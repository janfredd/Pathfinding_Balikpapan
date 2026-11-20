"""Folium visualisation of a computed route."""

from __future__ import annotations

import html
import webbrowser
from pathlib import Path

import folium

FREE_TILES = "OpenStreetMap"
AVERAGE_SPEED_KMH = 40.0


def estimate_minutes(distance_m: float) -> float:
    """Estimated travel time in minutes at 40 km/h."""

    return (float(distance_m) / 1000.0) / AVERAGE_SPEED_KMH * 60.0


def route_coordinates(G, path):
    coordinates = []
    for node in path:
        data = G.nodes[node]
        lat = data.get("y", data.get("lat"))
        lon = data.get("x", data.get("lon"))
        if lat is None or lon is None:
            raise KeyError(f"Node {node!r} has no y/x (lat/lon) coordinates")
        coordinates.append((float(lat), float(lon)))
    return coordinates


def path_length_m(G, path):
    """Sum the shortest parallel-edge length between consecutive nodes."""

    total = 0.0
    for u, v in zip(path, path[1:]):
        edge_data = G.get_edge_data(u, v)
        if edge_data is None:
            continue

        if G.is_multigraph():
            candidates = edge_data.values()
        else:
            candidates = (edge_data,)

        lengths = []
        for data in candidates:
            try:
                lengths.append(float(data.get("length")))
            except (TypeError, ValueError):
                continue
        if lengths:
            total += min(lengths)
    return total


def _route_tooltip(label, distance_m, total_cost):
    lines = [f"<b>{html.escape(str(label))}</b>"]
    lines.append(f"Total jarak: {distance_m / 1000.0:,.2f} km")
    lines.append(f"Estimasi waktu: {estimate_minutes(distance_m):,.2f} menit")
    if total_cost is not None:
        lines.append(f"Total cost: {total_cost:,.2f}")
    return "<br>".join(lines)


def render_route(
    G,
    path,
    output_html="results/route.html",
    *,
    open_browser=True,
    color="#1f77b4",
    label="route",
    total_cost=None,
):
    """Render ``path`` on a Folium map and (optionally) open it.

    Returns the :class:`pathlib.Path` of the written HTML file.
    """

    if not path:
        raise ValueError("Cannot render an empty path")

    coordinates = route_coordinates(G, path)
    distance_m = path_length_m(G, path)
    tooltip = _route_tooltip(label, distance_m, total_cost)

    output_path = Path(output_html)
    if output_path.parent == Path("."):
        output_path = Path("results") / output_path.name

    centre = coordinates[len(coordinates) // 2]
    route_map = folium.Map(location=centre, zoom_start=14, tiles=FREE_TILES)

    folium.PolyLine(
        coordinates,
        weight=10,
        color="#ffffff",
        opacity=0.9,
    ).add_to(route_map)

    folium.PolyLine(
        coordinates,
        weight=7,
        color=color,
        opacity=0.95,
        tooltip=tooltip,
        popup=folium.Popup(tooltip, max_width=320),
    ).add_to(route_map)

    folium.Marker(
        coordinates[0],
        tooltip="Origin",
        popup="Origin",
        icon=folium.Icon(color="green", icon="play"),
    ).add_to(route_map)

    folium.Marker(
        coordinates[-1],
        tooltip="Destination",
        popup="Destination",
        icon=folium.Icon(color="red", icon="stop"),
    ).add_to(route_map)

    lats = [lat for lat, _ in coordinates]
    lons = [lon for _, lon in coordinates]
    route_map.fit_bounds(
        [[min(lats), min(lons)], [max(lats), max(lons)]]
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    route_map.save(str(output_path))

    if open_browser:
        webbrowser.open(output_path.resolve().as_uri())

    return output_path
