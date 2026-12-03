#!/usr/bin/env python3
"""Freeze the task-agnostic exiD Random100 rows (Iñigo's option A, 2026-12-02) for the v2 pilot.

Definition (same as inD Random100, without any task condition):
* unit = one exiD vehicle track (recording, track id) of a class the exiD adapter supports, with
  positive source length and width and at least 226 source frames;
* units are ranked by SHA-256 of (protocol id, seed, recording, track id); phases of a unit are
  the 226-frame windows starting at ``initialFrame + 50 k``, ranked the same way;
* a phase is eligible when it passes the exiD census v4 source gates that do not depend on a task
  family: contiguous finite ego rows, full 91-sample ego interpolation, >= 95% lane/heading map
  support, map registration delta <= 0.5 m, and every lanelet transition a directed successor or
  a dashed same-direction lateral edge (the census's most permissive route rule);
* walking units in rank order, the first eligible phase of a unit is taken when it meets
  independence L1 against every row already selected (``--reserved``, e.g. the frozen Interactive
  pilot rows, then earlier Random rows); stop at ``--count``.
No gate, planner or interaction outcome is read. Moving context = supported-class tracks with
>= 2 raw rows in the window and >= 1 m raw path (the converter's definition), for the ledger log.

    GEOTRANSFER_PROJECT=$PWD .venv/bin/python tools/select_exid_random_v2.py --count 8 \
        --reserved runs/session_3/step4/pilot_interactive.json --output runs/session_3/step4/pilot_random.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import catalog_exid_source_tasks as v4  # noqa: E402
from geotransfer_gap.config import settings  # noqa: E402
from geotransfer_gap.corpus import independence_v2 as ind  # noqa: E402
from geotransfer_gap.sources.levelx import PROFILES, LevelXSource  # noqa: E402

PROTOCOL = "exid_random_task_agnostic_v1"
SEED = 20261203
WINDOW = 225
STRIDE = 50
GOAL_PROFILE = "highway_v1"


def rank(*parts) -> str:
    return hashlib.sha256(json.dumps([PROTOCOL, SEED, *parts]).encode()).hexdigest()


def units(source: LevelXSource):
    classes = PROFILES["exid"]["classes"]
    out = []
    for meta_path in sorted((source.root / "data").glob("*_tracksMeta.csv")):
        for row in csv.DictReader(meta_path.open(newline="")):
            if row["class"] not in classes:
                continue
            if v4.parse_float(row.get("length"), 0.0) <= 0 or v4.parse_float(row.get("width"), 0.0) <= 0:
                continue
            if int(row["numFrames"]) < WINDOW + 1:
                continue
            out.append((int(row["recordingId"]), int(row["trackId"]), int(row["initialFrame"]), int(row["finalFrame"])))
    return sorted(out, key=lambda u: rank(u[0], u[1]))


class Recording:
    """Lazy per-recording source rows, track metadata and map."""

    def __init__(self, source: LevelXSource, recording: int):
        data = source.root / "data"
        self.meta = next(csv.DictReader((data / f"{recording:02d}_recordingMeta.csv").open(newline="")))
        self.track_meta = {int(r["trackId"]): r for r in csv.DictReader((data / f"{recording:02d}_tracksMeta.csv").open(newline=""))}
        self.tracks: dict[int, list[dict]] = {}
        with (data / f"{recording:02d}_tracks.csv").open(newline="") as stream:
            for row in csv.DictReader(stream):
                self.tracks.setdefault(int(row["trackId"]), []).append(row)
        for rows in self.tracks.values():
            rows.sort(key=lambda r: int(r["frame"]))
        self.map_obj, self.map_report = v4.make_map_data(source, recording, self.meta)


def moving_context(rec: Recording, first: int, last: int) -> list[int]:
    classes = PROFILES["exid"]["classes"]
    out = []
    for track_id, rows in rec.tracks.items():
        if rec.track_meta.get(track_id, {}).get("class") not in classes:
            continue
        window = [r for r in rows if first <= int(r["frame"]) <= last]
        if len(window) < 2:
            continue
        path = sum(math.dist((float(a["xCenter"]), float(a["yCenter"])), (float(b["xCenter"]), float(b["yCenter"])))
                   for a, b in zip(window, window[1:]))
        if path >= 1.0:
            out.append(track_id)
    return sorted(out)


def phase_gate(source: LevelXSource, rec: Recording, recording: int, ego: int, first: int) -> tuple[list[str], dict]:
    last = first + WINDOW
    rows = v4.phase_rows(rec.tracks.get(ego, ()), first, last)
    if rows is None:
        return ["ego_source_frame_identity_gap_or_duplicate"], {}
    reasons = []
    for field in ("xCenter", "yCenter", "heading", "xVelocity", "yVelocity"):
        if any(v4.parse_float(r.get(field)) is None for r in rows):
            reasons.append(f"ego_nonfinite_{field}")
    actor, error = v4.interpolate_phase(source, recording, ego, first, rows, rec.track_meta)
    if error:
        reasons.append(error)
    evidence = {}
    if actor:
        support = v4.map_phase_support(rows, rec.map_obj, actor, first)
        evidence["map_support"] = support
        if support["fraction"] < .95:
            reasons.append("phase_map_lane_heading_support_below_95_percent")
    if rec.map_report["map_registration"]["opendrive_offset_delta_m"] > .5:
        reasons.append("map_registration_delta_above_0_5m")
    ok, edges, route_error = v4.route_support(rows, rec.map_obj, "lane_change_interaction")
    evidence["route_support"] = {"accepted": ok, "transitions": edges, "reason": route_error}
    if not ok:
        reasons.append("route_transition_not_supported_by_map_topology")
    return reasons, evidence


def main(argv=None) -> int:
    root = Path(os.environ.get("GEOTRANSFER_PROJECT", HERE.parent))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--count", type=int, required=True)
    ap.add_argument("--reserved", type=Path, action="append", default=[])
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.output.exists():
        ap.error(f"{args.output} exists; selections are frozen once written")
    source = LevelXSource("exid", Path(settings().source).parent)
    held = []
    reserved_inputs = {}
    for path in args.reserved:
        raw = path.read_bytes()
        reserved_inputs[str(path)] = hashlib.sha256(raw).hexdigest()
        for p in json.loads(raw)["candidates"]:
            held.append({"scene_id": f"exiD:{p['candidate_id']}", "dataset": "exiD", "recording": int(p["recording"]),
                         "ego_track_id": int(p["ego_source_id"]), "first_frame": int(p["first_source_frame"]),
                         "last_frame": int(p["last_source_frame"]),
                         "interaction_actor_ids": [int(a) for a in p["designated_actor_ids"]],
                         "moving_track_ids": [int(t) for t in p["full_source_moving_context_track_ids"]]})
    ranked = units(source)
    cache: dict[int, Recording] = {}
    picked, examined, rejections = [], 0, Counter()
    for recording, ego, initial, final in ranked:
        if len(picked) == args.count:
            break
        examined += 1
        starts = [initial + STRIDE * k for k in range((final - WINDOW - initial) // STRIDE + 1)]
        starts.sort(key=lambda f: rank(recording, ego, f))
        if recording not in cache:
            cache[recording] = Recording(source, recording)
        rec = cache[recording]
        chosen = None
        for first in starts:
            reasons, evidence = phase_gate(source, rec, recording, ego, first)
            if reasons:
                rejections.update(reasons)
                continue
            identity = {"dataset": "exid", "version": "2.1", "site": int(rec.meta["locationId"]), "recording": recording,
                        "ego_track_id": ego, "family": "random", "first_frame": first, "last_frame": first + WINDOW}
            sha = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            scene = {"scene_id": f"exiD:random:{sha}", "dataset": "exiD", "recording": recording, "ego_track_id": ego,
                     "first_frame": first, "last_frame": first + WINDOW, "interaction_actor_ids": [],
                     "moving_track_ids": moving_context(rec, first, first + WINDOW)}
            if not ind.admissible(scene, held, "L1"):
                rejections["independence_l1"] += 1
                continue
            chosen = (scene, identity, sha, evidence)
            break
        if chosen is None:
            rejections["unit_without_eligible_phase"] += 1
            continue
        scene, identity, sha, evidence = chosen
        held.append(scene)
        picked.append({"candidate_id": scene["scene_id"], "arm": "Random100", "goal_profile": GOAL_PROFILE,
                       "recording": recording, "site": identity["site"], "ego_track_id": ego,
                       "first_frame": scene["first_frame"], "last_frame": scene["last_frame"], "family": "random",
                       "interaction_actor_ids": [], "moving_track_ids": scene["moving_track_ids"],
                       "identity": identity, "identity_sha256": sha, "identity_namespace": PROTOCOL,
                       "unit_rank_sha256": rank(recording, ego), "phase_rank_sha256": rank(recording, ego, scene["first_frame"]),
                       "source_gate_evidence": evidence})
    if len(picked) < args.count:
        raise SystemExit(f"only {len(picked)} eligible units")
    out = {"admission_protocol": "v2", "selection_protocol": PROTOCOL, "seed": SEED, "goal_profile": GOAL_PROFILE,
           "definition": __doc__.split("\n\n")[1], "reserved_inputs": reserved_inputs,
           "ranked_unit_count": len(ranked), "units_examined": examined, "rejection_counts": dict(rejections),
           "by_site": dict(Counter(str(p["site"]) for p in picked)), "candidates": picked}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("ranked_unit_count", "units_examined", "rejection_counts", "by_site")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
