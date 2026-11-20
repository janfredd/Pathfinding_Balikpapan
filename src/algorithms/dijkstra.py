"""Uniform-cost (Dijkstra) search."""

from __future__ import annotations

import heapq
import itertools
import math
import time

from ._common import elapsed_ms, iter_out_edges, reconstruct_path


def find_path(G, origin, dest, cost_fn):
    """Find the minimum-cost path.

    Returns ``(path, total_cost, nodes_explored, elapsed_ms)``.
    """

    start = time.perf_counter()

    if origin not in G or dest not in G:
        return [], math.inf, 0, elapsed_ms(start)
    if origin == dest:
        return [origin], 0.0, 0, elapsed_ms(start)

    counter = itertools.count()
    open_heap = [(0.0, next(counter), origin)]
    came_from = {}
    g_score = {origin: 0.0}
    closed = set()
    explored = 0

    while open_heap:
        cost_so_far, _, node = heapq.heappop(open_heap)
        if node in closed:
            continue

        closed.add(node)
        explored += 1

        if node == dest:
            path = reconstruct_path(came_from, dest)
            return path, cost_so_far, explored, elapsed_ms(start)

        for neighbour, edge_data in iter_out_edges(G, node):
            if neighbour in closed:
                continue

            edge_cost = cost_fn(node, neighbour, edge_data)
            if not math.isfinite(edge_cost):
                continue

            new_cost = cost_so_far + edge_cost
            if new_cost < g_score.get(neighbour, math.inf):
                g_score[neighbour] = new_cost
                came_from[neighbour] = node
                heapq.heappush(open_heap, (new_cost, next(counter), neighbour))

    return [], math.inf, explored, elapsed_ms(start)
