import json
import random

import pytest

from geotransfer_gap.corpus import independence_v2 as ind


def scene(sid, ego, first, last, actors, ctx, recording=1, dataset="inD"):
    return {"scene_id": sid, "dataset": dataset, "recording": recording, "ego_track_id": ego,
            "first_frame": first, "last_frame": last, "interaction_actor_ids": list(actors),
            "moving_track_ids": list(ctx)}


# Hand-built recording 1 of inD, in the fixed candidate order s1..s8, s13, plus rows in other
# recordings/datasets that reuse the same track ids and frames and must never interact.
HAND = [
    scene("s1", 1, 0, 100, [10], [1, 10, 50]),
    scene("s2", 2, 50, 150, [11], [2, 11, 60]),      # overlaps s1, unrelated egos/actors/context
    scene("s3", 3, 200, 300, [12], [3, 12, 50]),     # no overlap, shares context track 50 with s1
    scene("s4", 1, 400, 500, [13], [1, 13]),         # ego 1 again: unique-ego rule
    scene("s5", 4, 60, 90, [10], [4, 10]),           # same interaction actor 10 as s1
    scene("s6", 10, 20, 40, [14], [10, 14]),         # ego 10 is actor of overlapping s1
    scene("s7", 5, 70, 80, [2], [5, 2]),             # actor 2 is ego of overlapping s2 (symmetric case)
    scene("s8", 10, 600, 700, [16], [10, 16, 70]),   # ego 10 is s1's actor but no overlap; shares track 10
    scene("s13", 8, 800, 900, [17], [8, 17, 90]),    # independent of everything
    scene("s9", 1, 0, 100, [10], [1, 10, 50], recording=2),               # clone of s1, other recording
    scene("s10", 1, 0, 100, [10], [1, 10, 50], dataset="exiD"),           # clone of s1, other dataset
]


def ids(rows):
    return [r["scene_id"] for r in rows]


def test_selection_per_level_is_known():
    assert ids(ind.select_independent(HAND, "L1")) == ["s1", "s2", "s3", "s8", "s13", "s9", "s10"]
    assert ids(ind.select_independent(HAND, "L2")) == ["s1", "s3", "s8", "s13", "s9", "s10"]
    assert ids(ind.select_independent(HAND, "L3")) == ["s1", "s13", "s9", "s10"]
    assert ids(ind.select_independent(HAND)) == ids(ind.select_independent(HAND, "L1"))


def test_levels_and_log_for_hand_selection():
    log = {e["scene_id"]: e for e in ind.scene_log(ind.select_independent(HAND, "L1"))}
    # s1 overlaps s2 (L1 only); s3 and s8 share context with s1 but overlap nothing (L2); rest are L3.
    assert {k: v["level"] for k, v in log.items()} == {
        "s1": "L1", "s2": "L1", "s3": "L2", "s8": "L2", "s13": "L3", "s9": "L3", "s10": "L3"}
    assert log["s1"] == {
        "scene_id": "s1", "level": "L1", "dataset": "inD", "recording": 1, "ego_track_id": 1,
        "interaction_actor_ids": [10], "overlapping_scene_ids": ["s2"],
        "shared_context_scene_ids": ["s3", "s8"], "shared_context_track_count": 2}  # tracks 50 and 10
    assert log["s3"]["shared_context_scene_ids"] == ["s1"] and log["s3"]["shared_context_track_count"] == 1
    assert log["s2"]["overlapping_scene_ids"] == ["s1"] and log["s2"]["shared_context_scene_ids"] == []
    assert set(log["s9"]) == set(ind.LOG_FIELDS)
    assert log["s9"]["overlapping_scene_ids"] == [] and log["s10"]["shared_context_scene_ids"] == []
    # Filtering the L1 selection to L2/L3 later (without re-running) is a level filter, not a re-selection.
    order = ind.LEVELS.index
    assert sorted(k for k, v in log.items() if order(v["level"]) >= order("L2")) == ["s10", "s13", "s3", "s8", "s9"]
    assert sorted(k for k, v in log.items() if v["level"] == "L3") == ["s10", "s13", "s9"]


def test_levels_when_selected_at_stricter_admission_rule():
    for rule, expected in (("L2", {"s1": "L2", "s3": "L2", "s8": "L2", "s13": "L3"}),
                           ("L3", {"s1": "L3", "s13": "L3"})):
        picked = [r for r in ind.select_independent(HAND, rule) if r["recording"] == 1 and r["dataset"] == "inD"]
        assert {e["scene_id"]: e["level"] for e in ind.scene_log(picked)} == expected


def test_frame_overlap_is_inclusive():
    a = scene("a", 1, 0, 100, [], [1])
    assert ids(ind.select_independent([a, scene("b", 2, 100, 120, [], [2])], "L2")) == ["a"]
    assert ids(ind.select_independent([a, scene("c", 2, 101, 120, [], [2])], "L2")) == ["a", "c"]


def test_same_input_order_same_selection_and_log():
    first = ind.select_independent(HAND, "L1")
    second = ind.select_independent(list(HAND), "L1")
    assert first == second
    assert ind.scene_log(first) == ind.scene_log(second)
    # A different order is allowed to select differently (greedy), but is deterministic itself.
    swapped = [HAND[2], HAND[0]] + HAND[1:2] + HAND[3:]
    assert ids(ind.select_independent(swapped, "L3"))[:1] == ["s3"]
    assert ind.select_independent(swapped, "L3") == ind.select_independent(list(swapped), "L3")


