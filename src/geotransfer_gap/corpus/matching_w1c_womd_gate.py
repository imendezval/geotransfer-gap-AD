"""W1c source eligibility screen for the frozen rich WOMD candidates."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box as shapely_box
from shapely.strtree import STRtree

from geotransfer_gap.corpus.matching_w1c import (
    angle_delta,
    control_disposition,
    resolve_following_alternatives,
    screen_braking_response,
    screen_control_lead,
    screen_control_map,
)


STEPS = tuple(range(10, 86))
LANE_ASSOCIATION_MAX_M = 3.5
LANE_HEADING_MAX_RAD = math.radians(25)
LANE_TIE_MARGIN_M = 0.25
CONFLICT_CROSSING_ANGLE_RAD = math.radians(20)


def _point_tuple(value: Mapping[str, Any]) -> tuple[float, float]:
    return float(value["x"]), float(value["y"])


def _state_by_step(actor: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    states = actor.get("states", {})
    return {int(step): dict(state) for step, state in states.items()}


def _point_segment(
    point: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> tuple[float, float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    size2 = dx * dx + dy * dy
    if size2 <= 1e-12:
        return math.dist(point, a), a[0], a[1]
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / size2))
    x, y = a[0] + t * dx, a[1] + t * dy
    return math.dist(point, (x, y)), x, y


class _LaneIndex:
    """Cache source centerline segments and use a conservative spatial shortlist."""

    def __init__(self, lanes: Mapping[int, Mapping[str, Any]]):
        self.lanes = lanes
        self.segments: dict[int, list[tuple[Any, ...]]] = {}
        self.bounds: dict[int, tuple[float, float, float, float]] = {}
        self.lines: dict[int, LineString] = {}
        for raw_id, lane in lanes.items():
            lane_id = int(raw_id)
            coords = [_point_tuple(value) for value in lane.get("centerline", ())]
            if len(coords) < 2:
                self.segments[lane_id] = []
                continue
            self.bounds[lane_id] = (
                min(point[0] for point in coords),
                min(point[1] for point in coords),
                max(point[0] for point in coords),
                max(point[1] for point in coords),
            )
            self.lines[lane_id] = LineString(coords)
            self.segments[lane_id] = [
                (
                    start,
                    end,
                    math.atan2(end[1] - start[1], end[0] - start[0]),
                    min(start[0], end[0]),
                    min(start[1], end[1]),
                    max(start[0], end[0]),
                    max(start[1], end[1]),
                )
                for start, end in zip(coords, coords[1:])
                if math.dist(start, end) > 1e-12
            ]
        self.tree_lane_ids = list(self.lines)
        self.tree = STRtree([self.lines[lane_id] for lane_id in self.tree_lane_ids]) if self.tree_lane_ids else None

    def nearest(self, point: tuple[float, float], heading: float) -> int | None:
        candidates: list[tuple[float, float, int]] = []
        x, y = point
        radius = LANE_ASSOCIATION_MAX_M
        if self.tree is None:
            return None
        lane_indices = self.tree.query(shapely_box(x - radius, y - radius, x + radius, y + radius))
        for raw_index in lane_indices:
            lane_id = self.tree_lane_ids[int(raw_index)]
            best_distance, best_heading = math.inf, math.inf
            for start, end, tangent, seg_min_x, seg_min_y, seg_max_x, seg_max_y in self.segments[lane_id]:
                if (
                    x < seg_min_x - radius
                    or x > seg_max_x + radius
                    or y < seg_min_y - radius
                    or y > seg_max_y + radius
                ):
                    continue
                distance, _, _ = _point_segment(point, start, end)
                heading_error = angle_delta(heading, tangent)
                if (distance, heading_error) < (best_distance, best_heading):
                    best_distance, best_heading = distance, heading_error
            if best_distance <= radius and best_heading <= LANE_HEADING_MAX_RAD:
                candidates.append((best_distance, best_heading, lane_id))
        candidates.sort()
        if not candidates:
            return None
        if len(candidates) > 1 and candidates[1][0] - candidates[0][0] < LANE_TIE_MARGIN_M:
            return None
        return candidates[0][2]


def _nearest_lane(
    point: tuple[float, float], heading: float, lane_index: _LaneIndex
) -> int | None:
    return lane_index.nearest(point, heading)


def _directed_successors(
    lane_features: Mapping[int, Mapping[str, Any]],
) -> tuple[dict[int, list[int]], list[dict[str, Any]]]:
    successors: dict[int, list[int]] = {}
    failures: list[dict[str, Any]] = []
    lane_ids = {int(lane_id) for lane_id in lane_features}
    entries_by_target = {
        int(target): set(int(value) for value in target_lane.get("entry_lanes", ()))
        for target, target_lane in lane_features.items()
    }
    for raw_id, lane in lane_features.items():
        lane_id = int(raw_id)
        exits = {int(value) for value in lane.get("exit_lanes", ())}
        if any(target not in lane_ids for target in exits):
            failures.append({"lane_id": lane_id, "reason": "exit_lane_missing_from_map"})
        for target in sorted(exits & lane_ids):
            if lane_id not in entries_by_target[target]:
                failures.append(
                    {
                        "lane_id": lane_id,
                        "target_lane_id": target,
                        "reason": "exit_entry_link_not_reciprocal",
                    }
                )
        successors[lane_id] = sorted(
            target for target in exits & lane_ids if lane_id in entries_by_target[target]
        )
    return successors, failures


def _lane_transition_coverage(
    lane_by_step: Mapping[int, int | None],
    lanes: Mapping[int, Mapping[str, Any]],
    successors: Mapping[int, list[int]],
) -> list[dict[str, Any]]:
    failures = []
    for step in range(10, 85):
        left, right = lane_by_step.get(step), lane_by_step.get(step + 1)
        if left is None or right is None:
            failures.append({"step": step + 1, "reason": "ego_lane_association_missing"})
        elif left != right and right not in successors.get(int(left), ()):
            failures.append(
                {
                    "step": step + 1,
                    "from_lane": int(left),
                    "to_lane": int(right),
                    "reason": "ego_route_lane_transition_not_directed_successor",
                }
            )
    for lane_id in {value for value in lane_by_step.values() if value is not None}:
        if lane_id not in lanes:
            failures.append({"lane_id": lane_id, "reason": "ego_route_lane_missing"})
    return failures


def _oriented_box(state: Mapping[str, Any]) -> Polygon:
    x, y, heading = float(state["x"]), float(state["y"]), float(state["heading"])
    half_length = float(state["length"]) / 2.0
    half_width = float(state["width"]) / 2.0
    c, s = math.cos(heading), math.sin(heading)
    return Polygon(
        [
            (x + a * c - b * s, y + a * s + b * c)
            for a, b in (
                (-half_length, -half_width),
                (half_length, -half_width),
                (half_length, half_width),
                (-half_length, half_width),
            )
        ]
    )


def _segment_heading_near(line: LineString, point: Point) -> float | None:
    coords = list(line.coords)
    if len(coords) < 2:
        return None
    index = min(
        range(len(coords) - 1),
        key=lambda i: LineString([coords[i], coords[i + 1]]).distance(point),
    )
    a, b = coords[index], coords[index + 1]
    if math.dist(a, b) <= 1e-12:
        return None
    return math.atan2(b[1] - a[1], b[0] - a[0])


def _possible_crossing_conflicts(
    route_lane_ids: set[int],
    lane_features: Mapping[int, Mapping[str, Any]],
    successors: Mapping[int, list[int]],
    lane_index: _LaneIndex,
) -> list[dict[str, Any]]:
    route_neighbors = set(route_lane_ids)
    for lane_id in route_lane_ids:
        route_neighbors.update(successors.get(lane_id, ()))
        lane = lane_features.get(lane_id, {})
        for key in ("left_neighbor", "right_neighbor"):
            relation = lane.get(key) or ()
            for value in relation:
                target = value.get("feature_id") if isinstance(value, Mapping) else value
                if target is not None:
                    route_neighbors.add(int(target))
    route_lines = {lane_id: lane_index.lines[lane_id] for lane_id in route_lane_ids if lane_id in lane_index.lines}
    conflicts = []
    for raw_id, lane in lane_features.items():
        lane_id = int(raw_id)
        if lane_id in route_neighbors or len(lane.get("centerline", ())) < 2:
            continue
        other = lane_index.lines.get(lane_id)
        if other is None:
            continue
        for route_id, route in route_lines.items():
            intersection = route.intersection(other)
            if intersection.is_empty:
                continue
            points = [intersection] if isinstance(intersection, Point) else list(getattr(intersection, "geoms", ()))
            for crossing in points:
                if not isinstance(crossing, Point):
                    continue
                route_heading = _segment_heading_near(route, crossing)
                other_heading = _segment_heading_near(other, crossing)
                if route_heading is None or other_heading is None:
                    continue
                angle = angle_delta(route_heading, other_heading)
                crossing_angle = min(angle, abs(math.pi - angle))
                if crossing_angle >= CONFLICT_CROSSING_ANGLE_RAD:
                    conflicts.append(
                        {
                            "route_lane_id": int(route_id),
                            "conflicting_lane_id": lane_id,
                            "crossing_angle_degrees": math.degrees(crossing_angle),
                        }
                    )
                    break
    return conflicts


def _compress_signal_states(states: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, int, str], list[int]] = defaultdict(list)
    for row in states:
        grouped[(int(row["lane_id"]), int(row["state"]), str(row.get("state_name") or ""))].append(int(row["step"]))
    runs = []
    for (lane_id, state, state_name), steps in sorted(grouped.items()):
        ordered = sorted(set(steps))
        if not ordered:
            continue
        first = previous = ordered[0]
        for step in ordered[1:]:
            if step == previous + 1:
                previous = step
                continue
            runs.append({"lane_id": lane_id, "state": state, "state_name": state_name, "first_step": first, "last_step": previous})
            first = previous = step
        runs.append({"lane_id": lane_id, "state": state, "state_name": state_name, "first_step": first, "last_step": previous})
    return runs


def screen_womd_map(
    candidate: Mapping[str, Any],
    lane_features: Mapping[int, Mapping[str, Any]],
    successors: Mapping[int, list[int]],
    link_failures: list[dict[str, Any]],
    lane_index: _LaneIndex,
) -> dict[str, Any]:
    ego_id = int(candidate["ego_id"])
    actors = candidate["actors"]
    ego_actor = actors.get(ego_id)
    if ego_actor is None:
        return {
            "evidence": {"coverage_complete": False, "coverage_failures": [{"reason": "ego_actor_missing"}]},
            "screen": screen_control_map({"coverage_complete": False}),
        }
    ego_states = _state_by_step(ego_actor)
    ego_lane_by_step = {
        step: _nearest_lane(
            (float(state["x"]), float(state["y"])), float(state["heading"]), lane_index
        )
        for step, state in ego_states.items()
        if step in STEPS
    }
    route_lane_ids = {int(value) for value in ego_lane_by_step.values() if value is not None}
    coverage_failures = _lane_transition_coverage(ego_lane_by_step, lane_features, successors)
    coverage_failures.extend(
        failure
        for failure in link_failures
        if int(failure.get("lane_id", -1)) in route_lane_ids
        or int(failure.get("target_lane_id", -1)) in route_lane_ids
    )
    for lane_id in route_lane_ids:
        lane = lane_features.get(lane_id, {})
        for key in ("left_neighbor", "right_neighbor"):
            for neighbor in lane.get(key) or ():
                target = neighbor.get("feature_id") if isinstance(neighbor, Mapping) else neighbor
                if target is not None and int(target) not in lane_features:
                    coverage_failures.append(
                        {
                            "lane_id": lane_id,
                            "neighbor_lane_id": int(target),
                            "reason": "route_neighbor_lane_missing_from_map",
                        }
                    )
    if len(ego_states.keys() & set(STEPS)) != len(STEPS):
        coverage_failures.append({"reason": "ego_source_horizon_incomplete"})
    for lane_id in route_lane_ids:
        lane = lane_features.get(lane_id)
        if lane is None or len(lane.get("centerline", ())) < 2:
            coverage_failures.append({"lane_id": lane_id, "reason": "route_lane_geometry_missing"})

    ego_boxes = {
        step: _oriented_box(state)
        for step, state in ego_states.items()
        if step in STEPS
        and state.get("dimension_supported")
        and float(state.get("length", 0.0)) > 0
        and float(state.get("width", 0.0)) > 0
    }
    if len(ego_boxes) != len(STEPS):
        coverage_failures.append({"reason": "ego_measured_footprint_dimensions_unavailable"})
    crosswalk_hits = []
    for feature_id, raw_polygon in candidate["map"].get("crosswalks", {}).items():
        try:
            polygon = Polygon([_point_tuple(value) for value in raw_polygon])
            if polygon.is_empty or not polygon.is_valid:
                raise ValueError("invalid source crosswalk polygon")
        except Exception as exc:
            coverage_failures.append(
                {"feature_id": int(feature_id), "reason": "crosswalk_geometry_unavailable", "error": type(exc).__name__}
            )
            continue
        steps = sorted(step for step, box in ego_boxes.items() if polygon.intersects(box))
        if steps:
            crosswalk_hits.append({"feature_id": int(feature_id), "ego_box_intersection_steps": steps})

    route_stop_signs = []
    for feature_id, feature in candidate["map"].get("stop_signs", {}).items():
        lane_ids = {int(value) for value in feature.get("lane_ids", ())}
        missing_lane_ids = sorted(lane_ids - set(lane_features))
        if missing_lane_ids:
            coverage_failures.append(
                {
                    "feature_id": int(feature_id),
                    "lane_ids": missing_lane_ids,
                    "reason": "stop_sign_lane_missing_from_map",
                }
            )
        if lane_ids & route_lane_ids:
            route_stop_signs.append(int(feature_id))

    route_dynamic_states = []
    for raw_step, states in candidate["map"].get("dynamic_lane_states", {}).items():
        step = int(raw_step)
        if step not in STEPS:
            continue
        for state in states:
            lane_id = int(state["lane_id"])
            if lane_id in route_lane_ids:
                route_dynamic_states.append(
                    {"step": step, "lane_id": lane_id, "state": int(state["state"]), "state_name": state.get("state_name")}
                )
            elif lane_id not in lane_features:
                coverage_failures.append(
                    {"step": step, "lane_id": lane_id, "reason": "dynamic_state_lane_missing"}
                )

    conflicts = _possible_crossing_conflicts(route_lane_ids, lane_features, successors, lane_index)
    route_dynamic_state_runs = _compress_signal_states(route_dynamic_states)
    coverage_complete = not coverage_failures
    evidence = {
        "coverage_complete": coverage_complete,
        "coverage_failures": coverage_failures,
        "route_lane_ids": sorted(route_lane_ids),
        "ego_lanelet_by_step": {str(step): lane_id for step, lane_id in sorted(ego_lane_by_step.items())},
        "crosswalk_ego_box_intersection_steps": sorted(
            {step for row in crosswalk_hits for step in row["ego_box_intersection_steps"]}
        ),
        "route_linked_stop_signs": sorted(route_stop_signs),
        "route_linked_signal_states": route_dynamic_state_runs,
        "regulatory_role_conflict": False,
        "potential_conflict_without_resolved_control": bool(conflicts),
        "potential_conflicts": conflicts,
    }
    return {
        "evidence": evidence,
        "screen": screen_control_map(evidence),
        "crosswalks": crosswalk_hits,
        "route_stop_sign_ids": sorted(route_stop_signs),
        "route_dynamic_lane_states": route_dynamic_state_runs,
        "potential_conflicts": conflicts,
        "successor_edges": {
            str(lane_id): list(targets)
            for lane_id, targets in sorted(successors.items())
            if lane_id in route_lane_ids
        },
    }


def _classify_actor_kind(value: Any) -> bool:
    name = str(value).lower()
    return "vehicle" in name or name in {"1", "vehicle"}


def _actor_lane_states(
    candidate: dict[str, Any],
    lane_features: Mapping[int, Mapping[str, Any]],
    lane_index: _LaneIndex,
) -> tuple[dict[int, dict[int, dict[str, Any]]], dict[int, list[int]], list[dict[str, Any]]]:
    actors: dict[int, dict[int, dict[str, Any]]] = {}
    lane_by_actor: dict[int, list[int]] = {}
    for raw_actor_id, actor in candidate["actors"].items():
        actor_id = int(raw_actor_id)
        states = _state_by_step(actor)
        lane_ids = []
        for step in STEPS:
            if step not in states:
                continue
            state = states[step]
            lane_id = _nearest_lane(
                (float(state["x"]), float(state["y"])), float(state["heading"]), lane_index
            )
            state["lane_id"] = lane_id
            if "dimension_supported" not in state:
                state["dimension_supported"] = bool(actor.get("dimension_supported", False))
            if "length" not in state:
                state["length"] = float(actor.get("length_m") or 0.0)
            if "width" not in state:
                state["width"] = float(actor.get("width_m") or 0.0)
            lane_ids.append(lane_id)
        actors[actor_id] = states
        lane_by_actor[actor_id] = lane_ids
    return actors, lane_by_actor, []


def screen_womd_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Assign directed WOMD lanes and return compact source-gate evidence."""
    candidate["actors"] = {int(actor_id): actor for actor_id, actor in candidate["actors"].items()}
    lane_features = {int(lane_id): lane for lane_id, lane in candidate["map"]["lane_features"].items()}
    lane_index = _LaneIndex(lane_features)
    successors, link_failures = _directed_successors(lane_features)
    actors, _, _ = _actor_lane_states(candidate, lane_features, lane_index)
    # Keep lane assignments only in memory for source-evidence calculations.
    for actor_id, states in actors.items():
        candidate["actors"][actor_id]["states"] = states
    map_result = screen_womd_map(candidate, lane_features, successors, link_failures, lane_index)
    ego_id = int(candidate["ego_id"])
    ego = actors.get(ego_id, {})
    lead_screens = []
    excluded_outside_scored_interval = []
    for actor_id, actor in actors.items():
        if actor_id == ego_id or not _classify_actor_kind(candidate["actors"][actor_id].get("type")):
            continue
        if not (set(actor) & set(STEPS)):
            valid_steps = sorted(int(step) for step in candidate["actors"][actor_id].get("valid_steps", actor))
            excluded_outside_scored_interval.append(
                {
                    "actor_id": actor_id,
                    "valid_step_count": len(valid_steps),
                    "first_last_valid_step": [valid_steps[0], valid_steps[-1]] if valid_steps else None,
                }
            )
            continue
        screen = screen_control_lead(ego, actor, directed_successors=successors)
        if screen["disposition"] == "no_observed_lead_exposure":
            continue
        lead_screens.append(
            {
                "actor_id": actor_id,
                "disposition": screen["disposition"],
                "observed_common_steps": len(screen["observed_common_steps"]),
                "first_last_common_step": (
                    [min(screen["observed_common_steps"]), max(screen["observed_common_steps"])]
                    if screen["observed_common_steps"] else None
                ),
                "longest_confirmed_run": screen["longest_confirmed_run"],
                "confirmed_sample_count": len(screen.get("confirmed_steps", ())),
                "potential_sample_count": len(screen.get("potential_steps", ())),
                "dimension_unknown_sample_count": len(screen.get("dimension_unknown_plausible_steps", ())),
                "same_lane_support_fraction_over_76": screen["same_lane_support_fraction_over_76"],
                "lane_relation_counts": dict(
                    __import__("collections").Counter(
                        sample.get("lane_relation", "unknown") for sample in screen["samples"]
                    )
                ),
                "signed_gap_min_max_m": _minmax(
                    [sample["signed_gap_m"] for sample in screen["samples"] if sample["signed_gap_m"] is not None]
                ),
                "relative_speed_min_max_mps": _minmax(
                    [sample["relative_speed_mps"] for sample in screen["samples"]]
                ),
            }
        )
    candidate_statuses = candidate.get("candidate_statuses", {})
    if candidate_statuses.get("longitudinal_following"):
        following = _screen_womd_following(candidate, actors, successors, lead_screens)
        map_disposition = map_result["screen"]["disposition"]
        if map_disposition != "eligible_clear":
            disposition = map_disposition
        elif following["disposition"] == "eligible_braking_response":
            disposition = "eligible_braking_response"
        else:
            disposition = "unresolved"
    elif candidate_statuses.get("uncontested_control"):
        disposition = control_disposition(lead_screens, map_result["screen"])
        following = None
    else:
        following = None
        disposition = "task_outside_frozen_scope"
    return {
        "scenario_id": candidate["identity"]["scenario_id"],
        "stage": int(candidate["identity"]["stage"]),
        "w1a_candidate_statuses": dict(candidate_statuses),
        "source_disposition": disposition,
        "ego_valid_sample_count_steps10_85": len(set(ego) & set(STEPS)),
        "actor_lead_screens": lead_screens,
        "actors_without_valid_scored_observations_excluded": sorted(
            excluded_outside_scored_interval, key=lambda row: row["actor_id"]
        ),
        "map": map_result,
        "following": following,
        "directed_link_failures": link_failures,
    }


