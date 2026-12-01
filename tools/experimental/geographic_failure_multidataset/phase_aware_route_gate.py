"""Small, fail-closed gate for one source-observed lateral phase edge.

This verifies an evidence packet; it does not edit a map, binary, or native
route graph. Candidate discovery and raw map inspection belong to the frozen
evidence producer.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
import math
from typing import Any


ROUTE_ONLY_BLOCKERS = frozenset({
    "converter_goal_sample85_route_unreachable",
    "converter_native_scope_excluded",
})


class PhaseGateError(ValueError):
    """The evidence does not justify a route-only overlay."""


def shortest_path(graph: Mapping[int, Sequence[int]], start: int, goal: int) -> list[int] | None:
    """Breadth-first path using the frozen directed successor graph."""
    previous: dict[int, int | None] = {start: None}
    queue = deque([start])
    while queue:
        lane = queue.popleft()
        if lane == goal:
            break
        for target in graph.get(lane, ()):
            target = int(target)
            if target not in previous:
                previous[target] = lane
                queue.append(target)
    if goal not in previous:
        return None
    path: list[int] = []
    lane: int | None = goal
    while lane is not None:
        path.append(lane)
        lane = previous[lane]
    return list(reversed(path))


def _require(facts: Mapping[str, Any], required: Mapping[str, Any], label: str) -> None:
    for key, value in required.items():
        if facts.get(key) != value:
            raise PhaseGateError(f"{label}.{key} is {facts.get(key)!r}; expected {value!r}")


def verify_phase_route(
    *,
    start_lane: int,
    goal_lane: int,
    source_route: Sequence[int],
    successor_graph: Mapping[int, Sequence[int]],
    phase_edge: tuple[int, int],
    lanelet2: Mapping[str, Any],
    opendrive: Mapping[str, Any],
    physical_blockers: Sequence[str],
) -> dict[str, Any]:
    """Prove a single legal lateral edge completes an otherwise exact route.

    Lanelet2 and OpenDRIVE facts must already be tied to the exact source map
    bytes by the producer. This gate checks their required values and rejects
    any physical blocker outside the frozen route-only pair.
    """
    route = [int(lane) for lane in source_route]
    start_lane, goal_lane = int(start_lane), int(goal_lane)
    phase_from, phase_to = map(int, phase_edge)
    if len(route) < 2 or route[0] != start_lane or route[-1] != goal_lane:
        raise PhaseGateError("source route endpoints differ from the fixed start/goal")
    route_edges = list(zip(route, route[1:]))
    if route_edges.count((phase_from, phase_to)) != 1:
        raise PhaseGateError("source route must contain the exact phase edge once")

    _require(lanelet2, {
        "from_lane": phase_from,
        "to_lane": phase_to,
        "directly_shared_boundary": True,
        "source_role": "left",
        "target_role": "right",
        "source_one_way": "yes",
        "target_one_way": "yes",
        "source_subtype": "highway",
        "target_subtype": "highway",
        "boundary_way_type": "line_thin",
        "boundary_way_subtype": "dashed",
        "native_left_neighbor": phase_to,
        "germany_vehicle_can_change_lane": True,
        "loader_error_count": 0,
        "access_restrictions": [],
    }, "lanelet2")
    try:
        errors = [float(opendrive.get("source_centerline_match_error_m", float("inf"))),
                  float(opendrive.get("target_centerline_match_error_m", float("inf"))),
                  float(opendrive.get("shared_boundary_match_error_m", float("inf")))]
    except (TypeError, ValueError, OverflowError) as exc:
        raise PhaseGateError("Lanelet2/OpenDRIVE match errors must be finite nonnegative numbers") from exc
    _require(opendrive, {
        "same_lane_section": True,
        "adjacent_lanes": True,
        "same_direction": True,
        "road_mark_type": "broken",
        "lane_change": "both",
    }, "opendrive")
    if not all(math.isfinite(error) and 0 <= error < 0.5 for error in errors):
        raise PhaseGateError("Lanelet2/OpenDRIVE match errors must be in [0, 0.5) m")

    blockers = frozenset(map(str, physical_blockers))
    if blockers != ROUTE_ONLY_BLOCKERS:
        raise PhaseGateError(f"physical blockers are not route-only: {sorted(blockers)}")
    graph = {int(source): sorted({int(target) for target in targets})
             for source, targets in successor_graph.items()}
    graph_nodes = set(graph)
    graph_nodes.update(target for targets in graph.values() for target in targets)
    required_nodes = {start_lane, goal_lane, phase_from, phase_to}
    if not required_nodes.issubset(graph_nodes):
        raise PhaseGateError(f"frozen graph is missing required route vertices: {sorted(required_nodes - graph_nodes)}")
    if shortest_path(graph, start_lane, goal_lane) is not None:
        raise PhaseGateError("historic successor-only route must remain unreachable")
    if phase_to in graph.get(phase_from, []):
        raise PhaseGateError("phase edge must be absent from the frozen successor graph")
    for source, target in route_edges:
        if (source, target) != (phase_from, phase_to) and target not in graph.get(source, []):
            raise PhaseGateError(f"non-lateral route successor is missing: {source}->{target}")

    # Work on a private copy. The caller's serialized graph is never mutated.
    overlay = {source: list(targets) for source, targets in graph.items()}
    overlay[phase_from] = sorted(set(overlay.get(phase_from, []) + [phase_to]))
    if any(target not in overlay.get(source, []) for source, target in route_edges):
        raise PhaseGateError("the source route is incomplete after the one-edge overlay")
    overlay_path = shortest_path(overlay, start_lane, goal_lane)
    if overlay_path is None:
        raise PhaseGateError("one-edge overlay does not reach the fixed goal")
    return {
        "historic_successor_only_reachable": False,
        "temporary_phase_overlay_reachable": True,
        "phase_edge": {"from": phase_from, "to": phase_to},
        "source_route": route,
        "temporary_overlay_shortest_path": overlay_path,
        "exit_lanes_changed": False,
    }
