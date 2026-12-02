"""Synthetic tests for the exiD v6 source screen (ramp events by support route, route gate, census, gate)."""

import copy
import json
from collections import Counter
from pathlib import Path

import pytest

import catalog_exid_source_tasks_v6 as V6

V5 = V6.v5
V4 = V6.v4
REPO = Path(__file__).resolve().parents[1]
DRAFT = REPO / V6.PROTOCOL_V6_REL
ORIGINAL_EXPECTED_SHA = V6.PROTOCOL_V6_SHA256


@pytest.fixture(autouse=True)
def no_expected_hash(monkeypatch):
    """Temp protocol copies have their own hash; the constant is tested explicitly below."""
    monkeypatch.setattr(V6, "PROTOCOL_V6_SHA256", None)


# ------------------------------------------------------------------ synthetic map

def lane(left_way, right_way, left_nodes, right_nodes):
    return {"refs": {"left": left_way, "right": right_way},
            "left_nodes": left_nodes, "right_nodes": right_nodes, "coords": [(0.0, 0.0), (10.0, 0.0)]}


def osm_xml(ways):
    body = "".join(f'<way id="{way}"><tag k="type" v="{kind}"/><tag k="subtype" v="{sub}"/></way>'
                   for way, (kind, sub) in ways.items())
    return f'<?xml version="1.0"?><osm>{body}</osm>'


# registered kind of every lanelet
KINDS = {
    10: "entry", 20: "none",            # directed entry -> none
    11: "entry", 21: "none",            # dashed lateral pair (shared way 100)
    12: "entry", 22: "none",            # solid pair (shared way 101): no lateral edge
    13: "entry", 23: "none",            # unrelated, no relation at all
    14: "entry", 24: "none",            # directed and dashed (shared way 103)
    30: "none", 40: "exit",             # directed none -> exit
    31: "none", 41: "exit",             # dashed lateral pair (shared way 104)
    32: "none", 42: "exit",             # solid pair (shared way 105)
    50: "entry", 51: "entry",           # entry -> entry directed
    60: "exit", 61: "exit",             # exit -> exit directed
    70: "both", 71: "none",
    72: "none",                         # 72 -> 80 where 80 is not in the ramp map
    73: "both",
}


def make_map(tmp_path):
    lanes = {
        10: lane(900, 901, [1], [2]), 20: lane(902, 903, [3], [4]),
        11: lane(100, 904, [5, 6], [7]), 21: lane(905, 100, [8], [5, 6]),
        12: lane(101, 906, [9, 10], [11]), 22: lane(907, 101, [12], [9, 10]),
        14: lane(103, 908, [13, 14], [15]), 24: lane(909, 103, [16], [13, 14]),
        31: lane(104, 910, [17, 18], [19]), 41: lane(911, 104, [20], [17, 18]),
        32: lane(105, 912, [21, 22], [23]), 42: lane(913, 105, [24], [21, 22]),
    }
    osm = tmp_path / "map.osm"
    osm.write_text(osm_xml({100: ("line_thin", "dashed"), 101: ("line_thick", "solid"),
                            103: ("line_thin", "dashed"), 104: ("line_thin", "dashed"),
                            105: ("line_thick", "solid")}))
    relation_tags = {lane_id: {"subtype": "highway"} for lane_id in lanes}
    edges = V4.lane_change_edges(lanes, osm, relation_tags)
    successors = {10: [20], 14: [24], 30: [40], 50: [51], 60: [61], 70: [71], 73: [40], 72: [70]}
    return {"lanes": {lane_id: {} for lane_id in KINDS}, "successors": successors,
            "lateral_edges": edges, "relation_tags": relation_tags,
            "ramp_kinds": {k: v for k, v in KINDS.items() if v in ("entry", "exit")},
            "ramp_kind_registered": dict(KINDS)}


@pytest.fixture
def map_obj(tmp_path):
    return make_map(tmp_path)


def track(*lane_ids_by_start, flag_frames=(), first=0, last=300):
    """Ego rows: lane id changes at the given (start_frame, lane) pairs; laneChange flag on flag_frames."""
    rows, current = [], None
    changes = dict(lane_ids_by_start)
    for frame in range(first, last + 1):
        current = changes.get(frame, current)
        rows.append({"frame": str(frame), "laneletId": str(current),
                     "laneChange": "1" if frame in flag_frames else "0", "leadId": "-1",
                     "xCenter": str(frame * 0.8), "yCenter": "0.0", "heading": "0.0",
                     "xVelocity": "20.0", "yVelocity": "0.0"})
    return rows


