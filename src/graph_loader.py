"""Load the Balikpapan road network from a GraphML file."""

from __future__ import annotations

from pathlib import Path

import osmnx as ox


def load_graph(path: str | Path = "data/balikpapan_drive.graphml"):
    """Load an OSMnx graph from ``path``.

    Parameters
    ----------
    path:
        GraphML file produced by :mod:`download_graph` or another OSMnx
        export.

    Returns
    -------
    networkx.MultiDiGraph
        The road network with ``x``/``y`` node attributes and edge
        ``length``/``highway`` attributes.
    """

    graph_path = Path(path)
    if not graph_path.exists():
        raise FileNotFoundError(
            f"Graph file not found: {graph_path.resolve()}. "
            "Run download_graph.py first or pass a valid --graph path."
        )

    return ox.load_graphml(str(graph_path))
