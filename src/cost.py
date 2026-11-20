"""Vehicle-aware edge cost model.

The base cost of an edge is its OSM ``length`` in metres.  That value is
scaled by:

* vehicle restrictions (``maxheight`` / ``maxweight``) -> infinite cost,
* a highway-class multiplier when capacity metadata is missing,
* ``penalty_narrow`` for residential / living_street / service roads,
* the severity of every obstacle whose Haversine radius covers the edge.

The returned callable also exposes ``min_multiplier`` so that A* can build
an admissible Haversine heuristic.
"""

from __future__ import annotations

import ast
import math
import re
from typing import Any, Iterable, Mapping, Sequence

EARTH_RADIUS_M = 6_371_008.8

NARROW_HIGHWAYS = {"residential", "living_street", "service"}

# Fallback multiplier used when an edge has no maxheight/maxweight metadata.
# Lower is better (primary roads), higher is a detour penalty.
HIGHWAY_MULTIPLIERS = {
    "motorway": 0.80,
    "motorway_link": 0.85,
    "trunk": 0.90,
    "trunk_link": 0.95,
    "primary": 1.00,
    "primary_link": 1.05,
    "secondary": 1.10,
    "secondary_link": 1.15,
    "tertiary": 1.20,
    "tertiary_link": 1.25,
    "unclassified": 1.50,
    "residential": 2.00,
    "living_street": 2.20,
    "service": 2.50,
    "road": 1.50,
}
DEFAULT_HIGHWAY_MULTIPLIER = 1.50

_NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS-84 points, in metres."""

    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = phi2 - phi1
    d_lambda = math.radians(float(lon2) - float(lon1))

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def node_latlon(G, node) -> tuple[float, float]:
    """Return ``(lat, lon)`` for an OSMnx node.

    OSMnx stores latitude in ``y`` and longitude in ``x``.  ``lat``/``lon``
    are accepted as a fallback for graphs written by other tools.
    """

    data = G.nodes[node]
    lat = data.get("y", data.get("lat"))
    lon = data.get("x", data.get("lon"))
    if lat is None or lon is None:
        raise KeyError(f"Node {node!r} has no y/x (lat/lon) coordinates")
    return float(lat), float(lon)


def _parse_measure(value: Any) -> float | None:
    """Parse OSM values such as ``4``, ``"4.5 m"``, ``["3", "4"]``."""

    if value is None:
        return None
    if isinstance(value, (list, tuple, set)):
        parsed = [_parse_measure(item) for item in value]
        parsed = [item for item in parsed if item is not None]
        return min(parsed) if parsed else None
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        text = str(value).strip().lower()
        if not text or text in {"none", "no", "default", "unknown", "nan"}:
            return None
        match = _NUMBER_RE.search(text)
        if not match:
            return None
        number = float(match.group())
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _highway_types(value: Any) -> list[str]:
    """Normalise ``highway`` which may be a string or an OSM list."""

    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip().lower() for item in value if str(item).strip()]

    text = str(value).strip()
    if text.startswith("[") and text.endswith("]"):
        try:
            parsed = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            parsed = [item.strip(" '\"") for item in text.strip("[]").split(",")]
        if isinstance(parsed, (list, tuple, set)):
            return [str(item).strip().lower() for item in parsed if str(item).strip()]

    return [text.lower()] if text else []


def _normalise_obstacles(obstacles: Any) -> list[tuple[float, float, float, float]]:
    """Return obstacles as ``(lat, lon, severity, radius_m)`` tuples."""

    if obstacles is None:
        return []

    if hasattr(obstacles, "to_dict"):
        obstacles = obstacles.to_dict("records")

    normalised: list[tuple[float, float, float, float]] = []
    for obstacle in obstacles:
        if not isinstance(obstacle, Mapping):
            continue

        lat = _parse_measure(obstacle.get("lat"))
        lon = _parse_measure(obstacle.get("lon"))
        if lat is None or lon is None:
            continue

        severity = _parse_measure(obstacle.get("severity"))
        if severity is None or severity <= 0:
            severity = 1.0

        radius = _parse_measure(obstacle.get("radius_m"))
        if radius is None or radius < 0:
            radius = 0.0

        normalised.append((lat, lon, severity, radius))

    return normalised


def _obstacle_multiplier(
    lat: float,
    lon: float,
    obstacles: Sequence[tuple[float, float, float, float]],
) -> float:
    """Largest obstacle severity covering the point (1.0 when clear)."""

    multiplier = 1.0
    for obs_lat, obs_lon, severity, radius in obstacles:
        if haversine(lat, lon, obs_lat, obs_lon) <= radius:
            multiplier = max(multiplier, severity)
    return multiplier


def _edge_midpoint(G, u, v, edge_data: Mapping) -> tuple[float, float]:
    """Representative point of an edge, using its geometry when available."""

    geometry = edge_data.get("geometry")
    if geometry is not None and hasattr(geometry, "interpolate"):
        try:
            point = geometry.interpolate(0.5, normalized=True)
            return float(point.y), float(point.x)
        except (ValueError, TypeError, AttributeError):
            pass

    lat1, lon1 = node_latlon(G, u)
    lat2, lon2 = node_latlon(G, v)
    return (lat1 + lat2) / 2.0, (lon1 + lon2) / 2.0


def obstacle_coverage(G, obstacles: Any, *, radius_override: float | None = None):
    """Diagnose obstacle coverage against edge midpoints.

    Returns one report entry per obstacle with the nearest edge distance and
    the number of edges whose midpoint falls inside the obstacle radius.
    ``radius_override`` is useful when testing a larger detection radius.
    """

    normalised = _normalise_obstacles(obstacles)
    if not normalised:
        return []

    if G.is_multigraph():
        edge_iter = G.edges(keys=True, data=True)
    else:
        edge_iter = ((u, v, None, data) for u, v, data in G.edges(data=True))

    edges = []
    for u, v, _key, edge_data in edge_iter:
        lat, lon = _edge_midpoint(G, u, v, edge_data)
        edges.append((u, v, edge_data.get("highway"), lat, lon))

    report = []
    for index, (obs_lat, obs_lon, severity, radius) in enumerate(
        normalised, start=1
    ):
        effective_radius = radius_override if radius_override is not None else radius
        nearest_distance = math.inf
        nearest_edge = None
        within_radius = 0

        for u, v, highway, lat, lon in edges:
            distance = haversine(obs_lat, obs_lon, lat, lon)
            if distance < nearest_distance:
                nearest_distance = distance
                nearest_edge = (u, v, highway)
            if distance <= effective_radius:
                within_radius += 1

        report.append(
            {
                "index": index,
                "lat": obs_lat,
                "lon": obs_lon,
                "severity": severity,
                "radius_m": effective_radius,
                "min_distance_m": nearest_distance,
                "nearest_edge": nearest_edge,
                "edges_within_radius": within_radius,
            }
        )

    return report


def _minimum_multiplier(
    vehicle_profile: Mapping,
    obstacles: Sequence[tuple[float, float, float, float]],
) -> float:
    """Smallest possible positive multiplier, for an admissible heuristic."""

    candidates = [1.0, *HIGHWAY_MULTIPLIERS.values()]

    penalty = _parse_measure(vehicle_profile.get("penalty_narrow"))
    if penalty is not None and penalty > 0:
        candidates.append(penalty)

    for _, _, severity, _ in obstacles:
        if severity > 0:
            candidates.append(severity)

    return min(candidates)


def build_cost_function(
    G,
    vehicle_profile: Mapping | None,
    obstacles: Any = None,
    *,
    debug: bool = False,
):
    """Build a ``cost(u, v, edge_data)`` callable for ``G``.

    The callable returns a float cost; unreachable edges return
    ``float("inf")``.  It carries ``min_multiplier`` for A* and ``stats`` for
    diagnostics.  With ``debug=True`` a few sample edges and obstacle hits
    are printed to the terminal.
    """

    profile = vehicle_profile or {}
    max_height = _parse_measure(profile.get("max_height_m"))
    max_weight = _parse_measure(profile.get("max_weight_ton"))

    penalty_narrow = _parse_measure(profile.get("penalty_narrow"))
    if penalty_narrow is None or penalty_narrow <= 0:
        penalty_narrow = 1.0

    normalised_obstacles = _normalise_obstacles(obstacles)
    cache: dict[tuple[Any, Any, int], float] = {}
    stats = {
        "calls": 0,
        "obstacle_hits": 0,
        "impassable": 0,
        "max_obstacle_multiplier": 1.0,
    }

    if debug:
        print(
            "[cost] build_cost_function: "
            f"max_height={max_height}, max_weight={max_weight}, "
            f"penalty_narrow={penalty_narrow}, "
            f"obstacles={len(normalised_obstacles)}"
        )

    def cost(u, v, edge_data) -> float:
        cache_key = (u, v, id(edge_data))
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        stats["calls"] += 1

        length = _parse_measure(edge_data.get("length"))
        if length is None or length < 0:
            lat1, lon1 = node_latlon(G, u)
            lat2, lon2 = node_latlon(G, v)
            length = haversine(lat1, lon1, lat2, lon2)

        edge_height = _parse_measure(edge_data.get("maxheight"))
        edge_weight = _parse_measure(edge_data.get("maxweight"))

        if (
            max_height is not None
            and edge_height is not None
            and edge_height < max_height
        ):
            stats["impassable"] += 1
            if debug and stats["impassable"] <= 3:
                print(
                    f"[cost] IMPASSABLE edge {u}->{v}: "
                    f"maxheight={edge_height} < kendaraan {max_height}"
                )
            cache[cache_key] = math.inf
            return math.inf

        if (
            max_weight is not None
            and edge_weight is not None
            and edge_weight < max_weight
        ):
            stats["impassable"] += 1
            if debug and stats["impassable"] <= 3:
                print(
                    f"[cost] IMPASSABLE edge {u}->{v}: "
                    f"maxweight={edge_weight} < kendaraan {max_weight}"
                )
            cache[cache_key] = math.inf
            return math.inf

        highways = _highway_types(edge_data.get("highway"))
        multiplier = 1.0

        has_restriction_data = edge_height is not None or edge_weight is not None
        if not has_restriction_data:
            if highways:
                multiplier *= max(
                    HIGHWAY_MULTIPLIERS.get(hw, DEFAULT_HIGHWAY_MULTIPLIER)
                    for hw in highways
                )
            else:
                multiplier *= DEFAULT_HIGHWAY_MULTIPLIER

        if any(hw in NARROW_HIGHWAYS for hw in highways):
            multiplier *= penalty_narrow

        base_multiplier = multiplier
        obstacle_multiplier = 1.0

        if normalised_obstacles:
            lat, lon = _edge_midpoint(G, u, v, edge_data)
            obstacle_multiplier = _obstacle_multiplier(
                lat, lon, normalised_obstacles
            )
            if obstacle_multiplier > 1.0:
                stats["obstacle_hits"] += 1
                stats["max_obstacle_multiplier"] = max(
                    stats["max_obstacle_multiplier"], obstacle_multiplier
                )
            multiplier *= obstacle_multiplier

        total = length * multiplier
        cache[cache_key] = total

        if debug and stats["calls"] <= 3:
            print(
                f"[cost] sample #{stats['calls']}: edge {u}->{v} "
                f"hw={highways} length={length:.2f}m "
                f"base_mult={base_multiplier:.2f} "
                f"obstacle_mult={obstacle_multiplier:.2f} "
                f"total={total:.2f}"
            )

        if debug and obstacle_multiplier > 1.0 and stats["obstacle_hits"] <= 5:
            print(
                f"[cost] HIT obstacle #{stats['obstacle_hits']}: edge {u}->{v} "
                f"cost={total:.2f} (obstacle x{obstacle_multiplier:.2f})"
            )

        return total

    cost.min_multiplier = _minimum_multiplier(profile, normalised_obstacles)
    cost.stats = stats
    cost.debug = debug
    return cost
