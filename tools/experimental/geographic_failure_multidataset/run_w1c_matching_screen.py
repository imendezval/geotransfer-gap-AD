#!/usr/bin/env python3
"""Run the frozen W1c source gate on the exact ten/411 matching frame."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from geotransfer_gap.corpus.matching_w1c import (
    control_disposition,
    resolve_following_alternatives,
    screen_braking_response,
    screen_control_lead,
)
from geotransfer_gap.corpus.matching_w1c_womd_gate import screen_womd_candidate
from geotransfer_gap.corpus.matching_w1c_pairs import (
    build_w1c_pair_funnel,
    load_frozen_w1a_pair_tools,
)

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import run_w1c_w1b_regressions as ind_gate


PROTOCOL_SHA256 = "5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c"
SCREEN_METHODS_SHA256 = "19c6c713e65544214b6a4a7a0d16bae330d3b15e06b13529fc58f4d0b3a3ed29"
W1A_CENSUS_SHA256 = "1ea01bebbcfff4a3573685ffcbb8de3c38cd75f7335cb7bdc13f63f8975bd06d"
W1A_CANDIDATE_INDEX_SHA256 = "184d2a7e64ccf1ddabfb0b1443398a7cd158a79873379e903f7a687f5abd4397"
W1A_PAIRWISE_SUPPORT_SHA256 = "2c4f4f03961f79dc59fb8eea0704afd27dc7163c395b48a76051f3f16d273686"
W1A_PAIR_DIAGNOSTIC_SHA256 = "35a928eb8d5ec03ebfcc8d398af04b9c8d11d7b83e8f2d3af25120e7e41cc62f"
W1B_HELPER_SHA256 = "617fef3efe530e2d450e6c99ee20027ac9ab8fbfe21068203092768def8ac607"
W1B_REGRESSION_RECEIPT_SHA256 = "d5186b5e6021164ba4fed9f57d2c2072cae1c40e2017b80d7b5b0e08beb369db"
WOMD_ADAPTER_SHA256 = "3bde4d20813aeab6d3278546cb513aa6947f8012b783733181e7f859d5b8cf71"
WOMD_ADAPTER_RECEIPT_SHA256 = "d105e0975660db17b5e5bb09aab25b22c5a16c6a893a06c79edb5d6386db5e5b"
WOMD_PROJECTION_SHA256 = "b2ac98253b5570ef403f59d923bb292b1b6a994b1ae6f316805b99d474feff15"
EXPECTED_GERMAN_COHORTS = {
    "frozen_v1_random": 100,
    "frozen_v1_following": 20,
    "independent_reserve_random": 272,
    "independent_reserve_following": 19,
}
EXPECTED_GERMAN_COUNT = 411
EXPECTED_CONTROL_COUNT = 111
EXPECTED_BRAKING_RESPONSE_COUNT = 33
EXPECTED_OUT_OF_SCOPE_COUNT = 267


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def identity_sha(identity: dict[str, Any]) -> str:
    raw = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def verify_w1a_inputs(workspace: Path, protocol_path: Path) -> dict[str, Any]:
    require(sha(protocol_path) == PROTOCOL_SHA256, "W1c protocol SHA-256 mismatch")
    methods = protocol_path.with_name("german_us_source_matching_w1c_screen_methods.json")
    require(sha(methods) == SCREEN_METHODS_SHA256, "W1c screen methods SHA-256 mismatch")
    w1a_dir = workspace / "runs/geographic_failure_multidataset/us_common_support"
    census_path = w1a_dir / "german_source_census.json"
    candidate_index = w1a_dir / "candidate_index.json"
    pair_support = w1a_dir / "pairwise_support.json"
    require(sha(census_path) == W1A_CENSUS_SHA256, "frozen W1a German census changed")
    require(sha(candidate_index) == W1A_CANDIDATE_INDEX_SHA256, "frozen W1a candidate index changed")
    require(sha(pair_support) == W1A_PAIRWISE_SUPPORT_SHA256, "frozen W1a pair support changed")
    return {
        "w1a_dir": w1a_dir,
        "census_path": census_path,
        "candidate_index_path": candidate_index,
        "pair_support_path": pair_support,
    }


def verify_womd_handoff(
    workspace: Path,
    w1a_dir: Path,
    receipt_path: Path,
    projection_path: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    adapter_receipt_path = receipt_path
    require(sha(adapter_receipt_path) == WOMD_ADAPTER_RECEIPT_SHA256, "W1c WOMD adapter receipt changed")
    require(sha(projection_path) == WOMD_PROJECTION_SHA256, "W1c WOMD candidate projection changed")
    adapter_receipt = read_json(adapter_receipt_path)
    require(adapter_receipt.get("adapter_sha256") == WOMD_ADAPTER_SHA256, "W1c WOMD adapter code pin mismatch")
    require(adapter_receipt.get("status") == "completed_bounded_source_only_extraction", "WOMD extraction receipt is not complete")
    population = adapter_receipt.get("population", {})
    require(population.get("raw_record_count") == 512, "WOMD adapter raw identity denominator changed")
    require(population.get("stage_counts") == {"stage1": 128, "stage2": 384}, "WOMD adapter stage denominators changed")
    require(population.get("recording_or_log_identity") == "not represented in local Waymo Scenario proto", "WOMD source recording identity changed")
    projection = read_json(projection_path)
    require(projection.get("schema") == "geotransfer-gap-w1c-womd-candidate-source-projection-v1", "WOMD projection schema mismatch")
    require(projection.get("w1c_protocol_sha256") == PROTOCOL_SHA256, "WOMD projection protocol pin mismatch")
    require(projection.get("provenance_receipt") == adapter_receipt_path.name, "WOMD projection points to a different population receipt")
    candidates = projection.get("candidates")
    require(isinstance(candidates, list) and len(candidates) == 10, "WOMD rich candidate denominator changed")
    candidate_ids = [str(row["identity"]["scenario_id"]) for row in candidates]
    require(candidate_ids == population.get("rich_candidate_ids_in_w1a_order"), "WOMD candidate order differs from adapter receipt")

    stage1 = read_json(w1a_dir / "us_scan_stage1.json")
    stage2 = read_json(w1a_dir / "us_scan_stage2.json")
    records = {
        str(row["scenario_id"]): row
        for stage in (stage1, stage2)
        for row in stage.get("records", ())
        if row.get("candidate_eligible_for_new_count") is True
    }
    require(set(candidate_ids) == set(records), "W1c handoff candidates differ from frozen W1a rich prefilter")
    for candidate in candidates:
        identity = candidate["identity"]
        row = records[str(identity["scenario_id"])]
        for output_key, input_key in (
            ("stage", "stage"),
            ("scan_order", "scan_order"),
            ("shard_id", "shard_id"),
            ("record_index_in_shard", "record_index_in_shard"),
            ("raw_record_sha256", "raw_record_sha256"),
            ("json_sha256", "json_sha256"),
            ("binary_sha256", "binary_sha256"),
            ("recording_or_log_id", "recording_or_log_id"),
        ):
            require(identity.get(output_key) == row.get(input_key), f"WOMD handoff identity mismatch for {identity['scenario_id']}: {output_key}")
        require(candidate.get("candidate_statuses") == row.get("candidate_statuses"), f"WOMD phenotype mask mismatch for {identity['scenario_id']}")

    adapter_module = workspace / "src/geotransfer_gap/corpus/matching_w1c_womd.py"
    require(sha(adapter_module) == WOMD_ADAPTER_SHA256, "integrated W1c WOMD adapter source hash mismatch")
    summary = {
        "raw_record_count": 512,
        "stage_counts": {"stage1": 128, "stage2": 384},
        "stage_status_counts": population.get("stage_status_counts", {}),
        "adapter_status": adapter_receipt["status"],
        "w1a_rich_candidate_count": len(candidates),
        "candidate_ids_in_w1a_order": candidate_ids,
        "candidate_status_mask_counts": adapter_receipt["candidate_projection_summary"]["candidate_status_mask_counts"],
        "recording_or_log_identity": population["recording_or_log_identity"],
        "selected_shards": [
            {"shard_id": item["shard_id"], "bytes": item["bytes"], "sha256": item["sha256"]}
            for item in population["selected_shards"]
        ],
        "full_shard_hashes_recomputed": False,
        "identity_reverification_note": "adapter re-read and recomputed all 512 planned payload hashes; selected shard SHA-256 values are historical W1a pins, not freshly recomputed over full shards",
    }
    return adapter_receipt, candidates, summary


def verify_german_inputs(census: dict[str, Any], source: Path) -> dict[str, Any]:
    rows = census.get("german_candidate_features")
    require(isinstance(rows, list) and len(rows) == EXPECTED_GERMAN_COUNT, "frozen German census row count changed")
    cohort_counts = Counter(str(row["cohort"]) for row in rows)
    require(dict(cohort_counts) == EXPECTED_GERMAN_COHORTS, "frozen German cohort denominators changed")
    seen = set()
    for row in rows:
        identity = row["identity"]
        require(identity_sha(identity) == row["identity_sha256"], "frozen German window identity hash mismatch")
        key = row["identity_sha256"]
        require(key not in seen, "duplicate frozen German source window")
        seen.add(key)

    recording_hashes = census.get("source_tracks_sha256_by_recording", {})
    verified_recording_hashes = {}
    for recording, row in sorted(recording_hashes.items(), key=lambda item: int(item[0])):
        verified_recording_hashes[str(recording)] = {}
        paths = {
            "recording_meta_csv": source / f"data/{int(recording):02d}_recordingMeta.csv",
            "tracks_csv": source / f"data/{int(recording):02d}_tracks.csv",
            "tracks_meta_csv": source / f"data/{int(recording):02d}_tracksMeta.csv",
        }
        expected = row.get("expected", {})
        actual_from_census = row.get("actual", {})
        for name, path in paths.items():
            digest = sha(path)
            require(digest == expected.get(name), f"inD source file differs from frozen W1a hash: recording {recording} {name}")
            require(digest == actual_from_census.get(name), f"inD census actual hash mismatch: recording {recording} {name}")
            verified_recording_hashes[str(recording)][name] = digest

    map_hashes = census.get("source_map_sha256_by_path", {})
    verified_map_hashes = {}
    for raw_path, row in sorted(map_hashes.items()):
        path = Path(raw_path)
        digest = sha(path)
        require(digest == row.get("expected_sha256"), f"inD source map differs from frozen W1a hash: {path}")
        require(digest == row.get("actual_sha256"), f"inD source map census actual hash mismatch: {path}")
        verified_map_hashes[raw_path] = digest

    old_classes = Counter()
    source_by_recording = defaultdict(list)
    for row in rows:
        task = row.get("task_class")
        if task == "uncontested_control_candidate_pending_map_review":
            old_classes["w1a_control_candidate"] += 1
        elif task == "longitudinal_following" and row.get("following_subtype") == "braking_response":
            old_classes["w1a_braking_response"] += 1
        else:
            old_classes["task_outside_frozen_scope"] += 1
        source_by_recording[int(row["recording"])].append(row)
    require(old_classes["w1a_control_candidate"] == EXPECTED_CONTROL_COUNT, "W1a German control candidate denominator changed")
    require(old_classes["w1a_braking_response"] == EXPECTED_BRAKING_RESPONSE_COUNT, "W1a German braking-response denominator changed")
    require(old_classes["task_outside_frozen_scope"] == EXPECTED_OUT_OF_SCOPE_COUNT, "W1a German out-of-scope denominator changed")
    return {
        "rows": rows,
        "cohort_counts": dict(cohort_counts),
        "old_class_counts": dict(old_classes),
        "source_by_recording": source_by_recording,
        "recording_hash_count": len(recording_hashes),
        "map_hash_count": len(map_hashes),
        "verified_recording_hashes": verified_recording_hashes,
        "verified_map_hashes": verified_map_hashes,
    }


def compact_lane_runs(lane_by_step: dict[str, int | None]) -> list[dict[str, Any]]:
    rows = sorted((int(step), lane) for step, lane in lane_by_step.items())
    output = []
    for step, lane_id in rows:
        if output and step == output[-1]["last_step"] + 1 and lane_id == output[-1]["lanelet_id"]:
            output[-1]["last_step"] = step
        else:
            output.append({"first_step": step, "last_step": step, "lanelet_id": lane_id})
    return output


def compact_lead_screens(screens: list[dict[str, Any]], actors: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for screen in screens:
        actor_id = int(screen["track_id"])
        actor = actors[actor_id]
        result.append(
            {
                "actor_id": actor_id,
                "disposition": screen["disposition"],
                "observed_common_steps": len(screen["observed_common_steps"]),
                "first_last_common_step": (
                    [min(screen["observed_common_steps"]), max(screen["observed_common_steps"])]
                    if screen["observed_common_steps"] else None
                ),
                "longest_confirmed_run": screen["longest_confirmed_run"],
                "confirmed_sample_count": len(screen.get("confirmed_steps", ())),
                "potential_sample_count": len(screen.get("potential_steps", ())),
                "dimension_unknown_sample_count": len(screen.get("dimension_unknown_plausible_steps", ())),
                "same_lane_support_fraction_over_76": screen["same_lane_support_fraction_over_76"],
                "lane_relation_counts": dict(sorted(Counter(sample.get("lane_relation", "unknown") for sample in screen["samples"]).items())),
                "source_dimensions_m": {
                    "length": float(actor["length"]),
                    "width": float(actor["width"]),
                    "dimension_supported": not bool(actor["dimension_imputed"]),
                },
                "signed_gap_min_max_m": _minmax(
                    [sample["signed_gap_m"] for sample in screen["samples"] if sample["signed_gap_m"] is not None]
                ),
                "relative_speed_min_max_mps": _minmax(
                    [sample["relative_speed_mps"] for sample in screen["samples"]]
                ),
            }
        )
    return result


def _interpolate_chunk_state(
    chunk: list[dict[str, Any]], target_frame: float, metadata: dict[str, str] | None,
    lanes: dict[int, dict[str, Any]], polygons: dict[int, Any],
) -> dict[str, Any] | None:
    """Recover only a source-supported sample inside one contiguous raw chunk."""
    if not chunk:
        return None
    frames = [int(row["frame"]) for row in chunk]
    if target_frame < frames[0] or target_frame > frames[-1]:
        return None
    if len(chunk) == 1:
        if abs(target_frame - frames[0]) > 1e-8:
            return None
        left = right = 0
        fraction = 0.0
    else:
        right = next((index for index, frame in enumerate(frames) if frame >= target_frame), len(frames) - 1)
        left = max(0, right - 1)
        if abs(target_frame - frames[right]) <= 1e-8:
            left = right
            fraction = 0.0
        else:
            span = frames[right] - frames[left]
            if span <= 0:
                return None
            fraction = (target_frame - frames[left]) / span

    row_a, row_b = chunk[left], chunk[right]
    def lerp(key: str) -> float:
        a, b = float(row_a[key]), float(row_b[key])
        return a + fraction * (b - a)

    heading_a, heading_b = math.radians(float(row_a["heading"])), math.radians(float(row_b["heading"]))
    heading_delta = (heading_b - heading_a + math.pi) % (2 * math.pi) - math.pi
    heading = heading_a + fraction * heading_delta
    x, y = lerp("xCenter"), lerp("yCenter")
    actor_meta = metadata or {}
    try:
        length, width = float(actor_meta.get("length", 0)), float(actor_meta.get("width", 0))
    except (TypeError, ValueError):
        length, width = 0.0, 0.0
    dimension_supported = length > 0 and width > 0
    return {
        "x": x,
        "y": y,
        "heading": heading,
        "vx": lerp("xVelocity"),
        "vy": lerp("yVelocity"),
        "length": length,
        "width": width,
        "dimension_supported": dimension_supported,
        "lane_id": ind_gate.nearest_centerline_lane((x, y), heading, lanes, polygons),
    }


def audit_dropped_source_observations(
    spec: dict[str, int],
    recording_rows: dict[str, Any],
    map_assets: dict[str, Any],
    analysis: dict[str, Any],
) -> dict[str, Any]:
    """Measure source-supported 10 Hz samples skipped by the old chunk helper.

    The audit never interpolates across missing raw frames. It only reconstructs
    target samples falling inside a contiguous raw chunk that the shared helper
    dropped because it yielded fewer than two scored target samples.
    """
    first, last = int(spec["first"]), int(spec["last"])
    ego_id = int(spec["ego"])
    target_frames = {step: first + 2.5 * step for step in range(10, 86)}
    ego_actor = analysis.get("actors", {}).get(ego_id)
    ego_states = (ego_actor or {}).get("states_10_85", {})
    dropped_chunks = 0
    dropped_singleton_chunks = 0
    dropped_sample_count = 0
    metadata_hole_ids: set[int] = set()
    unsupported_class_ids: set[int] = set()
    unsupported_dimension_ids: set[int] = set()
    missed_by_actor: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    ego_dropped_steps: set[int] = set()

    for raw_actor_id, raw_rows in recording_rows["rows_by_actor"].items():
        actor_id = int(raw_actor_id)
        selected = [row for row in raw_rows if first <= int(row["frame"]) <= last]
        if not selected:
            continue
        chunks = ind_gate.contiguous_source_chunks(selected)
        metadata = recording_rows["metadata"].get(actor_id)
        actor_class = metadata.get("class") if metadata else None

        for chunk in chunks:
            scored_steps = [
                step for step, frame in target_frames.items()
                if int(chunk[0]["frame"]) <= frame <= int(chunk[-1]["frame"])
            ]
            if not scored_steps:
                continue
            if metadata is None or any(
                not metadata.get(field) for field in ("class", "length", "width")
            ):
                metadata_hole_ids.add(actor_id)
            elif actor_class not in ("car", "truck_bus", "pedestrian", "bicycle"):
                unsupported_class_ids.add(actor_id)
            if metadata is not None:
                try:
                    if float(metadata.get("length", 0)) <= 0 or float(metadata.get("width", 0)) <= 0:
                        unsupported_dimension_ids.add(actor_id)
                except (TypeError, ValueError):
                    unsupported_dimension_ids.add(actor_id)
            if actor_class in ("car", "truck_bus", "pedestrian", "bicycle") and len(chunk) >= 2 and len(scored_steps) >= 2:
                continue
            dropped_chunks += 1
            if len(chunk) == 1:
                dropped_singleton_chunks += 1
            dropped_sample_count += len(scored_steps)
            if actor_id == ego_id:
                ego_dropped_steps.update(scored_steps)
                continue
            if actor_class in ("pedestrian", "bicycle"):
                continue
            for step in scored_steps:
                state = _interpolate_chunk_state(
                    chunk, target_frames[step], metadata,
                    map_assets["lanes"], map_assets["polygons"],
                )
                if state is not None:
                    missed_by_actor[actor_id][step] = state

    relevant_actor_ids: list[int] = []
    relevant_steps_by_actor: dict[str, list[int]] = {}
    for actor_id, missed_states in sorted(missed_by_actor.items()):
        existing = (analysis.get("actors", {}).get(actor_id) or {}).get("states_10_85", {})
        combined = dict(existing)
        combined.update(missed_states)
        screen = screen_control_lead(
            ego_states,
            combined,
            directed_successors=map_assets["following"],
        )
        relevant_steps = sorted(
            set(missed_states)
            & (set(screen.get("confirmed_steps", ())) | set(screen.get("potential_steps", ())))
        )
        if relevant_steps:
            relevant_actor_ids.append(actor_id)
            relevant_steps_by_actor[str(actor_id)] = relevant_steps

    return {
        "dropped_chunks_with_scored_source_samples": dropped_chunks,
        "dropped_singleton_chunks_with_scored_source_samples": dropped_singleton_chunks,
        "dropped_scored_sample_count": dropped_sample_count,
        "metadata_hole_actor_ids_with_scored_source_samples": sorted(metadata_hole_ids),
        "unsupported_actor_class_ids_with_scored_source_samples": sorted(unsupported_class_ids),
        "unsupported_dimension_actor_ids_with_scored_source_samples": sorted(unsupported_dimension_ids),
        "ego_dropped_scored_steps": sorted(ego_dropped_steps),
        "relevant_unscreened_lead_actor_ids": relevant_actor_ids,
        "relevant_unscreened_steps_by_actor": relevant_steps_by_actor,
    }


def _minmax(values: list[float]) -> list[float] | None:
    return [min(values), max(values)] if values else None


def _following_gate(row: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    actors = analysis["actors"]
    ego_id = int(row["identity"]["ego_track_id"])
    lead = row.get("following_lead") or {}
    lead_id = lead.get("track_id")
    if lead_id is None or int(lead_id) not in actors:
        return {"disposition": "unresolved", "reason": "frozen_w1a_lead_actor_missing", "lead_id": lead_id}
    lead_id = int(lead_id)
    primary = screen_braking_response(
        actors.get(ego_id, {}).get("states_10_85", {}),
        actors[lead_id].get("states_10_85", {}),
        directed_successors=analysis["directed_successors"],
    )
    alternatives = [
        int(item["track_id"])
        for item in analysis["actor_lead_screens"]
        if int(item["track_id"]) != lead_id and item["disposition"] in ("exposure", "unresolved")
    ]
    candidates = [
        {
            "lead_id": lead_id,
            "disposition": primary["disposition"],
            "possible_same_lane_response": primary["disposition"] in ("eligible_braking_response", "unresolved"),
        }
    ]
    candidates.extend(
        {"lead_id": actor_id, "disposition": "unresolved", "possible_same_lane_response": True}
        for actor_id in alternatives
    )
    resolution = resolve_following_alternatives(candidates)
    if resolution["disposition"] == "not_supported":
        resolution = {
            "disposition": "unresolved",
            "reason": "frozen_w1a_braking_response_not_reverified",
        }
    return {
        "disposition": resolution["disposition"],
        "lead_id": lead_id,
        "primary": primary,
        "alternative_actor_ids": alternatives,
        "resolution_reason": resolution.get("reason"),
    }


def compact_german_map(map_result: dict[str, Any]) -> dict[str, Any]:
    return {
        "screen": map_result.get("screen", {}),
        "coverage_complete": map_result.get("evidence", {}).get("coverage_complete", False),
        "coverage_failures": map_result.get("coverage_failures", map_result.get("evidence", {}).get("coverage_failures", [])),
        "route_lanelet_runs": compact_lane_runs(map_result.get("ego_center_lanelet_by_step", {})),
        "route_occupied_lanelet_ids": map_result.get("route_occupied_lanelet_ids", []),
        "crosswalks": map_result.get("crosswalks", []),
        "regulatory_relations": map_result.get("regulatory_relations", []),
        "route_linked_control_features": map_result.get("route_linked_control_features", []),
        "regulatory_roles_by_occupied_lanelet": map_result.get("regulatory_roles_by_occupied_lanelet", {}),
        "conflicting_lanelet_ids": map_result.get("conflicting_lanelet_ids", []),
    }


def source_gate_german(rows: list[dict[str, Any]], source: Path, progress_every: int = 25) -> list[dict[str, Any]]:
    eligible_rows_by_recording: dict[int, list[dict[str, Any]]] = defaultdict(list)
    output_by_identity: dict[str, dict[str, Any]] = {}
    outside_count = 0
    for row in rows:
        identity = row["identity"]
        recording = int(identity["recording"])
        source_class = None
        if row.get("task_class") == "uncontested_control_candidate_pending_map_review":
            source_class = "uncontested_control"
        elif row.get("task_class") == "longitudinal_following" and row.get("following_subtype") == "braking_response":
            source_class = "braking_response"
        if source_class is None:
            outside_count += 1
            output_by_identity[row["identity_sha256"]] = {
                "identity": identity,
                "identity_sha256": row["identity_sha256"],
                "cohort": row["cohort"],
                "recording": recording,
                "location": int(row["location"]),
                "w1a_task_class": row["task_class"],
                "w1a_following_subtype": row.get("following_subtype"),
                "source_family": "task_outside_frozen_scope",
                "source_disposition": "task_outside_frozen_scope",
                "reason": "outside_frozen_control_or_braking_response_phenotype",
            }
            continue
        eligible_rows_by_recording[recording].append(row)

    processed = 0
    for recording in sorted(eligible_rows_by_recording):
        source_rows = eligible_rows_by_recording[recording]
        record_specs = [
            {
                "recording": recording,
                "ego": int(row["identity"]["ego_track_id"]),
                "first": int(row["identity"]["first_frame"]),
                "last": int(row["identity"]["last_frame"]),
            }
            for row in source_rows
        ]
        try:
            recording_rows = ind_gate.load_ind_recording_rows(record_specs, source)
            map_assets = ind_gate.load_ind_map_assets(record_specs[0], source)
            frame_rate = float(map_assets["recording_meta"]["frameRate"])
            require(frame_rate == 25.0, f"unexpected inD source frame rate for recording {recording}")
        except Exception as exc:
            for row in source_rows:
                identity_hash = row["identity_sha256"]
                output_by_identity[identity_hash] = {
                    "identity": row["identity"],
                    "identity_sha256": identity_hash,
                    "cohort": row["cohort"],
                    "recording": recording,
                    "location": int(row["location"]),
                    "w1a_task_class": row["task_class"],
                    "w1a_following_subtype": row.get("following_subtype"),
                    "source_family": "uncontested_control" if row["task_class"] == "uncontested_control_candidate_pending_map_review" else "braking_response",
                    "source_disposition": "coverage_unavailable",
                    "reason": "recording_map_or_source_lookup_unavailable",
                    "failure_type": type(exc).__name__,
                }
            print(f"Recording {recording} source gate coverage unavailable: {type(exc).__name__}", flush=True)
            continue

        for row, spec in zip(source_rows, record_specs):
            try:
                analysis = ind_gate.analyze_ind_source_window(spec, source, recording_rows, map_assets)
                dropped_observation_audit = audit_dropped_source_observations(
                    spec, recording_rows, map_assets, analysis
                )
                identity_hash = row["identity_sha256"]
                base = {
                    "identity": row["identity"],
                    "identity_sha256": identity_hash,
                    "cohort": row["cohort"],
                    "recording": recording,
                    "location": int(row["location"]),
                    "w1a_task_class": row["task_class"],
                    "w1a_following_subtype": row.get("following_subtype"),
                    "ego_valid_sample_count_steps10_85": analysis["ego_valid_sample_count_steps10_85"],
                    "actor_lead_screens": compact_lead_screens(analysis["actor_lead_screens"], analysis["actors"]),
                    "map": compact_german_map(analysis["map"]),
                    "dropped_source_observation_audit": dropped_observation_audit,
                }
                map_status = analysis["map"]["screen"]["disposition"]
                if row["task_class"] == "uncontested_control_candidate_pending_map_review":
                    actor_disposition = control_disposition(
                        analysis["actor_lead_screens"], {"disposition": "eligible_clear"}
                    )
                    disposition = analysis["control_disposition"]
                    if actor_disposition == "eligible_clear" and dropped_observation_audit["relevant_unscreened_lead_actor_ids"]:
                        actor_disposition = "unresolved"
                    if disposition == "eligible_clear" and dropped_observation_audit["relevant_unscreened_lead_actor_ids"]:
                        disposition = "unresolved"
                    gate = {"family": "uncontested_control", "result": None}
                else:
                    gate = _following_gate(row, analysis)
                    actor_disposition = gate["disposition"]
                    missed_alternatives = sorted(
                        set(dropped_observation_audit["relevant_unscreened_lead_actor_ids"])
                        - ({int(gate["lead_id"])} if gate.get("lead_id") is not None else set())
                    )
                    if missed_alternatives and actor_disposition == "eligible_braking_response":
                        gate["disposition"] = "unresolved"
                        gate["reason"] = "dropped_short_actor_possible_alternative"
                        gate["alternative_actor_ids"] = sorted(
                            set(gate.get("alternative_actor_ids", ())) | set(missed_alternatives)
                        )
                        actor_disposition = gate["disposition"]
                    if map_status != "eligible_clear":
                        disposition = map_status
                    else:
                        disposition = gate["disposition"]
                base["source_family"] = "uncontested_control" if row["task_class"] == "uncontested_control_candidate_pending_map_review" else "braking_response"
                base["actor_disposition"] = actor_disposition
                base["map_disposition"] = map_status
                base["source_disposition"] = disposition
                base["following"] = gate if base["source_family"] == "braking_response" else None
                output_by_identity[identity_hash] = base
                processed += 1
                if processed % progress_every == 0:
                    print(f"German source gate processed {processed}/{EXPECTED_CONTROL_COUNT + EXPECTED_BRAKING_RESPONSE_COUNT}", flush=True)
            except Exception as exc:
                identity_hash = row["identity_sha256"]
                output_by_identity[identity_hash] = {
                    "identity": row["identity"],
                    "identity_sha256": identity_hash,
                    "cohort": row["cohort"],
                    "recording": recording,
                    "location": int(row["location"]),
                    "w1a_task_class": row["task_class"],
                    "w1a_following_subtype": row.get("following_subtype"),
                    "source_family": "uncontested_control" if row["task_class"] == "uncontested_control_candidate_pending_map_review" else "braking_response",
                    "source_disposition": "coverage_unavailable",
                    "reason": "window_source_or_map_classification_unavailable",
                    "failure_type": type(exc).__name__,
                }
                print(
                    f"German window {identity_hash[:12]} source gate coverage unavailable: {type(exc).__name__}",
                    flush=True,
                )

    require(outside_count == EXPECTED_OUT_OF_SCOPE_COUNT, "German out-of-scope denominator changed")
    require(len(output_by_identity) == EXPECTED_GERMAN_COUNT, "German source gate did not return all 411 disjoint dispositions")
    return [output_by_identity[row["identity_sha256"]] for row in rows]


def _classify_us(candidate: dict[str, Any], screen: dict[str, Any]) -> dict[str, Any]:
    statuses = candidate["candidate_statuses"]
    if statuses.get("longitudinal_following"):
        family = "longitudinal_following"
    elif statuses.get("uncontested_control"):
        family = "uncontested_control"
    else:
        raise RuntimeError(f"W1a rich candidate has no frozen task family: {candidate['identity']['scenario_id']}")
    identity = candidate["identity"]
    return {
        "identity": {
            key: identity[key]
            for key in (
                "scenario_id", "stage", "scan_order", "shard_id", "record_index_in_shard",
                "raw_record_sha256", "json_path", "json_sha256", "binary_path", "binary_sha256",
                "recording_or_log_id",
            )
        },
        "candidate_statuses": dict(statuses),
        "classified_family": family,
        "source_disposition": screen["source_disposition"],
        "source_gate": {key: value for key, value in screen.items() if key not in ("scenario_id", "stage", "w1a_candidate_statuses", "source_disposition")},
        "w1a_features": candidate["w1a_features"],
    }


def screen_us(candidates: list[dict[str, Any]], progress_every: int = 2) -> list[dict[str, Any]]:
    output = []
    for index, candidate in enumerate(candidates, start=1):
        source = screen_womd_candidate(candidate)
        output.append(_classify_us(candidate, source))
        if index % progress_every == 0:
            print(f"WOMD rich source gate processed {index}/{len(candidates)}", flush=True)
    return output


def pair_german_features(row: dict[str, Any], source_disposition: str) -> dict[str, Any]:
    return {
        "german_candidate_features": row,
        "source_disposition": source_disposition,
    }


def summarize_german_gate_evidence(rows: list[dict[str, Any]]) -> dict[str, Any]:
    attempted = [row for row in rows if row.get("source_family") != "task_outside_frozen_scope"]
    actor_dispositions = Counter(str(row.get("actor_disposition", "not_evaluated")) for row in attempted)
    map_dispositions = Counter(str(row.get("map_disposition", "coverage_unavailable")) for row in attempted)
    rule_exposure = Counter()
    lead_exposure_rows = 0
    map_exposure_rows = 0
    both_map_and_lead_exposure = 0
    crosswalk_rows = 0
    regulatory_relation_rows = 0
    stop_or_signal_rows = 0
    by_family_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in attempted:
        by_family_rows[str(row["source_family"])].append(row)
        map_result = row.get("map") or {}
        screen = map_result.get("screen") or {}
        actor_exposure = any(
            item.get("disposition") == "exposure"
            for item in row.get("actor_lead_screens", ())
        )
        map_exposure = row.get("map_disposition") == "exposure"
        lead_exposure_rows += int(actor_exposure)
        map_exposure_rows += int(map_exposure)
        both_map_and_lead_exposure += int(actor_exposure and map_exposure)
        rule_exposure[str(screen.get("rule_exposure", "not_recorded"))] += 1
        crosswalk_rows += int(bool(map_result.get("crosswalks")))
        regulatory_relation_rows += int(bool(map_result.get("regulatory_relations")))
        stop_or_signal_rows += int(bool(map_result.get("route_linked_control_features")))
    by_family = {}
    for family, family_rows in sorted(by_family_rows.items()):
        family_actor = Counter(str(row.get("actor_disposition", "not_evaluated")) for row in family_rows)
        family_map = Counter(str(row.get("map_disposition", "coverage_unavailable")) for row in family_rows)
        family_joint = Counter(str(row["source_disposition"]) for row in family_rows)
        family_map_exposure = 0
        family_lead_exposure = 0
        family_both = 0
        family_crosswalk = 0
        family_regulatory = 0
        for row in family_rows:
            map_result = row.get("map") or {}
            actor_exposure = any(item.get("disposition") == "exposure" for item in row.get("actor_lead_screens", ()))
            map_exposure = row.get("map_disposition") == "exposure"
            family_map_exposure += int(map_exposure)
            family_lead_exposure += int(actor_exposure)
            family_both += int(map_exposure and actor_exposure)
            family_crosswalk += int(bool(map_result.get("crosswalks")))
            family_regulatory += int(bool(map_result.get("regulatory_relations")))
        by_family[family] = {
            "rows": len(family_rows),
            "actor_only_dispositions": dict(sorted(family_actor.items())),
            "map_only_dispositions": dict(sorted(family_map.items())),
            "joint_dispositions": dict(sorted(family_joint.items())),
            "map_exposure_rows": family_map_exposure,
            "actor_lead_exposure_rows": family_lead_exposure,
            "map_and_actor_lead_exposure_rows": family_both,
            "crosswalk_evidence_rows": family_crosswalk,
            "regulatory_relation_evidence_rows": family_regulatory,
        }
    return {
        "attempted_windows": len(attempted),
        "actor_only_dispositions": dict(sorted(actor_dispositions.items())),
        "map_only_dispositions": dict(sorted(map_dispositions.items())),
        "map_rule_exposure_rows_by_kind": dict(sorted(rule_exposure.items())),
        "map_exposure_rows": map_exposure_rows,
        "actor_lead_exposure_rows": lead_exposure_rows,
        "map_and_actor_lead_exposure_rows": both_map_and_lead_exposure,
        "map_only_exposure_rows": map_exposure_rows - both_map_and_lead_exposure,
        "actor_lead_only_exposure_rows": lead_exposure_rows - both_map_and_lead_exposure,
        "crosswalk_evidence_rows": crosswalk_rows,
        "regulatory_relation_evidence_rows": regulatory_relation_rows,
        "route_linked_stop_or_signal_rows": stop_or_signal_rows,
        "by_source_family": by_family,
        "note": "Map and actor counts overlap; rule applicability remains a separate unresolved field when the source schema cannot adjudicate it.",
    }


def summarize_dropped_source_audits(rows: list[dict[str, Any]]) -> dict[str, Any]:
    audited = [
        row for row in rows
        if isinstance(row.get("dropped_source_observation_audit"), dict)
    ]
    audits = [row["dropped_source_observation_audit"] for row in audited]
    relevant = {}
    metadata_holes = set()
    for row in audited:
        audit = row["dropped_source_observation_audit"]
        rec = str(row["recording"])
        for actor_id in audit["relevant_unscreened_lead_actor_ids"]:
            key = f"{rec}:{int(actor_id)}"
            relevant.setdefault(key, set()).update(
                audit["relevant_unscreened_steps_by_actor"].get(str(actor_id), ())
            )
        for actor_id in audit["metadata_hole_actor_ids_with_scored_source_samples"]:
            metadata_holes.add(f"{rec}:{int(actor_id)}")
    return {
        "windows_with_dropped_scored_chunks": sum(audit["dropped_chunks_with_scored_source_samples"] > 0 for audit in audits),
        "dropped_chunks_with_scored_source_samples": sum(audit["dropped_chunks_with_scored_source_samples"] for audit in audits),
        "dropped_singleton_chunks_with_scored_source_samples": sum(audit["dropped_singleton_chunks_with_scored_source_samples"] for audit in audits),
        "dropped_scored_sample_count": sum(audit["dropped_scored_sample_count"] for audit in audits),
        "metadata_hole_actor_occurrences_by_window": sum(len(audit["metadata_hole_actor_ids_with_scored_source_samples"]) for audit in audits),
        "metadata_hole_recording_actor_ids": sorted(metadata_holes),
        "unsupported_class_actor_occurrences_by_window": sum(len(audit["unsupported_actor_class_ids_with_scored_source_samples"]) for audit in audits),
        "unsupported_dimension_actor_occurrences_by_window": sum(len(audit["unsupported_dimension_actor_ids_with_scored_source_samples"]) for audit in audits),
        "ego_dropped_scored_sample_count": sum(len(audit["ego_dropped_scored_steps"]) for audit in audits),
        "windows_with_relevant_unscreened_lead_evidence": sum(bool(audit["relevant_unscreened_lead_actor_ids"]) for audit in audits),
        "relevant_unscreened_recording_actor_steps": {
            key: sorted(steps) for key, steps in sorted(relevant.items())
        },
        "audit_windows": len(audits),
        "scope_note": "Exact 144 W1a control/braking-response windows only. Only source-supported target samples inside one contiguous raw 25 Hz chunk were considered; no interpolation crossed missing frames.",
    }


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def make_report(receipt: dict[str, Any], output_dir: Path) -> str:
    summary = receipt["counts"]
    womd_stage = summary["womd_stage_status_counts"]
    womd_stage_dispositions = summary["womd_dispositions_by_stage"]
    pair = summary["pair_funnel"]
    german_evidence = summary["german_gate_evidence"]
    stage_rows = []
    for stage_name, label in (("stage1", "1"), ("stage2", "2")):
        raw_count = summary["womd_stage_counts"][stage_name]
        candidate_count = womd_stage[stage_name].get("source_task_candidate", 0)
        disps = {
            key.split("|", 1)[1]: value
            for key, value in womd_stage_dispositions.items()
            if key.startswith(f"{label}|")
        }
        stage_rows.append(
            f"| WOMD stage {label} | {raw_count} | {candidate_count} | {candidate_count} | "
            f"{disps.get('eligible_clear', 0)} | {disps.get('eligible_braking_response', 0)} | "
            f"{disps.get('exposure', 0)} | {disps.get('unresolved', 0)} | {disps.get('coverage_unavailable', 0)} |"
        )
    de_rows = []
    for family, label in (
        ("uncontested_control", "W1a control candidates"),
        ("braking_response", "W1a braking-response following"),
    ):
        row = german_evidence["by_source_family"][family]
        de_rows.append(
            f"| {label} | {row['rows']} | {json.dumps(row['actor_only_dispositions'], sort_keys=True)} | "
            f"{json.dumps(row['map_only_dispositions'], sort_keys=True)} | "
            f"{json.dumps(row['joint_dispositions'], sort_keys=True)} |"
        )
    pair_rows = []
    for task_class, label in (
        ("uncontested_control", "Control"),
        ("longitudinal_following", "Braking-response following"),
    ):
        denom = pair["pair_denominators_by_class"][task_class]
        pair_rows.append(
            f"| {label} | {denom['us_eligible']} | {denom['german_eligible']} | "
            f"{denom['same_class_feature_pairs']} | "
            f"{pair['feature_pairs_passing_pinned_source_overlap_by_class'][task_class]} | "
            f"{pair['feature_pairs_passing_pinned_calipers_and_bins_by_class'][task_class]} | "
            f"{pair['selected_review_pair_counts_by_class'].get(task_class, 0)} |"
        )
    lines = [
        "# W1c German–US source gate",
        "",
        f"Protocol SHA-256: `{receipt['inputs']['w1c_protocol_sha256']}`",
        f"Map/task methods SHA-256: `{receipt['inputs']['screen_methods_sha256']}`",
        f"Runner SHA-256: `{receipt['inputs']['matching_screen_script_sha256']}`",
        f"Output directory: `{output_dir}`",
        "",
        "This is a bounded, outcome-blind source screen. It reads no planner/model output and performs no worker, simulator, or native replay.",
        "",
        "## Stage-by-stage source funnel",
        "",
        f"WOMD reverified **{summary['womd_raw_records']}** planned identities: stage 1 **{summary['womd_stage_counts']['stage1']}**, stage 2 **{summary['womd_stage_counts']['stage2']}**. The prefilter retains **{summary['womd_rich_candidate_count']}** of those records as rich W1a candidates. There are ten selected candidates; 32 raw identities lack CSV-linked JSON/binary triplets and 470 have no source task candidate. The W1a phenotype filter is a possible false-negative boundary, so this is not a population-wide absence claim.",
        "",
        "| Source stage | Raw identities | W1a source-task candidates | W1c rich candidates | Eligible clear | Eligible following | Exposure | Unresolved | Coverage unavailable |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        *stage_rows,
        "",
        f"Three following-only, six control-only, and one dual-flag candidate retain their original masks; the dual-flag record is counted once under following precedence, for four following-class rows total. Out-of-scored-interval vehicle actor exclusions are retained by scenario in the receipt. The WOMD proto has no recording/log identity field; do not infer independence from scenario IDs.",
        "",
        f"Germany rechecked the exact **{summary['german_windows']}** census rows: **{summary['german_gate_attempted']}** deep-gate rows (111 W1a control candidates and 33 braking-response following rows) plus **{summary['german_task_outside']}** frozen task-outside rows. Current hashes for all pinned source tracks, metadata, recording metadata, Lanelet2 maps, and OpenDRIVE maps were verified against W1a.",
        "",
        "| German W1a source family | Rows | Actor-only dispositions | Map-only dispositions | Joint source dispositions |",
        "|---|---:|---|---|---|",
        *de_rows,
        "",
        "## Disjoint source dispositions",
        "",
        f"WOMD: `{json.dumps(summary['womd_dispositions'], sort_keys=True)}`.",
        f"Germany: `{json.dumps(summary['german_dispositions'], sort_keys=True)}`.",
        "",
        "## Overlapping map and actor evidence",
        "",
        f"German evidence: `{json.dumps(german_evidence, sort_keys=True)}`.",
        "Map rules, crosswalks, and lead evidence overlap. Rule exposure is recorded separately from applicability; unresolved applicability is not a legal adjudication. This breakdown explains whether a row was withheld by map context, actor evidence, or both.",
        "",
        f"Dropped short-source audit: `{json.dumps(summary['german_dropped_source_observation_audit'], sort_keys=True)}`.",
        "The audit checks scored target samples that the legacy interpolation helper would discard from raw contiguous chunks with fewer than two target samples, plus metadata and unsupported-class holes. It compares only source-supported samples inside each chunk and does not interpolate over missing frames. A relevant missing lead sample prevents an otherwise clear or verified actor gate from passing; where known map exposure already excludes the row, the higher-priority disjoint exposure disposition is retained. The receipt reports whether such a case occurred in this exact 144-window scope.",
        "",
        "## Frozen pair funnel",
        "",
        "| Pair class | Eligible WOMD | Eligible Germany | Same-class feature pairs | Pass pinned source overlap | Pass pinned calipers and bins | Selected review pairs |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *pair_rows,
        "",
        f"Overlapping pair rejection reasons: `{json.dumps(pair['overlapping_reject_reason_counts_by_class'], sort_keys=True)}`. Pair row exclusions: `{json.dumps(pair['excluded_row_reasons'], sort_keys=True)}`.",
        f"Selected pair count: **{pair['selected_pair_count']}**. The W1a selector outputs review pairs only; it does not authorize workers or native replay.",
        "",
        "## Regression and reproduction",
        "",
        f"The accepted W1b regression receipt remains bound at `{receipt['inputs']['w1b_regression_receipt_sha256']}`. Population-gate receipt SHA-256: `{sha(output_dir / 'receipt.json') if (output_dir / 'receipt.json').exists() else 'written after this report'}`.",
        f"Reproduction command: `{json.dumps(receipt['inputs']['reproduction_command'])}`.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--ind-source", type=Path, default=os.environ.get("GEOTRANSFER_SOURCE"))
    parser.add_argument("--womd-receipt", type=Path)
    parser.add_argument("--womd-projection", type=Path)
    parser.add_argument("--progress-every", type=int, default=25)
    args = parser.parse_args()
    if args.ind_source is None:
        raise SystemExit("provide --ind-source or GEOTRANSFER_SOURCE")
    workspace = ind_gate.workspace_root()
    worktree = ind_gate.worktree_root()
    source = Path(args.ind_source).resolve()
    protocol_path = worktree / "docs/protocols/german_us_source_matching_w1c.json"
    inputs = verify_w1a_inputs(workspace, protocol_path)
    w1a_dir = inputs["w1a_dir"]
    output_root = workspace / "runs/geographic_failure_multidataset/integration_v1/matching"
    w1b_output = output_root / "w1b_regressions_frozen_methods_v2/w1c_w1b_regressions.json"
    require(sha(w1b_output) == W1B_REGRESSION_RECEIPT_SHA256, "accepted W1b regression receipt hash changed")
    ind_runner = SCRIPT_DIR / "run_w1c_w1b_regressions.py"
    w1b_helper = workspace / "runs/geographic_failure_multidataset/us_source_gate/audit_w1b_pairs.py"
    require(sha(w1b_helper) == W1B_HELPER_SHA256, "pinned W1b source helper changed")
    w1a_pair_helper = workspace / "runs/geographic_failure_multidataset/us_common_support/derive_common_support.py"
    require(sha(w1a_pair_helper) == W1A_PAIR_DIAGNOSTIC_SHA256, "pinned W1a pair helper changed")
    pair_tools = load_frozen_w1a_pair_tools(
        protocol_path,
        w1a_pair_helper,
        w1a_dir / "predeclared_protocol.json",
        workspace / "configs/evaluation/geographic_comparison.toml",
    )
    output_dir = args.output_dir
    if not output_dir.is_absolute():
        output_dir = worktree / output_dir
    output_dir = output_dir.resolve()
    require(output_root.resolve() in output_dir.parents, f"output must stay under {output_root}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise SystemExit(f"refusing to overwrite existing output directory: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "receipt.json", "womd_source_gate.json", "german_source_gate.json", "pairing_input.json",
        "source_eligible_pair_rows.json", "pair_funnel.json", "report.md",
    ):
        require(not (output_dir / name).exists(), f"refusing to overwrite existing file: {output_dir / name}")

    adapter_receipt_path = args.womd_receipt or output_root / "womd_adapter/w1c_womd_population_receipt.json"
    projection_path = args.womd_projection or output_root / "womd_adapter/w1c_womd_candidate_source_projection.json"
    adapter_receipt, womd_candidates, womd_population = verify_womd_handoff(
        workspace, w1a_dir, adapter_receipt_path, projection_path
    )
    print("WOMD identities and ten-candidate handoff verified", flush=True)
    womd_rows = screen_us(womd_candidates)
    del womd_candidates

    census = read_json(inputs["census_path"])
    german_inputs = verify_german_inputs(census, source)
    print(f"Verified exact German frame: {len(german_inputs['rows'])} windows", flush=True)
    german_rows = source_gate_german(german_inputs["rows"], source, args.progress_every)

    german_dispositions = Counter(row["source_disposition"] for row in german_rows)
    german_by_family = Counter((row["source_family"], row["source_disposition"]) for row in german_rows)
    german_by_cohort = Counter((row["cohort"], row["source_disposition"]) for row in german_rows)
    german_by_location = Counter((row["location"], row["source_disposition"]) for row in german_rows)
    womd_dispositions = Counter(row["source_disposition"] for row in womd_rows)
    womd_by_family = Counter((row["classified_family"], row["source_disposition"]) for row in womd_rows)
    womd_by_stage = Counter((row["identity"]["stage"], row["source_disposition"]) for row in womd_rows)
    womd_mask_counts = Counter(
        "longitudinal_following+uncontested_control"
        if row["candidate_statuses"].get("longitudinal_following") and row["candidate_statuses"].get("uncontested_control")
        else "longitudinal_following"
        if row["candidate_statuses"].get("longitudinal_following")
        else "uncontested_control"
        for row in womd_rows
    )
    eligible_womd = sum(row["source_disposition"] in ("eligible_clear", "eligible_braking_response") for row in womd_rows)
    eligible_german = sum(row["source_disposition"] in ("eligible_clear", "eligible_braking_response") for row in german_rows)
    pair_input = {
        "schema": "geotransfer-gap-w1c-source-eligible-pair-input-v1",
        "base_protocol_sha256": PROTOCOL_SHA256,
        "screen_methods_sha256": SCREEN_METHODS_SHA256,
        "womd_adapter_receipt_sha256": WOMD_ADAPTER_RECEIPT_SHA256,
        "womd_projection_sha256": WOMD_PROJECTION_SHA256,
        "w1a_german_census_sha256": W1A_CENSUS_SHA256,
        "womd_rows": womd_rows,
        "german_rows": [
            {
                **pair_german_features(source_row, gated_row["source_disposition"]),
                "source_family": gated_row["source_family"],
                "source_gate_evidence": {
                    "actor_lead_screens": gated_row.get("actor_lead_screens", []),
                    "map": gated_row.get("map"),
                    "following": gated_row.get("following"),
                    "reason": gated_row.get("reason"),
                },
            }
            for source_row, gated_row in zip(german_inputs["rows"], german_rows)
        ],
    }
    source_eligible_pair_rows = {
        "womd": [
            row for row in womd_rows
            if row["source_disposition"] in ("eligible_clear", "eligible_braking_response")
        ],
        "german": [
            row for row in pair_input["german_rows"]
            if row["source_disposition"] in ("eligible_clear", "eligible_braking_response")
        ],
    }
    pair_funnel = build_w1c_pair_funnel(
        pair_input["womd_rows"],
        pair_input["german_rows"],
        pair_tools.pair_diagnostic,
        pair_tools.config,
        choose_review_pairs=pair_tools.choose_review_pairs,
        helper_provenance=pair_tools.provenance,
    )
    counts = {
        "womd_raw_records": womd_population["raw_record_count"],
        "womd_stage_counts": womd_population["stage_counts"],
        "womd_stage_status_counts": womd_population["stage_status_counts"],
        "womd_rich_candidate_count": len(womd_rows),
        "womd_candidate_mask_counts": dict(womd_mask_counts),
        "womd_dispositions": dict(sorted(womd_dispositions.items())),
        "womd_dispositions_by_family": {f"{a}|{b}": count for (a, b), count in sorted(womd_by_family.items())},
        "womd_dispositions_by_stage": {f"{a}|{b}": count for (a, b), count in sorted(womd_by_stage.items())},
        "womd_out_of_scored_interval_actor_counts_by_scenario": {
            str(row["identity"]["scenario_id"]): len(
                row["source_gate"].get("actors_without_valid_scored_observations_excluded", ())
            )
            for row in womd_rows
        },
        "womd_out_of_scored_interval_actor_summaries_by_scenario": {
            str(row["identity"]["scenario_id"]): row["source_gate"].get(
                "actors_without_valid_scored_observations_excluded", []
            )
            for row in womd_rows
        },
        "womd_source_eligible_count": eligible_womd,
        "german_windows": len(german_rows),
        "german_gate_attempted": EXPECTED_CONTROL_COUNT + EXPECTED_BRAKING_RESPONSE_COUNT,
        "german_task_outside": german_inputs["old_class_counts"]["task_outside_frozen_scope"],
        "german_w1a_old_class_counts": german_inputs["old_class_counts"],
        "german_cohort_counts": german_inputs["cohort_counts"],
        "german_dispositions": dict(sorted(german_dispositions.items())),
        "german_dispositions_by_family": {f"{a}|{b}": count for (a, b), count in sorted(german_by_family.items())},
        "german_dispositions_by_cohort": {f"{a}|{b}": count for (a, b), count in sorted(german_by_cohort.items())},
        "german_dispositions_by_location": {f"{a}|{b}": count for (a, b), count in sorted(german_by_location.items())},
        "german_source_eligible_count": eligible_german,
        "german_gate_evidence": summarize_german_gate_evidence(german_rows),
        "german_dropped_source_observation_audit": summarize_dropped_source_audits(german_rows),
        "source_eligible_pair_pool_sizes_by_class": {
            "uncontested_control": {
                "womd": sum(row["source_disposition"] == "eligible_clear" and row["classified_family"] == "uncontested_control" for row in womd_rows),
                "german": sum(row["source_disposition"] == "eligible_clear" and row["source_family"] == "uncontested_control" for row in german_rows),
            },
            "longitudinal_following_braking_response": {
                "womd": sum(row["source_disposition"] == "eligible_braking_response" and row["classified_family"] == "longitudinal_following" for row in womd_rows),
                "german": sum(row["source_disposition"] == "eligible_braking_response" and row["source_family"] == "braking_response" for row in german_rows),
            },
        },
        "pair_funnel": {
            "eligible_counts_by_class": pair_funnel["eligible_counts_by_class"],
            "us_eligible_counts_by_stage_and_class": pair_funnel["us_eligible_counts_by_stage_and_class"],
            "excluded_row_reasons": pair_funnel["excluded_row_reasons"],
            "pair_denominators_by_class": pair_funnel["pair_denominators_by_class"],
            "overlapping_reject_reason_counts": pair_funnel["overlapping_reject_reason_counts"],
            "overlapping_reject_reason_counts_by_class": pair_funnel["overlapping_reject_reason_counts_by_class"],
            "feature_pairs_passing_pinned_source_overlap_by_class": pair_funnel["feature_pairs_passing_pinned_source_overlap_by_class"],
            "feature_pairs_passing_pinned_calipers_and_bins_by_class": pair_funnel["feature_pairs_passing_pinned_calipers_and_bins_by_class"],
            "selected_review_pair_counts_by_class": pair_funnel["selected_review_pair_counts_by_class"],
            "selected_pair_count": pair_funnel["selected_pair_count"],
        },
    }
    receipt = {
        "schema": "geotransfer-gap-w1c-matching-source-gate-v1",
        "scope": "source-only W1c recheck of the exact 512 WOMD raw-record prefix, ten historical W1a candidates, and 411 frozen German windows; no planner/model/worker/native execution",
        "conditional_population_limit": "W1c applies only to the ten old W1a WOMD phenotype candidates and the exact frozen German W1a feature frame. W1a phenotype and source restrictions may exclude additional source windows; zero eligible rows is not a population-wide absence claim.",
        "inputs": {
            "w1c_protocol_sha256": PROTOCOL_SHA256,
            "screen_methods_sha256": SCREEN_METHODS_SHA256,
            "w1a_german_census_sha256": W1A_CENSUS_SHA256,
            "w1a_candidate_index_sha256": W1A_CANDIDATE_INDEX_SHA256,
            "w1a_pairwise_support_sha256": W1A_PAIRWISE_SUPPORT_SHA256,
            "w1a_pair_diagnostic_sha256": W1A_PAIR_DIAGNOSTIC_SHA256,
            "w1b_helper_sha256": W1B_HELPER_SHA256,
            "w1b_regression_receipt_sha256": W1B_REGRESSION_RECEIPT_SHA256,
            "womd_adapter_sha256": WOMD_ADAPTER_SHA256,
            "womd_adapter_receipt_sha256": WOMD_ADAPTER_RECEIPT_SHA256,
            "womd_projection_sha256": WOMD_PROJECTION_SHA256,
            "womd_gate_sha256": sha(worktree / "src/geotransfer_gap/corpus/matching_w1c_womd_gate.py"),
            "pair_funnel_module_sha256": sha(worktree / "src/geotransfer_gap/corpus/matching_w1c_pairs.py"),
            "matching_screen_script_sha256": sha(Path(__file__).resolve()),
            "w1b_runner_sha256": sha(ind_runner),
            "inD_source_root": str(source),
            "inD_track_recording_count_verified": german_inputs["recording_hash_count"],
            "inD_source_map_count_verified": german_inputs["map_hash_count"],
            "inD_recording_source_sha256": german_inputs["verified_recording_hashes"],
            "inD_map_source_sha256": german_inputs["verified_map_hashes"],
            "inD_current_source_hashes_verified": True,
            "adapter_selected_shard_checksums": "historical W1a pins; all 512 payload hashes were recomputed by the adapter, full shard hashes were not recomputed",
            "pair_helper_provenance": pair_tools.provenance,
            "reproduction_command": {
                "cwd": str(worktree),
                "argv": [
                    "env",
                    f"GEOTRANSFER_SOURCE={source}",
                    f"PYTHONPATH={worktree / 'src'}:{workspace / 'runs/german_200_research_verification/evaluation_geometry'}",
                    "OMP_NUM_THREADS=1", "OPENBLAS_NUM_THREADS=1", "MKL_NUM_THREADS=1", "NUMEXPR_NUM_THREADS=1",
                    str(workspace / ".venv/bin/python"),
                    "tools/experimental/geographic_failure_multidataset/run_w1c_matching_screen.py",
                    "--output-dir", str(output_dir), "--progress-every", str(args.progress_every),
                ],
            },
        },
        "counts": counts,
        "artifact_sha256": {},
    }
    write_json(output_dir / "womd_source_gate.json", {"population": womd_population, "rows": womd_rows})
    write_json(output_dir / "german_source_gate.json", {"rows": german_rows, "counts": counts})
    write_json(output_dir / "pairing_input.json", pair_input)
    write_json(output_dir / "source_eligible_pair_rows.json", source_eligible_pair_rows)
    write_json(output_dir / "pair_funnel.json", pair_funnel)
    receipt["artifact_sha256"] = {
        name: sha(output_dir / name)
        for name in (
            "womd_source_gate.json", "german_source_gate.json", "pairing_input.json",
            "source_eligible_pair_rows.json", "pair_funnel.json",
        )
    }
    write_json(output_dir / "receipt.json", receipt)
    report_text = make_report(receipt, output_dir)
    (output_dir / "report.md").write_text(report_text, encoding="utf-8")
    print(
        json.dumps(
            {
                "output_dir": str(output_dir),
                "womd_dispositions": counts["womd_dispositions"],
                "german_dispositions": counts["german_dispositions"],
                "source_eligible_pair_pool_sizes_by_class": counts["source_eligible_pair_pool_sizes_by_class"],
                "receipt_sha256": sha(output_dir / "receipt.json"),
                "pairing_input_sha256": sha(output_dir / "pairing_input.json"),
            },
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
