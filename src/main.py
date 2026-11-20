"""Command-line entry point for the Balikpapan pathfinding project."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import osmnx as ox
import pandas as pd

from src.algorithms import a_star, dijkstra, greedy
from src.cost import build_cost_function
from src.graph_loader import load_graph
from src.visualize import render_route

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GRAPH = PROJECT_ROOT / "data" / "balikpapan_drive.graphml"
DEFAULT_OBSTACLES = PROJECT_ROOT / "data" / "obstacles.csv"
DEFAULT_PROFILES = PROJECT_ROOT / "config" / "vehicle_profile.json"

ALGORITHMS = (
    ("A*", a_star.find_path, "#1f77b4"),
    ("Dijkstra", dijkstra.find_path, "#2ca02c"),
    ("Greedy", greedy.find_path, "#d62728"),
)


def _parse_coordinates(text: str, label: str) -> tuple[float, float]:
    parts = [part.strip() for part in text.replace(";", ",").split(",")]
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(
            f"{label} must be 'lat,lon' (got {text!r})"
        )
    try:
        lat, lon = (float(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"{label} must contain two numbers (got {text!r})"
        ) from exc
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise argparse.ArgumentTypeError(f"{label} is out of range: {text!r}")
    return lat, lon


def _prompt_coordinates(label: str) -> tuple[float, float]:
    while True:
        text = input(f"{label} (lat,lon): ").strip()
        try:
            return _parse_coordinates(text, label)
        except argparse.ArgumentTypeError as exc:
            print(f"  {exc}")


def _resolve_path(value: str | Path, default: Path) -> Path:
    if value is None:
        return default
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _load_profiles(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        profiles = json.load(handle)
    if not isinstance(profiles, dict) or not profiles:
        raise ValueError(f"No vehicle profiles found in {path}")
    return profiles


def _print_table(results, origin_node, dest_node):
    header = (
        f"{'Algorithm':<12}"
        f"{'Total cost':>16}"
        f"{'Nodes explored':>18}"
        f"{'Time (ms)':>14}"
        f"{'Path nodes':>13}"
    )
    print()
    print(f"Origin node: {origin_node}   Destination node: {dest_node}")
    print(header)
    print("-" * len(header))
    for name, path, total_cost, explored, elapsed in results:
        if path and math.isfinite(total_cost):
            cost_text = f"{total_cost:,.2f}"
            nodes_text = str(len(path))
        else:
            cost_text = "unreachable"
            nodes_text = "-"
        print(
            f"{name:<12}"
            f"{cost_text:>16}"
            f"{explored:>18}"
            f"{elapsed:>14.2f}"
            f"{nodes_text:>13}"
        )
    print()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Cari rute di Balikpapan dengan A*, Dijkstra, dan Greedy, "
            "lalu visualisasikan hasilnya dengan Folium."
        )
    )
    parser.add_argument(
        "--origin",
        help="Koordinat asal 'lat,lon' (interaktif jika kosong)",
    )
    parser.add_argument(
        "--dest",
        help="Koordinat tujuan 'lat,lon' (interaktif jika kosong)",
    )
    parser.add_argument(
        "--profile",
        default="default",
        help="Nama profil kendaraan di config/vehicle_profile.json",
    )
    parser.add_argument(
        "--graph",
        default=str(DEFAULT_GRAPH),
        help="Path ke file GraphML",
    )
    parser.add_argument(
        "--obstacles",
        default=str(DEFAULT_OBSTACLES),
        help="Path ke CSV obstacle",
    )
    parser.add_argument(
        "--ignore-obstacles",
        action="store_true",
        help="Abaikan obstacle (hanya cost jalan dan profil kendaraan)",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "results"),
        help="Folder untuk file HTML visualisasi",
    )
    return parser


def main(argv=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    origin = (
        _parse_coordinates(args.origin, "origin")
        if args.origin
        else _prompt_coordinates("Koordinat asal")
    )
    destination = (
        _parse_coordinates(args.dest, "destination")
        if args.dest
        else _prompt_coordinates("Koordinat tujuan")
    )

    profiles = _load_profiles(DEFAULT_PROFILES)
    if args.profile not in profiles:
        parser.error(
            f"Profil '{args.profile}' tidak ditemukan. "
            f"Pilihan: {', '.join(sorted(profiles))}"
        )
    vehicle_profile = profiles[args.profile]

    obstacles = []
    if not args.ignore_obstacles:
        obstacles_path = _resolve_path(args.obstacles, DEFAULT_OBSTACLES)
        if obstacles_path.exists():
            obstacles = pd.read_csv(obstacles_path)
            print(f"Obstacle dimuat: {len(obstacles)} dari {obstacles_path}")
        else:
            print(f"Peringatan: obstacle tidak ditemukan di {obstacles_path}")

    graph_path = _resolve_path(args.graph, DEFAULT_GRAPH)
    print(f"Memuat graph: {graph_path}")
    graph = load_graph(graph_path)
    print(f"Graph dimuat: {len(graph.nodes):,} node, {len(graph.edges):,} edge")

    origin_node = ox.distance.nearest_nodes(graph, X=origin[1], Y=origin[0])
    dest_node = ox.distance.nearest_nodes(
        graph, X=destination[1], Y=destination[0]
    )

    cost_fn = build_cost_function(graph, vehicle_profile, obstacles)

    results = []
    for name, algorithm, _ in ALGORITHMS:
        print(f"Menjalankan {name}...")
        path, total_cost, explored, elapsed = algorithm(
            graph, origin_node, dest_node, cost_fn=cost_fn
        )
        results.append((name, path, total_cost, explored, elapsed))

    _print_table(results, origin_node, dest_node)

    best_name = None
    best_cost = math.inf
    for name, path, total_cost, _, _ in results:
        if path and math.isfinite(total_cost) and total_cost < best_cost:
            best_name = name
            best_cost = total_cost

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    rendered = 0
    for (name, path, total_cost, _, _), (_, _, color) in zip(
        results, ALGORITHMS
    ):
        if not path:
            continue
        slug = name.lower().replace("*", "star").replace(" ", "_")
        output_html = output_dir / f"{slug}_route.html"
        render_route(
            graph,
            path,
            output_html,
            open_browser=(name == best_name),
            color=color,
            label=name,
            total_cost=total_cost,
        )
        print(f"Visualisasi {name}: {output_html}")
        rendered += 1

    if rendered == 0:
        print("Tidak ada rute yang dapat divisualisasikan.")
        return 1

    if best_name:
        print(f"Rute terbaik: {best_name} (cost {best_cost:,.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
