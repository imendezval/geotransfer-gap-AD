#!/usr/bin/env python3
"""Supply check for v2 independence on the frozen inD D3 reservoir inputs (read-only).

Replays the D3 candidate order (off-stride Interactive tasks, stride-50 Interactive tasks, Random
recording/ego units; phases in frozen order; one selected phase per unit; only map-passing phases)
through ``independence_v2`` at L3, L2 and L1, with and without the 222 frozen v1 reservations
(16 anchors + 200 primaries + 6 retained fallbacks) as pre-selected rows.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from geotransfer_gap.corpus import independence_v2 as ind  # noqa: E402

ARMS = ("Interactive100", "Random100")
LEVEL_RULES = ("L3", "L2", "L1")
CAPS = {"Interactive100": 111, "Random100": 272}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def map_ok(preflight) -> bool:
    """Same predicate as audit_german_200_yield_reservoir.map_stage."""
    return bool(preflight and preflight.get("source_track_complete") is True
                and preflight.get("outside_sample_count") == 0 and preflight.get("directed_route") is True)


def candidate(arm, stage, recording, ego, first, last, actor, moving, identity):
    return {"scene_id": identity, "dataset": "inD", "recording": int(recording), "ego_track_id": int(ego),
            "first_frame": int(first), "last_frame": int(last),
            "interaction_actor_ids": [] if actor is None else [int(actor)],
            "moving_track_ids": [int(t) for t in moving], "arm": arm, "stage": stage}


def load_stages(frozen: Path):
    """[(arm, stage, [unit, ...])], each unit a list of candidate rows in frozen phase order."""
    off = load_json(frozen / "ordered_incremental_offstride_reservoir.json.gz")
    off_units = []
    for task in off["ordered_task_rows"]:
        recording, ego, actor = task["task_key"]
        rows = []
        for ph in task["ordered_phases"]:
            ta = ph.get("source_task_actor")
            if ta is None or ta.get("moving") is not True or not map_ok(ph.get("source_map_preflight")):
                continue
            assert ta["track_id"] == actor
            rows.append(candidate("Interactive100", "offstride", recording, ego, ph["first_frame"], ph["last_frame"],
                                  actor, ph["moving_track_ids"], ph["source_window_identity_sha256"]))
        off_units.append(rows)
    stages = [("Interactive100", "offstride", off_units)]
    for arm, name, stage in (("Interactive100", "interactive_rank_reserve", "stride50"),
                             ("Random100", "random_rank_reserve", "stride50")):
        units = []
        for unit in load_json(frozen / f"{name}.json.gz")["units"]:
            recording, ego = unit["unit"][0], unit["unit"][1]
            actor = unit["unit"][2] if arm == "Interactive100" else None
            units.append([candidate(arm, stage, recording, ego, ph["first_frame"], ph["last_frame"], actor,
                                    ph["moving_track_ids"], ph["source_window_identity_sha256"])
                          for ph in unit["ordered_phases"] if map_ok(ph["source_map_preflight"])])
        stages.append((arm, stage, units))
    return stages


def run_selection(stages, min_level, reserved):
    """Greedy, one phase per unit, first admissible phase in frozen order."""
    held = defaultdict(list)
    for row in reserved:
        held[(row["dataset"], row["recording"])].append(row)
    selected = []
    for _arm, _stage, units in stages:
        for unit in units:
            for row in unit:
                if ind.admissible(row, held[(row["dataset"], row["recording"])], min_level):
                    held[(row["dataset"], row["recording"])].append(row)
                    selected.append(row)
                    break
    return selected


def summarize(selected):
    by_arm = Counter(r["arm"] for r in selected)
    by_stage = Counter(r["stage"] + ":" + r["arm"] for r in selected)
    levels = Counter(e["level"] for e in ind.scene_log(selected))
    return {"by_arm": {a: by_arm[a] for a in ARMS}, "by_arm_and_stage": dict(sorted(by_stage.items())),
            "levels_among_selected": {k: levels[k] for k in ind.LEVELS if levels[k]},
            "recordings": len({r["recording"] for r in selected})}


def main(argv=None):
    root = Path(os.environ.get("GEOTRANSFER_PROJECT", Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-dir", type=Path, default=root / "runs/german_200_overnight/reservoir_final/run_005")
    parser.add_argument("--baseline-rows", type=Path, default=root / "runs/session_2/independence_supply_baseline_rows.json")
    parser.add_argument("--output", type=Path, default=root / "runs/session_2/independence_supply.json")
    args = parser.parse_args(argv)
    if args.output.resolve().is_relative_to((root / "runs/german_200_overnight").resolve()):
        parser.error("refusing to write under runs/german_200_overnight")

    frozen = args.frozen_dir
    stages = load_stages(frozen)
    base_doc = load_json(args.baseline_rows)
    reserved = []
    for r in base_doc["rows"]:
        reserved.append({"scene_id": r["sha"], "dataset": "inD", "recording": r["recording"], "ego_track_id": r["ego_track_id"],
                         "first_frame": r["first_frame"], "last_frame": r["last_frame"],
                         "interaction_actor_ids": [] if r["actor"] is None else [r["actor"]],
                         "moving_track_ids": r["moving_track_ids"]})
    witness = load_json(frozen / "selected_witness.json.gz")
    witness_ids = sorted(r["identity_sha256"] for r in witness["selected_rows"])
    witness_arms = Counter(r["arm"] for r in witness["selected_rows"])

    # ego and actors are inside moving_track_ids for every input row (so L3 equals the v1 rule)
    all_rows = [r for _a, _s, units in stages for unit in units for r in unit] + reserved
    missing = sum(1 for r in all_rows if r["ego_track_id"] not in r["moving_track_ids"]
                  or not set(r["interaction_actor_ids"]) <= set(r["moving_track_ids"]))

    results, selections = {}, {}
    for variant, held in (("with_222_reservations", reserved), ("no_reservations", [])):
        results[variant] = {}
        for rule in LEVEL_RULES:
            picked = run_selection(stages, rule, held)
            selections[(variant, rule)] = picked
            results[variant][rule] = summarize(picked)
    l3 = sorted(r["scene_id"] for r in selections[("with_222_reservations", "L3")])
    reproduces = l3 == witness_ids

    inputs = {}
    for name in ("selected_witness.json.gz", "interactive_rank_reserve.json.gz", "random_rank_reserve.json.gz",
                 "ordered_incremental_offstride_reservoir.json.gz", "replay_d3.py", "d3_receipt.json"):
        inputs[f"{frozen.name}/{name}"] = sha256(frozen / name)
    inputs[args.baseline_rows.name] = sha256(args.baseline_rows)
    extract = args.baseline_rows.parent / "independence_supply_extract_baseline.py"
    if extract.is_file():
        inputs[extract.name] = sha256(extract)

    gaps = {arm: results["with_222_reservations"]["L3"]["by_arm"][arm] - CAPS[arm] for arm in ARMS}
    report = {
        "schema_version": 1,
        "protocol": "independence_v2 supply check on frozen inD D3 inputs",
        "frozen_dir": str(frozen), "input_sha256": inputs,
        "v1_cap": CAPS, "witness_arm_counts": {a: witness_arms[a] for a in ARMS},
        "counts": results,
        "l3_with_reservations_gap_vs_v1_cap": gaps,
        "l3_with_reservations_reproduces_v1_witness_identity_set": reproduces,
        "baseline_rows": len(reserved),
        "rows_with_ego_or_actor_outside_moving_context": missing,
        "candidate_units": {f"{a}:{s}": len(u) for a, s, u in stages},
        "candidate_phases": {f"{a}:{s}": sum(len(x) for x in u) for a, s, u in stages},
        "notes": [
            "Order: off-stride Interactive tasks, stride-50 Interactive units, Random units, each unit's phases in frozen order, one selected phase per unit, map-passing phases only (same as replay_d3.py).",
            "with_222_reservations: the 16 anchors, 200 v1 primaries and 6 retained fallbacks are pre-selected at the same rule (not returned, not checked among themselves; the 6 fallback-vs-own-primary conflicts are v1 alternatives). This is the D3 setting.",
            "no_reservations: same order from an empty set, for reference.",
            "L3 is the D3 rule: inclusive window overlap or any shared moving track is a conflict. Ego and actors are inside moving_track_ids for all inputs (see rows_with_ego_or_actor_outside_moving_context).",
            "Counts are source-map-qualified greedy witnesses, not maximum independent sets and not admission yield.",
            "levels_among_selected is the strictest level each selected scene meets against all other selected scenes of that run (reservations excluded).",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    log_path = args.output.with_name("independence_supply_l1_scene_log.jsonl")
    ind.write_scene_log(log_path, ind.scene_log(selections[("with_222_reservations", "L1")]))
    print(json.dumps({v: {r: results[v][r]["by_arm"] for r in LEVEL_RULES} for v in results}, indent=1))
    print("L3 reproduces v1 witness identity set:", reproduces)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
