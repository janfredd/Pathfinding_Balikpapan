"""Shared helpers for the search algorithms."""

from __future__ import annotations

import time

from ..cost import haversine, node_latlon


def iter_out_edges(G, node):
    """Yield ``(neighbour, edge_data)`` for directed, multigraph-safe edges."""

    for neighbour, payload in G[node].items():
        if G.is_multigraph():
            for edge_data in payload.values():
                yield neighbour, edge_data
        else:
            yield neighbour, payload


def reconstruct_path(came_from, node):
    """Rebuild a path from a ``came_from`` mapping."""

    path = [node]
    while node in came_from:
        node = came_from[node]
        path.append(node)
    path.reverse()
    return path


def elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000.0


def make_heuristic(G, destination, cost_fn):
    """Haversine distance scaled by the smallest cost multiplier."""

    min_multiplier = float(getattr(cost_fn, "min_multiplier", 1.0))
    dest_lat, dest_lon = node_latlon(G, destination)

    def heuristic(node) -> float:
        lat, lon = node_latlon(G, node)
        return haversine(lat, lon, dest_lat, dest_lon) * min_multiplier

    return heuristic
