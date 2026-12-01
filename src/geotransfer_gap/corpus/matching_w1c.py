"""Outcome-blind source eligibility primitives for the W1c matching review.

This module deliberately accepts already sampled, source-valid observations.
It does not fill validity gaps or infer motion between absent observations.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any


STEPS = tuple(range(10, 86))
SAME_DIRECTION_RAD = math.radians(15.0)
LEAD_CORRIDOR_LATERAL_M = 3.5
CONTROL_LEAD_GAP_MAX_M = 30.0
CONTROL_LEAD_SUSTAINED_STEPS = 5
FOLLOWING_LANE_SUPPORT_MIN = 0.80
FOLLOWING_INITIAL_GAP_MIN_M = 3.0
FOLLOWING_INITIAL_GAP_MAX_M = 50.0
BRAKING_LEAD_SPEED_DROP_MIN_MPS = 2.0
BRAKING_EGO_RESPONSE_DROP_MIN_MPS = 1.0
BRAKING_RESPONSE_LOOKAHEAD_STEPS = 15


def angle_delta(a: float, b: float) -> float:
    """Return the absolute wrapped angular difference in radians."""
    return abs((float(a) - float(b) + math.pi) % (2 * math.pi) - math.pi)


def contiguous_runs(steps: Iterable[int]) -> list[tuple[int, ...]]:
    """Partition observed step IDs; gaps always split episodes."""
    ordered = sorted(set(int(step) for step in steps))
    if not ordered:
        return []
    result: list[list[int]] = [[ordered[0]]]
    for step in ordered[1:]:
        if step == result[-1][-1] + 1:
            result[-1].append(step)
        else:
            result.append([step])
    return [tuple(run) for run in result]


def observed_relative_state(
    ego: Mapping[str, Any], actor: Mapping[str, Any]
) -> dict[str, float | bool | int | None]:
    """Compute same-step signed longitudinal gap and relative speed.

    `length` and `width` must be measured, positive source dimensions. The gap
    follows the frozen W1a longitudinal box convention; width is retained for
    evidence and dimension support, not used to invent a lane relation.
    """
    ex, ey = float(ego["x"]), float(ego["y"])
    ax, ay = float(actor["x"]), float(actor["y"])
    eh, ah = float(ego["heading"]), float(actor["heading"])
    dx, dy = ax - ex, ay - ey
    longitudinal = dx * math.cos(eh) + dy * math.sin(eh)
    lateral = -dx * math.sin(eh) + dy * math.cos(eh)
    ego_vx, ego_vy = float(ego["vx"]), float(ego["vy"])
    actor_vx, actor_vy = float(actor["vx"]), float(actor["vy"])
    relative_speed = (actor_vx - ego_vx) * math.cos(eh) + (actor_vy - ego_vy) * math.sin(eh)
    dimensions_supported = bool(
        ego.get("dimension_supported", False)
        and actor.get("dimension_supported", False)
        and float(ego.get("length", 0.0)) > 0
        and float(ego.get("width", 0.0)) > 0
        and float(actor.get("length", 0.0)) > 0
        and float(actor.get("width", 0.0)) > 0
    )
    signed_gap = (
        longitudinal - 0.5 * (float(ego["length"]) + float(actor["length"]))
        if dimensions_supported
        else None
    )
    return {
        "longitudinal_m": longitudinal,
        "lateral_m": lateral,
        "heading_difference_rad": angle_delta(eh, ah),
        "relative_speed_mps": relative_speed,
        "signed_gap_m": signed_gap,
        "dimensions_supported": dimensions_supported,
        "same_lane_id": (
            int(ego["lane_id"]) == int(actor["lane_id"])
            if ego.get("lane_id") is not None and actor.get("lane_id") is not None
            else None
        ),
    }


def directed_lane_relation(
    ego_lane_id: int | None,
    actor_lane_id: int | None,
    directed_successors: Mapping[int, Iterable[int]] | None = None,
) -> str:
    """Classify same-lane or directly verified longitudinal successor relation."""
    if ego_lane_id is None or actor_lane_id is None:
        return "unknown"
    if int(ego_lane_id) == int(actor_lane_id):
        return "same_lane"
    successors = directed_successors or {}
    if int(actor_lane_id) in {int(x) for x in successors.get(int(ego_lane_id), ())}:
        return "direct_successor"
    return "different_lane"


def screen_control_lead(
    ego: Mapping[int, Mapping[str, Any]],
    actor: Mapping[int, Mapping[str, Any]],
    *,
    expected_steps: Sequence[int] = STEPS,
    directed_successors: Mapping[int, Iterable[int]] | None = None,
) -> dict[str, Any]:
    """Screen one actor for partial but sustained same-lane lead exposure.

    Inputs contain only valid source observations. A candidate actor is a
    confirmed exposure after five consecutive 10 Hz samples with a measured
    same-lane relation, same direction, a positive longitudinal center, and a
    signed box gap no greater than 30 m. Shorter/relevant evidence and missing
    lane or dimension support are unresolved. No interpolation is performed.
    """
    expected = {int(x) for x in expected_steps}
    common = sorted(
        (set(int(x) for x in ego) & set(int(x) for x in actor)) & expected
    )
    if not common:
        return {
            "disposition": "coverage_unavailable",
            "observed_common_steps": [],
            "missing_common_step_count": len(expected_steps),
            "longest_confirmed_run": 0,
            "same_lane_support_fraction_over_76": 0.0,
            "dimension_unknown_plausible_steps": [],
            "samples": [],
        }

    confirmed: list[int] = []
    potential: list[int] = []
    dimension_unknown_steps: list[int] = []
    samples: list[dict[str, Any]] = []
    for step in common:
        relative = observed_relative_state(ego[step], actor[step])
        in_corridor = (
            relative["longitudinal_m"] > 0
            and abs(float(relative["lateral_m"])) <= LEAD_CORRIDOR_LATERAL_M
            and float(relative["heading_difference_rad"]) <= SAME_DIRECTION_RAD
        )
        near_with_measured_dimensions = (
            in_corridor
            and relative["signed_gap_m"] is not None
            and float(relative["signed_gap_m"]) <= CONTROL_LEAD_GAP_MAX_M
        )
        lane_relation = directed_lane_relation(
            ego[step].get("lane_id"),
            actor[step].get("lane_id"),
            directed_successors,
        )
        same_directed_route = lane_relation in ("same_lane", "direct_successor")
        unknown_dim_near = (
            not relative["dimensions_supported"]
            and float(relative["longitudinal_m"]) > 0
            and float(relative["longitudinal_m"]) <= 50.0
            and abs(float(relative["lateral_m"])) <= 10.0
            and float(relative["heading_difference_rad"]) <= SAME_DIRECTION_RAD
            and lane_relation != "different_lane"
        )
        if unknown_dim_near:
            dimension_unknown_steps.append(step)
        if near_with_measured_dimensions:
            if same_directed_route and relative["dimensions_supported"]:
                confirmed.append(step)
            elif lane_relation == "unknown":
                potential.append(step)
        elif unknown_dim_near:
            potential.append(step)
        samples.append(
            {
                "step": step,
                **relative,
                "lane_relation": lane_relation,
                "compatible_near_lead": bool(
                    near_with_measured_dimensions and same_directed_route
                ),
                "dimension_unknown_plausible": bool(unknown_dim_near),
            }
        )

    runs = contiguous_runs(confirmed)
    longest = max((len(run) for run in runs), default=0)
    support = len(confirmed) / len(expected_steps)
    if longest >= CONTROL_LEAD_SUSTAINED_STEPS:
        disposition = "exposure"
    elif confirmed or potential:
        disposition = "unresolved"
    else:
        disposition = "no_observed_lead_exposure"
    return {
        "disposition": disposition,
        "observed_common_steps": common,
        "missing_common_step_count": len(expected_steps) - len(common),
        "longest_confirmed_run": longest,
        "confirmed_steps": confirmed,
        "potential_steps": potential,
        "dimension_unknown_plausible_steps": dimension_unknown_steps,
        "same_lane_support_fraction_over_76": support,
        "samples": samples,
    }


def screen_control_map(evidence: Mapping[str, Any]) -> dict[str, Any]:
    """Classify route-linked map context without deciding legal applicability."""
    has_exposure = bool(
        evidence.get("crosswalk_ego_box_intersection_steps")
        or evidence.get("route_linked_regulatory_relations")
        or evidence.get("route_linked_stop_signs")
        or evidence.get("route_linked_signal_states")
        or evidence.get("route_linked_control_features")
    )
    if has_exposure:
        status = "exposure"
    elif not evidence.get("coverage_complete", False):
        status = "coverage_unavailable"
    elif evidence.get("potential_conflict_without_resolved_control") or evidence.get(
        "regulatory_role_conflict"
    ):
        status = "unresolved"
    else:
        status = "eligible_clear"
    has_crosswalk = bool(evidence.get("crosswalk_ego_box_intersection_steps"))
    rule_ambiguity = bool(evidence.get("regulatory_role_conflict")) or bool(
        evidence.get("potential_conflict_without_resolved_control")
    )
    if rule_ambiguity:
        applicability = "unresolved"
    elif evidence.get("route_linked_regulatory_relations"):
        applicability = "route_linked_not_legal_adjudication"
    elif has_crosswalk:
        applicability = "not_established_from_crosswalk_geometry"
    elif (
        evidence.get("route_linked_stop_signs")
        or evidence.get("route_linked_signal_states")
        or evidence.get("route_linked_control_features")
    ):
        applicability = "not_adjudicated_from_map_presence"
    else:
        applicability = "no_route_linked_rule_evidence"

    if evidence.get("route_linked_regulatory_relations"):
        rule_exposure = "route_linked_source_rule"
    elif (
        evidence.get("route_linked_stop_signs")
        or evidence.get("route_linked_signal_states")
        or evidence.get("route_linked_control_features")
    ):
        rule_exposure = "route_linked_control_feature"
    elif has_crosswalk:
        rule_exposure = "route_crosswalk_overlap"
    elif evidence.get("potential_conflict_without_resolved_control") or evidence.get(
        "regulatory_role_conflict"
    ):
        rule_exposure = "potential_conflict"
    else:
        rule_exposure = "none_observed"
    return {
        "disposition": status,
        "rule_exposure": rule_exposure,
        "applicability": applicability,
        "applicability_unresolved": applicability != "no_route_linked_rule_evidence",
        "crosswalk_ego_box_intersection_steps": list(
            evidence.get("crosswalk_ego_box_intersection_steps", ())
        ),
        "regulatory_relation_ids": [
            int(x["id"]) for x in evidence.get("route_linked_regulatory_relations", ())
        ],
        "route_linked_stop_sign_ids": [
            int(x) for x in evidence.get("route_linked_stop_signs", ())
        ],
        "route_linked_signal_lane_ids": [
            int(x.get("lane_id")) if isinstance(x, Mapping) else int(x)
            for x in evidence.get("route_linked_signal_states", ())
        ],
        "route_linked_control_feature_ids": [
            int(x["way_id"]) for x in evidence.get("route_linked_control_features", ())
        ],
    }


def control_disposition(
    actor_screens: Iterable[Mapping[str, Any]], map_screen: Mapping[str, Any]
) -> str:
    """Return one disjoint source disposition for a control candidate."""
    screens = list(actor_screens)
    if map_screen.get("disposition") == "exposure" or any(
        x.get("disposition") == "exposure" for x in screens
    ):
        return "exposure"
    if map_screen.get("disposition") == "coverage_unavailable" or any(
        x.get("disposition") == "coverage_unavailable" for x in screens
    ):
        return "coverage_unavailable"
    if map_screen.get("disposition") == "unresolved" or any(
        x.get("disposition") == "unresolved" for x in screens
    ):
        return "unresolved"
    if map_screen.get("disposition") == "eligible_clear":
        return "eligible_clear"
    return "unresolved"


def screen_braking_response(
    ego: Mapping[int, Mapping[str, Any]],
    lead: Mapping[int, Mapping[str, Any]],
    *,
    expected_steps: Sequence[int] = STEPS,
    directed_successors: Mapping[int, Iterable[int]] | None = None,
) -> dict[str, Any]:
    """Verify a fully observed braking-response following candidate.

    The historical 10–85 scoring interval is retained for comparable initial
    and minimum-gap features. The response itself must be source-valid at every
    step from lead deceleration through the ego response window. Same-lane
    support is map-directed and uses the frozen 80% threshold.
    """
    steps = tuple(int(x) for x in expected_steps)
    if any(step not in ego or step not in lead for step in steps):
        return {
            "disposition": "unresolved",
            "reason": "ego_or_lead_not_observed_over_full_scored_interval",
            "same_lane_support_fraction": None,
        }
    relations = []
    gaps = []
    ego_speeds = []
    lead_speeds = []
    for step in steps:
        relative = observed_relative_state(ego[step], lead[step])
        ego_state, lead_state = ego[step], lead[step]
        lane_supported = directed_lane_relation(
            ego_state.get("lane_id"),
            lead_state.get("lane_id"),
            directed_successors,
        ) in ("same_lane", "direct_successor")
        same_direction = float(relative["heading_difference_rad"]) <= SAME_DIRECTION_RAD
        forward = float(relative["longitudinal_m"]) > 0
        in_corridor = abs(float(relative["lateral_m"])) <= LEAD_CORRIDOR_LATERAL_M
        relations.append(lane_supported and same_direction and forward and in_corridor)
        if not relative["dimensions_supported"] or relative["signed_gap_m"] is None:
            return {
                "disposition": "unresolved",
                "reason": "causal_dimensions_unavailable_or_imputed",
                "same_lane_support_fraction": sum(relations) / len(relations),
            }
        gaps.append(float(relative["signed_gap_m"]))
        ego_speeds.append(math.hypot(float(ego_state["vx"]), float(ego_state["vy"])))
        lead_speeds.append(math.hypot(float(lead_state["vx"]), float(lead_state["vy"])))
    lane_fraction = sum(relations) / len(steps)
    initial_gap = gaps[0]
    if lane_fraction < FOLLOWING_LANE_SUPPORT_MIN:
        return {
            "disposition": "unresolved",
            "reason": "directed_same_lane_support_below_0_80",
            "same_lane_support_fraction": lane_fraction,
            "initial_signed_gap_m": initial_gap,
            "minimum_signed_gap_m": min(gaps),
        }
    if not FOLLOWING_INITIAL_GAP_MIN_M <= initial_gap <= FOLLOWING_INITIAL_GAP_MAX_M:
        return {
            "disposition": "not_supported",
            "reason": "initial_gap_outside_frozen_3_to_50m_support",
            "same_lane_support_fraction": lane_fraction,
            "initial_signed_gap_m": initial_gap,
            "minimum_signed_gap_m": min(gaps),
        }

    response = None
    for start in range(len(steps) - 1):
        stop_limit = min(len(steps) - 1, start + BRAKING_RESPONSE_LOOKAHEAD_STEPS)
        for end in range(start + 1, stop_limit + 1):
            if lead_speeds[start] - lead_speeds[end] < BRAKING_LEAD_SPEED_DROP_MIN_MPS:
                continue
            response_end = min(len(steps) - 1, end + BRAKING_RESPONSE_LOOKAHEAD_STEPS)
            if min(ego_speeds[end : response_end + 1]) <= (
                ego_speeds[start] - BRAKING_EGO_RESPONSE_DROP_MIN_MPS
            ):
                response = {
                    "lead_deceleration_start_step": steps[start],
                    "lead_deceleration_end_step": steps[end],
                    "ego_response_end_step": steps[response_end],
                    "lead_speed_drop_mps": lead_speeds[start] - lead_speeds[end],
                    "ego_speed_drop_mps": ego_speeds[start]
                    - min(ego_speeds[end : response_end + 1]),
                }
                if not all(relations[start : response_end + 1]):
                    return {
                        "disposition": "unresolved",
                        "reason": "directed_lane_relation_not_verified_through_response",
                        "same_lane_support_fraction": lane_fraction,
                        "initial_signed_gap_m": initial_gap,
                        "minimum_signed_gap_m": min(gaps),
                        "response": response,
                    }
                break
        if response is not None:
            break
    if response is None:
        return {
            "disposition": "not_supported",
            "reason": "no_complete_source_observed_braking_response",
            "same_lane_support_fraction": lane_fraction,
            "initial_signed_gap_m": initial_gap,
            "minimum_signed_gap_m": min(gaps),
        }
    return {
        "disposition": "eligible_braking_response",
        "reason": "verified_complete_source_observed_response",
        "same_lane_support_fraction": lane_fraction,
        "initial_signed_gap_m": initial_gap,
        "minimum_signed_gap_m": min(gaps),
        "lead_speed_drop_mps": max(lead_speeds) - min(lead_speeds),
        "response": response,
    }


def resolve_following_alternatives(
    candidates: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Keep multiple plausible response actors explicit instead of choosing one."""
    rows = list(candidates)
    plausible = [
        row
        for row in rows
        if row.get("possible_same_lane_response")
        or row.get("disposition") == "eligible_braking_response"
        or row.get("disposition") == "unresolved"
    ]
    eligible = [row for row in plausible if row.get("disposition") == "eligible_braking_response"]
    if len(plausible) > 1:
        return {
            "disposition": "unresolved",
            "reason": "multiple_plausible_lead_or_route_alternatives",
            "alternatives": [
                {"lead_id": row.get("lead_id"), "disposition": row.get("disposition")}
                for row in plausible
            ],
        }
    if len(eligible) == 1:
        return {"disposition": "eligible_braking_response", "selected": eligible[0]}
    if plausible:
        return {
            "disposition": "unresolved",
            "reason": "single_plausible_lead_has_incomplete_or_ambiguous_evidence",
            "selected": plausible[0],
        }
    return {"disposition": "not_supported", "reason": "no_source_verified_braking_response"}