def _minmax(values: list[float]) -> list[float] | None:
    return [min(values), max(values)] if values else None


def _screen_womd_following(
    candidate: Mapping[str, Any],
    actors: Mapping[int, Mapping[int, Mapping[str, Any]]],
    successors: Mapping[int, list[int]],
    lead_screens: list[dict[str, Any]],
) -> dict[str, Any]:
    w1a = candidate.get("w1a_features", {})
    lead_feature = w1a.get("following_lead") or {}
    lead_id = lead_feature.get("id", lead_feature.get("track_id"))
    if lead_id is None or int(lead_id) not in actors:
        return {
            "disposition": "unresolved",
            "reason": "frozen_w1a_lead_actor_missing_from_rich_source",
            "lead_id": int(lead_id) if lead_id is not None else None,
        }
    lead_id = int(lead_id)
    primary = screen_braking_response(
        actors.get(int(candidate["ego_id"]), {}),
        actors[lead_id],
        directed_successors=successors,
    )
    plausible = [
        {
            "lead_id": lead_id,
            "disposition": primary["disposition"],
            "possible_same_lane_response": primary["disposition"] in ("eligible_braking_response", "unresolved"),
        }
    ]
    alternative_ids = [
        int(row["actor_id"])
        for row in lead_screens
        if int(row["actor_id"]) != lead_id and row["disposition"] in ("exposure", "unresolved")
    ]
    for actor_id in alternative_ids:
        plausible.append(
            {
                "lead_id": actor_id,
                "disposition": "unresolved",
                "possible_same_lane_response": True,
            }
        )
    resolution = resolve_following_alternatives(plausible)
    if primary["disposition"] != "eligible_braking_response" and resolution["disposition"] == "not_supported":
        resolution = {
            "disposition": "unresolved",
            "reason": "frozen_w1a_braking_response_not_reverified",
            "selected": {"lead_id": lead_id, "disposition": primary["disposition"]},
        }
    return {
        "disposition": resolution["disposition"],
        "lead_id": lead_id,
        "primary": primary,
        "alternatives": alternative_ids,
        "resolution_reason": resolution.get("reason"),
    }


__all__ = ["screen_womd_candidate"]
