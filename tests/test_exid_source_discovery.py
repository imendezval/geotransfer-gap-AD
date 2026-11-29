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


def test_frame_index_matches_naive_local_context_with_duplicate_rows():
    ego_rows = [
        {"frame": frame, "xCenter": "0", "yCenter": "0"}
        for frame in range(100, 108)
    ]
    actor_rows = [
        {"frame": frame, "xCenter": "2", "yCenter": "0", "xVelocity": "1", "yVelocity": "0"}
        for frame in range(100, 106)
    ]
    actor_rows.append({"frame": 102, "xCenter": "100", "yCenter": "0",
                       "xVelocity": "1", "yVelocity": "0"})
    tracks = {9: actor_rows, 1: ego_rows}
    meta = {9: {"class": "car"}, 1: {"class": "car"}}
    index = DISCOVERY.frame_to_row_entries(tracks)
    assert DISCOVERY.local_context_at_phase(1, ego_rows, tracks, meta) == [9]
    assert DISCOVERY.local_context_at_phase(1, ego_rows, tracks, meta, index) == [9]


def test_frame_index_matches_naive_lane_witness_fields_and_track_order():
    ego_rows = [
        {"frame": frame, "laneletId": "20", "xCenter": "0", "yCenter": "0", "heading": "0"}
        for frame in range(90, 115)
    ]
    first_actor = [
        {"frame": frame, "laneletId": "30", "xCenter": "-10", "yCenter": "0"}
        for frame in range(100, 106)
    ]
    first_actor.append({"frame": 102, "laneletId": "99", "xCenter": "-10", "yCenter": "0"})
    second_actor = [
        {"frame": frame, "laneletId": "30", "xCenter": "10", "yCenter": "0"}
        for frame in range(100, 105)
    ]
    tracks = {9: first_actor, 3: second_actor, 1: ego_rows}
    meta = {9: {"class": "car"}, 3: {"class": "car"}, 1: {"class": "car"}}
    map_obj = {"successors": {30: [31]}}
    event = {"frame": 102, "to_lane": 30, "ego_track_id": 1}
    naive = DISCOVERY.target_lane_witness(event, "lane_change_interaction", ego_rows,
                                          tracks, meta, map_obj)
    indexed = DISCOVERY.target_lane_witness(
        event, "lane_change_interaction", ego_rows, tracks, meta, map_obj,
        DISCOVERY.frame_to_row_entries(tracks), {9: 0, 3: 1, 1: 2})
    assert indexed == naive
    assert indexed[0] == [3, 9]
    assert indexed[1] == [
        {"track_id": 9, "frames": [100, 101, 103, 104, 105], "mapped_class": "car"},
        {"track_id": 3, "frames": [100, 101, 102, 103, 104], "mapped_class": "car"},
    ]


def test_track_frame_cache_matches_uncached_following_metrics():
    ego_rows = [
        {"frame": frame, "leadId": "9", "leadDHW": "20", "laneletId": "10"}
        for frame in range(100, 110)
    ]
    leader_rows = [
        {"frame": frame, "laneletId": "10"}
        for frame in range(100, 110)
    ]
    tracks = {9: leader_rows}
    map_obj = {"successors": {10: []}}
    uncached = DISCOVERY.following_metrics(ego_rows, tracks, map_obj, False)
    cached = DISCOVERY.following_metrics(ego_rows, tracks, map_obj, {})
    assert cached == uncached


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


def test_candidate_flows_through_selector_and_manifest_with_full_context_alias(tmp_path):
    class FakeLevelX:
        def interpolate_actor(self, config, frames, track_id, rows, meta):
            assert meta["class"] == "car"
            return {"valid": [1] * DISCOVERY.OUTPUT_SAMPLES,
                    "position": [{"x": 4 + index * .1, "y": 0.0}
                                 for index in range(DISCOVERY.OUTPUT_SAMPLES)],
                    "heading": [0.0] * DISCOVERY.OUTPUT_SAMPLES}

    source_rows = [
        {"frame": str(frame), "xCenter": f"{frame * .04}", "yCenter": "0",
         "heading": "0", "xVelocity": "1", "yVelocity": "0",
         "laneletId": "10", "leadId": "-1", "leadDHW": "-1", "laneChange": "0"}
        for frame in range(100, 326)
    ]
    meta = {7: {"class": "car", "length": "4.5", "width": "1.8"}}
    map_obj = {
        "lanes": {10: {"coords": [(0.0, 0.0), (30.0, 0.0)], "width": 4.0}},
        "successors": {10: []}, "lateral_edges": [], "ramp_kinds": {},
        "relation_tags": {10: {"subtype": "highway"}},
        "lanelet_path": "/source/site.osm", "opendrive_path": "/source/site.xodr",
        "report": {"map_registration": {"opendrive_offset_delta_m": 0.0}},
    }
    phase = {"family": "uncontested_control", "first_frame": 100,
             "event_frame": None, "rows": source_rows,
             "evidence_fraction": 1.0, "event_strength": 0.0}
    helper_tracks = {7: DISCOVERY.np.asarray([
        [int(row["frame"]), float(row["xCenter"]), 0.0, 0.0, 1.0, 0.0]
        for row in source_rows], dtype=float)}
    frame_to_tracks = {frame: {7} for frame in range(100, 326)}
    candidate, evidence = DISCOVERY.make_candidate(
        7, phase, FakeLevelX(), map_obj, {7: source_rows}, meta, 2,
        {"locationId": "0"}, {}, lambda row, tracks, metadata: [],
        (helper_tracks, meta, frame_to_tracks),
        {"source_context_rows": {}, "actor_window": {}})
    candidate.update({
        "tracks_csv_path": "/source/tracks.csv", "tracks_csv_sha256": "a" * 64,
        "tracks_meta_csv_path": "/source/tracksMeta.csv", "tracks_meta_csv_sha256": "b" * 64,
        "recording_meta_csv_path": "/source/recordingMeta.csv", "recording_meta_csv_sha256": "c" * 64,
        "lanelet2_map_path": "/source/site.osm", "lanelet2_map_sha256": "d" * 64,
        "opendrive_map_path": "/source/site.xodr", "opendrive_map_sha256": "e" * 64,
        "site_map_preflight_path": "runs/v2/site-map.json", "site_map_preflight_sha256": "f" * 64,
    })
    selected = DISCOVERY.select_batched_cohort(
        [DISCOVERY.selection_input(candidate)], batch_quotas={"uncontested_control": 1},
        quota_order=("uncontested_control",), fallback_order=("uncontested_control",),
        batch_names=("B1", "B2"))
    assert selected["primaries"][0]["identity_sha256"] == candidate["identity_sha256"]
    assert selected["primaries"][0]["full_source_context_track_ids"] == []
    row = DISCOVERY.manifest_candidate_row(
        candidate, "source_eligible_primary", batch="B1", selection_rank=1,
        evidence_path="runs/v2/evidence.json", evidence_sha="1" * 64,
        protocol_sha="2" * 64, independence_sha="3" * 64)
    output = tmp_path / "manifest-row.json"
    DISCOVERY.write_json(output, row)
    assert json.loads(output.read_text())["candidate_id"] == candidate["identity_sha256"]
    assert row["source_window_raw_sha256"] == evidence["source_window_raw_sha256"]


