"""Synthetic tests for the exiD v5 source screen (census/pool, rate-aware braking, ramps, resume)."""

import copy
import inspect
import json
from pathlib import Path

import pytest

import catalog_exid_source_tasks_v5 as V5

V4 = V5.v4
PROTOCOL = json.loads((Path(__file__).resolve().parents[1] / V5.PROTOCOL_V5_REL).read_text())


# ------------------------------------------------------------ leader braking

def test_frame_count_for_1p2_seconds_is_exact():
    assert V5.brake_frame_count("25.0") == 31
    assert V5.brake_frame_count("25") == 31
    assert V5.brake_frame_count(25.0) == 31
    assert V5.brake_frame_count("10.0") == 13
    assert V5.brake_frame_count("10") == 13
    assert V5.brake_frame_count("29.97") == 37     # ceil(35.964) + 1
    assert V5.brake_frame_count("24.99") == 31     # ceil(29.988) + 1
    with pytest.raises(ValueError):
        V5.brake_frame_count("0")
    assert V4.MIN_BRAKE_ROWS == 13                  # v4 default is untouched
    assert inspect.signature(V4.leader_event_phase).parameters["brake_rows"].default == 13
    assert inspect.signature(V4.family_phase_options).parameters["brake_rows"].default == 13


def following_scene(rate_hz, episodes, frames=700):
    """Ego follows leader 2 in lane 10; leader brakes per (start, n_frames, accel) episodes."""
    ego = [{"frame": str(f), "laneletId": "10", "leadId": "2", "leadDHW": "20.0"} for f in range(frames)]
    speed, leader, current = {}, [], 20.0
    accel_at = {}
    for start, count, accel in episodes:
        for k in range(count):
            accel_at[start + k] = accel
    for f in range(frames):
        acc = accel_at.get(f, 0.0)
        leader.append({"frame": str(f), "laneletId": "10", "lonAcceleration": str(acc),
                       "lonVelocity": str(current)})
        current += acc / rate_hz          # velocity after this frame's acceleration
    return ego, leader


def event_for(episodes, brake_rows, rate_hz=25.0):
    ego, leader = following_scene(rate_hz, episodes)
    tracks = {1: ego, 2: leader}
    map_obj = {"successors": {10: []}}
    V4._PHASE_ROWS_CACHE.clear()
    following = V4.earliest_following_phase(ego, tracks, map_obj)
    assert following and following["following"]["accepted"]
    return V4.leader_event_phase(ego, tracks, map_obj, following, "leader_braking", None, brake_rows)


def test_one_second_of_minus_1p2_is_not_a_25hz_braking_event():
    assert event_for([(250, 25, -1.2)], brake_rows=31) is None            # 1.0 s, drop 1.2 m/s


def test_1p3_seconds_with_enough_drop_is_a_braking_event_at_25hz():
    phase = event_for([(250, 33, -1.5)], brake_rows=31)                   # 1.32 s, 30 frames drop 1.8 m/s
    assert phase is not None
    assert phase["event_frame"] == 250 and phase["first_frame"] == 200
    assert phase["evidence_fraction"] == pytest.approx(31 / V4.PHASE_ROWS)
    assert phase["event_strength"] == pytest.approx(1.8)


def test_31_frames_at_minus_1_without_a_1p5_drop_is_not_an_event():
    # 30 intervals x 1.0/25 = 1.2 m/s < 1.5 m/s
    assert event_for([(250, 40, -1.0)], brake_rows=31) is None


def test_a_13_frame_burst_is_an_event_only_under_the_v4_window():
    burst = [(250, 13, -5.0)]                                             # 0.52 s at 25 Hz, drop 2.4 m/s
    assert event_for(burst, brake_rows=31) is None
    v4_style = event_for(burst, brake_rows=V4.MIN_BRAKE_ROWS)
    assert v4_style is not None and v4_style["event_frame"] == 250
    assert v4_style["evidence_fraction"] == pytest.approx(13 / V4.PHASE_ROWS)


