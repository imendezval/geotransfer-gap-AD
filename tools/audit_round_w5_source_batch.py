#!/usr/bin/env python3
"""Independently audit an already selected rounD W5 source batch.

This reads only the primary identities in an existing source catalog. It does
not discover candidates, rerank rows, or perform conversion/native work.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from geotransfer_gap.corpus.source_only_protocol import source_context_actors
from geotransfer_gap.sources.levelx import LevelXSource
from geotransfer_gap.sources.levelx_task_selection import (
    full_source_context_ids,
    independence_conflicts,
    source_mask_sha256,
    source_window_identity_sha256,
    source_window_rows_sha256,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json_fresh(path: Path, value) -> None:
    if path.exists():
        raise FileExistsError(f"refusing to overwrite independent audit receipt: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def audit(primary_path: Path, run_receipt_path: Path, output_path: Path) -> dict:
    primary_path = primary_path.resolve()
    run_receipt_path = run_receipt_path.resolve()
    output_path = output_path.resolve()
    primary_payload = json.loads(primary_path.read_text())
    run_receipt = json.loads(run_receipt_path.read_text())
    if primary_payload.get("schema") != "geotransfer-gap-round-source-primary-batches-v1":
        raise ValueError("unexpected primary batch schema")
    primary_rows = primary_payload["primaries"]
    source_dataset_root = Path(primary_rows[0]["source_files"]["tracks_csv"]["path"]).resolve().parent.parent
    source = LevelXSource("round", source_dataset_root.parent)

    rows_by_recording = defaultdict(list)
    for row in primary_rows:
        rows_by_recording[int(row["recording"])].append(row)

    input_files = {}
    reconstructed = []
    discrepancies = []
    recomputed_masks = 0
    for recording, selected in sorted(rows_by_recording.items()):
        windows = {row["identity_sha256"]: [] for row in selected}
        tracks_by_window = {row["identity_sha256"]: defaultdict(list) for row in selected}
        tracks_path = source.root / "data" / f"{recording:02d}_tracks.csv"
        with tracks_path.open(newline="") as stream:
            for raw in csv.DictReader(stream):
                frame = int(raw["frame"])
                for row in selected:
                    if int(row["first_frame"]) <= frame <= int(row["last_frame"]):
                        identity_sha = row["identity_sha256"]
                        windows[identity_sha].append(raw)
                        tracks_by_window[identity_sha][int(raw["trackId"])].append([
                            float(raw["frame"]), float(raw["xCenter"]), float(raw["yCenter"]),
                            float(raw["heading"]), float(raw["xVelocity"]), float(raw["yVelocity"]),
                        ])
        metadata_path = source.root / "data" / f"{recording:02d}_tracksMeta.csv"
        with metadata_path.open(newline="") as stream:
            raw_metadata = {int(row["trackId"]): row for row in csv.DictReader(stream)}
        mapped_metadata = {
            track_id: dict(row, source_class=row["class"],
                           **{"class": source.profile["classes"][row["class"]]})
            for track_id, row in raw_metadata.items()
        }

        for row in selected:
            identity_sha = row["identity_sha256"]
            source_rows = windows[identity_sha]
            if source_window_identity_sha256(row) != identity_sha:
                discrepancies.append({"identity_sha256": identity_sha, "check": "identity_digest"})
            if source_window_rows_sha256(row, source_rows) != row["source_window_rows_sha256"]:
                discrepancies.append({"identity_sha256": identity_sha, "check": "raw_row_digest"})
            tracks = {
                track_id: np.asarray(sorted(track_rows, key=lambda values: values[0]), dtype=float)
                for track_id, track_rows in tracks_by_window[identity_sha].items()
            }
            context_identity = {
                "dataset": "round", "version": "1.1", "site": int(row["site"]),
                "location": int(row["site"]), "recording": recording, "ego_track_id": -1,
                "family": "context", "first_frame": int(row["first_frame"]),
                "last_frame": int(row["last_frame"]),
            }
            context = source_context_actors(context_identity, tracks, mapped_metadata)
            context_ids = full_source_context_ids(
                context,
                designated_track_ids=[int(row["ego_track_id"])],
                stricter_track_ids=([int(row["target_track_id"])]
                                    if row["target_track_id"] is not None else []),
            )
            if context_ids != row["full_source_context_track_ids"]:
                discrepancies.append({"identity_sha256": identity_sha, "check": "moving_context_ids"})
            converter_ids = [actor["track_id"] for actor in context]
            if converter_ids != row["source_context_definition"]["converter_context_actor_ids"]:
                discrepancies.append({"identity_sha256": identity_sha, "check": "converter_context_ids"})

            masks = row["source_context_definition"]["actor_sample_masks"]
            sample_frames = int(row["first_frame"]) + np.arange(91, dtype=float) * 2.5
            for track_id in context_ids:
                track = tracks.get(track_id)
                if track is None:
                    discrepancies.append({"identity_sha256": identity_sha,
                                          "check": "missing_context_track", "track_id": track_id})
                    continue
                mask = [int(track[0, 0] <= frame <= track[-1, 0]) for frame in sample_frames]
                if (masks[str(track_id)]["bits"] != "".join(map(str, mask))
                        or masks[str(track_id)]["sha256"] != source_mask_sha256(mask)):
                    discrepancies.append({"identity_sha256": identity_sha,
                                          "check": "actor_sample_mask", "track_id": track_id})
                recomputed_masks += 1

            for file_record in row["source_files"].values():
                path = Path(file_record["path"]).resolve()
                expected = file_record["sha256"]
                if path not in input_files:
                    input_files[path] = sha256_file(path)
                if input_files[path] != expected:
                    discrepancies.append({"identity_sha256": identity_sha,
                                          "check": "source_file_sha256", "path": str(path)})
            reconstructed.append({
                "identity_sha256": identity_sha,
                "raw_source_rows": len(source_rows),
                "converter_context_actor_count": len(context),
                "moving_context_actor_count": len(context_ids),
            })

    pair_conflicts = []
    for index, left in enumerate(primary_rows):
        for right in primary_rows[index + 1:]:
            for conflict in independence_conflicts(right, [left], 250):
                pair_conflicts.append({
                    "left_identity_sha256": left["identity_sha256"],
                    "right_identity_sha256": right["identity_sha256"],
                    **conflict,
                })
    site_counts = Counter(int(row["site"]) for row in primary_rows)
    recording_counts = Counter(int(row["recording"]) for row in primary_rows)
    family_counts = Counter(row["family"] for row in primary_rows)
    batch_counts = Counter(row["batch"] for row in primary_rows)
    selection = primary_payload["selection"]
    receipt = {
        "schema": "geotransfer-gap-round-source-independent-audit-v1",
        "audit_status": "pass" if not discrepancies and not pair_conflicts else "fail",
        "selection_run_receipt_sha256": sha256_file(run_receipt_path),
        "primary_batches_sha256": sha256_file(primary_path),
        "selection_summary_sha256": run_receipt["selection_summary_sha256"],
        "catalog_producer_sha256": run_receipt["source_selection_tool_sha256"],
        "selection_helper_sha256": run_receipt["selection_helper_sha256"],
        "primary_count": len(primary_rows),
        "batch_counts": dict(sorted(batch_counts.items())),
        "site_counts": dict(sorted(site_counts.items())),
        "recording_counts": dict(sorted(recording_counts.items())),
        "recording_max": max(recording_counts.values(), default=0),
        "family_counts": dict(sorted(family_counts.items())),
        "site_cap": selection["site_cap"],
        "recording_cap": selection["recording_cap"],
        "source_files_rehashed_unique_count": len(input_files),
        "source_identity_and_row_digest_recomputed_count": len(reconstructed),
        "source_context_sets_recomputed_count": len(reconstructed),
        "actor_sample_masks_recomputed_count": recomputed_masks,
        "independence_pairs_checked": len(primary_rows) * (len(primary_rows) - 1) // 2,
        "independence_conflict_count": len(pair_conflicts),
        "source_reconstruction_discrepancies": discrepancies,
        "independence_conflicts": pair_conflicts,
        "native_status": "not_run",
        "conversion_status": "not_run",
    }
    if len(primary_rows) != 24 or max(site_counts.values(), default=0) > selection["site_cap"]:
        receipt["audit_status"] = "fail"
    if max(recording_counts.values(), default=0) > selection["recording_cap"]:
        receipt["audit_status"] = "fail"
    write_json_fresh(output_path, receipt)
    receipt["audit_receipt_sha256"] = sha256_file(output_path)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary-batches", type=Path, required=True)
    parser.add_argument("--run-receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.primary_batches, args.run_receipt, args.output),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