def events_of(rows, map_obj):
    return [(e["family"], e["frame"], e["support"]) for e in V6.transition_events(rows, map_obj)]


def counts_of(rows, map_obj):
    return dict(V6.ramp_transition_counts(rows, map_obj))


# ------------------------------------------------------------ the map fixture itself

def test_fixture_lateral_edges_come_from_the_unchanged_v4_edge_function(map_obj):
    pairs = {(e["source"], e["target"]) for e in map_obj["lateral_edges"]}
    assert (11, 21) in pairs and (21, 11) in pairs
    assert (31, 41) in pairs and (14, 24) in pairs
    assert not any(12 in p or 22 in p or 32 in p or 42 in p for p in pairs)      # solid boundary


# ----------------------------------------------------------------- entry_merge

def test_entry_to_none_directed_successor_is_an_entry_merge_event(map_obj):
    rows = track((0, 10), (100, 20))
    assert events_of(rows, map_obj) == [("entry_merge", 100, "directed_only")]
    event = V6.transition_events(rows, map_obj)[0]
    assert (event["from_lane"], event["to_lane"], event["source_ramp_kind"]) == (10, 20, "entry")
    assert counts_of(rows, map_obj) == {"entry_merge.events_directed_only": 1}


def test_entry_to_none_lateral_dashed_with_lane_change_flag_is_an_event(map_obj):
    rows = track((0, 11), (100, 21), flag_frames={100})
    assert events_of(rows, map_obj) == [("entry_merge", 100, "lateral_only")]
    assert V6.transition_events(rows, map_obj)[0]["edge"]["shared_boundary_way"] == 100
    assert counts_of(rows, map_obj) == {"entry_merge.events_lateral_only": 1}


def test_lateral_without_the_flag_on_the_transition_frame_is_unsupported(map_obj):
    for flags in ((), {99}, {101}):
        rows = track((0, 11), (100, 21), flag_frames=flags)
        assert events_of(rows, map_obj) == []
        assert counts_of(rows, map_obj) == {"entry_merge.unsupported_neither": 1}


def test_lateral_across_a_solid_boundary_or_unrelated_lanes_is_unsupported(map_obj):
    for before, after in ((12, 22), (13, 23)):
        rows = track((0, before), (100, after), flag_frames={100})
        assert events_of(rows, map_obj) == []
        assert counts_of(rows, map_obj) == {"entry_merge.unsupported_neither": 1}


def test_directed_and_lateral_together_is_counted_as_both(map_obj):
    rows = track((0, 14), (100, 24), flag_frames={100})
    assert events_of(rows, map_obj) == [("entry_merge", 100, "both")]
    assert counts_of(rows, map_obj) == {"entry_merge.events_both": 1}
    # the same directed transition without the flag is directed only
    assert events_of(track((0, 14), (100, 24)), map_obj) == [("entry_merge", 100, "directed_only")]


def test_reverse_direction_none_to_entry_is_not_an_entry_merge(map_obj):
    rows = track((0, 20), (100, 10), flag_frames={100})
    assert events_of(rows, map_obj) == []
    assert counts_of(rows, map_obj) == {"ramp_internal.none>entry": 1}


# ------------------------------------------------------------------------ exit

def test_none_to_exit_directed_and_lateral_are_exit_events(map_obj):
    directed = track((0, 30), (100, 40))
    assert events_of(directed, map_obj) == [("exit", 100, "directed_only")]
    assert V6.transition_events(directed, map_obj)[0]["target_ramp_kind"] == "exit"
    lateral = track((0, 31), (100, 41), flag_frames={100})
    assert events_of(lateral, map_obj) == [("exit", 100, "lateral_only")]
    assert counts_of(lateral, map_obj) == {"exit.events_lateral_only": 1}