def test_ten_hz_trace_uses_13_frames():
    n = V5.brake_frame_count("10.0")
    assert n == 13
    assert event_for([(250, 13, -1.5)], brake_rows=n, rate_hz=10.0) is not None     # drop 12 x 0.15 = 1.8
    assert event_for([(250, 12, -1.5)], brake_rows=n, rate_hz=10.0) is None
    # the same 13 frames at 25 Hz are not enough
    assert event_for([(250, 13, -1.5)], brake_rows=V5.brake_frame_count("25.0")) is None


def test_first_qualifying_event_is_taken_not_all_events():
    phase = event_for([(250, 40, -2.0), (400, 40, -2.0)], brake_rows=31)
    assert phase["event_frame"] == 250


# ------------------------------------------------------------- ramp kinds hook

def make_map(ramp_origin=(10.0, 20.0)):
    map_obj = {"lanes": {10: {}, 20: {}, 30: {}}, "ramp_kinds": {}, "report": {},
               "successors": {10: [20], 20: [30]},
               "relation_tags": {k: {"subtype": "highway"} for k in (10, 20, 30)}}
    ramp_map = {"frame": {"recording_meta_origin_utm": list(ramp_origin)},
                "lanelets": [{"id": 10, "kind": "entry"}, {"id": 20, "kind": "none"},
                             {"id": 30, "kind": "exit"}]}
    return map_obj, ramp_map


def test_opendrive_kinds_replace_lanelet2_tags_and_drive_the_v4_transition_rules():
    map_obj, ramp_map = make_map()
    report = {"explicit_entry_lanelet_ids": [99], "ambiguous_ramp_lanelet_ids": [98]}
    meta = {"recordingId": "5", "xUtmOrigin": "10.0", "yUtmOrigin": "20.0"}
    V5.apply_ramp_kinds(map_obj, report, ramp_map, meta)
    assert map_obj["ramp_kinds"] == {10: "entry", 30: "exit"}
    assert report["explicit_entry_lanelet_ids"] == [10]
    assert report["explicit_exit_lanelet_ids"] == [30]
    assert report["ambiguous_ramp_lanelet_ids"] == []
    rows = [{"frame": 100, "laneletId": "10"}, {"frame": 101, "laneletId": "20"},
            {"frame": 102, "laneletId": "30"}]
    events = V4.transition_events(rows, map_obj)
    assert [(e["family"], e["frame"]) for e in events] == [("entry_merge", 101), ("exit", 102)]
    # a transition that is not an explicit directed successor is counted as unsupported, not an event
    map_obj["successors"][10] = []
    counts = V5.ramp_transition_diagnostics(rows, map_obj)
    assert counts["entry_merge_unsupported_not_directed"] == 1
    assert counts["entry_merge_directed_events"] == 0 and counts["exit_directed_events"] == 1
    assert counts["exit_directed_events_from_non_ramp_lanelet"] == 1


def test_ramp_hook_fails_on_origin_or_lanelet_set_mismatch():
    map_obj, ramp_map = make_map()
    with pytest.raises(RuntimeError, match="origin"):
        V5.apply_ramp_kinds(map_obj, {}, ramp_map,
                            {"recordingId": "5", "xUtmOrigin": "11.0", "yUtmOrigin": "20.0"})
    del map_obj["lanes"][30]
    with pytest.raises(RuntimeError, match="lanelet set"):
        V5.apply_ramp_kinds(map_obj, {}, ramp_map,
                            {"recordingId": "5", "xUtmOrigin": "10.0", "yUtmOrigin": "20.0"})


# --------------------------------------------------------- pool and census

def protocol_pool_fields():
    schema = PROTOCOL["hashes_and_outputs"]["candidate_pool_row_schema"]
    base = PROTOCOL["hashes_and_outputs"]["primary_and_reserve_row_schema"]["required_fields"]
    return (set(base) - set(schema["remove"])) | set(schema["add"])


