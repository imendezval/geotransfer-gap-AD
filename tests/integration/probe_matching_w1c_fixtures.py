"""Synthetic, outcome-free regression fixtures for W1c source predicates."""

from __future__ import annotations

import json
from pathlib import Path

from geotransfer_gap.corpus.matching_w1c import (
    CONTROL_LEAD_GAP_MAX_M,
    CONTROL_LEAD_SUSTAINED_STEPS,
    FOLLOWING_LANE_SUPPORT_MIN,
    STEPS,
    control_disposition,
    screen_braking_response,
    screen_control_lead,
    screen_control_map,
    contiguous_runs,
    resolve_following_alternatives,
)


def observed_state(x, vx, lane_id=10, *, length=4.5, width=1.8, dimensions=True):
    return {
        "x": float(x),
        "y": 0.0,
        "heading": 0.0,
        "vx": float(vx),
        "vy": 0.0,
        "length": float(length) if dimensions else None,
        "width": float(width) if dimensions else None,
        "dimension_supported": dimensions,
        "lane_id": lane_id,
    }


def lead_series(steps, *, gap=20.0, lane_id=10, dimensions=True):
    ego = {}
    actor = {}
    for step in steps:
        x = (step - 10) * 1.0
        ego[step] = observed_state(x, 10.0, lane_id=10)
        actor[step] = observed_state(
            x + gap, 10.0, lane_id=lane_id, dimensions=dimensions
        )
    return ego, actor


def braking_series():
    ego = {}
    lead = {}
    ego_x = 0.0
    lead_x = 31.0
    for step in STEPS:
        index = step - 10
        lead_speed = 12.0 if step <= 20 else max(10.0, 12.0 - 0.4 * (step - 20))
        ego_speed = 13.5 if step <= 30 else 12.3
        ego[step] = observed_state(ego_x, ego_speed)
        lead[step] = observed_state(lead_x, lead_speed)
        if step < 85:
            ego_x += ego_speed * 0.1
            lead_x += lead_speed * 0.1
    return ego, lead


