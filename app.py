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
        return pd.DataFrame(columns=["id", "lat", "lon", "type", "severity", "radius_m"])
    return pd.read_csv(OBSTACLES_PATH)


def init_state() -> None:
    defaults = {
        "start": None,
        "end": None,
        "last_click": None,
        "results": None,
        "result_meta": None,
        "use_obstacles": True,
        "display_algorithm": "A*",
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


def format_point(point: tuple[float, float] | None) -> str:
    if point is None:
        return "Belum dipilih"
    return f"{point[0]:.6f}, {point[1]:.6f}"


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


def run_algorithms(
    graph,
    start: tuple[float, float],
    end: tuple[float, float],
    profile_name: str,
    use_obstacles: bool,
):
    profiles = get_profiles()
    obstacles = get_obstacles() if use_obstacles else None

    print("\n" + "=" * 70)
    print(
        "[app] Cari Rute: "
        f"obstacle={'AKTIF' if use_obstacles else 'NONAKTIF'}, "
        f"profil={profile_name}"
    )

    if use_obstacles and obstacles is not None:
        coverage = obstacle_coverage(graph, obstacles)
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
        print("[app] Obstacle nonaktif: obstacle_multiplier selalu 1.0")

    cost_fn = build_cost_function(
        graph, profiles[profile_name], obstacles, debug=True
    )
    print(
        f"[app] cost_fn KUSTOM dibuat (id={id(cost_fn)}, "
        f"min_multiplier={cost_fn.min_multiplier})"
    )

    origin_node = ox.distance.nearest_nodes(graph, X=start[1], Y=start[0])
    dest_node = ox.distance.nearest_nodes(graph, X=end[1], Y=end[0])
    print(f"[app] node graph: {origin_node} -> {dest_node}")

    results = {}
    for name, (algorithm, color) in ALGORITHMS.items():
        print(f"[app] {name}: find_path(..., cost_fn=cost_fn kustom)")
        path, total_cost, explored, elapsed = algorithm(
            graph, origin_node, dest_node, cost_fn=cost_fn
        )
        print(
            f"[app] {name}: cost={total_cost:.2f}, "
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

    print(f"[cost] statistik: {cost_fn.stats}")

    meta = {
        "origin_node": origin_node,
        "dest_node": dest_node,
        "profile": profile_name,
        "use_obstacles": use_obstacles,
    }
    return results, meta


def route_tooltip(name: str, result: dict) -> str:
    cost = result["cost"]
    cost_text = f"{cost:,.2f}" if math.isfinite(cost) else "Tidak ditemukan"
    distance_km = result["distance_m"] / 1000.0
    eta_minutes = result.get("eta_minutes")
    eta_text = f"{eta_minutes:,.2f} menit" if eta_minutes is not None else "-"
    return (
        f"<b>{name}</b><br>"
        f"Total cost: {cost_text}<br>"
        f"Jarak: {distance_km:,.2f} km<br>"
        f"Estimasi waktu: {eta_text}"
    )


def build_map(start, end, selected_name=None, selected_result=None):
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

    focus_points = []
    if selected_result and selected_result["coords"]:
        coords = selected_result["coords"]
        focus_points = coords
        if len(coords) >= 2:
            tooltip = route_tooltip(selected_name, selected_result)
            folium.PolyLine(
                locations=coords,
                weight=10,
                color="#ffffff",
                opacity=0.9,
            ).add_to(route_map)
            folium.PolyLine(
                locations=coords,
                weight=7,
                color=selected_result["color"],
                opacity=0.95,
                tooltip=tooltip,
                popup=folium.Popup(tooltip, max_width=320),
            ).add_to(route_map)
        else:
            folium.CircleMarker(
                location=coords[0],
                radius=8,
                color=selected_result["color"],
                fill=True,
                fill_opacity=0.9,
                tooltip=route_tooltip(selected_name, selected_result),
            ).add_to(route_map)
    else:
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


init_state()
profiles = get_profiles()
profile_options = sorted(profiles)
if st.session_state.get("profile_name") not in profiles:
    st.session_state.profile_name = (
        "default" if "default" in profiles else profile_options[0]
    )

st.sidebar.title("Kontrol Rute")
st.sidebar.caption(
    "Klik peta sekali untuk Start (hijau), klik lagi untuk End (merah). "
    "Klik berikutnya memulai rute baru."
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
st.sidebar.checkbox(
    "Gunakan obstacle",
    key="use_obstacles",
    on_change=clear_results,
)
st.sidebar.caption(
    "Mengubah profil atau obstacle mengosongkan hasil lama. "
    "Tekan Cari Rute lagi untuk menghitung ulang."
)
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
        with st.spinner("Menjalankan A*, Dijkstra, dan Greedy..."):
            try:
                results, meta = run_algorithms(
                    get_graph(),
                    st.session_state.start,
                    st.session_state.end,
                    st.session_state.profile_name,
                    st.session_state.use_obstacles,
                )
            except Exception as exc:
                st.sidebar.error(f"Gagal mencari rute: {exc}")
            else:
                st.session_state.results = results
                st.session_state.result_meta = meta

results = st.session_state.results
selected_name = st.session_state.display_algorithm
selected_result = results.get(selected_name) if results else None

st.title("Pathfinding Balikpapan")
st.caption(
    "Pilih titik awal dan tujuan dengan mengklik peta, lalu tekan "
    "**Cari Rute** untuk membandingkan A*, Dijkstra, dan Greedy."
)

if results:
    if selected_result and selected_result["path"]:
        metric_cols = st.columns(4)
        metric_cols[0].metric("Algoritma", selected_name)
        metric_cols[1].metric("Cost", f"{selected_result['cost']:,.2f}")
        metric_cols[2].metric(
            "Jarak",
            f"{selected_result['distance_m'] / 1000.0:,.2f} km",
        )
        metric_cols[3].metric(
            "Estimasi Waktu (menit)",
            f"{selected_result['eta_minutes']:,.2f}",
        )
    elif selected_result:
        st.warning(f"{selected_name} tidak menemukan rute untuk titik ini.")

route_map = build_map(
    st.session_state.start,
    st.session_state.end,
    selected_name,
    selected_result,
)
map_data = st_folium(
    route_map,
    key="balikpapan_map",
    height=620,
    use_container_width=True,
    returned_objects=["last_clicked"],
)

if results:
    st.subheader("Perbandingan Algoritma")
    table = results_dataframe(results)
    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        column_config={
            "Cost": st.column_config.NumberColumn("Cost", format="%.2f"),
            "Waktu (ms)": st.column_config.NumberColumn("Waktu (ms)", format="%.2f"),
            "Jarak (km)": st.column_config.NumberColumn("Jarak (km)", format="%.2f"),
            "Estimasi Waktu (menit)": st.column_config.NumberColumn(
                "Estimasi Waktu (menit)", format="%.2f"
            ),
        },
    )

    valid_results = [
        (name, result)
        for name, result in results.items()
        if result["path"] and math.isfinite(result["cost"])
    ]
    if valid_results:
        best_name, best_result = min(
            valid_results, key=lambda item: item[1]["cost"]
        )
        st.caption(
            f"Cost terendah: **{best_name}** "
            f"({best_result['cost']:,.2f}, "
            f"{best_result['distance_m'] / 1000.0:,.2f} km, "
            f"ETA {best_result['eta_minutes']:,.2f} menit)."
        )

    meta = st.session_state.result_meta
    if meta:
        obstacle_text = "aktif" if meta["use_obstacles"] else "nonaktif"
        st.caption(
            f"Node graph: {meta['origin_node']} -> {meta['dest_node']} | "
            f"Profil: {meta['profile']} | Obstacle: {obstacle_text}"
        )

handle_map_click(map_data)
