import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "tools/catalog_exid_source_tasks.py"
SPEC = importlib.util.spec_from_file_location("w5a_exid_source_discovery", SCRIPT_PATH)
DISCOVERY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DISCOVERY)


def test_first_phase_then_protocol_tie_precedence_is_stable():
    options = [
        {"family": "uncontested_control", "first_frame": 20, "event_frame": None},
        {"family": "leader_stop", "first_frame": 20, "event_frame": 70},
        {"family": "leader_braking", "first_frame": 20, "event_frame": 60},
        {"family": "longitudinal_following", "first_frame": 19, "event_frame": None},
    ]
    assert DISCOVERY.select_phase(options)["family"] == "longitudinal_following"
    tied = [options[0], options[1], options[2]]
    for permutation in (tied, list(reversed(tied))):
        chosen = DISCOVERY.select_phase(permutation)
        assert chosen["family"] == "leader_braking"
        assert chosen["event_frame"] == 60


def test_entry_and_exit_require_directed_semantic_lane_transitions():
    rows = [
        {"frame": 100, "laneletId": "10"},
        {"frame": 101, "laneletId": "20"},
        {"frame": 102, "laneletId": "30"},
    ]
    map_obj = {
        "ramp_kinds": {10: "entry", 30: "exit"},
        "relation_tags": {10: {"subtype": "highway"}, 20: {"subtype": "highway"},
                          30: {"subtype": "highway"}},
        "successors": {10: [20], 20: [30]},
    }
    events = DISCOVERY.transition_events(rows, map_obj)
    assert [(row["family"], row["frame"]) for row in events] == [
        ("entry_merge", 101), ("exit", 102)]
    map_obj["successors"][10] = []
    assert DISCOVERY.transition_events(rows, map_obj) == [events[1]]


def test_interaction_witness_requires_five_overlapping_target_lane_frames():
    ego_rows = [
        {"frame": frame, "laneletId": "20", "xCenter": "0", "yCenter": "0", "heading": "0"}
        for frame in range(90, 115)
    ]
    other_rows = [
        {"frame": frame, "laneletId": "30", "xCenter": "-10", "yCenter": "0",
         "xVelocity": "1", "yVelocity": "0"}
        for frame in range(100, 105)
    ]
    tracks = {2: other_rows}
    meta = {2: {"class": "car"}}
    event = {"frame": 102, "to_lane": 30, "ego_track_id": 1}
    witness, evidence = DISCOVERY.target_lane_witness(
        event, "lane_change_interaction", ego_rows, tracks, meta,
        {"successors": {30: [31]}})
    assert witness == [2]
    assert evidence[0]["frames"] == [100, 101, 102, 103, 104]
    tracks[2] = other_rows[:4]
    witness, evidence = DISCOVERY.target_lane_witness(
        event, "lane_change_interaction", ego_rows, tracks, meta,
        {"successors": {30: [31]}})
    assert witness == []
    assert evidence == []


def test_control_local_context_counts_five_distinct_simultaneous_frames():
    ego_rows = [
        {"frame": frame, "xCenter": "0", "yCenter": "0"}
        for frame in range(10, 20)
    ]
    other_rows = [
        {"frame": frame, "xCenter": "2", "yCenter": "0", "xVelocity": "1", "yVelocity": "0"}
        for frame in range(10, 15)
    ]
    tracks = {2: other_rows}
    meta = {2: {"class": "car"}}
    assert DISCOVERY.local_context_at_phase(1, ego_rows, tracks, meta) == [2]
    tracks[2] = other_rows[:4]
    assert DISCOVERY.local_context_at_phase(1, ego_rows, tracks, meta) == []


def test_levelx_interpolation_receives_the_single_ego_or_context_meta_row():
    class FakeLevelX:
        def __init__(self):
            self.calls = []

        def interpolate_actor(self, config, frames, track_id, rows, meta):
            self.calls.append((config, track_id, rows, meta))
            return {"valid": [1] * DISCOVERY.OUTPUT_SAMPLES}

    source = FakeLevelX()
    ego_meta = {"class": "car", "length": "4.5", "width": "1.8"}
    context_meta = {"class": "truck", "length": "8.0", "width": "2.5"}
    metadata = {17: ego_meta, 42: context_meta}
    actor, error = DISCOVERY.interpolate_phase(
        source, recording=3, ego=17, first=100, rows=[], meta=metadata)
    assert error is None
    assert actor["valid"] == [1] * DISCOVERY.OUTPUT_SAMPLES
    assert source.calls[-1][1] == 17
    assert source.calls[-1][3] is ego_meta
    DISCOVERY.interpolate_source_actor(source, source.calls[-1][0], [], 42, [], metadata)
    assert source.calls[-1][1] == 42
    assert source.calls[-1][3] is context_meta


def test_leader_event_keeps_same_id_and_directed_lane_relation_throughout_event():
    ego = {frame: {"leadId": "8", "laneletId": "10"} for frame in range(40, 53)}
    leader = {frame: {"laneletId": "11"} for frame in range(40, 53)}
    map_obj = {"successors": {10: [11]}}
    assert DISCOVERY.leader_event_relation_supported(ego, leader, 8, 40, 13, map_obj)
    ego[46]["leadId"] = "9"
    assert not DISCOVERY.leader_event_relation_supported(ego, leader, 8, 40, 13, map_obj)
    ego[46]["leadId"] = "8"
    leader[46]["laneletId"] = "12"
    assert not DISCOVERY.leader_event_relation_supported(ego, leader, 8, 40, 13, map_obj)


def test_v2_resource_preregistration_preserves_all_source_selection_criteria():
    docs = SCRIPT_PATH.parents[1] / "docs/audits"
    v1 = json.loads((docs / "w5a_exid_source_expansion_protocol.json").read_text())
    v2 = json.loads((docs / "w5a_exid_source_expansion_protocol_v2.json").read_text())
    for key in ("families", "source_task_unit", "map_and_source_preflights",
                "moving_context_and_independence", "scoring_and_selection"):
        assert v2[key] == v1[key]
    assert v2["resource_budget"]["max_track_rows_per_recording"] == 1_250_000
    assert v2["resource_budget"]["max_track_rows_total"] == 9_000_000
    assert v2["resource_budget"]["minimum_available_ram_bytes_before_candidate_parsing"] == 20 * 1024**3
