"""Interactive Streamlit map for Balikpapan route finding.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import folium
import osmnx as ox
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from src.algorithms import a_star, dijkstra, greedy
from src.cost import build_cost_function, obstacle_coverage
from src.graph_loader import load_graph
from src.visualize import (
    FREE_TILES,
    estimate_minutes,
    path_length_m,
    route_coordinates,
)

PROJECT_ROOT = Path(__file__).resolve().parent
GRAPH_PATH = PROJECT_ROOT / "data" / "balikpapan_drive.graphml"
PROFILES_PATH = PROJECT_ROOT / "config" / "vehicle_profile.json"
OBSTACLES_PATH = PROJECT_ROOT / "data" / "obstacles.csv"

BALIKPAPAN_CENTER = (-1.2379, 116.8529)
BALIKPAPAN_ZOOM = 13

ALGORITHMS = {
    "A*": (a_star.find_path, "#1f77b4"),
    "Dijkstra": (dijkstra.find_path, "#2ca02c"),
    "Greedy": (greedy.find_path, "#d62728"),
}

PROFILE_HELP = {
    "default": (
        "Kendaraan besar standar (misal: truk engkel/bus). "
        "Batas tinggi 4m, berat 20 ton. Penalti jalan sempit: 5x."
    ),
    "oversize": (
        "Kendaraan sangat besar (misal: truk trailer/kontainer). "
        "Batas tinggi 4.5m, berat 40 ton. Penalti jalan sempit: 10x."
    ),
}

CLICK_MODE_ROUTE = "Rute (Start/End)"
CLICK_MODE_OBSTACLE = "Hambatan"
CLICK_MODES = (CLICK_MODE_ROUTE, CLICK_MODE_OBSTACLE)

BASELINE_COLOR = "#6c757d"
OBSTACLE_COLOR = "#ff7f0e"
OBSTACLE_COLUMNS = [
    "id",
    "lat",
    "lon",
    "type",
    "severity",
    "radius_m",
    "road_name",
    "source",
    "assumption",
]

st.set_page_config(
    page_title="Pathfinding Balikpapan",
    layout="wide",
)


def get_graph():
    return load_graph(GRAPH_PATH)


def get_profiles() -> dict:
    with PROFILES_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def get_obstacles() -> pd.DataFrame:
    if not OBSTACLES_PATH.exists():
        return pd.DataFrame(columns=OBSTACLE_COLUMNS)
    return pd.read_csv(OBSTACLES_PATH)


def get_active_obstacles() -> pd.DataFrame:
    """Gabungkan hambatan yang dipilih di peta dengan hambatan CSV."""

    frames = []

    custom = st.session_state.custom_obstacles
    if custom:
        frames.append(pd.DataFrame(custom))

    if st.session_state.get("include_csv_obstacles", True):
        csv_obstacles = get_obstacles()
        if not csv_obstacles.empty:
            frames.append(csv_obstacles)

    if not frames:
        return pd.DataFrame(columns=OBSTACLE_COLUMNS)
    return pd.concat(frames, ignore_index=True, sort=False)


def init_state() -> None:
    defaults = {
        "start": None,
        "end": None,
        "last_click": None,
        "results": None,
        "result_meta": None,
        "display_algorithm": "A*",
        "custom_obstacles": [],
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def clear_results() -> None:
    st.session_state.results = None
    st.session_state.result_meta = None


def reset_selection() -> None:
    st.session_state.start = None
    st.session_state.end = None
    clear_results()


def reset_last_click() -> None:
    st.session_state.last_click = None


def remove_obstacle(index: int) -> None:
    obstacles = st.session_state.custom_obstacles
    st.session_state.custom_obstacles = [
        obstacle
        for position, obstacle in enumerate(obstacles)
        if position != index
    ]
    clear_results()


def clear_custom_obstacles() -> None:
    st.session_state.custom_obstacles = []
    clear_results()


def format_point(point: tuple[float, float] | None) -> str:
    if point is None:
        return "Belum dipilih"
    return f"{point[0]:.6f}, {point[1]:.6f}"


def add_custom_obstacle(point: tuple[float, float]) -> None:
    obstacles = st.session_state.custom_obstacles
    next_id = max(
        (int(obstacle.get("id", 0)) for obstacle in obstacles),
        default=0,
    ) + 1
    severity = float(st.session_state.get("obstacle_severity", 5.0))
    radius = float(st.session_state.get("obstacle_radius_m", 200.0))

    st.session_state.custom_obstacles = [
        *obstacles,
        {
            "id": next_id,
            "lat": point[0],
            "lon": point[1],
            "type": "manual",
            "severity": severity,
            "radius_m": radius,
            "road_name": "Titik peta",
            "source": "Dipilih langsung di peta",
            "assumption": "Hambatan buatan pengguna",
        },
    ]


def handle_map_click(map_data: dict | None) -> None:
    clicked = (map_data or {}).get("last_clicked")
    if not clicked:
        return

    try:
        lat = float(clicked["lat"])
        lng = float(clicked["lng"])
    except (KeyError, TypeError, ValueError):
        return

    point = (round(lat, 7), round(lng, 7))
    if st.session_state.last_click == point:
        return

    st.session_state.last_click = point

    if st.session_state.get("click_mode") == CLICK_MODE_OBSTACLE:
        add_custom_obstacle(point)
        clear_results()
        st.rerun()

    if st.session_state.start is None:
        st.session_state.start = point
        st.session_state.end = None
    elif st.session_state.end is None:
        st.session_state.end = point
    else:
        st.session_state.start = point
        st.session_state.end = None

    clear_results()
    st.rerun()


def _obstacle_count(obstacles: pd.DataFrame | None) -> int:
    if obstacles is None:
        return 0
    return int(len(obstacles))


def run_scenario(
    graph,
    origin_node,
    dest_node,
    profile: dict,
    obstacles: pd.DataFrame | None,
    label: str,
) -> dict:
    """Jalankan semua algoritma untuk satu skenario."""

    print(
        f"\n[app] Skenario {label}: "
        f"hambatan={_obstacle_count(obstacles)} titik"
    )

    cost_fn = build_cost_function(graph, profile, obstacles, debug=True)
    print(
        f"[app] cost_fn KUSTOM dibuat (id={id(cost_fn)}, "
        f"min_multiplier={cost_fn.min_multiplier})"
    )

    results = {}
    for name, (algorithm, color) in ALGORITHMS.items():
        print(f"[app] {label} | {name}: find_path(..., cost_fn kustom)")
        path, total_cost, explored, elapsed = algorithm(
            graph, origin_node, dest_node, cost_fn=cost_fn
        )
        print(
            f"[app] {label} | {name}: cost={total_cost:.2f}, "
            f"path_nodes={len(path)}, explored={explored}, "
            f"elapsed={elapsed:.2f}ms"
        )
        distance_m = path_length_m(graph, path) if path else 0.0
        results[name] = {
            "path": path,
            "coords": route_coordinates(graph, path) if path else [],
            "cost": total_cost,
            "explored": explored,
            "elapsed_ms": elapsed,
            "distance_m": distance_m,
            "eta_minutes": estimate_minutes(distance_m) if path else None,
            "color": color,
        }

    print(f"[cost] statistik {label}: {cost_fn.stats}")
    return results


def run_comparison(
    graph,
    start: tuple[float, float],
    end: tuple[float, float],
    profile_name: str,
    obstacles: pd.DataFrame,
):
    """Hitung rute tanpa hambatan dan dengan hambatan untuk dibandingkan."""

    profiles = get_profiles()
    profile = profiles[profile_name]
    active_obstacles = obstacles if obstacles is not None and not obstacles.empty else None

    print("\n" + "=" * 70)
    print(
        "[app] Cari Rute (perbandingan): "
        f"hambatan={_obstacle_count(active_obstacles)} titik, "
        f"profil={profile_name}"
    )

    if active_obstacles is not None:
        coverage = obstacle_coverage(graph, active_obstacles)
        total_affected = 0
        for item in coverage:
            nearest = item["nearest_edge"]
            print(
                f"[obstacle] #{item['index']} "
                f"({item['lat']:.4f}, {item['lon']:.4f}) "
                f"radius={item['radius_m']:.0f}m severity={item['severity']:.0f}: "
                f"edge terdekat {item['min_distance_m']:.1f}m {nearest}, "
                f"edge dalam radius={item['edges_within_radius']}"
            )
            total_affected += item["edges_within_radius"]
        print(f"[obstacle] total edge terpengaruh: {total_affected}")
    else:
        print("[app] Tidak ada hambatan aktif pada skenario dengan hambatan.")

    origin_node = ox.distance.nearest_nodes(graph, X=start[1], Y=start[0])
    dest_node = ox.distance.nearest_nodes(graph, X=end[1], Y=end[0])
    print(f"[app] node graph: {origin_node} -> {dest_node}")

    results = {
        "without": run_scenario(
            graph,
            origin_node,
            dest_node,
            profile,
            None,
            "TANPA hambatan",
        ),
        "with": run_scenario(
            graph,
            origin_node,
            dest_node,
            profile,
            active_obstacles,
            "DENGAN hambatan",
        ),
    }

    meta = {
        "origin_node": origin_node,
        "dest_node": dest_node,
        "profile": profile_name,
        "obstacle_count": _obstacle_count(active_obstacles),
        "custom_obstacle_count": len(st.session_state.custom_obstacles),
    }
    return results, meta


def route_tooltip(label: str, result: dict) -> str:
    cost = result["cost"]
    cost_text = f"{cost:,.2f}" if math.isfinite(cost) else "Tidak ditemukan"
    distance_km = result["distance_m"] / 1000.0
    eta_minutes = result.get("eta_minutes")
    eta_text = f"{eta_minutes:,.2f} menit" if eta_minutes is not None else "-"
    return (
        f"<b>{label}</b><br>"
        f"Total cost: {cost_text}<br>"
        f"Jarak: {distance_km:,.2f} km<br>"
        f"Estimasi waktu: {eta_text}"
    )


def _draw_route(route_map, result, label, *, color, dashed=False):
    coords = result.get("coords") or []
    tooltip = route_tooltip(label, result)

    if len(coords) >= 2:
        folium.PolyLine(
            locations=coords,
            weight=6,
            color=color,
            opacity=0.9,
            dash_array="8 8" if dashed else None,
            tooltip=tooltip,
            popup=folium.Popup(tooltip, max_width=320),
        ).add_to(route_map)
    elif coords:
        folium.CircleMarker(
            location=coords[0],
            radius=8,
            color=color,
            fill=True,
            fill_opacity=0.9,
            tooltip=tooltip,
        ).add_to(route_map)


def build_map(start, end, obstacles, selected_name=None, comparison=None):
    route_map = folium.Map(
        location=list(BALIKPAPAN_CENTER),
        zoom_start=BALIKPAPAN_ZOOM,
        tiles=FREE_TILES,
        control_scale=True,
    )

    if start is not None:
        folium.Marker(
            location=list(start),
            tooltip="Start",
            popup=f"Start<br>{format_point(start)}",
            icon=folium.Icon(color="green", icon="play"),
        ).add_to(route_map)

    if end is not None:
        folium.Marker(
            location=list(end),
            tooltip="End",
            popup=f"End<br>{format_point(end)}",
            icon=folium.Icon(color="red", icon="stop"),
        ).add_to(route_map)

    if obstacles is not None and not obstacles.empty:
        for _, obstacle in obstacles.iterrows():
            try:
                lat = float(obstacle["lat"])
                lon = float(obstacle["lon"])
            except (KeyError, TypeError, ValueError):
                continue

            radius_value = obstacle.get("radius_m")
            radius = (
                float(radius_value)
                if pd.notna(radius_value)
                else 0.0
            )
            severity_value = obstacle.get("severity")
            severity = (
                float(severity_value)
                if pd.notna(severity_value)
                else 1.0
            )
            type_value = obstacle.get("type")
            obstacle_type = (
                "hambatan" if pd.isna(type_value) else str(type_value)
            )

            tooltip = (
                f"Hambatan: {obstacle_type}<br>"
                f"Severity: {severity:,.0f}<br>"
                f"Radius: {radius:,.0f} m"
            )
            folium.Circle(
                location=[lat, lon],
                radius=max(radius, 1.0),
                color=OBSTACLE_COLOR,
                weight=1,
                fill=True,
                fill_color=OBSTACLE_COLOR,
                fill_opacity=0.18,
                tooltip=tooltip,
                popup=folium.Popup(tooltip, max_width=260),
            ).add_to(route_map)
            folium.CircleMarker(
                location=[lat, lon],
                radius=4,
                color=OBSTACLE_COLOR,
                fill=True,
                fill_color=OBSTACLE_COLOR,
                fill_opacity=1.0,
            ).add_to(route_map)

    comparison = comparison or {}
    baseline_result = comparison.get("without", {}).get(selected_name)
    obstacle_result = comparison.get("with", {}).get(selected_name)

    focus_points = []
    if baseline_result and baseline_result.get("coords"):
        focus_points.extend(baseline_result["coords"])
        _draw_route(
            route_map,
            baseline_result,
            f"{selected_name} — Tanpa hambatan",
            color=BASELINE_COLOR,
            dashed=True,
        )

    if obstacle_result and obstacle_result.get("coords"):
        focus_points.extend(obstacle_result["coords"])
        _draw_route(
            route_map,
            obstacle_result,
            f"{selected_name} — Dengan hambatan",
            color=obstacle_result["color"],
        )

    if not focus_points:
        focus_points = [point for point in (start, end) if point is not None]

    if len(focus_points) >= 2:
        lats = [point[0] for point in focus_points]
        lons = [point[1] for point in focus_points]
        route_map.fit_bounds(
            [[min(lats), min(lons)], [max(lats), max(lons)]]
        )

    return route_map


def results_dataframe(results: dict) -> pd.DataFrame:
    rows = []
    for name, result in results.items():
        rows.append(
            {
                "Algoritma": name,
                "Cost": result["cost"] if math.isfinite(result["cost"]) else None,
                "Nodes Explored": result["explored"],
                "Waktu (ms)": result["elapsed_ms"],
                "Node Rute": len(result["path"]),
                "Jarak (km)": (
                    result["distance_m"] / 1000.0 if result["path"] else None
                ),
                "Estimasi Waktu (menit)": result.get("eta_minutes"),
            }
        )
    return pd.DataFrame(rows)


def _valid_cost(result):
    if not result or not result["path"] or not math.isfinite(result["cost"]):
        return None
    return result["cost"]


def _valid_distance_km(result):
    if not result or not result["path"]:
        return None
    return result["distance_m"] / 1000.0


def _valid_eta(result):
    if not result or not result["path"]:
        return None
    return result.get("eta_minutes")


def comparison_dataframe(comparison: dict) -> pd.DataFrame:
    rows = []
    for name in ALGORITHMS:
        baseline = comparison.get("without", {}).get(name)
        obstacle = comparison.get("with", {}).get(name)

        baseline_cost = _valid_cost(baseline)
        obstacle_cost = _valid_cost(obstacle)
        delta_cost = None
        if baseline_cost is not None and obstacle_cost is not None:
            delta_cost = obstacle_cost - baseline_cost

        route_changed = None
        if baseline and obstacle and baseline["path"] and obstacle["path"]:
            route_changed = (
                "Ya" if baseline["coords"] != obstacle["coords"] else "Tidak"
            )

        rows.append(
            {
                "Algoritma": name,
                "Cost tanpa": baseline_cost,
                "Cost dengan": obstacle_cost,
                "Selisih cost": delta_cost,
                "Jarak tanpa (km)": _valid_distance_km(baseline),
                "Jarak dengan (km)": _valid_distance_km(obstacle),
                "ETA tanpa (menit)": _valid_eta(baseline),
                "ETA dengan (menit)": _valid_eta(obstacle),
                "Rute berubah": route_changed,
            }
        )
    return pd.DataFrame(rows)


def render_scenario_metrics(title: str, result: dict | None) -> None:
    st.markdown(f"**{title}**")
    if result and result["path"]:
        cols = st.columns(4)
        cols[0].metric("Cost", f"{result['cost']:,.2f}")
        cols[1].metric("Jarak", f"{result['distance_m'] / 1000.0:,.2f} km")
        cols[2].metric(
            "Estimasi Waktu", f"{result['eta_minutes']:,.2f} menit"
        )
        cols[3].metric("Node Rute", len(result["path"]))
    else:
        st.warning(f"{title}: rute tidak ditemukan.")


init_state()
profiles = get_profiles()
profile_options = sorted(profiles)
if st.session_state.get("profile_name") not in profiles:
    st.session_state.profile_name = (
        "default" if "default" in profiles else profile_options[0]
    )

st.sidebar.title("Kontrol Rute")
st.sidebar.radio(
    "Mode klik peta",
    options=list(CLICK_MODES),
    key="click_mode",
    on_change=reset_last_click,
    help=(
        "Pilih 'Rute' untuk menetapkan Start/End. Pilih 'Hambatan' lalu "
        "klik peta untuk menambah titik hambatan."
    ),
)
st.sidebar.caption(
    "Mode Rute: klik peta sekali untuk Start (hijau), klik lagi untuk End "
    "(merah). Mode Hambatan: setiap klik menambah hambatan baru."
)

st.sidebar.markdown(f"**Start:** `{format_point(st.session_state.start)}`")
st.sidebar.markdown(f"**End:** `{format_point(st.session_state.end)}`")

st.sidebar.divider()
current_profile = st.session_state.profile_name
st.sidebar.selectbox(
    "Profil kendaraan",
    options=profile_options,
    key="profile_name",
    on_change=clear_results,
    help=PROFILE_HELP.get(current_profile, "Pilih profil kendaraan."),
)
st.sidebar.caption(
    "Default: truk engkel/bus, tinggi maks. 4 m dan berat 20 ton, "
    "penalti jalan sempit 5x. Oversize: truk trailer/kontainer, "
    "tinggi maks. 4.5 m dan berat 40 ton, penalti jalan sempit 10x."
)

st.sidebar.divider()
st.sidebar.subheader("Hambatan")
st.sidebar.number_input(
    "Tingkat hambatan (severity)",
    min_value=1.0,
    max_value=50.0,
    value=5.0,
    step=1.0,
    key="obstacle_severity",
    help="Semakin tinggi, semakin besar biaya edge yang terkena hambatan.",
)
st.sidebar.number_input(
    "Radius hambatan (meter)",
    min_value=10.0,
    max_value=2000.0,
    value=200.0,
    step=10.0,
    key="obstacle_radius_m",
    help="Edge yang titik tengahnya berada dalam radius ini akan terkena penalti.",
)
st.sidebar.checkbox(
    "Sertakan hambatan bawaan (CSV)",
    value=True,
    key="include_csv_obstacles",
    on_change=clear_results,
)

custom_obstacles = st.session_state.custom_obstacles
if custom_obstacles:
    st.sidebar.markdown(f"**Hambatan manual: {len(custom_obstacles)} titik**")
    for index, obstacle in enumerate(custom_obstacles):
        label_col, delete_col = st.sidebar.columns([4, 1])
        label_col.markdown(
            f"`{obstacle['lat']:.5f}, {obstacle['lon']:.5f}` · "
            f"S{obstacle['severity']:.0f} · R{obstacle['radius_m']:.0f} m"
        )
        delete_col.button(
            "×",
            key=f"delete_obstacle_{index}",
            on_click=remove_obstacle,
            args=(index,),
            help="Hapus hambatan ini",
        )
    st.sidebar.button(
        "Hapus semua hambatan",
        on_click=clear_custom_obstacles,
        width="stretch",
    )
else:
    st.sidebar.caption(
        "Belum ada hambatan manual. Pilih mode 'Hambatan' lalu klik peta."
    )

st.sidebar.divider()
st.sidebar.radio(
    "Algoritma ditampilkan",
    options=list(ALGORITHMS),
    key="display_algorithm",
)

st.sidebar.divider()
search_clicked = st.sidebar.button(
    "Cari Rute",
    type="primary",
    width="stretch",
)
st.sidebar.button(
    "Reset Titik",
    on_click=reset_selection,
    width="stretch",
)

if search_clicked:
    if st.session_state.start is None or st.session_state.end is None:
        st.sidebar.warning("Tentukan Start dan End dengan mengklik peta.")
    else:
        clear_results()
        with st.spinner(
            "Menjalankan A*, Dijkstra, dan Greedy untuk kedua skenario..."
        ):
            try:
                results, meta = run_comparison(
                    get_graph(),
                    st.session_state.start,
                    st.session_state.end,
                    st.session_state.profile_name,
                    get_active_obstacles(),
                )
            except Exception as exc:
                st.sidebar.error(f"Gagal mencari rute: {exc}")
            else:
                st.session_state.results = results
                st.session_state.result_meta = meta

results = st.session_state.results
selected_name = st.session_state.display_algorithm
comparison = results
active_obstacles = get_active_obstacles()

st.title("Pathfinding Balikpapan")
st.caption(
    "Pilih Start dan End dengan mengklik peta, tambahkan hambatan bila perlu "
    "lewat mode **Hambatan**, lalu tekan **Cari Rute**. Hasil menampilkan "
    "perbandingan rute **tanpa hambatan** dan **dengan hambatan** sekaligus."
)

if comparison:
    st.markdown(f"### Algoritma: {selected_name}")
    render_scenario_metrics(
        "Tanpa hambatan",
        comparison.get("without", {}).get(selected_name),
    )
    render_scenario_metrics(
        "Dengan hambatan",
        comparison.get("with", {}).get(selected_name),
    )

    baseline = comparison.get("without", {}).get(selected_name)
    obstacle = comparison.get("with", {}).get(selected_name)
    if (
        baseline
        and obstacle
        and baseline["path"]
        and obstacle["path"]
        and math.isfinite(baseline["cost"])
        and math.isfinite(obstacle["cost"])
    ):
        delta_cost = obstacle["cost"] - baseline["cost"]
        delta_distance = (
            obstacle["distance_m"] - baseline["distance_m"]
        ) / 1000.0
        st.caption(
            f"Perubahan akibat hambatan: cost "
            f"{delta_cost:+,.2f}, jarak {delta_distance:+,.2f} km. "
            "Garis abu-abu putus-putus = tanpa hambatan, garis berwarna = "
            "dengan hambatan."
        )

route_map = build_map(
    st.session_state.start,
    st.session_state.end,
    active_obstacles,
    selected_name,
    comparison,
)
map_data = st_folium(
    route_map,
    key="balikpapan_map",
    height=620,
    use_container_width=True,
    returned_objects=["last_clicked"],
)

if comparison:
    st.subheader("Perbandingan Rute: Tanpa vs Dengan Hambatan")
    table = comparison_dataframe(comparison)
    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        column_config={
            "Cost tanpa": st.column_config.NumberColumn(
                "Cost tanpa", format="%.2f"
            ),
            "Cost dengan": st.column_config.NumberColumn(
                "Cost dengan", format="%.2f"
            ),
            "Selisih cost": st.column_config.NumberColumn(
                "Selisih cost", format="%+.2f"
            ),
            "Jarak tanpa (km)": st.column_config.NumberColumn(
                "Jarak tanpa (km)", format="%.2f"
            ),
            "Jarak dengan (km)": st.column_config.NumberColumn(
                "Jarak dengan (km)", format="%.2f"
            ),
            "ETA tanpa (menit)": st.column_config.NumberColumn(
                "ETA tanpa (menit)", format="%.2f"
            ),
            "ETA dengan (menit)": st.column_config.NumberColumn(
                "ETA dengan (menit)", format="%.2f"
            ),
        },
    )

    for scenario_key, scenario_label in (
        ("without", "tanpa hambatan"),
        ("with", "dengan hambatan"),
    ):
        valid_results = [
            (name, result)
            for name, result in comparison.get(scenario_key, {}).items()
            if result["path"] and math.isfinite(result["cost"])
        ]
        if valid_results:
            best_name, best_result = min(
                valid_results, key=lambda item: item[1]["cost"]
            )
            st.caption(
                f"Cost terendah {scenario_label}: **{best_name}** "
                f"({best_result['cost']:,.2f}, "
                f"{best_result['distance_m'] / 1000.0:,.2f} km, "
                f"ETA {best_result['eta_minutes']:,.2f} menit)."
            )

    st.caption(
        "Garis abu-abu putus-putus pada peta adalah rute tanpa hambatan; "
        "garis berwarna adalah rute dengan hambatan. Pilih algoritma di "
        "sidebar untuk mengganti pasangan rute yang ditampilkan."
    )

    with st.expander("Detail performa algoritma"):
        st.markdown("**Tanpa hambatan**")
        st.dataframe(
            results_dataframe(comparison["without"]),
            width="stretch",
            hide_index=True,
            column_config={
                "Cost": st.column_config.NumberColumn(
                    "Cost", format="%.2f"
                ),
                "Waktu (ms)": st.column_config.NumberColumn(
                    "Waktu (ms)", format="%.2f"
                ),
                "Jarak (km)": st.column_config.NumberColumn(
                    "Jarak (km)", format="%.2f"
                ),
                "Estimasi Waktu (menit)": st.column_config.NumberColumn(
                    "Estimasi Waktu (menit)", format="%.2f"
                ),
            },
        )
        st.markdown("**Dengan hambatan**")
        st.dataframe(
            results_dataframe(comparison["with"]),
            width="stretch",
            hide_index=True,
            column_config={
                "Cost": st.column_config.NumberColumn(
                    "Cost", format="%.2f"
                ),
                "Waktu (ms)": st.column_config.NumberColumn(
                    "Waktu (ms)", format="%.2f"
                ),
                "Jarak (km)": st.column_config.NumberColumn(
                    "Jarak (km)", format="%.2f"
                ),
                "Estimasi Waktu (menit)": st.column_config.NumberColumn(
                    "Estimasi Waktu (menit)", format="%.2f"
                ),
            },
        )

    meta = st.session_state.result_meta
    if meta:
        st.caption(
            f"Node graph: {meta['origin_node']} -> {meta['dest_node']} | "
            f"Profil: {meta['profile']} | "
            f"Hambatan aktif: {meta['obstacle_count']} titik "
            f"({meta['custom_obstacle_count']} manual)."
        )
        if meta["obstacle_count"] == 0:
            st.info(
                "Belum ada hambatan aktif, sehingga kedua skenario memakai "
                "biaya yang sama. Tambahkan hambatan lewat mode **Hambatan** "
                "atau aktifkan hambatan CSV."
            )

handle_map_click(map_data)