def test_reserved_rows_block_but_are_not_returned():
    reserved = [scene("r1", 99, 0, 100, [], [99, 50])]
    # r1 covers frames 0-100 and context track 50. L3: s1, s2, s5, s6, s7 overlap it and s3 shares
    # track 50, so s4 (ego 1 is free once s1 is out), s8 and s13 survive.
    assert ids(ind.select_independent(HAND, "L3", reserved)) == ["s4", "s8", "s13", "s9", "s10"]
    # L2 drops only the overlapping scenes, so s3 comes back.
    assert ids(ind.select_independent(HAND, "L2", reserved)) == ["s3", "s4", "s8", "s13", "s9", "s10"]
    # at L1 the reserved window overlaps s1 and s2 with unrelated egos and actors: still allowed
    assert ids(ind.select_independent(HAND, "L1", reserved)) == ids(ind.select_independent(HAND, "L1"))


def test_admissible_matches_selection_step():
    assert ind.admissible(HAND[1], [HAND[0]], "L1") and not ind.admissible(HAND[1], [HAND[0]], "L2")
    assert not ind.admissible(HAND[3], [HAND[0]], "L1")
    assert ind.admissible(HAND[9], [HAND[0]], "L3")


def test_bad_input():
    with pytest.raises(ValueError):
        ind.select_independent(HAND, "L0")
    with pytest.raises(ValueError):
        ind.select_independent([HAND[0], dict(HAND[0])])
    with pytest.raises(ValueError):
        ind.select_independent([scene("x", 1, 10, 5, [], [1])])


def test_write_scene_log_jsonl(tmp_path):
    log = ind.scene_log(ind.select_independent(HAND, "L1"))
    path = tmp_path / "log.jsonl"
    ind.write_scene_log(path, log)
    lines = path.read_text().splitlines()
    assert [json.loads(line) for line in lines] == log
    assert all(set(json.loads(line)) == set(ind.LOG_FIELDS) for line in lines)
    ind.write_scene_log(tmp_path / "again.jsonl", log)
    assert (tmp_path / "again.jsonl").read_text() == path.read_text()


# ---- brute-force recomputation from the definitions, using explicit frame sets ----

def brute_level(a, others):
    """Strictest level of scene ``a`` against ``others``, straight from the written rules."""
    peers = [o for o in others if o is not a and (o["dataset"], o["recording"]) == (a["dataset"], a["recording"])]
    def frames(s):
        return set(range(s["first_frame"], s["last_frame"] + 1))
    def l1(o):
        if a["ego_track_id"] == o["ego_track_id"]:
            return False
        if set(a["interaction_actor_ids"]) & set(o["interaction_actor_ids"]):
            return False
        if frames(a) & frames(o):
            if a["ego_track_id"] in o["interaction_actor_ids"] or o["ego_track_id"] in a["interaction_actor_ids"]:
                return False
        return True
    def l2(o):
        return l1(o) and not (frames(a) & frames(o))
    def l3(o):
        return l2(o) and not (set(a["moving_track_ids"]) & set(o["moving_track_ids"]))
    if all(l3(o) for o in peers):
        return "L3"
    if all(l2(o) for o in peers):
        return "L2"
    if all(l1(o) for o in peers):
        return "L1"
    return "L0"


def random_scenes(seed, n=60):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        first = rng.randrange(0, 400)
        ego = rng.randrange(1, 14)
        actors = rng.sample(range(1, 20), rng.randrange(0, 3))
        ctx = {ego, *actors, *rng.sample(range(1, 30), rng.randrange(0, 6))}
        rows.append(scene(f"r{i}", ego, first, first + rng.randrange(0, 120), actors, sorted(ctx),
                          recording=rng.randrange(1, 3), dataset=rng.choice(["inD", "inD", "exiD"])))
    return rows


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("rule", ["L1", "L2", "L3"])
def test_levels_never_stricter_than_brute_force_and_selection_is_greedy(seed, rule):
    rows = random_scenes(seed)
    selected = ind.select_independent(rows, rule)
    log = ind.scene_log(selected)
    assert ids(selected) == [e["scene_id"] for e in log]
    for scene_row, entry in zip(selected, log):
        expected = brute_level(scene_row, selected)
        assert entry["level"] == expected
        assert ind.LEVELS.index(expected) >= ind.LEVELS.index(rule)
    # greedy: every rejected row fails the rule against some earlier selected row
    chosen = set(ids(selected))
    for i, row in enumerate(rows):
        if row["scene_id"] not in chosen:
            earlier = [r for r in rows[:i] if r["scene_id"] in chosen]
            assert ind.LEVELS.index(brute_level(row, earlier + [row])) < ind.LEVELS.index(rule)
    # log lists agree with set definitions
    by_id = {r["scene_id"]: r for r in selected}
    for entry in log:
        me = by_id[entry["scene_id"]]
        peers = [r for r in selected if r is not me and (r["dataset"], r["recording"]) == (me["dataset"], me["recording"])]
        assert entry["overlapping_scene_ids"] == sorted(
            p["scene_id"] for p in peers if max(me["first_frame"], p["first_frame"]) <= min(me["last_frame"], p["last_frame"]))
        sharing = [p for p in peers if set(me["moving_track_ids"]) & set(p["moving_track_ids"])]
        assert entry["shared_context_scene_ids"] == sorted(p["scene_id"] for p in sharing)
        assert entry["shared_context_track_count"] == len({t for p in sharing for t in me["moving_track_ids"]
                                                           if t in p["moving_track_ids"]})
