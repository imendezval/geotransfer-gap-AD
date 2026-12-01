"""Synthetic W1c class-pair funnel tests; no trajectory or map inputs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

WORKTREE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKTREE / "src"))

from geotransfer_gap.corpus.matching_w1c_pairs import (
    FOLLOWING,
    CONTROL,
    W1cPairError,
    build_w1c_pair_funnel,
    load_frozen_w1a_pair_tools,
)


def _project_root_with_frozen_w1a_inputs() -> Path | None:
    """Find local frozen inputs from either an integrated checkout or worktree."""
    for candidate in (WORKTREE, *WORKTREE.parents[:10]):
        w1a = candidate / "runs/geographic_failure_multidataset/us_common_support"
        paths = (
            w1a / "derive_common_support.py",
            w1a / "predeclared_protocol.json",
            candidate / "configs/evaluation/geographic_comparison.toml",
        )
        if all(path.is_file() for path in paths):
            return candidate
    return None


def _us(
    scenario_id: str,
    task_class: str,
    disposition: str,
    *,
    dual_flag: bool = False,
    subtype: str | None = None,
    allow: bool = True,
):
    following = task_class == FOLLOWING or dual_flag
    control = task_class == CONTROL or dual_flag
    statuses = {FOLLOWING: following, CONTROL: control}
    return {
        "identity": {
            "scenario_id": scenario_id,
            "stage": 1,
            "shard_id": 1,
            "record_index_in_shard": 1,
            "raw_record_sha256": "a" * 64,
            "json_sha256": "b" * 64,
            "binary_sha256": "c" * 64,
            "recording_or_log_id": "not represented in local Waymo Scenario proto",
        },
        "candidate_statuses": statuses,
        "w1a_features": {
            "candidate_statuses": dict(statuses),
            "time_count": 91,
            "current_time_index": 10,
            "common_time_ok": True,
            "common_goal_ok": True,
            "geometry_class": "straight",
            "initial_speed_m_s": 12.0,
            "path_length_m": 70.0,
            "route_curvature_per_m": 0.001,
            "goal_distance_m": 70.0,
            "traffic_density_actors_per_km": 12.0,
            "traffic_composition_buckets": {"type_vehicle": "2+", "type_pedestrian": "0", "type_cyclist": "0"},
            "following_lead": {"subtype": subtype} if subtype is not None else None,
            "existing_matrix_worker_source_route_recognized": False,
            "causal_dimension_failures": [],
            "unsupported_map_features": [],
            "route_signal_states": [],
            "synthetic_allow": allow,
        },
        "source_disposition": disposition,
    }


def _de(
    identity: str,
    recording: int,
    task_class: str,
    disposition: str,
    *,
    subtype: str | None = None,
    allow: bool = True,
):
    return {
        "german_candidate_features": {
            "identity": {"location": 1, "recording": recording, "ego_track_id": 100, "first_frame": 1000},
            "identity_sha256": identity,
            "cohort": "independent_reserve_random",
            "recording": recording,
            "location": 1,
            "task_class": task_class,
            "following_subtype": subtype,
            "sample_count_steps10_85": 76,
            "sample_period_s": 0.1,
            "goal_ok": True,
            "geometry_class": "straight",
            "initial_speed_m_s": 12.0,
            "ego_path_length_m": 70.0,
            "route_curvature_per_m": 0.001,
            "goal_distance_from_step10_m": 70.0,
            "traffic_density_actors_per_km": 12.0,
            "traffic_composition_buckets": {"vehicle": "2+", "pedestrian": "0", "cyclist": "0"},
            "following_lead": {
                "initial_physical_gap_m": 12.0,
                "initial_speed_m_s": 10.0,
                "minimum_physical_gap_m": 10.0,
                "speed_drop_m_s": 3.0,
                "same_lane_fraction": 1.0,
            } if subtype is not None else None,
            "synthetic_allow": allow,
        },
        "source_disposition": disposition,
    }


def _diagnostic(us, de, _config):
    us_class = FOLLOWING if us["candidate_statuses"].get(FOLLOWING) else CONTROL
    de_class = FOLLOWING if de["task_class"] == FOLLOWING else CONTROL
    reasons = []
    if us_class != de_class:
        reasons.append("different_task_family")
    if us_class == FOLLOWING and (us.get("following_lead") or {}).get("subtype") != de.get("following_subtype"):
        reasons.append("following_subtype_mismatch")
    if not us.get("synthetic_allow") or not de.get("synthetic_allow"):
        reasons.append("initial_speed_caliper")
    return {
        "us_scenario_id": us["scenario_id"],
        "us_stage": us["stage"],
        "us_shard_id": us["shard_id"],
        "us_record_index_in_shard": us["record_index_in_shard"],
        "german_source_window_identity_sha256": de["identity_sha256"],
        "german_source_window_identity": de["identity"],
        "german_candidate_cohort": de["cohort"],
        "german_recording": de["recording"],
        "task_class": us_class,
        "feature_differences": {"synthetic": {"caliper_pass": not reasons}},
        "source_overlap_pass": not reasons,
        "source_overlap_failure_reasons": reasons,
        "normalized_feature_distance": 0.1,
        "executable_eligible": False,
        "executable_blockers": ["review_only"],
    }


def _selector(rows, maximum=2):
    result = []
    for task_class in (CONTROL, FOLLOWING):
        used_us = set()
        used_recording = set()
        for row in sorted(rows, key=lambda x: (x["normalized_feature_distance"], x["us_scenario_id"], x["german_source_window_identity_sha256"])):
            if row["task_class"] != task_class:
                continue
            if row["us_scenario_id"] in used_us or row["german_recording"] in used_recording:
                continue
            result.append(row)
            used_us.add(row["us_scenario_id"])
            used_recording.add(row["german_recording"])
            if len(used_us) == maximum:
                break
    return result


def test_positive_same_class_cross_products_and_review_caps():
    us = [
        _us("us-c0", CONTROL, "eligible_clear"),
        _us("us-c1", CONTROL, "eligible_clear"),
        _us("us-f0", FOLLOWING, "eligible_braking_response", subtype="braking_response"),
    ]
    de = [
        _de("de-0", 10, "uncontested_control_candidate_pending_map_review", "eligible_clear"),
        _de("de-1", 11, "uncontested_control_candidate_pending_map_review", "eligible_clear"),
        _de("de-f0", 12, FOLLOWING, "eligible_braking_response", subtype="braking_response"),
    ]
    result = build_w1c_pair_funnel(us, de, _diagnostic, {}, choose_review_pairs=_selector)
    assert result["eligible_counts_by_class"] == {
        CONTROL: {"us": 2, "german": 2},
        FOLLOWING: {"us": 1, "german": 1},
    }
    assert result["pair_denominators_by_class"][CONTROL]["same_class_feature_pairs"] == 4
    assert result["pair_denominators_by_class"][FOLLOWING]["same_class_feature_pairs"] == 1
    assert result["feature_pairs_passing_pinned_source_overlap_by_class"] == {CONTROL: 4, FOLLOWING: 1}
    assert result["feature_pairs_passing_pinned_calipers_and_bins_by_class"] == {CONTROL: 4, FOLLOWING: 1}
    assert result["selected_review_pair_counts_by_class"] == {CONTROL: 2, FOLLOWING: 1}
    assert len(result["selected_pairs"]) == 3
    assert all(row["execution_elevation"] == "none_review_pair_only" for row in result["selected_pairs"])


def test_ineligible_source_rows_are_excluded_and_pair_reasons_overlap():
    us = [
        _us("us-good", CONTROL, "eligible_clear"),
        _us("us-exposure", CONTROL, "exposure"),
        _us("us-old-follower", FOLLOWING, "eligible_clear", subtype="braking_response"),
    ]
    de = [
        _de("de-good", 20, "uncontested_control_candidate_pending_map_review", "eligible_clear"),
        _de("de-bad", 21, "uncontested_control_candidate_pending_map_review", "eligible_clear", allow=False),
        _de("de-stop", 22, FOLLOWING, "eligible_braking_response", subtype="stop_and_restart"),
    ]
    result = build_w1c_pair_funnel(us, de, _diagnostic, {}, choose_review_pairs=_selector)
    assert result["input_counts"] == {"us_rows": 3, "german_rows": 3}
    assert result["eligible_counts_by_class"][CONTROL] == {"us": 1, "german": 2}
    assert result["eligible_counts_by_class"][FOLLOWING] == {"us": 0, "german": 0}
    assert result["pair_denominators_by_class"][CONTROL]["same_class_feature_pairs"] == 2
    assert result["overlapping_reject_reason_counts"] == {"initial_speed_caliper": 1}
    assert result["selected_pair_count"] == 1


def test_dual_flag_us_row_uses_following_precedence_without_mutating_flags():
    dual = _us("us-dual", FOLLOWING, "eligible_braking_response", dual_flag=True, subtype="braking_response")
    original_flags = dict(dual["candidate_statuses"])
    control_de = _de("de-c", 31, "uncontested_control_candidate_pending_map_review", "eligible_clear")
    follow_de = _de("de-f", 32, FOLLOWING, "eligible_braking_response", subtype="braking_response")
    seen = []

    def diagnostic(us, de, config):
        seen.append((us["scenario_id"], dict(us["candidate_statuses"]), de["task_class"]))
        return _diagnostic(us, de, config)

    result = build_w1c_pair_funnel([dual], [control_de, follow_de], diagnostic, {}, choose_review_pairs=_selector)
    assert result["eligible_counts_by_class"][CONTROL]["us"] == 0
    assert result["eligible_counts_by_class"][FOLLOWING]["us"] == 1
    assert [(row[0], row[2]) for row in seen] == [("us-dual", FOLLOWING)]
    assert seen[0][1] == original_flags == {FOLLOWING: True, CONTROL: True}
    assert dual["candidate_statuses"] == original_flags


def test_selector_deduplicates_us_scenarios_and_german_recordings():
    us = [_us(f"us-{i}", CONTROL, "eligible_clear") for i in range(3)]
    de = [
        _de(f"de-{i}", 40 + i // 2, "uncontested_control_candidate_pending_map_review", "eligible_clear")
        for i in range(4)
    ]
    result = build_w1c_pair_funnel(us, de, _diagnostic, {}, choose_review_pairs=_selector)
    selected = result["selected_pairs"]
    assert len(selected) == 2
    assert len({row["us_identity"]["scenario_id"] for row in selected}) == 2
    assert len({row["german_recording"] for row in selected}) == 2


def test_actual_pinned_w1a_diagnostic_and_nested_selector_load_when_available():
    project = _project_root_with_frozen_w1a_inputs()
    if project is None:
        pytest.skip("frozen local W1a helper/config inputs are unavailable")
    w1a = project / "runs/geographic_failure_multidataset/us_common_support"
    helper = w1a / "derive_common_support.py"
    protocol = w1a / "predeclared_protocol.json"
    config = project / "configs/evaluation/geographic_comparison.toml"
    w1c_protocol = WORKTREE / "docs/protocols/german_us_source_matching_w1c.json"
    if not w1c_protocol.is_file():
        w1c_protocol = project / "docs/protocols/german_us_source_matching_w1c.json"
    if not all(path.is_file() for path in (helper, protocol, config, w1c_protocol)):
        pytest.skip("frozen local W1a helper/config inputs are unavailable")
    tools = load_frozen_w1a_pair_tools(w1c_protocol, helper, protocol, config)
    candidates = [
        {"task_class": CONTROL, "us_scenario_id": "us-a", "german_source_window_identity_sha256": "a", "german_recording": 1, "normalized_feature_distance": 0.3},
        {"task_class": CONTROL, "us_scenario_id": "us-b", "german_source_window_identity_sha256": "b", "german_recording": 2, "normalized_feature_distance": 0.2},
        {"task_class": CONTROL, "us_scenario_id": "us-c", "german_source_window_identity_sha256": "c", "german_recording": 3, "normalized_feature_distance": 0.1},
        {"task_class": FOLLOWING, "us_scenario_id": "us-f", "german_source_window_identity_sha256": "f", "german_recording": 4, "normalized_feature_distance": 0.1},
    ]
    chosen = tools.choose_review_pairs(candidates)
    assert len(chosen) == 3
    assert len([row for row in chosen if row["task_class"] == CONTROL]) == 2
    assert len([row for row in chosen if row["task_class"] == FOLLOWING]) == 1
    assert callable(tools.pair_diagnostic)
    assert tools.provenance["w1a_pair_diagnostic_helper_sha256"] == "35a928eb8d5ec03ebfcc8d398af04b9c8d11d7b83e8f2d3af25120e7e41cc62f"
    result = build_w1c_pair_funnel(
        [_us("us-frozen", CONTROL, "eligible_clear")],
        [_de("de-frozen", 50, "uncontested_control_candidate_pending_map_review", "eligible_clear")],
        tools.pair_diagnostic,
        tools.config,
        choose_review_pairs=tools.choose_review_pairs,
        helper_provenance=tools.provenance,
    )
    assert result["feature_pairs_passing_pinned_source_overlap_by_class"][CONTROL] == 1
    assert result["selected_pair_count"] == 1


def test_helper_loader_rejects_unpinned_protocol_before_import(tmp_path):
    bad_protocol = tmp_path / "protocol.json"
    bad_helper = tmp_path / "derive_common_support.py"
    bad_config = tmp_path / "geographic_comparison.toml"
    bad_protocol.write_text("{}", encoding="utf-8")
    bad_helper.write_text("def pair_diagnostic(*args): pass\n", encoding="utf-8")
    bad_config.write_text("[matching]\n", encoding="utf-8")
    with pytest.raises(W1cPairError, match="W1c protocol hash mismatch"):
        load_frozen_w1a_pair_tools(bad_protocol, bad_helper, bad_protocol, bad_config)


def test_project_root_lookup_works_from_integration_root_and_nested_worktree(monkeypatch):
    project = _project_root_with_frozen_w1a_inputs()
    if project is None:
        pytest.skip("frozen local W1a helper/config inputs are unavailable")
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "WORKTREE", project)
    assert _project_root_with_frozen_w1a_inputs() == project
    nested = project / "runs/geographic_failure_multidataset/integration_v1/worktrees/w1c-pairs"
    if nested.is_dir():
        monkeypatch.setattr(module, "WORKTREE", nested)
        assert _project_root_with_frozen_w1a_inputs() == project