def test_v3_ram_and_adapter_repairs_preserve_scientific_rules():
    docs = SCRIPT_PATH.parents[1] / "docs/audits"
    v1 = json.loads((docs / "w5a_exid_source_expansion_protocol.json").read_text())
    v3 = json.loads((docs / "w5a_exid_source_expansion_protocol_v3.json").read_text())
    for key in ("families", "source_task_unit", "map_and_source_preflights",
                "moving_context_and_independence", "scoring_and_selection"):
        assert v3[key] == v1[key]
    assert v3["resource_budget"]["minimum_available_ram_bytes_before_candidate_parsing"] == 8 * 1024**3
    assert v3["resource_budget"]["max_track_rows_per_recording"] == 1_250_000
    assert v3["resource_budget"]["max_track_rows_total"] == 9_000_000
    assert v3["prior_v2_interrupted_attempt"]["exit_code"] == 130
    assert v3["hashes_and_outputs"]["output_root"].endswith("exid_batch_v3")


def test_v4_index_preregistration_preserves_science_and_frozen_slots():
    docs = SCRIPT_PATH.parents[1] / "docs/audits"
    v1 = json.loads((docs / "w5a_exid_source_expansion_protocol.json").read_text())
    v3 = json.loads((docs / "w5a_exid_source_expansion_protocol_v3.json").read_text())
    v4 = json.loads((docs / "w5a_exid_source_expansion_protocol_v4.json").read_text())
    for key in ("families", "source_task_unit", "recording_inventory_and_order",
                "map_and_source_preflights", "moving_context_and_independence",
                "scoring_and_selection"):
        assert v4[key] == v1[key] == v3[key]
    assert v4["resource_budget"]["max_track_rows_per_recording"] == 1_250_000
    assert v4["resource_budget"]["max_track_rows_total"] == 9_000_000
    assert v4["resource_budget"]["minimum_available_ram_bytes_before_candidate_parsing"] == 8 * 1024**3
    assert v4["prior_v3_interrupted_attempt"]["checkpoint_sha256"] == (
        "32f6950d3275f84588a97ef7b43fa72315d9f9b2c658a1fbef88cd66bce54e60")
    assert v4["hashes_and_outputs"]["output_root"].endswith("exid_batch_v4")


def test_window_slicing_preserves_the_accepted_helper_row_crop():
    arrays = {
        1: DISCOVERY.np.asarray([[frame, float(frame), 0, 0, 1, 0]
                                 for frame in range(0, 20)], dtype=float),
        2: DISCOVERY.np.asarray([[frame, 2.0, 0, 0, 0, 0]
                                 for frame in range(10, 16)], dtype=float),
        3: DISCOVERY.np.asarray([[0, 0.0, 0, 0, 0, 0]], dtype=float),
    }
    frame_to_tracks = {}
    for track_id, values in arrays.items():
        for frame in values[:, 0].astype(int):
            frame_to_tracks.setdefault(int(frame), set()).add(track_id)

    def accepted_helper_crop(identity, tracks, metadata):
        start, end = identity["first_frame"], identity["last_frame"]
        return {track_id: array[(array[:, 0] >= start) & (array[:, 0] <= end)].tolist()
                for track_id, array in tracks.items()
                if ((array[:, 0] >= start) & (array[:, 0] <= end)).any()}

    identity = {"first_frame": 10, "last_frame": 15}
    full = accepted_helper_crop(identity, arrays, {})
    sliced = DISCOVERY.source_context_window(
        accepted_helper_crop, identity, arrays, {}, frame_to_tracks, 10, 15,
        named_track_ids=(3,))
    assert sliced == full
    frame_rows = {frame: [(track_id, {"frame": int(frame)}) for track_id in track_ids]
                  for frame, track_ids in frame_to_tracks.items()}
    indexed = DISCOVERY.source_context_window(
        accepted_helper_crop, identity, arrays, {}, frame_rows, 10, 15,
        named_track_ids=(3,))
    assert indexed == full