def fake_candidate(recording=3, ego=7, family="longitudinal_following"):
    identity = f"{recording:02d}{ego:04d}".ljust(64, "0")
    base = {
        "identity_sha256": identity, "site": 1, "recording": recording, "ego_source_id": ego,
        "task_family": family, "task_phase": {"start_frame": 10, "end_frame": 236, "event_frame": None,
                                              "designated_actor_ids": [2]},
        "first_frame": 10, "last_frame": 236,
        "source_eligibility_evidence": {"source_gate_measurements": {"map_support": {"fraction": 1.0}}},
        "ego_source_mask": [1] * 91, "ego_source_mask_sha256": "m",
        "designated_actor_ids": [2], "full_source_moving_context_track_ids": [2, 3],
        "local_interaction_track_ids": [3], "source_window_raw_sha256": "r",
        "full_context_bundle_sha256": "c",
        "selection_score": {"evidence_fraction": 1.0},
    }
    for key in ("tracks_csv", "tracks_meta_csv", "recording_meta_csv"):
        base[f"{key}_path"], base[f"{key}_sha256"] = f"/d/{key}", "h"
    for key in ("lanelet2_map", "opendrive_map"):
        base[f"{key}_path"], base[f"{key}_sha256"] = f"/m/{key}", "h"
    base["site_map_preflight_path"] = "/x"
    return base


def forbidden_keys(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            if key in V5.SELECTION_KEYS:
                found.add(key)
            forbidden_keys(item, found)
    elif isinstance(value, list):
        for item in value:
            forbidden_keys(item, found)
    return found


def test_pool_row_has_exactly_the_protocol_fields_and_no_selection_fields():
    row = V5.candidate_pool_row(fake_candidate(), protocol_sha256="p", ramp_path="r/site1.json",
                                ramp_sha256="s")
    assert set(row) == protocol_pool_fields() | {"schema"}
    assert row["schema"] == "geotransfer-gap-w5a-exid-source-candidate-pool-v5"
    assert row["source_status"] == "source_eligible" and row["technical_status"] == "not_run_source_only"
    assert row["ramp_map_receipt_path"] == "r/site1.json" and row["ramp_map_receipt_sha256"] == "s"
    assert not forbidden_keys(row)
    for field in PROTOCOL["hashes_and_outputs"]["candidate_pool_row_schema"]["independence_fields"]:
        assert field in row


def census_record(recording, site, eligible=1, excluded=0, status="processed"):
    families = {f: {"phase_options": 0, "candidates_after_one_phase_rule": 0, "eligible": 0,
                    "excluded": 0, "exclusion_reasons": {}} for f in V5.FAMILIES}
    families["leader_braking"].update(phase_options=eligible + excluded,
                                      candidates_after_one_phase_rule=eligible + excluded,
                                      eligible=eligible, excluded=excluded,
                                      exclusion_reasons={"x": excluded} if excluded else {})
    unsupported = {"entry_merge": {"directed_events": 2, "phase_options": 1, "unsupported_not_directed": 1},
                   "exit": {"directed_events": 1, "phase_options": 1, "unsupported_not_directed": 0}}
    return {"recording": recording, "site": site, "frame_rate_hz": 25.0,
            "leader_braking_frame_count_N": 31, "status": status, "recording_exclusion_reasons": [],
            "logical_csv_rows": 100, "track_ids_with_source_rows": 5,
            "ego_tracks_without_candidate_phase": {"no_supported_raw_phase_option": 2},
            "families": families, "source_exclusion_reason_counts": {},
            "unsupported_ramp_opportunities": unsupported}


def test_census_totals_add_up_per_site_and_overall_and_carry_no_selection_fields():
    records = [census_record(1, 0, 3, 1), census_record(2, 0, 2, 0), census_record(3, 1, 5, 2)]
    census = V5.build_census(records, protocol_sha256="p", scope={"subset": True})
    overall = census["overall"]["families"]["leader_braking"]
    assert (overall["eligible"], overall["excluded"], overall["phase_options"]) == (10, 3, 13)
    site_sum = sum(site["families"]["leader_braking"]["eligible"] for site in census["sites"].values())
    assert site_sum == overall["eligible"]
    assert census["sites"]["0"]["recording_ids"] == [1, 2]
    assert census["overall"]["unsupported_ramp_opportunities"]["entry_merge.unsupported_not_directed"] == 3
    assert census["leader_braking_frame_count_N"] == {"25.0": 31}
    assert not forbidden_keys(census)
    assert set(census["overall"]["families"]) == set(V5.FAMILIES)


def test_family_counts_checks_that_chosen_equals_eligible_plus_excluded():
    result = {"phase_opportunity_counts": {"leader_braking": 3, "leader_braking:chosen": 2},
              "candidate_rows": [{"candidate": {"task_family": "leader_braking"}}],
              "excluded_rows": [{"candidate": {"task_family": "leader_braking",
                                                "source_exclusion_reasons": ["a", "b"]}}]}
    counts = V5.family_counts(result)["leader_braking"]
    assert counts == {"phase_options": 3, "candidates_after_one_phase_rule": 2, "eligible": 1,
                      "excluded": 1, "exclusion_reasons": {"a": 1, "b": 1}}
    result["phase_opportunity_counts"]["leader_braking:chosen"] = 5
    with pytest.raises(RuntimeError):
        V5.family_counts(result)


# -------------------------------------------------------------- resumable scan

class FakeProcessor:
    def __init__(self, out):
        self.out, self.calls = out, []

    def __call__(self, row, order):
        recording, site = int(row["recording"]), int(row["site"])
        self.calls.append(recording)
        candidate = fake_candidate(recording=recording, ego=recording)
        pool_row = V5.candidate_pool_row(candidate, protocol_sha256="p", ramp_path=f"ramp_maps/site{site}.json",
                                         ramp_sha256="s")
        ramp_relative = f"ramp_maps/site{site}.json"
        path = self.out / ramp_relative
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"site": site}) + "\n"
        path.write_text(text)
        import hashlib
        return {"census": census_record(recording, site), "pool_rows": [pool_row],
                "evidence": {candidate["identity_sha256"]: {"candidate": {"recording": recording}}},
                "input_hashes": {"tracks_csv_sha256": "h"}, "status": "processed",
                "logical_csv_rows": 100, "tracks_csv_size_bytes": 10,
                "ramp_maps": {site: {"path": ramp_relative, "path_relative": ramp_relative,
                                     "sha256": hashlib.sha256(text.encode()).hexdigest()}}}


