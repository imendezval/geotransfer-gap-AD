#!/usr/bin/env python3
"""Freeze a new inD admission-v2 batch queue from the frozen D3 reservoir at independence L1.

Replays the frozen D3 candidate order (off-stride Interactive tasks, stride-50 Interactive units,
Random recording/ego units; phases in frozen SHA-ranked order; one phase per unit; map-passing
phases only) through ``independence_v2`` at L1 with the 222 German-200 v1 reservations
pre-selected (``tools/independence_supply_v2.py``, same order and rule), and takes the first
``--interactive`` and ``--random`` selected rows per arm in that order. No planner outcome or
gate result is read. Rows are rebuilt in the v1 queue-row format (source hashes and the exact
converted-context reconstruction of ``freeze_random_interactive_v1``) so the v2 batch runner
can verify them; the reservoir's own moving-track list must match the rebuilt one.

    GEOTRANSFER_PROJECT=$PWD .venv/bin/python tools/build_ind_v2_queue.py \
        --interactive 110 --random 100 --output runs/session_3/step3/queue.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import independence_supply_v2 as supply  # noqa: E402
from geotransfer_gap.corpus import freeze_random_interactive_v1 as v1  # noqa: E402
from geotransfer_gap.corpus.source_only_protocol import (  # noqa: E402
    source_context_actors,
    source_window_identity_sha256,
    split_label,
)

QUEUE_PROTOCOL = "ind_v2_l1_reservoir_queue_v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reservoir_phases(frozen: Path) -> dict[str, dict]:
    """identity sha -> (phase dict, unit info) for every phase in the three reservoir files."""
    out = {}
    off = supply.load_json(frozen / "ordered_incremental_offstride_reservoir.json.gz")
    for task in off["ordered_task_rows"]:
        recording, ego, actor = task["task_key"]
        for ph in task["ordered_phases"]:
            out[ph["source_window_identity_sha256"]] = {
                "phase": ph, "families": task.get("families") or [], "location": task.get("location"),
                "recording": recording, "ego": ego, "actor": actor, "stage": "offstride"}
    for name in ("interactive_rank_reserve", "random_rank_reserve"):
        for unit in supply.load_json(frozen / f"{name}.json.gz")["units"]:
            actor = unit["unit"][2] if name.startswith("interactive") else None
            for ph in unit["ordered_phases"]:
                out[ph["source_window_identity_sha256"]] = {
                    "phase": ph, "families": unit.get("source_task_families") or [], "location": None,
                    "recording": unit["unit"][0], "ego": unit["unit"][1], "actor": actor, "stage": "stride50"}
    return out


def build_row(arm: str, sel: dict, info: dict, recording_data: dict, location: int, index: int) -> dict:
    ph = info["phase"]
    recording, ego = int(sel["recording"]), int(sel["ego_track_id"])
    first, last = int(sel["first_frame"]), int(sel["last_frame"])
    tracks, track_meta, source_hashes = recording_data[recording]
    identity = {"recording": recording, "location": location, "ego_track_id": ego,
                "first_frame": first, "last_frame": last}
    sha = source_window_identity_sha256(identity)
    if sha != sel["scene_id"]:
        raise ValueError(f"identity hash mismatch for {sel['scene_id']}")
    context = source_context_actors(identity, tracks, track_meta)
    moving = [a["track_id"] for a in context if a["moving"]]
    if sorted(moving) != sorted(int(t) for t in ph["moving_track_ids"]):
        raise ValueError(f"{sha}: rebuilt moving context differs from the frozen reservoir row")
    actor = sel["interaction_actor_ids"][0] if sel["interaction_actor_ids"] else None
    by_id = {a["track_id"]: a for a in context}
    source_actor = None
    if actor is not None:
        source_actor = dict(by_id[actor], included_in_converted_context=True) if actor in by_id else {
            "track_id": actor, "class": track_meta.get(actor, {}).get("class"),
            "included_in_converted_context": False, "moving": False}
    families = sorted(ph.get("source_task_families") or info["families"] or [])
    return {
        "admission_protocol": "v2",
        "candidate_id": f"{arm}-v2s3-{index:03d}-{sha[:12]}",
        "arm": arm,
        "arm_index": index,
        "reservoir_stage": info["stage"],
        "source_window_identity": identity,
        "source_window_identity_sha256": sha,
        "recording": recording,
        "location": location,
        "ego_track_id": ego,
        "actor": actor,
        "first_frame": first,
        "last_frame": last,
        "split": split_label(location, recording),
        "source_task_families": families,
        "source_interaction_kinds": sorted(ph.get("source_interaction_kinds") or []),
        "source_selector_names": sorted(ph.get("source_selector_names") or []),
        "selector_evidence": ph.get("selector_evidence") or [],
        "source_actor": source_actor,
        "context_actor_ids": [a["track_id"] for a in context],
        "moving_track_ids": moving,
        "source_context_actors": context,
        "source_context_actor_count": len(context),
        "source_moving_context_actor_count": len(moving),
        "source_catalog_metadata": ph.get("source_catalog_metadata"),
        "source_map_preflight": ph.get("source_map_preflight"),
        "phase_rank_sha256": ph.get("phase_rank_sha256"),
        "source_hashes": source_hashes,
        "alternate_source_windows": [],
        "planner_outcomes_present": False,
    }


def main(argv=None) -> int:
    root = Path(os.environ.get("GEOTRANSFER_PROJECT", HERE.parent))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--frozen-dir", type=Path, default=root / "runs/german_200_overnight/reservoir_final/run_005")
    ap.add_argument("--baseline-rows", type=Path, default=root / "runs/session_2/independence_supply_baseline_rows.json")
    ap.add_argument("--interactive", type=int, required=True)
    ap.add_argument("--random", type=int, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.output.exists():
        ap.error(f"{args.output} exists; queues are frozen once written")

    stages = supply.load_stages(args.frozen_dir)
    reserved = [{"scene_id": r["sha"], "dataset": "inD", "recording": r["recording"], "ego_track_id": r["ego_track_id"],
                 "first_frame": r["first_frame"], "last_frame": r["last_frame"],
                 "interaction_actor_ids": [] if r["actor"] is None else [r["actor"]],
                 "moving_track_ids": r["moving_track_ids"]}
                for r in supply.load_json(args.baseline_rows)["rows"]]
    selected = supply.run_selection(stages, "L1", reserved)
    want = {"Interactive100": args.interactive, "Random100": args.random}
    picked = {arm: [r for r in selected if r["arm"] == arm][:n] for arm, n in want.items()}
    for arm, n in want.items():
        if len(picked[arm]) < n:
            raise SystemExit(f"{arm}: only {len(picked[arm])} L1-selectable rows, wanted {n}")

    phases = reservoir_phases(args.frozen_dir)
    recordings = sorted({r["recording"] for rows in picked.values() for r in rows})
    recording_data = {rec: v1._load_recording_source(rec) for rec in recordings}
    locations = {}
    for rec in recordings:
        rec_meta = Path(recording_data[rec][2]["source_paths"]["recording_meta_csv"])
        with rec_meta.open(newline="") as stream:
            locations[rec] = int(next(csv.DictReader(stream))["locationId"])
    rows = []
    for arm in ("Interactive100", "Random100"):
        for index, sel in enumerate(picked[arm]):
            info = phases[sel["scene_id"]]
            rows.append(build_row(arm, sel, info, recording_data, locations[sel["recording"]], index))

    inputs = {p.name: sha256(p) for p in (
        args.frozen_dir / "ordered_incremental_offstride_reservoir.json.gz",
        args.frozen_dir / "interactive_rank_reserve.json.gz",
        args.frozen_dir / "random_rank_reserve.json.gz",
        args.baseline_rows, Path(supply.__file__), Path(__file__))}
    queue = {
        "admission_protocol": "v2",
        "queue_protocol": QUEUE_PROTOCOL,
        "selection": {
            "order": "frozen D3 order: off-stride Interactive tasks, stride-50 Interactive units, Random units; phases in frozen SHA-ranked order; one phase per unit; map-passing phases only",
            "independence": "L1 (admission protocol v2, decision 2B) greedy against the 222 German-200 v1 reservations and earlier selected rows",
            "take": "first N selected rows per arm in that order",
            "requested": want,
            "l1_selectable": dict(Counter(r["arm"] for r in selected)),
            "planner_or_gate_outcomes_read": False,
        },
        "input_sha256": inputs,
        "row_counts": {arm: len(picked[arm]) for arm in want},
        "rows_by_stage": dict(Counter(f"{r['arm']}:{r['reservoir_stage']}" for r in rows)),
        "rows_by_location": dict(Counter(str(r["location"]) for r in rows)),
        "candidates": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(queue, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: queue[k] for k in ("row_counts", "rows_by_stage", "rows_by_location")}, indent=1))
    print("L1 selectable:", queue["selection"]["l1_selectable"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
