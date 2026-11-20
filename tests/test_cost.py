"""Unit tests for the vehicle-aware cost function."""

from __future__ import annotations

import math
import unittest

import networkx as nx

from src.cost import build_cost_function, haversine

PROFILE = {
    "max_height_m": 4.0,
    "max_weight_ton": 20.0,
    "penalty_narrow": 5.0,
}


def make_graph(**edge_attributes):
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=116.8000, y=-1.2000)
    graph.add_node(2, x=116.8100, y=-1.2000)
    attributes = {"length": 100.0}
    attributes.update(edge_attributes)
    graph.add_edge(1, 2, key=0, **attributes)
    return graph


def edge_data(graph):
    return next(iter(graph.edges(data=True)))[2]


class CostFunctionTests(unittest.TestCase):
    def test_primary_road_uses_fallback_multiplier_one(self):
        graph = make_graph(highway="primary")
        cost = build_cost_function(graph, PROFILE)
        self.assertAlmostEqual(cost(1, 2, edge_data(graph)), 100.0)

    def test_residential_gets_fallback_and_narrow_penalty(self):
        graph = make_graph(highway="residential")
        cost = build_cost_function(graph, PROFILE)
        # fallback 2.0 * penalty_narrow 5.0
        self.assertAlmostEqual(cost(1, 2, edge_data(graph)), 1000.0)

    def test_maxheight_below_vehicle_is_impassable(self):
        graph = make_graph(highway="primary", maxheight=3.0)
        cost = build_cost_function(graph, PROFILE)
        self.assertEqual(cost(1, 2, edge_data(graph)), math.inf)

    def test_maxweight_below_vehicle_is_impassable(self):
        graph = make_graph(highway="primary", maxweight=10.0)
        cost = build_cost_function(graph, PROFILE)
        self.assertEqual(cost(1, 2, edge_data(graph)), math.inf)

    def test_obstacle_inside_radius_multiplies_by_severity(self):
        graph = make_graph(highway="primary", maxheight=5.0, maxweight=30.0)
        obstacles = [
            {
                "lat": -1.2,
                "lon": 116.805,
                "severity": 3.0,
                "radius_m": 300.0,
            }
        ]
        cost = build_cost_function(graph, PROFILE, obstacles)
        self.assertAlmostEqual(cost(1, 2, edge_data(graph)), 300.0)

    def test_obstacle_outside_radius_has_no_effect(self):
        graph = make_graph(highway="primary", maxheight=5.0, maxweight=30.0)
        obstacles = [
            {
                "lat": -1.3,
                "lon": 116.9,
                "severity": 3.0,
                "radius_m": 100.0,
            }
        ]
        cost = build_cost_function(graph, PROFILE, obstacles)
        self.assertAlmostEqual(cost(1, 2, edge_data(graph)), 100.0)

    def test_missing_length_falls_back_to_haversine(self):
        graph = make_graph(highway="primary")
        data = edge_data(graph)
        data.pop("length")
        cost = build_cost_function(graph, PROFILE)
        expected = haversine(-1.2, 116.8, -1.2, 116.81)
        self.assertAlmostEqual(cost(1, 2, data), expected)

    def test_min_multiplier_is_exposed_for_a_star(self):
        graph = make_graph(highway="primary")
        cost = build_cost_function(graph, PROFILE)
        self.assertLessEqual(cost.min_multiplier, 1.0)


if __name__ == "__main__":
    unittest.main()