def test_none_to_exit_without_flag_or_across_solid_boundary_is_unsupported(map_obj):
    assert events_of(track((0, 31), (100, 41)), map_obj) == []
    assert counts_of(track((0, 31), (100, 41)), map_obj) == {"exit.unsupported_neither": 1}
    assert events_of(track((0, 32), (100, 42), flag_frames={100}), map_obj) == []
    assert counts_of(track((0, 32), (100, 42), flag_frames={100}), map_obj) == {"exit.unsupported_neither": 1}


# ------------------------------------------------------------- ramp-internal

def test_ramp_internal_transitions_are_never_events_and_are_counted_by_kind_pair(map_obj):
    # directed entry->entry and exit->exit; the flag is set to show it changes nothing
    assert events_of(track((0, 50), (100, 51), flag_frames={100}), map_obj) == []
    assert counts_of(track((0, 50), (100, 51)), map_obj) == {"ramp_internal.entry>entry": 1}
    assert events_of(track((0, 60), (100, 61)), map_obj) == []
    assert counts_of(track((0, 60), (100, 61)), map_obj) == {"ramp_internal.exit>exit": 1}
    # entry -> exit, exit -> entry, exit -> none
    rows = track((0, 50), (50, 60), (100, 51), (150, 61))
    assert events_of(rows, map_obj) == []
    assert counts_of(rows, map_obj) == {"ramp_internal.entry>exit": 2, "ramp_internal.exit>entry": 1}
    assert events_of(track((0, 60), (100, 20)), map_obj) == []
    assert counts_of(track((0, 60), (100, 20)), map_obj) == {"ramp_internal.exit>none": 1}


def test_kind_both_is_not_a_highway_lane_and_not_a_ramp_kind_for_events(map_obj):
    # both -> none directed (70 -> 71): the v4/v5 code would call this an exit-side/other event
    rows = track((0, 70), (100, 71))
    assert events_of(rows, map_obj) == []
    assert counts_of(rows, map_obj) == {"ramp_internal.both>none": 1}
    # none/entry sources are the only ones that count: both -> exit and entry -> both are ramp-internal
    rows = track((0, 73), (100, 40))
    assert events_of(rows, map_obj) == [] and counts_of(rows, map_obj) == {"ramp_internal.both>exit": 1}
    rows = track((0, 10), (100, 70), flag_frames={100})
    assert events_of(rows, map_obj) == [] and counts_of(rows, map_obj) == {"ramp_internal.entry>both": 1}
    # a lanelet absent from the ramp map is not a highway lane either
    rows = track((0, 10), (100, 80))
    assert events_of(rows, map_obj) == []
    assert counts_of(rows, map_obj) == {"unregistered.entry>unregistered": 1}
    # highway to emergency-lane style changes between none and unregistered lanelets are not ramp transitions
    assert counts_of(track((0, 72), (100, 80)), map_obj) == {}


def test_ordinary_highway_lane_changes_are_not_ramp_transitions(map_obj):
    assert counts_of(track((0, 20), (100, 21), flag_frames={100}), map_obj) == {}
    assert events_of(track((0, 20), (100, 21), flag_frames={100}), map_obj) == []


def test_missing_registered_kinds_fail_loudly(map_obj):
    del map_obj["ramp_kind_registered"]
    with pytest.raises(KeyError):
        V6.transition_events(track((0, 10), (100, 20)), map_obj)


def test_apply_ramp_kinds_keeps_the_v5_kinds_and_adds_the_registered_ones():
    map_obj = {"lanes": {10: {}, 20: {}, 30: {}, 40: {}}, "ramp_kinds": {}}
    ramp_map = {"frame": {"recording_meta_origin_utm": [10.0, 20.0]},
                "lanelets": [{"id": 10, "kind": "entry"}, {"id": 20, "kind": "none"},
                             {"id": 30, "kind": "exit"}, {"id": 40, "kind": "both"}]}
    meta = {"recordingId": "5", "xUtmOrigin": "10.0", "yUtmOrigin": "20.0"}
    report = {}
    with V6.v6_rules():
        V5.apply_ramp_kinds(map_obj, report, ramp_map, meta)       # the v5 call site sees the v6 hook
    assert map_obj["ramp_kinds"] == {10: "entry", 30: "exit"}
    assert map_obj["ramp_kind_registered"] == {10: "entry", 20: "none", 30: "exit", 40: "both"}
    ramp_map["lanelets"][3]["kind"] = "weird"
    with V6.v6_rules(), pytest.raises(RuntimeError, match="unknown lanelet kinds"):
        V5.apply_ramp_kinds(map_obj, report, ramp_map, meta)


