#!/usr/bin/env python3
"""Synthetic, source-free tests for the W1c WOMD lane/map gate."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from geotransfer_gap.corpus.matching_w1c_womd_gate import screen_womd_candidate


def point(x: float, y: float) -> dict[str, float]:
    return {"x": x, "y": y}


def lane(line, *, entries=(), exits=(), left=(), right=()):
    return {
        "centerline": [point(x, y) for x, y in line],
        "entry_lanes": list(entries),
        "exit_lanes": list(exits),
        "left_neighbor": [{"feature_id": value} for value in left],
        "right_neighbor": [{"feature_id": value} for value in right],
    }


def actor(x_shift=0.0, *, valid_steps=range(10, 86), speed=10.0, bad_dimension_step=None):
    states = {}
    for step in valid_steps:
        states[step] = {
            "x": float(step + x_shift),
            "y": 0.0,
            "heading": 0.0,
            "vx": speed,
            "vy": 0.0,
            "length": 4.0,
            "width": 2.0,
            "dimension_supported": step != bad_dimension_step,
        }
    return {
        "type": "type_vehicle",
        "length_m": 4.0,
        "width_m": 2.0,
        "dimension_supported": True,
        "dimension_source": "synthetic",
        "valid_steps": sorted(states),
        "states": states,
    }


def candidate(*, map_features=None, actors=None, statuses=None, w1a=None):
    raw_map = {
        "lane_features": {
            10: lane([(-20, 0), (100, 0)]),
            11: lane([(-20, 5), (100, 5)]),
        },
        "stop_signs": {},
        "crosswalks": {},
        "dynamic_lane_states": {},
        "static_features": {},
    }
    for key, value in (map_features or {}).items():
        if key == "lane_features":
            raw_map[key].update(value)
        else:
            raw_map[key] = value
    return {
        "identity": {"scenario_id": "fixture", "stage": 1},
        "candidate_statuses": statuses or {"uncontested_control": True, "longitudinal_following": False},
        "w1a_features": w1a or {},
        "ego_id": 1,
        "actors": actors or {1: actor()},
        "map": raw_map,
    }


def main() -> None:
    clear = candidate()
    clear_result = screen_womd_candidate(clear)
    assert clear_result["map"]["screen"]["disposition"] == "eligible_clear"
    assert clear_result["source_disposition"] == "eligible_clear"

    out_of_interval_actor = candidate(actors={1: actor(), 2: actor(valid_steps=range(0, 6))})
    out_of_interval_result = screen_womd_candidate(out_of_interval_actor)
    assert out_of_interval_result["source_disposition"] == "eligible_clear"
    assert out_of_interval_result["actor_lead_screens"] == []
    assert out_of_interval_result["actors_without_valid_scored_observations_excluded"] == [
        {"actor_id": 2, "valid_step_count": 6, "first_last_valid_step": [0, 5]}
    ]

    lead = candidate(actors={1: actor(), 2: actor(15.0)})
    lead_result = screen_womd_candidate(lead)
    assert lead_result["source_disposition"] == "exposure"
    assert lead_result["actor_lead_screens"][0]["actor_id"] == 2
    assert lead_result["actor_lead_screens"][0]["longest_confirmed_run"] == 76

    dual_flag = candidate(
        actors={1: actor(), 2: actor(15.0)},
        statuses={"uncontested_control": True, "longitudinal_following": True},
        w1a={"following_lead": {"id": 2}},
    )
    dual_flag_result = screen_womd_candidate(dual_flag)
    assert dual_flag_result["source_disposition"] == "unresolved"
    assert dual_flag_result["following"] is not None

    crosswalk = candidate(
        map_features={"crosswalks": {200: [point(38, -2), point(44, -2), point(44, 2), point(38, 2)]}}
    )
    crosswalk_result = screen_womd_candidate(crosswalk)
    assert crosswalk_result["source_disposition"] == "exposure"
    assert crosswalk_result["map"]["evidence"]["crosswalk_ego_box_intersection_steps"]

    signal = candidate(map_features={"dynamic_lane_states": {40: [{"lane_id": 10, "state": 1}]}})
    signal_result = screen_womd_candidate(signal)
    assert signal_result["source_disposition"] == "exposure"

    conflict = candidate(
        map_features={"lane_features": {20: lane([(50, -10), (50, 10)])}}
    )
    conflict_result = screen_womd_candidate(conflict)
    assert conflict_result["map"]["screen"]["disposition"] == "unresolved"
    assert conflict_result["source_disposition"] == "unresolved"
    assert conflict_result["map"]["potential_conflicts"]

    missing_dimensions = candidate(actors={1: actor(bad_dimension_step=40)})
    missing_dimension_result = screen_womd_candidate(missing_dimensions)
    assert missing_dimension_result["map"]["screen"]["disposition"] == "coverage_unavailable"

    unlinked_transition = candidate(actors={1: actor()})
    states = unlinked_transition["actors"][1]["states"]
    for step in range(50, 86):
        states[step]["y"] = 5.0
    transition_result = screen_womd_candidate(unlinked_transition)
    assert transition_result["map"]["screen"]["disposition"] == "coverage_unavailable"
    assert any(
        failure["reason"] == "ego_route_lane_transition_not_directed_successor"
        for failure in transition_result["map"]["evidence"]["coverage_failures"]
    )

    sign = candidate(map_features={"stop_signs": {300: {"lane_ids": [10], "position": point(30, 0)}}})
    sign_result = screen_womd_candidate(sign)
    assert sign_result["source_disposition"] == "exposure"
    assert sign_result["map"]["route_stop_sign_ids"] == [300]

    print(
        {
            "clear": clear_result["source_disposition"],
            "out_of_scored_interval_actor": out_of_interval_result["source_disposition"],
            "partial_lead": lead_result["source_disposition"],
            "dual_flag_following_precedence": dual_flag_result["source_disposition"],
            "crosswalk": crosswalk_result["source_disposition"],
            "signal": signal_result["source_disposition"],
            "potential_conflict": conflict_result["source_disposition"],
            "dimension_coverage": missing_dimension_result["map"]["screen"]["disposition"],
            "unlinked_route": transition_result["map"]["screen"]["disposition"],
            "stop_sign": sign_result["source_disposition"],
            "passed": True,
        }
    )


if __name__ == "__main__":
    main()