def plan_for(recordings):
    return [{"recording": r, "site": r % 2, "frame_rate_hz": 25.0} for r in recordings]


def run_scan(out, recordings, processor=None, state=None):
    processor = processor or FakeProcessor(out)
    receipt = V5.scan(out, plan_for(recordings), processor, protocol_sha256="p",
                      all_recordings=[1, 2, 3], ramp_map_state={} if state is None else state,
                      log=lambda message: None)
    return receipt, processor


def test_subset_run_says_so_and_resume_skips_completed_recordings(tmp_path):
    out = tmp_path / "scan"
    receipt, first = run_scan(out, [1, 2])
    assert first.calls == [1, 2]
    assert receipt["status"] == "complete_subset" and receipt["scope"]["subset"] is True
    assert receipt["scope"]["recordings_not_included"] == [3] and "SUBSET" in receipt["scope"]["statement"]
    assert [r["recording"] for r in receipt["recordings"]] == [1, 2]
    assert all("site" in r and r["output_sha256"] for r in receipt["recordings"])
    # second invocation asks for everything: only recording 3 is processed
    receipt, second = run_scan(out, [1, 2, 3])
    assert second.calls == [3]
    assert receipt["status"] == "complete" and receipt["scope"]["subset"] is False
    assert receipt["last_invocation"]["recordings_skipped_as_complete"] == [1, 2]
    assert [r["recording"] for r in receipt["recordings"]] == [1, 2, 3]
    # a rerun of the completed scan processes nothing
    receipt, third = run_scan(out, [1, 2, 3])
    assert third.calls == []
    pool = json.loads((out / "candidate_pool.json").read_text())
    census = json.loads((out / "candidate_census.json").read_text())
    assert pool["row_count"] == 3 and [row["recording"] for row in pool["rows"]] == [1, 2, 3]
    assert census["overall"]["families"]["leader_braking"]["eligible"] == 3
    assert not forbidden_keys(pool) and not forbidden_keys(census) and not forbidden_keys(receipt)
    # every output file listed in the receipt hash-matches
    for relative, digest in receipt["output_sha256"].items():
        assert V4.sha256(out / relative) == digest, relative
    assert (out / "receipt.sha256").read_text().split()[0] == V4.sha256(out / "receipt.json")