# ------------------------------------------------------------------ route gate

def test_route_gate_accepts_a_lateral_edge_anywhere_in_the_window_for_entry_merge_and_exit(map_obj):
    # directed ramp transition at the event frame (offset 50), lateral lane change 20 frames earlier
    rows = track((0, 21), (30, 11), (50, 10), first=0, last=225)        # 21 -> 11 (dashed), 11 -> 10 (neither)
    with V6.v6_rules():
        ok, _, why = V4.route_support(rows, map_obj, "entry_merge")
    assert (ok, why) == (False, "transition_not_in_supported_topology")        # 11 -> 10 is not supported
    rows = track((0, 21), (30, 11), first=0, last=225)                  # only the dashed lateral edge
    for family, expected in (("entry_merge", True), ("exit", True), ("lane_change_interaction", True),
                             ("longitudinal_following", False), ("uncontested_control", False),
                             ("leader_braking", False)):
        with V6.v6_rules():
            ok, edges, why = V4.route_support(rows, map_obj, family)
        assert ok is expected, family
        if expected:
            assert edges == [{"from": 21, "to": 11, "directed_successor": False, "dashed_lateral": True}]
        else:
            assert why == "transition_not_in_supported_topology"


def test_route_gate_still_accepts_directed_transitions_and_rejects_unsupported_ones(map_obj):
    with V6.v6_rules():
        ok, edges, _ = V4.route_support(track((0, 10), (50, 20), first=0, last=225), map_obj, "entry_merge")
        bad, _, why = V4.route_support(track((0, 12), (50, 22), first=0, last=225), map_obj, "entry_merge")
    assert ok and edges[0]["directed_successor"] is True
    assert not bad and why == "transition_not_in_supported_topology"


def test_v4_route_gate_and_functions_are_restored_after_the_scan_context(map_obj):
    originals = {key: getattr(*key) for key in V6.OVERRIDES}
    lateral = track((0, 21), (30, 11), first=0, last=225)
    with V6.v6_rules():
        assert V4.transition_events is V6.transition_events and V4.route_support is V6.route_support
        assert V5.PROTOCOL_V5_REL == V6.PROTOCOL_V6_REL
        with pytest.raises(RuntimeError, match="already active"), V6.v6_rules():
            pass
    assert all(getattr(*key) is value for key, value in originals.items())
    assert V5.PROTOCOL_V5_REL.name.endswith("protocol_v5.json")
    # v4 behaviour: lateral edges only for lane_change_interaction
    assert V4.route_support(lateral, map_obj, "entry_merge")[0] is False
    assert V4.route_support(lateral, map_obj, "lane_change_interaction")[0] is True
    # the context restores even if the body raises
    with pytest.raises(ValueError), V6.v6_rules():
        raise ValueError("boom")
    assert all(getattr(*key) is value for key, value in originals.items())


def test_option_b_is_one_function_away(map_obj, monkeypatch):
    """Option B (lateral edge only at the event transition) only has to change route_lateral_edges."""
    def at_event_only(rows, map_obj, family):
        edges = original(rows, map_obj, family)
        if family not in ("entry_merge", "exit"):
            return edges
        pair = (int(rows[V4.EVENT_OFFSET - 1]["laneletId"]), int(rows[V4.EVENT_OFFSET]["laneletId"]))
        return [edge for edge in edges if (edge["source"], edge["target"]) == pair]

    original = V6.route_lateral_edges
    early = track((0, 21), (30, 11), first=0, last=225)                 # lateral edge at frame 30
    at_event = track((0, 21), (50, 11), first=0, last=225)              # lateral edge at frame 50
    with V6.v6_rules():
        assert V4.route_support(early, map_obj, "exit")[0] is True      # option A
    monkeypatch.setattr(V6, "route_lateral_edges", at_event_only)
    with V6.v6_rules():
        assert V4.route_support(early, map_obj, "exit")[0] is False     # option B
        assert V4.route_support(at_event, map_obj, "exit")[0] is True
        assert V4.route_support(early, map_obj, "lane_change_interaction")[0] is True


# ---------------------------------------------------- phase options (v4 code, v6 rules)

