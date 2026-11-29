#!/usr/bin/env python3
"""Compare indexed W5a screens with their pre-index definitions on real exiD rows."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np


REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "w5a_exid_source_discovery", REPO / "tools/catalog_exid_source_tasks.py")
DISCOVERY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DISCOVERY)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def first_source_track_id(path: Path) -> int:
    with path.open(newline="") as stream:
        row = next(csv.DictReader(stream))
    return int(row["trackId"])


def verify_slot(source, recording_row: dict) -> dict:
    recording = int(recording_row["recording"])
    DISCOVERY._PHASE_ROWS_CACHE.clear()
    tracks_path = source._data_path(recording, "tracks")
    tracks, meta, recording_meta = source.load_tracks(
        SimpleNamespace(recording=recording,
                        ego=first_source_track_id(tracks_path)),
        np.asarray([0.0, 1e9]))
    for rows in tracks.values():
        rows.sort(key=lambda row: int(row["frame"]))
    map_obj, map_report = DISCOVERY.make_map_data(source, recording, recording_meta)
    frame_rows = DISCOVERY.frame_to_row_entries(tracks)
    ego_id, ego_rows, sample = None, None, None
    for candidate_ego in sorted(tracks):
        candidate_rows = tracks[candidate_ego]
        for row in candidate_rows:
            first = int(row["frame"])
            candidate = DISCOVERY.phase_rows(
                candidate_rows, first, first + DISCOVERY.WINDOW_FRAMES)
            if candidate is not None:
                ego_id, ego_rows, sample = candidate_ego, candidate_rows, candidate
                break
        if sample is not None:
            break
    if sample is None:
        raise RuntimeError(f"selected audit ego has no complete 226-frame source window: {recording}")

    local_naive = DISCOVERY.local_context_at_phase(ego_id, sample, tracks, meta)
    local_indexed = DISCOVERY.local_context_at_phase(ego_id, sample, tracks, meta, frame_rows)
    following_naive = DISCOVERY.following_metrics(sample, tracks, map_obj, False)
    following_indexed = DISCOVERY.following_metrics(sample, tracks, map_obj, {})
    target_source = None
    target_ego_id, target_rows, target_event = None, None, None
    for candidate_ego in sorted(tracks):
        for event_row in DISCOVERY.lane_change_events(tracks[candidate_ego], map_obj):
            event_frame = int(event_row["frame"])
            rows = DISCOVERY.phase_rows(tracks[candidate_ego], event_frame - 12, event_frame + 12)
            if rows is not None:
                target_source = "first_map_supported_source_lane_change_by_ego_id_then_frame"
                target_ego_id, target_rows, target_event = candidate_ego, rows, event_row
                break
        if target_event is not None:
            break
    if target_event is None:
        target_source = "fixed_first_complete_window_midpoint_no_source_lane_change_found"
        target_ego_id = ego_id
        target_rows = sample
        middle = sample[len(sample) // 2]
        target_event = {"frame": int(middle["frame"]),
                        "to_lane": DISCOVERY.parse_int(middle.get("laneletId"), -1)}
    event = {"frame": int(target_event["frame"]), "to_lane": int(target_event["to_lane"]),
             "ego_track_id": int(target_ego_id)}
    target_naive = DISCOVERY.target_lane_witness(
        event, "lane_change_interaction", target_rows, tracks, meta, map_obj)
    target_indexed = DISCOVERY.target_lane_witness(
        event, "lane_change_interaction", target_rows, tracks, meta, map_obj,
        frame_rows, {int(track_id): index for index, track_id in enumerate(tracks)})
    if local_naive != local_indexed or following_naive != following_indexed or target_naive != target_indexed:
        raise AssertionError(f"indexed/naive result mismatch at recording {recording}")
    identity = {"dataset": "exid", "version": "2.1", "site": int(recording_meta["locationId"]),
                "recording": recording, "ego_track_id": ego_id,
                "first_frame": int(sample[0]["frame"]), "last_frame": int(sample[-1]["frame"])}
    return {
        "site": int(recording_meta["locationId"]), "recording": recording,
        "raw_rows_loaded": sum(len(rows) for rows in tracks.values()),
        "tracks_csv_sha256": source.recording_files["tracks_csv_sha256"],
        "lanelet2_map_sha256": map_report["lanelet2_sha256"],
        "opendrive_map_sha256": map_report["opendrive_sha256"],
        "sample_identity_without_family": identity,
        "sample_raw_rows_sha256": hashlib.sha256(
            json.dumps(sample, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest(),
        "local_context_track_ids": local_indexed,
        "following_metrics": following_indexed,
        "target_lane_event_source": target_source,
        "target_lane_event": {**event, "ego_source_id": target_ego_id},
        "target_lane_witness": {"track_ids": target_indexed[0], "evidence": target_indexed[1]},
        "naive_equals_indexed": {"local_context": True, "following_metrics": True,
                                  "target_lane_witness_and_evidence_order": True},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slots", default="1,2", help="1-based fixed preflight slots to audit")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    main_repo = DISCOVERY.MAIN_REPO
    preflight_path = main_repo / "runs/geographic_failure_multidataset/exid_batch_v2_preflight/selected_row_counts.json"
    protocol_path = REPO / "docs/audits/w5a_exid_source_expansion_protocol_v4.json"
    catalog_path = REPO / "tools/catalog_exid_source_tasks.py"
    preflight = json.loads(preflight_path.read_text())
    selected = preflight["selected_order"]
    slots = [int(value) for value in args.slots.split(",")]
    source = DISCOVERY.LevelXSource("exid", main_repo.parent / "data/levelxdata")
    reports = [verify_slot(source, selected[slot - 1]) for slot in slots]
    output = {
        "schema": "geotransfer-gap-w5a-exid-index-equivalence-audit-v1",
        "protocol_path": "docs/audits/w5a_exid_source_expansion_protocol_v4.json",
        "protocol_sha256": sha256(protocol_path),
        "catalog_source_sha256": sha256(catalog_path),
        "verifier_source_sha256": sha256(Path(__file__).resolve()),
        "selected_row_count_preflight": {
            "path": "runs/geographic_failure_multidataset/exid_batch_v2_preflight/selected_row_counts.json",
            "sha256": sha256(preflight_path)},
        "selected_slots": slots,
        "scope": "source-only raw-row function equivalence; no candidate selection, native execution, or model evaluation",
        "recordings": reports,
        "command": sys.argv,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    print(json.dumps({"out": str(args.out), "recordings": [
        {"site": row["site"], "recording": row["recording"],
         "raw_rows_loaded": row["raw_rows_loaded"], "naive_equals_indexed": row["naive_equals_indexed"]}
        for row in reports]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