def test_resume_reverifies_hashes_of_completed_outputs(tmp_path):
    out = tmp_path / "scan"
    receipt, _ = run_scan(out, [1])
    evidence = next(iter(p for p in receipt["recordings"][0]["output_sha256"] if p.startswith("candidate_evidence/")))
    (out / evidence).write_text("tampered")
    with pytest.raises(SystemExit, match="hash changed"):
        run_scan(out, [1, 2])
    (out / evidence).unlink()
    with pytest.raises(SystemExit, match="missing"):
        run_scan(out, [1, 2])


def test_resume_rejects_a_receipt_from_another_protocol_and_foreign_output_roots(tmp_path):
    out = tmp_path / "scan"
    run_scan(out, [1])
    with pytest.raises(SystemExit, match="different protocol"):
        V5.scan(out, plan_for([2]), FakeProcessor(out), protocol_sha256="other",
                all_recordings=[1, 2, 3], log=lambda m: None)
    stray = tmp_path / "stray"
    stray.mkdir()
    (stray / "something.txt").write_text("x")
    with pytest.raises(SystemExit, match="nonempty"):
        run_scan(stray, [1])


def test_budget_stop_is_recorded_without_skipping_or_replacing(tmp_path):
    out = tmp_path / "scan"
    processor = FakeProcessor(out)

    def stopping(row, order):
        if int(row["recording"]) == 2:
            raise V4.BudgetStop("available_ram_below_preregistered_minimum", 2, {"x": 1})
        return processor(row, order)

    receipt = V5.scan(out, plan_for([1, 2, 3]), stopping, protocol_sha256="p",
                      all_recordings=[1, 2, 3], log=lambda m: None)
    assert receipt["status"] == "budget_stopped" and receipt["budget_stop"]["recording"] == 2
    assert processor.calls == [1]
    assert [r["recording"] for r in receipt["recordings"]] == [1]


def test_recordings_argument_and_plan_rows():
    assert V5.parse_recordings_arg(None, [1, 2]) is None
    assert V5.parse_recordings_arg("28, 18,28", [18, 28, 52]) == [18, 28]
    with pytest.raises(SystemExit):
        V5.parse_recordings_arg("5", [18, 28])
    with pytest.raises(SystemExit):
        V5.parse_recordings_arg("a", [18, 28])
    inventory = [{"recording": 2, "site": 1}, {"recording": 0, "site": 0}, {"recording": 1, "site": 1}]
    plan = V5.plan_rows(inventory, [1, 2])
    assert [(r["recording"], r["selected_sorted_index"], r["site_recording_count"]) for r in plan] == [
        (1, 0, 2), (2, 1, 2)]


def test_output_root_is_confined_to_runs_session_1():
    assert V5.resolve_out(Path("runs/session_1/x"), V5.OUTPUT_DEFAULT).name == "x"
    with pytest.raises(SystemExit):
        V5.resolve_out(Path("runs/other/x"), V5.OUTPUT_DEFAULT)
    with pytest.raises(SystemExit):
        V5.resolve_out(Path("/tmp/x"), V5.OUTPUT_DEFAULT)


def test_frozen_protocol_is_the_one_the_tool_binds():
    path = Path(__file__).resolve().parents[1] / V5.PROTOCOL_V5_REL
    assert V4.sha256(path) == V5.PROTOCOL_V5_SHA256
    assert PROTOCOL["schema"] == V5.PROTOCOL_V5_SCHEMA
    assert PROTOCOL["hashes_and_outputs"]["output_root"] == V5.OUTPUT_DEFAULT.as_posix()