def run() -> dict:
    # W1b regression: actors survive only a partial valid prefix but remain
    # continuous and close enough to disqualify an uncontested-control label.
    ego_377, actor_377 = lead_series(range(10, 74), gap=16.57)
    ego_376, actor_376 = lead_series(range(10, 57), gap=31.51)
    screen_377 = screen_control_lead(ego_377, actor_377)
    screen_376 = screen_control_lead(ego_376, actor_376)
    assert screen_377["disposition"] == "exposure"
    assert screen_377["longest_confirmed_run"] == 64
    assert screen_376["disposition"] == "exposure"
    assert screen_376["longest_confirmed_run"] == 47
    assert 26.9 < screen_376["samples"][0]["signed_gap_m"] < 27.3

    # Five source-valid timestamps span 0.4 s; four are unresolved.
    ego_short, actor_short = lead_series(range(10, 14), gap=20.0)
    assert screen_control_lead(ego_short, actor_short)["disposition"] == "unresolved"
    ego_split, actor_split = lead_series((10, 11, 13, 14), gap=20.0)
    split = screen_control_lead(ego_split, actor_split)
    assert split["disposition"] == "unresolved"
    assert split["longest_confirmed_run"] == 2
    assert contiguous_runs((10, 11, 13, 14)) == [(10, 11), (13, 14)]

    # A directly verified directed successor is not treated as a parallel lane.
    ego_succ, actor_succ = lead_series(range(10, 16), gap=20.0, lane_id=11)
    for step in ego_succ:
        ego_succ[step]["lane_id"] = 10
        actor_succ[step]["lane_id"] = 11
    successor = screen_control_lead(
        ego_succ, actor_succ, directed_successors={10: (11,)}
    )
    assert successor["disposition"] == "exposure"

    # Unknown dimensions inside the frozen forward context bound are unresolved.
    ego_unknown, actor_unknown = lead_series(
        range(10, 20), gap=40.0, dimensions=False
    )
    unknown = screen_control_lead(ego_unknown, actor_unknown)
    assert unknown["disposition"] == "unresolved"
    assert unknown["dimension_unknown_plausible_steps"] == list(range(10, 20))

    # States outside the frozen common horizon do not create evidence.
    outside_ego, outside_actor = lead_series((0, 1, 90), gap=10.0)
    outside = screen_control_lead(outside_ego, outside_actor)
    assert outside["disposition"] == "coverage_unavailable"

    # W1b rec5/ego155 map context: route-linked crosswalk plus conflicting
    # source regulatory roles, with legal applicability left unresolved.
    map_6a = screen_control_map(
        {
            "coverage_complete": True,
            "crosswalk_ego_box_intersection_steps": [47, 48, 49, 50, 51],
            "route_linked_regulatory_relations": [
                {"id": 1173, "role": "yield", "lanelet_id": 1024},
                {"id": 1171, "role": "right_of_way", "lanelet_id": 1024},
            ],
            "regulatory_role_conflict": True,
        }
    )
    assert map_6a["disposition"] == "exposure"
    assert map_6a["rule_exposure"] == "route_linked_source_rule"
    assert map_6a["applicability"] == "unresolved"
    assert map_6a["applicability_unresolved"]
    crosswalk_only = screen_control_map(
        {"coverage_complete": True, "crosswalk_ego_box_intersection_steps": [49]}
    )
    assert crosswalk_only["disposition"] == "exposure"
    assert crosswalk_only["applicability_unresolved"]

    map_clear = screen_control_map({"coverage_complete": True})
    no_actors = control_disposition([], map_clear)
    assert no_actors == "eligible_clear"
    assert control_disposition([split], map_clear) == "unresolved"
    assert control_disposition([screen_377], map_clear) == "exposure"

    # Frozen braking response: full source window, measured dimensions, full
    # directed lane support and a complete observed lead/ego speed response.
    ego_brake, lead_brake = braking_series()
    brake = screen_braking_response(ego_brake, lead_brake)
    assert brake["disposition"] == "eligible_braking_response"
    assert brake["same_lane_support_fraction"] == 1.0
    assert brake["response"]["lead_deceleration_end_step"] == 25

    # The horizon fraction alone cannot hide a lane break during the response.
    ego_break, lead_break = braking_series()
    lead_break[25] = {**lead_break[25], "lane_id": 11}
    broken = screen_braking_response(ego_break, lead_break)
    assert broken["disposition"] == "unresolved"
    assert broken["reason"] == "directed_lane_relation_not_verified_through_response"

    # A source validity gap makes following unresolved even if both sides have
    # valid states either side; the response cannot be interpolated across it.
    ego_gap, lead_gap = braking_series()
    del lead_gap[24]
    gap_result = screen_braking_response(ego_gap, lead_gap)
    assert gap_result["disposition"] == "unresolved"
    assert gap_result["reason"] == "ego_or_lead_not_observed_over_full_scored_interval"

    # Multiple plausible lead alternatives are retained as ambiguity.
    alternatives = resolve_following_alternatives(
        [
            {"lead_id": 7, "disposition": "eligible_braking_response"},
            {"lead_id": 8, "disposition": "unresolved", "possible_same_lane_response": True},
        ]
    )
    assert alternatives["disposition"] == "unresolved"
    assert len(alternatives["alternatives"]) == 2

    protocol = json.loads(
        Path("docs/protocols/german_us_source_matching_w1c.json").read_text()
    )
    assert protocol["population"]["womd_raw_records"] == 512
    assert protocol["population"]["womd_rich_candidate_count"] == 10
    assert protocol["actor_source_gate"]["sustained_control_exposure"][
        "minimum_consecutive_valid_samples"
    ] == CONTROL_LEAD_SUSTAINED_STEPS
    assert protocol["actor_source_gate"]["lead_corridor"][
        "measured_dimension_signed_gap_m_max"
    ] == CONTROL_LEAD_GAP_MAX_M
    assert protocol["actor_source_gate"]["following_response"][
        "directed_same_lane_support_min_fraction"
    ] == FOLLOWING_LANE_SUPPORT_MIN
    return {
        "passed": True,
        "w1b_partial_lead_positive_steps": {"377": 64, "376": 47},
        "short_and_gapped_leads": "unresolved",
        "known_map_rule_applicability": "unresolved",
        "clean_control": no_actors,
        "complete_braking_response": brake["disposition"],
    }


if __name__ == "__main__":
    import json

    print(json.dumps(run(), sort_keys=True))