def witness_track(first=0, last=300, lane_id=21):
    return [{"frame": str(f), "laneletId": str(lane_id), "laneChange": "0", "leadId": "-1",
             "xCenter": str(f * 0.8 + 5.0), "yCenter": "3.5", "heading": "0.0",
             "xVelocity": "20.0", "yVelocity": "0.0"} for f in range(first, last + 1)]


def options_for(map_obj, ego_rows, with_witness):
    tracks = {1: ego_rows}
    meta = {1: {"class": "car", "length": "4.5", "width": "1.8"}}
    if with_witness:
        tracks[2] = witness_track()
        meta[2] = {"class": "car", "length": "4.5", "width": "1.8"}
    V4._PHASE_ROWS_CACHE.clear()
    with V6.v6_rules():
        options = V4.family_phase_options(1, ego_rows, tracks, meta, map_obj)
    V4._PHASE_ROWS_CACHE.clear()
    return {(o["family"], o["event_frame"]): o for o in options if o["family"] in ("entry_merge", "exit")}


def test_lateral_entry_merge_needs_the_target_lane_witness_but_lateral_exit_does_not(map_obj):
    entry = track((0, 11), (100, 21), flag_frames={100})
    found = options_for(map_obj, entry, with_witness=True)
    assert set(found) == {("entry_merge", 100)}
    assert found[("entry_merge", 100)]["designated_actor_ids"] == [2]
    assert found[("entry_merge", 100)]["first_frame"] == 50
    assert options_for(map_obj, entry, with_witness=False) == {}
    exit_rows = track((0, 31), (100, 41), flag_frames={100})
    found = options_for(map_obj, exit_rows, with_witness=False)
    assert set(found) == {("exit", 100)}
    assert found[("exit", 100)]["designated_actor_ids"] == []
    assert found[("exit", 100)]["transition"]["support"] == "lateral_only"
    # an unsupported lateral transition produces no option at all
    assert options_for(map_obj, track((0, 31), (100, 41)), with_witness=True) == {}
    # outside v6 rules the v4 definition has no lateral support and no kind-none requirement
    assert V4.transition_events(entry, map_obj) == []


def test_precedence_and_one_phase_rule_are_the_v4_ones(map_obj):
    entry = track((0, 11), (100, 21), flag_frames={100})
    found = options_for(map_obj, entry, with_witness=True)
    lane_change = {"family": "lane_change_interaction", "first_frame": 50, "event_frame": 100}
    chosen = V4.select_phase([lane_change, found[("entry_merge", 100)]])
    assert chosen["family"] == "entry_merge"                    # same start frame: entry_merge precedes


# ----------------------------------------------------------------- census

def family_block(phase_options=0):
    return {f: {"phase_options": phase_options, "candidates_after_one_phase_rule": 0, "eligible": 0,
                "excluded": 0, "exclusion_reasons": {}} for f in V5.FAMILIES}


def test_census_block_splits_events_by_support_route_and_counts_ramp_internal_by_kind_pair():
    counts = Counter({"entry_merge.events_directed_only": 2, "entry_merge.events_lateral_only": 3,
                      "entry_merge.events_both": 1, "entry_merge.unsupported_neither": 4,
                      "exit.events_lateral_only": 5, "exit.unsupported_neither": 6,
                      "ramp_internal.entry>exit": 7, "ramp_internal.exit>exit": 1,
                      "unregistered.exit>unregistered": 2})
    families = family_block(3)
    ramp_map = {"counts": {"entry": 2, "exit": 0}}
    block = V6.ramp_transition_block(counts, families, ramp_map)
    assert block["entry_merge"] == {"events_directed_only": 2, "events_lateral_only": 3, "events_both": 1,
                                    "events_total": 6, "unsupported_neither": 4, "phase_options": 3}
    assert block["exit"]["events_total"] == 5 and block["exit"]["unsupported_neither"] == 6
    assert block["ramp_internal_by_kind_pair"] == {"entry>exit": 7, "exit>exit": 1}
    assert block["unregistered_ramp_transitions_by_kind_pair"] == {"exit>unregistered": 2}
    assert block["site_has_entry_kind_lanelets"] is True and block["site_has_exit_kind_lanelets"] is False


