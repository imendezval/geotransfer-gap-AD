#!/usr/bin/env python3
"""Freeze the Interactive100 rows of the exiD admission-v2 pilot from the v6 census pool (source only).

Quotas per task family (Iñigo, next-batch proposal step 4): longitudinal_following 12,
lane_change_interaction 4, entry_merge 4, exit 4. Within a family, pool rows are ranked by
SHA-256 of (protocol id, seed, candidate_id) and taken greedily when they meet independence L1
(admission protocol v2, decision 2B) against every row already taken; families are filled in
the order above. Goal profile for every row: ``highway_v1``. No gate or planner outcome is read.

The 8 Random100 pilot rows (task-agnostic exiD Random, option A) are a separate selection.

    GEOTRANSFER_PROJECT=$PWD .venv/bin/python tools/select_exid_pilot_v2.py \
        --output runs/session_3/step4/pilot_interactive.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from geotransfer_gap.corpus import independence_v2 as ind  # noqa: E402

PROTOCOL = "exid_v2_pilot_interactive_selection_v1"
SEED = 20261203
QUOTAS = (("longitudinal_following", 12), ("lane_change_interaction", 4), ("entry_merge", 4), ("exit", 4))
GOAL_PROFILE = "highway_v1"


def rank(candidate_id: str) -> str:
    return hashlib.sha256(json.dumps([PROTOCOL, SEED, candidate_id]).encode()).hexdigest()


def as_scene(p: dict) -> dict:
    return {"scene_id": f"exiD:{p['candidate_id']}", "dataset": "exiD", "recording": int(p["recording"]),
            "ego_track_id": int(p["ego_source_id"]), "first_frame": int(p["first_source_frame"]),
            "last_frame": int(p["last_source_frame"]),
            "interaction_actor_ids": [int(a) for a in p["designated_actor_ids"]],
            "moving_track_ids": [int(t) for t in p["full_source_moving_context_track_ids"]]}


def main(argv=None) -> int:
    root = Path(os.environ.get("GEOTRANSFER_PROJECT", HERE.parent))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pool", type=Path, default=root / "runs/session_1/exid_v6/candidate_pool.json")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.output.exists():
        ap.error(f"{args.output} exists; selections are frozen once written")
    raw = args.pool.read_bytes()
    pool = json.loads(raw)["rows"]
    taken, taken_scenes = [], []
    for family, quota in QUOTAS:
        rows = sorted((p for p in pool if p["task_family"] == family), key=lambda p: rank(p["candidate_id"]))
        got = 0
        for p in rows:
            scene = as_scene(p)
            if ind.admissible(scene, taken_scenes, "L1"):
                taken_scenes.append(scene)
                taken.append({"arm": "Interactive100", "goal_profile": GOAL_PROFILE, "selection_rank_sha256": rank(p["candidate_id"]),
                              "family_order": got, **p})
                got += 1
                if got == quota:
                    break
        if got < quota:
            raise SystemExit(f"{family}: only {got} L1-admissible rows, wanted {quota}")
    out = {
        "admission_protocol": "v2",
        "selection_protocol": PROTOCOL,
        "seed": SEED,
        "quotas": dict(QUOTAS),
        "goal_profile": GOAL_PROFILE,
        "independence": "L1 among the selected rows (exiD has no earlier reservations)",
        "pool": {"path": str(args.pool.resolve().relative_to(root.resolve())), "sha256": hashlib.sha256(raw).hexdigest(),
                 "rows": len(pool)},
        "row_counts": dict(Counter(r["task_family"] for r in taken)),
        "by_site": dict(Counter(str(r["site"]) for r in taken)),
        "independence_levels": dict(Counter(e["level"] for e in ind.scene_log(taken_scenes))),
        "candidates": taken,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("row_counts", "by_site", "independence_levels")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