def record_with(recording, site, counts, phase_options=1):
    families = family_block(phase_options)
    return {"recording": recording, "site": site, "frame_rate_hz": 25.0, "leader_braking_frame_count_N": 31,
            "status": "processed", "recording_exclusion_reasons": [], "logical_csv_rows": 10,
            "track_ids_with_source_rows": 3, "ego_tracks_without_candidate_phase": {},
            "families": families, "source_exclusion_reason_counts": {},
            "ramp_transitions": V6.ramp_transition_block(Counter(counts), families, {"counts": {"entry": 1, "exit": 1}})}


def test_census_sums_the_v6_fields_per_site_and_overall_and_keeps_the_v5_family_sums():
    records = [record_with(1, 0, {"entry_merge.events_both": 1, "ramp_internal.entry>exit": 2}),
               record_with(2, 0, {"entry_merge.events_both": 2, "exit.unsupported_neither": 1}),
               record_with(3, 1, {"ramp_internal.entry>exit": 5, "ramp_internal.exit>exit": 1})]
    census = V6.build_census(records, protocol_sha256="p", scope={"subset": True})
    assert census["schema"] == V6.CENSUS_SCHEMA and census["protocol_sha256"] == "p"
    overall = census["overall"]["ramp_transitions"]
    assert overall["entry_merge"]["events_both"] == 3 and overall["entry_merge"]["events_total"] == 3
    assert overall["exit"]["unsupported_neither"] == 1
    assert overall["ramp_internal_by_kind_pair"] == {"entry>exit": 7, "exit>exit": 1}
    site0 = census["sites"]["0"]["ramp_transitions"]
    assert site0["entry_merge"]["events_both"] == 3 and site0["ramp_internal_by_kind_pair"] == {"entry>exit": 2}
    assert census["sites"]["1"]["ramp_transitions"]["ramp_internal_by_kind_pair"] == {"entry>exit": 5, "exit>exit": 1}
    assert "unsupported_ramp_opportunities" not in census["overall"]
    assert census["overall"]["families"]["leader_braking"]["phase_options"] == 3
    assert [r["recording"] for r in census["recordings"]] == [1, 2, 3]


def test_recording_record_replaces_the_v5_ramp_block_with_the_v6_one(monkeypatch):
    v5_record = {"recording": 1, "site": 0, "families": family_block(2),
                 "unsupported_ramp_opportunities": {"stale": True}}
    monkeypatch.setitem(V6._ORIGINAL, (V5, "recording_census_record"), lambda *args: copy.deepcopy(v5_record))
    record = V6.recording_census_record({}, {}, 31, Counter({"exit.events_both": 1}), None)
    assert "unsupported_ramp_opportunities" not in record
    assert record["ramp_transitions"]["exit"]["events_both"] == 1
    assert record["ramp_transitions"]["exit"]["phase_options"] == 2
    assert record["ramp_transitions"]["site_has_entry_kind_lanelets"] is None


def test_the_scan_writes_a_v6_receipt_and_v6_census(tmp_path):
    out = tmp_path / "scan"
    class Fake:
        def __call__(self, row, order):
            recording = int(row["recording"])
            return {"census": record_with(recording, int(row["site"]), {"exit.events_both": 1}),
                    "pool_rows": [], "evidence": {}, "input_hashes": {}, "status": "processed",
                    "logical_csv_rows": 1, "tracks_csv_size_bytes": 1, "ramp_maps": {}}
    plan = [{"recording": 1, "site": 0, "frame_rate_hz": 25.0}, {"recording": 2, "site": 1, "frame_rate_hz": 25.0}]
    with V6.v6_rules():
        receipt = V5.scan(out, plan, Fake(), protocol_sha256="p", all_recordings=[1, 2], log=lambda m: None)
    assert receipt["protocol"]["path"] == V6.PROTOCOL_V6_REL.as_posix()
    census = json.loads((out / "candidate_census.json").read_text())
    assert census["schema"] == V6.CENSUS_SCHEMA
    assert census["overall"]["ramp_transitions"]["exit"]["events_both"] == 2


# ----------------------------------------------------------- protocol gate

def frozen_copy(tmp_path, **changes):
    protocol = json.loads(DRAFT.read_text())
    protocol["status"] = "frozen_before_scan"
    protocol.update(changes)
    path = tmp_path / "protocol_v6.json"
    path.write_text(json.dumps(protocol, indent=1, sort_keys=True))
    return path


def test_a_draft_protocol_is_refused_with_a_clear_message(tmp_path):
    path = frozen_copy(tmp_path, status="draft_awaiting_approval")
    with pytest.raises(SystemExit, match="refusing to run.*'draft_awaiting_approval'.*not a frozen status"):
        V6.verify_protocol(path)


def test_main_refuses_a_draft_before_touching_anything(tmp_path):
    path = frozen_copy(tmp_path, status="draft_awaiting_approval")
    root = V4.MAIN_REPO / "runs/session_1/exid_v6"
    existed = root.exists()
    for out in (None, "runs/session_1/tmp_v6_gate_test"):
        argv = ["--protocol", str(path), "--recordings", "28"] + ([] if out is None else ["--out", out])
        with pytest.raises(SystemExit, match="refusing to run"):
            V6.main(argv)
    assert root.exists() == existed
    assert not (V4.MAIN_REPO / "runs/session_1/tmp_v6_gate_test").exists()
    assert V6.build_parser().parse_args([]).protocol == V6.PROTOCOL_V6_REL      # default is the v6 protocol


@pytest.mark.parametrize("status", ["draft_awaiting_approval", "approved", "", None])
def test_only_frozen_statuses_pass(tmp_path, status):
    path = frozen_copy(tmp_path, status=status)
    with pytest.raises(SystemExit, match="not a frozen status"):
        V6.verify_protocol(path)


def test_frozen_copy_binds_the_hash_computed_at_run_time(tmp_path):
    path = frozen_copy(tmp_path)
    protocol, sha = V6.verify_protocol(path)
    assert sha == V4.sha256(path) and protocol["status"] == "frozen_before_scan"
    with pytest.raises(SystemExit, match="SHA changed"):
        V6.verify_protocol(path, expected_sha256="0" * 64)
    assert V6.verify_protocol(path, expected_sha256=sha)[1] == sha
    # editing the frozen file changes the bound hash
    other = frozen_copy(tmp_path, status_note="edited")
    assert V6.verify_protocol(other)[1] != sha


def test_the_expected_hash_constant_is_enforced_when_set(tmp_path, monkeypatch):
    path = frozen_copy(tmp_path)
    monkeypatch.setattr(V6, "PROTOCOL_V6_SHA256", V4.sha256(path))
    assert V6.verify_protocol(path)[1] == V4.sha256(path)
    monkeypatch.setattr(V6, "PROTOCOL_V6_SHA256", "f" * 64)
    with pytest.raises(SystemExit, match="SHA changed"):
        V6.verify_protocol(path)
    # the committed constant is either unset (draft) or the hash of the protocol file itself
    assert ORIGINAL_EXPECTED_SHA in (None, V4.sha256(DRAFT))


def test_frozen_copy_must_be_a_v6_protocol_with_the_known_v4_v5_ancestry(tmp_path):
    with pytest.raises(SystemExit, match="schema/version"):
        V6.verify_protocol(frozen_copy(tmp_path, version="v7"))
    protocol = json.loads(DRAFT.read_text())
    protocol["status"] = "frozen_before_scan"
    protocol["provenance"]["v5_protocol_sha256"] = "1" * 64
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(protocol))
    with pytest.raises(SystemExit, match="different v5 protocol"):
        V6.verify_protocol(path)


def test_draft_names_the_outputs_and_fields_this_tool_writes():
    protocol = json.loads(DRAFT.read_text())
    assert protocol["schema"] == V6.PROTOCOL_V6_SCHEMA and protocol["version"] == "v6"
    assert protocol["hashes_and_outputs"]["output_root"] == V6.OUTPUT_DEFAULT.as_posix()
    assert protocol["provenance"]["v5_protocol_sha256"] == V5.PROTOCOL_V5_SHA256
    assert protocol["provenance"]["v4_protocol_sha256"] == V5.PROTOCOL_V4_SHA256
    assert protocol["provenance"]["v4_code_reused_by_v6"]["sha256_at_draft"] == V4.sha256(
        Path(V4.__file__))                                      # v4 script untouched since the draft
    census_text = protocol["hashes_and_outputs"]["v5_output_files"]["census_contents"]
    assert "directed successor only, lateral only, both" in census_text
    assert "ramp-internal transitions" in census_text
