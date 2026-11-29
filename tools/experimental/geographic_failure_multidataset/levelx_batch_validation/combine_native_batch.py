#!/usr/bin/env python3
"""Build an ordered, offline index of one frozen rounD native batch."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


PROJECT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT / "src"))
from geotransfer_gap.sources.levelx_task_selection import source_window_identity_sha256  # noqa: E402

SCHEMA = "geotransfer-gap-w5-round-native-batch-index-v1"
SUPPORTED = "source_aligned_native_fidelity_supported_diagnostic_only"
NOT_SUPPORTED = "native_diagnostic_not_technically_supported"


class IndexError(ValueError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path | str) -> dict[str, Any]:
    value = json.loads(Path(path).read_text())
    if not isinstance(value, dict):
        raise IndexError(f"expected JSON object: {path}")
    return value


def file_receipt(path: Path | str, expected_sha256: str | None = None) -> dict[str, str]:
    path = Path(path).resolve()
    if not path.is_file():
        raise IndexError(f"evidence file is missing: {path}")
    actual = sha256(path)
    if expected_sha256 is not None and actual != expected_sha256:
        raise IndexError(f"evidence SHA mismatch: {path}")
    return {"path": str(path), "sha256": actual}


def _row_identity(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "dataset": str(row["dataset"]), "version": str(row["version"]),
        "site": int(row["site"]), "recording": int(row["recording"]),
        "ego_track_id": int(row["ego_track_id"]), "family": str(row["family"]),
        "first_frame": int(row["first_frame"]), "last_frame": int(row["last_frame"]),
    }


def _path_by_rank(path: Path, rank: int) -> Path:
    return path / f"row_{rank:02d}"


def _road_contact_summary(contacts: dict[str, Any]) -> dict[str, Any]:
    summary = {}
    for actor_id, hits in contacts.items():
        steps = [int(hit["step"]) for hit in hits]
        summary[str(actor_id)] = {
            "contact_count": len(hits),
            "edge_ids": sorted({int(hit["edge_id"]) for hit in hits}),
            "first_step": min(steps) if steps else None,
            "last_step": max(steps) if steps else None,
        }
    return summary


def _b2_native_row(native_root: Path, rank: int, candidate_id: str,
                   binding_row: dict[str, Any], manifest_sha: str,
                   batch_sha: str, binding_sha: str, physical_sha: str,
                   physical_row: dict[str, Any]) -> dict[str, Any]:
    row_dir = native_root / ("row_01_pathfix" if rank == 1 else f"row_{rank:02d}")
    receipt_path = row_dir / "native_stage.json"
    receipt = read_json(receipt_path)
    if (receipt.get("schema") != "geotransfer-gap-w5-levelx-physical-native-stage-v1"
            or receipt.get("candidate_id") != candidate_id
            or int(receipt.get("candidate_rank", -1)) != rank):
        raise IndexError(f"B2 native stage receipt identity/schema mismatch at rank {rank}")
    expected_receipts = {
        "manifest_sha256": manifest_sha,
        "batch_report_sha256": batch_sha,
        "native_binding_sha256": binding_sha,
        "physical_stage_sha256": physical_sha,
    }
    actual_receipts = receipt.get("input_receipts", {})
    if any(actual_receipts.get(key) != value for key, value in expected_receipts.items()):
        raise IndexError(f"B2 native stage input receipt mismatch at rank {rank}")
    runner = receipt.get("runner", {})
    if runner.get("returncode") != 0 or runner.get("profile") != "continue_goal4" or runner.get("threads") != 1:
        raise IndexError(f"B2 native process did not complete in the pinned one-thread profile at rank {rank}")
    report_pin = runner.get("report")
    if not report_pin:
        raise IndexError(f"B2 native runner report missing at rank {rank}")
    report_path = Path(report_pin["path"])
    report_file = file_receipt(report_path, report_pin["sha256"])
    report = read_json(report_path)
    if report.get("schema") != "geotransfer-gap-levelx-source-aligned-continue-v1":
        raise IndexError(f"B2 native runner report schema mismatch at rank {rank}")
    report_identity = report.get("identity", {})
    bound_identity = binding_row.get("identity", {})
    identity_fields = ("dataset", "version", "site", "recording", "ego_source_id", "first_source_frame")
    if (report.get("profile") != "continue_goal4"
            or any(str(report_identity.get(field)) != str(bound_identity.get(field)) for field in identity_fields)):
        raise IndexError(f"B2 native report profile/identity mismatch at rank {rank}")
    report_inputs = report.get("inputs", {})
    if report_inputs.get("binding_sha256") != binding_sha:
        raise IndexError(f"B2 native report binding SHA mismatch at rank {rank}")
    expected_input_hashes = {
        "scene_json_sha256": binding_row["files"]["scene_json"]["sha256"],
        "binary_sha256": binding_row["files"]["binary"]["sha256"],
        "tracks_csv_sha256": binding_row["files"]["tracks_csv"]["sha256"],
        "tracks_meta_csv_sha256": binding_row["files"]["tracks_meta_csv"]["sha256"],
        "recording_meta_csv_sha256": binding_row["files"]["recording_meta_csv"]["sha256"],
        "lanelet2_sha256": binding_row["files"]["source_lanelet2"]["sha256"],
        "opendrive_sha256": binding_row["files"]["source_opendrive"]["sha256"],
    }
    if any(report_inputs.get(key) != value for key, value in expected_input_hashes.items()):
        raise IndexError(f"B2 native report source/binary hash mismatch at rank {rank}")
    settings = report.get("native_settings", {})
    expected_settings = {
        "dynamics_model": "classic", "episode_length": 91, "goal_behavior": 4,
        "termination_mode_from_effective_env_ini": 0, "collision_behavior_ini": 2,
        "offroad_behavior_ini": 2, "collision_shrink_ini": 1.0,
        "action_type_flag": 1, "map_ids": [0], "resample_frequency": 0,
    }
    if any(settings.get(key) != value for key, value in expected_settings.items()):
        raise IndexError(f"B2 native report settings differ from the frozen W4 profile at rank {rank}")
    clock = report.get("native_clock", {})
    if (clock.get("observations") != 91 or clock.get("transitions") != 90
            or clock.get("contiguous_0_through_90") is not True
            or clock.get("clock_resets_or_skips") is not False
            or clock.get("source_observation_steps") != list(range(91))
            or clock.get("native_wrapper_ticks_before_observation") != list(range(91))
            or clock.get("native_wrapper_ticks_after_transition") != list(range(1, 91))):
        raise IndexError(f"B2 native observation/transition clock mismatch at rank {rank}")
    runtime = report.get("runtime", {})
    if (runtime.get("behaviorbench_commit") != "805fe04c6977b60c41c92c31f1a5211fbd704f44"
            or runtime.get("runtime_source_digest") != "beedf8f1b0e9c490"
            or runtime.get("runtime_binary_sha256") != "bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58"
            or runtime.get("python") != "3.11.18" or runtime.get("numpy") != "1.26.4"
            or any(runtime.get("thread_environment", {}).get(key) != "1" for key in
                   ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"))):
        raise IndexError(f"B2 native runtime/build/thread fingerprint mismatch at rank {rank}")
    assessment = receipt.get("native_assessment", {})
    if assessment.get("native_status") not in (SUPPORTED, NOT_SUPPORTED):
        raise IndexError(f"unrecognized B2 native assessment at rank {rank}")
    if assessment.get("fixed_clock_supported") is not True or assessment.get("runtime_provenance_supported") is not True:
        raise IndexError(f"B2 native assessor rejects clock/runtime at rank {rank}")
    support = report.get("source_support", {})
    source_comparison = assessment.get("source_mask_comparison", {})
    if source_comparison.get("binding_hashes_match_scene_and_capture") is not True:
        raise IndexError(f"B2 source actor masks are not bound to scene/capture at rank {rank}")
    expected_source_samples = int(source_comparison.get("expected_source_valid_observations", -1))
    compared_positions = int(support.get("compared_source_valid_positions", -1))
    compared_headings = int(support.get("compared_source_valid_headings", -1))
    missing = int(support.get("source_valid_missing_native_presence_count", -1))
    if (expected_source_samples < 0 or compared_positions != compared_headings
            or compared_positions + missing != expected_source_samples):
        raise IndexError(f"B2 native pose/mask support accounting mismatch at rank {rank}")
    if assessment.get("native_status") == SUPPORTED and (missing != 0 or assessment.get("blocker_codes")):
        raise IndexError(f"B2 supported status conflicts with missing actors/blockers at rank {rank}")

    ego_id = int(binding_row["identity"]["ego_source_id"])
    offroad_event = next((event for event in (assessment.get("ego_collision_offroad_or_removal_events") or [])
                          if int(event.get("collision_state", 0)) == 2), None)
    contacts = physical_row.get("physical_measurements", {}).get("road_boundary_contacts_by_vehicle", {}).get(str(ego_id), [])
    edge_ids_at_event = sorted({int(hit["edge_id"]) for hit in contacts
                                if offroad_event and int(hit["step"]) == int(offroad_event["step"])})
    return {
        "execution_status": "runner_report_emitted_exit_0",
        "stage_receipt": file_receipt(receipt_path),
        "runner_report": report_file,
        "stdout_log": file_receipt(runner["stdout_log"]["path"], runner["stdout_log"]["sha256"]),
        "stderr_log": file_receipt(runner["stderr_log"]["path"], runner["stderr_log"]["sha256"]),
        "outer_wrapper_command": [
            sys.executable,
            "tools/experimental/geographic_failure_multidataset/levelx_batch_validation/physical_native_stage.py",
            "native", "--manifest", "../../round_batch/source_scan_001/primary_batches.json",
            "--batch-report", "../../levelx_batch_validation/round_B2_conversion_v1/batch_report.json",
            "--binding", "../../levelx_batch_validation/round_B2_conversion_v1/native_input_binding.json",
            "--physical-receipt", "../../levelx_batch_validation/round_B2_physical_v1/physical_stage.json",
            "--candidate-id", candidate_id, "--output", str(row_dir.resolve()),
        ],
        "outer_wrapper_working_directory": str(PROJECT),
        "pinned_w4_runner_command": runner.get("command"),
        "profile": report.get("profile"),
        "runtime": {key: runtime.get(key) for key in (
            "behaviorbench_commit", "runtime_source_digest", "runtime_binary_sha256", "python", "numpy", "thread_environment")},
        "effective_native_settings": settings,
        "clock": {key: clock.get(key) for key in (
            "observations", "transitions", "contiguous_0_through_90", "clock_resets_or_skips")},
        "assessment": {
            "status": assessment.get("native_status"),
            "blocker_codes": assessment.get("blocker_codes", []),
            "max_position_error_m": support.get("max_source_aligned_errors", {}).get("position_m"),
            "max_heading_error_rad": support.get("max_source_aligned_errors", {}).get("heading_rad"),
            "compared_source_valid_positions": compared_positions,
            "compared_source_valid_headings": compared_headings,
            "missing_source_valid_native_samples": missing,
            "invalid_source_native_presence_count": support.get("invalid_source_native_presence_count"),
            "ego_collision_offroad_observations": assessment.get("ego_collision_offroad_observations"),
            "ego_terminal_or_removal_events": assessment.get("ego_terminal_or_removal_events"),
            "ego_goal_fact_steps_continue_profile_nonblocking": assessment.get("ego_goal_fact_steps_continue_profile_nonblocking"),
        },
        "first_ego_offroad_event": offroad_event,
        "source_edge_contacts_at_first_native_offroad_step": edge_ids_at_event,
        "source_ego_footprint_samples_outside_supported_road_union": physical_row.get(
            "physical_measurements", {}).get("ego_footprint_samples_outside_supported_road_union"),
        "edge_attribution_note": (
            "source contacts at the same source-time step are a geometric association; native capture records no road-edge feature ID"
            if offroad_event else None),
    }


def _batch_offroad_forensic(batch: str, rank: int, index_row: dict[str, Any],
                            physical_row: dict[str, Any], report_path: Path,
                            report_sha256: str) -> dict[str, Any] | None:
    file_receipt(report_path, report_sha256)
    report = read_json(report_path)
    assessment = index_row.get("native_assessment", index_row.get("native", {}).get("assessment", {}))
    ego_id = int(index_row["identity"].get("ego_track_id", index_row["identity"].get("ego_source_id")))
    frames_by_step = {}
    for frame in report.get("frames", []):
        frames_by_step.setdefault(int(frame["step"]), frame)
    event = None
    for step in sorted(frames_by_step):
        actor = next((item for item in frames_by_step[step].get("actors", [])
                      if int(item["source_id"]) == ego_id), None)
        if actor and int(actor.get("collision_state", 0)) == 2:
            event = {"step": step, "collision_state": 2,
                     "native_removed": bool(actor.get("native_removed")),
                     "source_valid": bool(actor.get("source_valid")),
                     "native_pose_supported": bool(actor.get("native_pose_supported"))}
            break
    if event is None:
        return None
    measurements = physical_row.get("physical_measurements", {})
    contacts = measurements.get("road_boundary_contacts_by_vehicle", {}).get(str(ego_id), [])
    return {
        "batch": batch,
        "batch_rank": rank,
        "candidate_id": index_row.get("candidate_id"),
        "identity": index_row.get("identity"),
        "runner_report_sha256": report_sha256,
        "first_native_offroad_event": event,
        "source_edge_ids_contacted_at_same_source_step": sorted({
            int(hit["edge_id"]) for hit in contacts if int(hit["step"]) == event["step"]}),
        "source_ego_footprint_samples_outside_supported_road_union": measurements.get(
            "ego_footprint_samples_outside_supported_road_union"),
        "native_ego_offroad_observation_count": assessment.get("ego_collision_offroad_observations", {}).get("offroad"),
        "native_edge_attribution_recorded": False,
        "interpretation": "same-step source boundary-contact/coverage association; native report does not identify the triggering edge segment",
    }


def _native_row(native_root: Path, rank: int, candidate_id: str,
                physical_row: dict[str, Any], binding_row: dict[str, Any],
                row_dir_override: Path | None = None) -> dict[str, Any]:
    row_dir = row_dir_override or _path_by_rank(native_root, rank)
    if rank == 1 and row_dir_override is None:
        receipt_path = row_dir / "recovery_receipt.json"
        receipt = read_json(receipt_path)
        if receipt.get("schema") != "geotransfer-gap-w5-levelx-native-wrapper-recovery-v1":
            raise IndexError("rank 1 recovery receipt schema mismatch")
        if receipt.get("recovery_mode") != "offline_assessment_of_saved_runner_report_no_native_rerun":
            raise IndexError("rank 1 is not the preserved no-rerun recovery record")
        if receipt.get("candidate_id") != candidate_id or int(receipt.get("batch_rank", -1)) != rank:
            raise IndexError("rank 1 recovery receipt identity mismatch")
        report_info = receipt["saved_runner_outputs"]["report"]
        report_path = Path(report_info["path"])
        report_file = file_receipt(report_path, report_info["sha256"])
        report = read_json(report_path)
        assessment = receipt["native_assessment"]
        runner_provenance = report.get("runtime", {})
        runner_settings = report.get("native_settings", {})
        process_status = "runner_report_emitted_returncode_not_persisted_by_wrapper"
        output_receipts = {
            "recovery_receipt": file_receipt(receipt_path),
            "runner_report": report_file,
            "stdout_summary": file_receipt(receipt["saved_runner_outputs"]["stdout_summary"]["path"],
                                           receipt["saved_runner_outputs"]["stdout_summary"]["sha256"]),
            "native_stdout_log": file_receipt(receipt["saved_runner_outputs"]["native_stdout_log"]["path"],
                                              receipt["saved_runner_outputs"]["native_stdout_log"]["sha256"]),
            "native_stderr_log": file_receipt(receipt["saved_runner_outputs"]["native_stderr_log"]["path"],
                                              receipt["saved_runner_outputs"]["native_stderr_log"]["sha256"]),
        }
        command = receipt["failed_wrapper"]["command"]
        command_type = "outer_wrapper_command_failed_after_saved_report"
        wrapper_note = receipt["failed_wrapper"]["failure"]
    else:
        receipt_path = row_dir / "native_stage.json"
        receipt = read_json(receipt_path)
        if receipt.get("schema") != "geotransfer-gap-w5-levelx-physical-native-stage-v1":
            raise IndexError(f"native receipt schema mismatch at rank {rank}")
        if receipt.get("candidate_id") != candidate_id or int(receipt.get("candidate_rank", -1)) != rank:
            raise IndexError(f"native receipt identity mismatch at rank {rank}")
        runner = receipt["runner"]
        if runner.get("returncode") != 0:
            raise IndexError(f"native runner process returned nonzero at rank {rank}")
        report_info = runner.get("report")
        if not report_info:
            raise IndexError(f"native report is missing at rank {rank}")
        report_path = Path(report_info["path"])
        report_file = file_receipt(report_path, report_info["sha256"])
        report = read_json(report_path)
        assessment = receipt["native_assessment"]
        runner_provenance = report.get("runtime", {})
        runner_settings = report.get("native_settings", {})
        process_status = "runner_process_exit_0_report_emitted"
        output_receipts = {
            "native_stage_receipt": file_receipt(receipt_path),
            "runner_report": report_file,
            "stdout_log": file_receipt(runner["stdout_log"]["path"], runner["stdout_log"]["sha256"]),
            "stderr_log": file_receipt(runner["stderr_log"]["path"], runner["stderr_log"]["sha256"]),
        }
        command = runner["command"]
        command_type = "pinned_w4_native_runner_command"
        wrapper_note = None

    if report.get("profile") != "continue_goal4":
        raise IndexError(f"native profile mismatch at rank {rank}")
    report_identity = report.get("identity", {})
    bound_identity = binding_row.get("identity", {})
    for field in ("dataset", "version", "site", "recording", "ego_source_id", "first_source_frame"):
        if str(report_identity.get(field)) != str(bound_identity.get(field)):
            raise IndexError(f"native runner/binding identity mismatch at rank {rank}: {field}")
    if assessment.get("native_status") not in (SUPPORTED, NOT_SUPPORTED):
        raise IndexError(f"unrecognized native assessment status at rank {rank}")
    if report.get("inputs", {}).get("binding_sha256") is None:
        raise IndexError(f"native report lacks the bound input hash at rank {rank}")
    if report.get("inputs", {}).get("binding_sha256") != receipt.get("input_receipts", {}).get("native_binding_sha256",
            receipt.get("inputs", {}).get("native_binding", {}).get("sha256")):
        raise IndexError(f"native report binding hash differs from batch at rank {rank}")

    source_support = report.get("source_support", {})
    mask_comparison = assessment.get("source_mask_comparison", {})
    births = assessment.get("births") or []
    exits = assessment.get("exits") or []
    return {
        "candidate_id": candidate_id,
        "batch_rank": rank,
        "identity": binding_row["identity"],
        "physical_status": physical_row["physical_disposition"],
        "native_execution_status": process_status,
        "wrapper_recovery_note": wrapper_note,
        "runner_command": command,
        "runner_command_kind": command_type,
        "runner_profile": "continue_goal4",
        "resources": {
            "cpu_only": True,
            "numeric_threads": 1,
            "thread_environment": runner_provenance.get("thread_environment"),
            "wall_time_recorded": False,
            "peak_memory_recorded": False,
        },
        "runner_provenance": {
            "behaviorbench_commit": runner_provenance.get("behaviorbench_commit"),
            "runtime_source_digest": runner_provenance.get("runtime_source_digest"),
            "runtime_binary_sha256": runner_provenance.get("runtime_binary_sha256"),
            "python": runner_provenance.get("python"),
            "numpy": runner_provenance.get("numpy"),
            "effective_native_settings": runner_settings,
            "report_binding_sha256": report.get("inputs", {}).get("binding_sha256"),
        },
        "native_assessment": {
            "status": assessment.get("native_status"),
            "blocker_codes": assessment.get("blocker_codes", []),
            "effective_settings_supported": assessment.get("effective_settings_supported"),
            "runner_inputs_match_binding": assessment.get("runner_inputs_match_binding"),
            "runtime_provenance_supported": assessment.get("runtime_provenance_supported"),
            "fixed_clock_supported": assessment.get("fixed_clock_supported"),
            "frame_snapshot_structure": assessment.get("native_frame_snapshot_structure"),
            "source_masks_and_presence_supported": assessment.get("source_masks_and_presence_supported"),
            "source_mask_comparison": mask_comparison,
            "max_position_error_m": assessment.get("max_position_error_m"),
            "max_heading_error_rad": assessment.get("max_heading_error_rad"),
            "position_tolerance_m_strict_less_than": assessment.get("position_tolerance_m_strict_less_than"),
            "heading_tolerance_rad_strict_less_than": assessment.get("heading_tolerance_rad_strict_less_than"),
            "ego_collision_offroad_observations": assessment.get("ego_collision_offroad_observations"),
            "all_actor_collision_offroad_and_removal_observations": assessment.get(
                "all_actor_collision_offroad_and_removal_observations"
            ),
            "ego_terminal_or_removal_events": assessment.get("ego_terminal_or_removal_events"),
            "ego_goal_fact_steps_continue_profile_nonblocking": assessment.get("ego_goal_fact_steps_continue_profile_nonblocking"),
            "births": births,
            "exits": exits,
            "birth_count": len(births),
            "exit_count": len(exits),
            "runner_wide_terminal_flag_count_recorded_not_used_as_ego_clock_gate": assessment.get(
                "aggregate_nonzero_native_terminal_flag_transition_count_recorded_not_used_as_clock_gate"
            ),
            "other_actor_collision_offroad_or_removal_events": assessment.get(
                "other_actor_collision_offroad_or_removal_events"
            ),
            "research_admission": assessment.get("research_admission"),
        },
        "runner_report_source_support": {
            "source_valid_missing_native_presence_count": source_support.get("source_valid_missing_native_presence_count"),
            "invalid_source_native_presence_count": source_support.get("invalid_source_native_presence_count"),
            "compared_source_valid_positions": source_support.get("compared_source_valid_positions"),
            "compared_source_valid_headings": source_support.get("compared_source_valid_headings"),
        },
        "output_evidence": output_receipts,
    }


def build_b2_offline_index(args: argparse.Namespace) -> dict[str, Any]:
    """Index frozen B2 stages and, after grant, their source-aligned diagnostics."""
    manifest_path = args.manifest.resolve()
    batch_path = args.batch_report.resolve()
    binding_path = args.binding.resolve()
    preflight_path = args.preflight.resolve()
    physical_path = args.physical_receipt.resolve()
    manifest, batch, binding = read_json(manifest_path), read_json(batch_path), read_json(binding_path)
    preflight, physical = read_json(preflight_path), read_json(physical_path)
    manifest_sha = sha256(manifest_path)
    if batch.get("manifest_sha256") != manifest_sha or binding.get("manifest_sha256") != manifest_sha:
        raise IndexError("manifest SHA does not bind conversion report and native binding")
    if (batch.get("dataset") != "round" or batch.get("batch") != "B2"
            or batch.get("native_execution") != "not_run" or binding.get("not_run") is not True):
        raise IndexError("conversion report/binding is not the frozen rounD B2 source-only stage")
    if batch.get("native_binding", {}).get("sha256") != sha256(binding_path):
        raise IndexError("conversion report does not pin the provided native-input binding")
    if preflight.get("manifest_sha256") != manifest_sha:
        raise IndexError("preflight is not bound to this manifest")
    if (physical.get("manifest_sha256") != manifest_sha
            or physical.get("batch_report_sha256") != sha256(batch_path)
            or physical.get("native_binding_sha256") != sha256(binding_path)
            or physical.get("native_execution") != "not_run"):
        raise IndexError("physical stage does not bind exact B2 source/conversion artifacts")
    catalog = preflight.get("catalog_receipts", {})
    if catalog.get("primary_batches_sha256") != manifest_sha:
        raise IndexError("source scan receipt does not pin this primary manifest")
    source_scan_receipt = file_receipt(catalog.get("path", ""), catalog.get("sha256"))
    native_contract = preflight.get("native_diagnostic_contract", {})
    pinned_native_files = {
        name: file_receipt(pin["path"], pin["sha256"])
        for name, pin in native_contract.get("files", {}).items()
    }
    if not native_contract or native_contract.get("status") != "pinned_not_run":
        raise IndexError("preflight lacks the pinned, unrun W4 diagnostic contract")
    physical_audit_source = PROJECT / "src/geotransfer_gap/validation/audit_physical_source.py"
    physical_audit_sha = sha256(physical_audit_source)
    if (physical.get("physical_audit_source_sha256") != physical_audit_sha
            or physical.get("expected_physical_audit_source_sha256") != physical_audit_sha):
        raise IndexError("physical receipt does not bind the current frozen pure source-geometry audit")

    manifest_rows = [row for row in manifest.get("primaries", []) if row.get("batch") == "B2"]
    manifest_rows.sort(key=lambda row: int(row["batch_rank"]))
    attempts = batch.get("attempts", [])
    physical_rows = physical.get("physical_stage_rows", [])
    binding_rows = binding.get("windows", [])
    if [int(row["batch_rank"]) for row in manifest_rows] != list(range(1, 13)):
        raise IndexError("frozen B2 manifest ranks are not 1..12")
    if len(attempts) != 12 or len(physical_rows) != 12 or len(binding_rows) != 12:
        raise IndexError("B2 conversion, binding, and physical receipts must each account for 12 rows")
    candidate_ids = [source_window_identity_sha256(_row_identity(row)) for row in manifest_rows]
    if [row.get("candidate_id") for row in attempts] != candidate_ids:
        raise IndexError("B2 conversion attempt order differs from frozen manifest")
    if [row.get("candidate_id") for row in physical_rows] != candidate_ids:
        raise IndexError("B2 physical-stage order differs from frozen manifest")
    attempt_by_id = {row["candidate_id"]: row for row in attempts}
    binding_by_id = {row["source_task_identity_sha256"]: row for row in binding_rows}
    physical_by_id = {row["candidate_id"]: row for row in physical_rows}
    if len(binding_by_id) != 12:
        raise IndexError("B2 binding does not contain 12 unique conversion outputs")
    if any(row.get("attempt_status") != "conversion_output_captured" for row in attempts):
        raise IndexError("B2 conversion contains a failed or missing row")

    rows = []
    for rank, manifest_row in enumerate(manifest_rows, 1):
        candidate_id = candidate_ids[rank - 1]
        attempt = attempt_by_id[candidate_id]
        binding_row = binding_by_id[candidate_id]
        physical_row = physical_by_id[candidate_id]
        identity = _row_identity(manifest_row)
        if attempt.get("batch_rank") != rank or binding_row.get("source_task_identity_sha256") != candidate_id:
            raise IndexError(f"B2 source/conversion identity mismatch at rank {rank}")
        if (str(attempt.get("identity", {}).get("ego_id")) != str(identity["ego_track_id"])
                or str(attempt.get("identity", {}).get("first_frame")) != str(identity["first_frame"])):
            raise IndexError(f"B2 conversion attempt identity differs at rank {rank}")
        attempt_identity = attempt.get("identity", {})
        attempt_fields = {
            "dataset": "dataset", "version": "version", "site": "site", "recording": "recording",
            "ego_track_id": "ego_id", "family": "family", "first_frame": "first_frame",
            "last_frame": "last_frame",
        }
        if any(str(attempt_identity.get(source)) != str(identity[target])
               for target, source in attempt_fields.items()):
            raise IndexError(f"B2 conversion attempt full identity differs at rank {rank}")
        binding_identity = binding_row.get("identity", {})
        binding_fields = {
            "dataset": "dataset", "version": "version", "site": "site", "recording": "recording",
            "ego_track_id": "ego_source_id", "first_frame": "first_source_frame",
        }
        if any(str(binding_identity.get(source)) != str(identity[target])
               for target, source in binding_fields.items()):
            raise IndexError(f"B2 binding full identity differs at rank {rank}")
        conversion_files = {}
        for key in ("scene_json", "binary", "validation_json"):
            pin, binding_pin = attempt[key], binding_row["files"][key]
            if (pin["sha256"] != binding_pin["sha256"]
                    or Path(pin["path"]).resolve() != Path(binding_pin["path"]).resolve()):
                raise IndexError(f"B2 conversion/binding capture mismatch at rank {rank}: {key}")
            conversion_files[key] = file_receipt(pin["path"], pin["sha256"])
        physical_identity = physical_row.get("identity", {})
        physical_fields = {
            "dataset": "dataset", "version": "version", "site": "site", "recording": "recording",
            "ego_track_id": "ego_source_id", "first_frame": "first_source_frame",
        }
        if (any(str(physical_identity.get(source)) != str(identity[target])
                for target, source in physical_fields.items())
                or physical_row.get("source_task", {}).get("source_window_identity_sha256") != candidate_id):
            raise IndexError(f"B2 physical full identity differs at rank {rank}")
        physical_status = physical_row.get("physical_disposition", {})
        if physical_status.get("native_readiness") not in (
                "ready_for_separate_native_diagnostic", "blocked_by_physical_or_route_gate"):
            raise IndexError(f"unrecognized B2 physical status at rank {rank}")
        source_file_receipts = {
            name: file_receipt(pin["path"], pin["sha256"])
            for name, pin in manifest_row["source_files"].items()
        }
        task = physical_row.get("source_task", {})
        measurements = physical_row.get("physical_measurements", {})
        rows.append({
            "candidate_id": candidate_id,
            "batch_rank": rank,
            "identity": identity,
            "source": {
                "source_window_rows_sha256": manifest_row.get("source_window_rows_sha256"),
                "source_window_raw_row_count": manifest_row.get("source_window_raw_row_count"),
                "source_files": source_file_receipts,
            },
            "conversion": {
                "status": attempt.get("attempt_status"),
                "returncode": attempt.get("returncode"),
                "stage_status": attempt.get("stage_status"),
                "source_adapter": attempt.get("source_adapter"),
                "command": attempt.get("command"),
                "captured_files": conversion_files,
            },
            "physical": {
                "status": physical_status,
                "blocker_codes": physical_status.get("blocker_codes", []),
                "source_route": task.get("source_route"),
                "ego_footprint_samples_outside_supported_road_union": measurements.get(
                    "ego_footprint_samples_outside_supported_road_union"),
                "moving_or_ego_overlap_count": measurements.get("moving_or_ego_overlap_count"),
                "maximum_overlap_penetration_m": measurements.get("maximum_overlap_penetration_m"),
                "road_boundary_contact_summary": _road_contact_summary(
                    measurements.get("road_boundary_contacts_by_vehicle", {})),
                "actor_count": physical_row.get("input_actor_support", {}).get("actor_count"),
                "dimension_imputed_actor_ids": physical_row.get("input_actor_support", {}).get(
                    "dimension_imputed_actor_ids", []),
            },
            "native_execution_status": "not_run_waiting_separate_native_grant",
        })

    counts = physical.get("stage_status_counts", {})
    ready = sum(row["physical"]["status"].get("native_readiness") == "ready_for_separate_native_diagnostic"
                for row in rows)
    blocked = len(rows) - ready
    if counts.get("ready_for_separate_native_diagnostic") != ready or counts.get("blocked_by_physical_or_route_gate") != blocked:
        raise IndexError("B2 physical stage summary disagrees with ordered rows")
    source_scan_path = Path(source_scan_receipt["path"])
    independence_path = source_scan_path.parent / "independent_audit_v1.json"
    independence = read_json(independence_path)
    independence_receipt = file_receipt(independence_path, independence.get("sha256"))
    if (independence.get("primary_batches_sha256") != manifest_sha
            or independence.get("independence_pairs_checked") != 276
            or independence.get("independence_conflict_count") != 0
            or independence.get("audit_status") != "pass"):
        raise IndexError("B1+B2 primary cohort independence audit is not a 276-pair clean pass")

    native_result_by_rank = {}
    native_counts: dict[str, int] = {}
    native_total_positions = 0
    native_total_headings = 0
    native_total_missing = 0
    native_max_position = 0.0
    native_max_heading = 0.0
    native_runtime_fingerprints = set()
    wrapper_recovery = None
    if args.native_root is not None:
        native_root = args.native_root.resolve()
        native_physical_blocked_ranks = [
            row["batch_rank"] for row in rows
            if row["physical"]["status"].get("native_readiness") != "ready_for_separate_native_diagnostic"
        ]
        expected_native_dirs = {f"row_{rank:02d}" for rank in range(1, 13)
                                 if rank not in native_physical_blocked_ranks}
        expected_native_dirs.add("row_01_pathfix")
        actual_rank_dirs = {path.name for path in native_root.iterdir()
                            if path.is_dir() and (path.name.startswith("row_") or path.name == "row_01_pathfix")}
        if actual_rank_dirs != expected_native_dirs:
            raise IndexError(f"B2 native output directories differ from frozen physically-ready rows: {actual_rank_dirs}")
        # The first rank's original relative-output invocation is retained as a failed wrapper attempt.
        failed_path = native_root / "row_01" / "native_stage.json"
        failed = read_json(failed_path)
        first_id = candidate_ids[0]
        if (failed.get("candidate_id") != first_id or int(failed.get("candidate_rank", -1)) != 1
                or failed.get("runner", {}).get("returncode") != 1
                or failed.get("runner", {}).get("report") is not None
                or failed.get("input_receipts", {}).get("manifest_sha256") != manifest_sha
                or failed.get("input_receipts", {}).get("batch_report_sha256") != sha256(batch_path)
                or failed.get("input_receipts", {}).get("native_binding_sha256") != sha256(binding_path)
                or failed.get("input_receipts", {}).get("physical_stage_sha256") != sha256(physical_path)):
            raise IndexError("preserved B2 rank 1 wrapper failure does not bind the frozen inputs")
        failed_runner = failed.get("runner", {})
        wrapper_recovery = {
            "failed_attempt": {
                "stage_receipt": file_receipt(failed_path),
                "stdout_log": file_receipt(failed_runner["stdout_log"]["path"], failed_runner["stdout_log"]["sha256"]),
                "stderr_log": file_receipt(failed_runner["stderr_log"]["path"], failed_runner["stderr_log"]["sha256"]),
                "returncode": failed_runner.get("returncode"),
                "runner_report_emitted": False,
                "outer_wrapper_command": [
                    sys.executable,
                    "tools/experimental/geographic_failure_multidataset/levelx_batch_validation/physical_native_stage.py",
                    "native", "--manifest", "../../round_batch/source_scan_001/primary_batches.json",
                    "--batch-report", "../../levelx_batch_validation/round_B2_conversion_v1/batch_report.json",
                    "--binding", "../../levelx_batch_validation/round_B2_conversion_v1/native_input_binding.json",
                    "--physical-receipt", "../../levelx_batch_validation/round_B2_physical_v1/physical_stage.json",
                    "--candidate-id", first_id,
                    "--output", "../../levelx_batch_validation/round_B2_native_v1/row_01",
                ],
                "classification": "relative_runner_output_path_resolved_outside_project_before_native_run",
            },
            "valid_same_candidate_run": "row_01_pathfix/native_stage.json",
            "recovery_change": "absolute output path only; same candidate, inputs, W4 runner, profile, settings, and assessment",
        }
        for rank, row in enumerate(rows, 1):
            physical_row = physical_by_id[row["candidate_id"]]
            is_ready = row["physical"]["status"].get("native_readiness") == "ready_for_separate_native_diagnostic"
            if not is_ready:
                if (native_root / f"row_{rank:02d}").exists():
                    raise IndexError(f"B2 physical reject unexpectedly has a native output at rank {rank}")
                row["native_execution_status"] = "not_run_physical_or_converted_route_reject"
                row["native"] = None
                continue
            binding_row = binding_by_id[row["candidate_id"]]
            result = _b2_native_row(native_root, rank, row["candidate_id"], binding_row,
                                    manifest_sha, sha256(batch_path), sha256(binding_path),
                                    sha256(physical_path), physical_row)
            row["native_execution_status"] = result["execution_status"]
            row["native"] = result
            status = result["assessment"]["status"]
            native_counts[status] = native_counts.get(status, 0) + 1
            native_total_positions += result["assessment"]["compared_source_valid_positions"]
            native_total_headings += result["assessment"]["compared_source_valid_headings"]
            native_total_missing += result["assessment"]["missing_source_valid_native_samples"]
            native_max_position = max(native_max_position, float(result["assessment"]["max_position_error_m"] or 0.0))
            native_max_heading = max(native_max_heading, float(result["assessment"]["max_heading_error_rad"] or 0.0))
            native_runtime_fingerprints.add(json.dumps(result["runtime"], sort_keys=True))
            native_result_by_rank[rank] = result
        if len(native_result_by_rank) != ready:
            raise IndexError("B2 native stage does not account for every physically-ready row")
        if len(native_runtime_fingerprints) != 1:
            raise IndexError("B2 native runs do not share one pinned runtime fingerprint")

    result = {
        "schema": ("geotransfer-gap-w5-round-b2-native-index-v2" if args.native_root is not None
                   else "geotransfer-gap-w5-round-b2-offline-stage-index-v1"),
        "mode": ("ordered_index_of_frozen_round_B2_conversion_physical_and_native_stages"
                 if args.native_root is not None else "offline_index_of_frozen_round_B2_conversion_and_physical_stages"),
        "dataset": "round", "batch": "B2", "candidate_namespace": "source_window_identity_sha256",
        "source_order": "all 12 frozen rows in batch_rank order",
        "input_receipts": {
            "manifest": file_receipt(manifest_path, manifest_sha),
            "batch_report": file_receipt(batch_path),
            "native_input_binding": file_receipt(binding_path),
            "preflight": file_receipt(preflight_path),
            "source_scan_receipt": source_scan_receipt,
            "whole_cohort_independence_audit": independence_receipt,
            "physical_stage": file_receipt(physical_path),
            "physical_audit_source": file_receipt(physical_audit_source, physical_audit_sha),
            "producer_fingerprints": preflight.get("producer_fingerprints"),
            "native_diagnostic_contract": native_contract,
            "native_contract_files_verified": pinned_native_files,
            "physical_native_stage_tool": file_receipt(Path(__file__).resolve().parent / "physical_native_stage.py"),
            "campaign_index_builder": file_receipt(Path(__file__).resolve()),
            "B2_native_execution": ({"native_root": str(args.native_root.resolve()),
                                     "direct_authorization": "root/orchestrator task message for exactly the ten physically-ready B2 rows"}
                                    if args.native_root is not None else None),
        },
        "counts": {
            "frozen_manifest_rows": len(rows),
            "source_conversion_captured": len(rows),
            "physical_ready_for_separate_native_diagnostic": ready,
            "physical_blocked_by_route_or_physical_gate": blocked,
            "native_execution_reported": len(native_result_by_rank),
            "native_diagnostic_fidelity_supported": native_counts.get(SUPPORTED, 0),
            "native_diagnostic_not_technically_supported": native_counts.get(NOT_SUPPORTED, 0),
            "native_execution_not_run": (blocked if args.native_root is not None else len(rows)),
            "research_admission": 0,
        },
        "native_execution_sequence": sorted(native_result_by_rank),
        "native_aggregates": ({
            "source_valid_position_comparisons": native_total_positions,
            "source_valid_heading_comparisons": native_total_headings,
            "missing_source_valid_native_samples": native_total_missing,
            "max_position_error_m": native_max_position,
            "max_heading_error_rad": native_max_heading,
            "runtime_fingerprints": [json.loads(value) for value in sorted(native_runtime_fingerprints)],
            "rank_1_wrapper_recovery": wrapper_recovery,
        } if args.native_root is not None else None),
        "unsupported_or_unmeasured": [
            "The W4 GOAL_CONTINUE profile is a source-aligned simulator diagnostic, not the original evaluation or controller-policy outcome.",
            "Source task/legal outcome and right-of-way are not assessed; traffic compatibility and pedestrian/cyclist dynamics are not established.",
            "Source data geometry does not attribute a particular ROAD_EDGE segment to a native offroad event; the native frame capture has no edge feature ID.",
            "Off-road footprint counts for other actors are geometry context, not ego native failures.",
            "GOAL_CONTINUE goal-counter observations do not establish human task completion or research admission.",
        ],
        "rows": rows,
    }
    if args.native_root is not None:
        if args.b1_index is None:
            raise IndexError("--b1-index is required for the two-batch rounD rollup")
        b1_index_path = args.b1_index.resolve()
        b1_index = read_json(b1_index_path)
        if b1_index.get("dataset") != "round" or b1_index.get("batch") != "B1":
            raise IndexError("comparison index is not the accepted rounD B1 index")
        b1_manifest_sha = b1_index.get("input_receipts", {}).get("manifest", {}).get("sha256")
        if b1_manifest_sha != manifest_sha or len(b1_index.get("rows", [])) != 12:
            raise IndexError("accepted B1 index does not bind the same frozen 24-row manifest")
        b1_manifest_rows = [row for row in manifest.get("primaries", []) if row.get("batch") == "B1"]
        b1_manifest_rows.sort(key=lambda row: int(row["batch_rank"]))
        b1_candidate_ids = [source_window_identity_sha256(_row_identity(row)) for row in b1_manifest_rows]
        b1_rows = b1_index["rows"]
        if [row.get("candidate_id") for row in b1_rows] != b1_candidate_ids:
            raise IndexError("accepted B1 index order differs from frozen manifest")
        b1_physical_receipt = b1_index.get("input_receipts", {}).get("physical_stage", {})
        b1_physical_path = Path(b1_physical_receipt.get("path", ""))
        b1_physical = read_json(b1_physical_path)
        if sha256(b1_physical_path) != b1_physical_receipt.get("sha256"):
            raise IndexError("accepted B1 physical receipt SHA mismatch")
        b1_physical_by_id = {row["candidate_id"]: row for row in b1_physical.get("physical_stage_rows", [])}
        if len(b1_physical_by_id) != 12:
            raise IndexError("B1 physical-stage receipt does not contain 12 rows")
        b1_summary_rows = []
        for b1row in b1_rows:
            b1_summary_rows.append({
                "batch": "B1", "batch_rank": b1row["batch_rank"], "candidate_id": b1row["candidate_id"],
                "identity": b1row["identity"], "physical_status": b1row.get("physical_status"),
                "native_execution_status": b1row.get("native_execution_status"),
                "native_status": (b1row.get("native_assessment") or {}).get("status"),
                "native_blocker_codes": (b1row.get("native_assessment") or {}).get("blocker_codes", []),
            })
        b2_summary_rows = [{
            "batch": "B2", "batch_rank": row["batch_rank"], "candidate_id": row["candidate_id"],
            "identity": row["identity"], "physical_status": row["physical"]["status"],
            "native_execution_status": row["native_execution_status"],
            "native_status": (row.get("native") or {}).get("assessment", {}).get("status"),
            "native_blocker_codes": (row.get("native") or {}).get("assessment", {}).get("blocker_codes", []),
        } for row in rows]
        all_rows = b1_summary_rows + b2_summary_rows
        combined_counts = {
            "frozen_primary_rows": len(all_rows),
            "source_conversion_captured": (
                sum(row.get("conversion", {}).get("attempt_status") == "conversion_output_captured"
                    for row in b1_rows) +
                sum(row.get("conversion", {}).get("status") == "conversion_output_captured"
                    for row in rows)),
            "physical_ready": sum(row.get("physical_status", {}).get("native_readiness") ==
                                  "ready_for_separate_native_diagnostic" for row in all_rows),
            "physical_or_route_rejected": sum(row.get("physical_status", {}).get("native_readiness") !=
                                               "ready_for_separate_native_diagnostic" for row in all_rows),
            "native_reports_emitted": sum(row.get("native_execution_status") in
                                           ("runner_process_exit_0_report_emitted", "runner_report_emitted_returncode_not_persisted_by_wrapper", "runner_report_emitted_exit_0")
                                           for row in all_rows),
            "native_fidelity_supported_diagnostic_only": sum(row.get("native_status") == SUPPORTED for row in all_rows),
            "native_diagnostic_not_supported": sum(row.get("native_status") == NOT_SUPPORTED for row in all_rows),
            "native_not_run_physical_or_route_rejected": sum(row.get("native_execution_status") in
                                                             ("not_run_physical_route_reject", "not_run_physical_or_converted_route_reject")
                                                             for row in all_rows),
            "research_admission": 0,
        }
        if (combined_counts["frozen_primary_rows"] != 24
                or combined_counts["physical_ready"] != 21
                or combined_counts["physical_or_route_rejected"] != 3
                or combined_counts["native_reports_emitted"] != 21
                or combined_counts["native_fidelity_supported_diagnostic_only"] != 17
                or combined_counts["native_diagnostic_not_supported"] != 4):
            raise IndexError("two-batch rollup does not match the accepted B1 and measured B2 denominators")
        forensic = []
        for rank in (6, 8):
            b1row = b1_rows[rank - 1]
            report_pin = b1row.get("output_evidence", {}).get("runner_report", {})
            evidence = _batch_offroad_forensic("B1", rank, b1row,
                                               b1_physical_by_id[b1row["candidate_id"]],
                                               Path(report_pin["path"]), report_pin["sha256"])
            if evidence is None:
                raise IndexError(f"expected accepted B1 offroad evidence absent at rank {rank}")
            forensic.append(evidence)
        for rank in (2, 8):
            row = rows[rank - 1]
            native = row.get("native") or {}
            report_pin = native.get("runner_report") or {}
            evidence = _batch_offroad_forensic("B2", rank, row,
                                               physical_by_id[row["candidate_id"]],
                                               Path(report_pin["path"]), report_pin["sha256"])
            if evidence is None:
                raise IndexError(f"expected measured B2 offroad evidence absent at rank {rank}")
            forensic.append(evidence)
        behaviorbench_root = Path("/home/inigo/data/git/repo/student-project/behavior-bench")
        drive_header = behaviorbench_root / "pufferlib/ocean/drive/drive.h"
        drive_header_receipt = file_receipt(drive_header,
            "15c6c0892e26909e0ecb9dfef3cc53b1da768574dbca8f09a322c2d3bf5ab830")
        result["two_batch_cohort"] = {
            "source_manifest_sha256": manifest_sha,
            "b1_index": file_receipt(b1_index_path),
            "b2_index_schema": result["schema"],
            "candidate_namespace": "source_window_identity_sha256",
            "ordered_rows": all_rows,
            "counts": combined_counts,
            "cohort_independence": independence_receipt,
            "edge_contact_forensics": forensic,
            "native_offroad_implementation": {
                "behaviorbench_commit": "805fe04c6977b60c41c92c31f1a5211fbd704f44",
                "source_file": drive_header_receipt,
                "code_locations": ["drive.h:1146-1175", "drive.h:1431-1445", "drive.h:1549-1558"],
                "mechanism": "nearby ROAD_EDGE segments are tested for line-segment intersection with each oriented-vehicle-box perimeter segment; any intersection sets OFFROAD (2), and REMOVE_AGENT marks the actor removed",
                "edge_identity_limit": "collision state records no road-edge feature ID, so per-hit native attribution is unavailable",
            },
        }
        result["input_receipts"]["accepted_B1_index"] = file_receipt(b1_index_path)
        result["input_receipts"]["B1_physical_stage"] = file_receipt(b1_physical_path, b1_physical_receipt["sha256"])
    elif args.b1_index is not None:
        raise IndexError("--b1-index is only valid with --native-root to build the two-batch rollup")
    return result


def build_index(args: argparse.Namespace) -> dict[str, Any]:
    if args.batch == "B2":
        return build_b2_offline_index(args)
    manifest_path = args.manifest.resolve()
    batch_path = args.batch_report.resolve()
    binding_path = args.binding.resolve()
    preflight_path = args.preflight.resolve()
    physical_path = args.physical_receipt.resolve()
    native_root = args.native_root.resolve()
    manifest, batch, binding = read_json(manifest_path), read_json(batch_path), read_json(binding_path)
    preflight, physical = read_json(preflight_path), read_json(physical_path)
    manifest_sha = sha256(manifest_path)
    if batch.get("manifest_sha256") != manifest_sha or binding.get("manifest_sha256") != manifest_sha:
        raise IndexError("manifest SHA does not bind conversion report and native binding")
    if batch.get("dataset") != "round" or batch.get("batch") != "B1" or batch.get("native_execution") != "not_run":
        raise IndexError("source conversion receipt is not the frozen rounD B1 source-only report")
    if batch.get("native_binding", {}).get("sha256") != sha256(binding_path):
        raise IndexError("conversion report does not pin the provided native-input binding")
    if preflight.get("manifest_sha256") != manifest_sha:
        raise IndexError("preflight is not bound to this manifest")
    if (physical.get("manifest_sha256") != manifest_sha
            or physical.get("batch_report_sha256") != sha256(batch_path)
            or physical.get("native_binding_sha256") != sha256(binding_path)):
        raise IndexError("physical stage does not bind exact B1 source/conversion artifacts")
    catalog = preflight.get("catalog_receipts", {})
    if catalog.get("primary_batches_sha256") != manifest_sha:
        raise IndexError("source scan receipt does not pin this primary manifest")
    source_scan_receipt = file_receipt(catalog.get("path", ""), catalog.get("sha256"))
    native_contract = preflight.get("native_diagnostic_contract", {})
    pinned_native_files = {
        name: file_receipt(pin["path"], pin["sha256"])
        for name, pin in native_contract.get("files", {}).items()
    }
    if not native_contract or native_contract.get("status") != "pinned_not_run":
        raise IndexError("preflight lacks the accepted W4 diagnostic runner contract")

    manifest_rows = [row for row in manifest.get("primaries", []) if row.get("batch") == "B1"]
    manifest_rows.sort(key=lambda row: int(row["batch_rank"]))
    attempts = batch.get("attempts", [])
    physical_rows = physical.get("physical_stage_rows", [])
    binding_rows = binding.get("windows", [])
    if [int(row["batch_rank"]) for row in manifest_rows] != list(range(1, 13)):
        raise IndexError("frozen B1 manifest ranks are not 1..12")
    if len(attempts) != 12 or len(physical_rows) != 12:
        raise IndexError("B1 conversion and physical receipts must each account for 12 rows")
    candidate_ids = [source_window_identity_sha256(_row_identity(row)) for row in manifest_rows]
    if [row.get("candidate_id") for row in attempts] != candidate_ids:
        raise IndexError("conversion attempt order differs from frozen manifest")
    if [row.get("candidate_id") for row in physical_rows] != candidate_ids:
        raise IndexError("physical-stage order differs from frozen manifest")
    attempt_by_id = {row["candidate_id"]: row for row in attempts}
    binding_by_id = {row["source_task_identity_sha256"]: row for row in binding_rows}
    physical_by_id = {row["candidate_id"]: row for row in physical_rows}
    if len(binding_by_id) != 12:
        raise IndexError("binding does not contain 12 unique conversion outputs")
    if any(row.get("attempt_status") != "conversion_output_captured" for row in attempts):
        raise IndexError("B1 conversion contains a failed or missing row")

    rows = []
    for rank, manifest_row in enumerate(manifest_rows, 1):
        candidate_id = candidate_ids[rank - 1]
        attempt, binding_row = attempt_by_id[candidate_id], binding_by_id[candidate_id]
        physical_row = physical_by_id[candidate_id]
        identity = _row_identity(manifest_row)
        if attempt.get("batch_rank") != rank or binding_row.get("source_task_identity_sha256") != candidate_id:
            raise IndexError(f"source/conversion identity mismatch at rank {rank}")
        conversion_files = {}
        for key in ("scene_json", "binary", "validation_json"):
            pin = attempt[key]
            binding_pin = binding_row["files"][key]
            if pin["sha256"] != binding_pin["sha256"] or Path(pin["path"]).resolve() != Path(binding_pin["path"]).resolve():
                raise IndexError(f"conversion/binding capture mismatch at rank {rank}: {key}")
            conversion_files[key] = file_receipt(pin["path"], pin["sha256"])
        native_status = physical_row.get("physical_disposition", {}).get("native_readiness")
        if rank == 11:
            if native_status != "blocked_by_physical_or_route_gate":
                raise IndexError("rank 11 route-negative must remain the distinct physical reject")
            if (_path_by_rank(native_root, 11)).exists():
                raise IndexError("rank 11 must have no native execution output")
            route = physical_row.get("source_task", {}).get("source_route", {})
            if route.get("converter_goal", {}).get("start_to_goal_reachable_by_converted_successors") is not False:
                raise IndexError("rank 11 sample-85 route negative changed")
            native = {
                "candidate_id": candidate_id, "batch_rank": rank, "identity": binding_row["identity"],
                "physical_status": physical_row["physical_disposition"],
                "native_execution_status": "not_run_physical_route_reject",
                "runner_command": None, "runner_command_kind": "not_launched",
                "runner_profile": None, "resources": None,
                "native_assessment": None, "output_evidence": {},
            }
        else:
            if native_status != "ready_for_separate_native_diagnostic":
                raise IndexError(f"expected native-ready row was blocked at rank {rank}")
            native = _native_row(native_root, rank, candidate_id, physical_row, binding_row)
        source_file_receipts = {}
        for name, pin in manifest_row["source_files"].items():
            source_file_receipts[name] = file_receipt(pin["path"], pin["sha256"])
        rows.append({
            **native,
            "identity": identity,
            "source": {
                "source_status": manifest_row.get("source_status"),
                "source_eligibility_status": manifest_row.get("source_eligibility_status"),
                "source_window_rows_sha256": manifest_row.get("source_window_rows_sha256"),
                "source_window_raw_row_count": manifest_row.get("source_window_raw_row_count"),
                "full_source_context_track_ids": manifest_row.get("full_source_context_track_ids"),
                "source_files": source_file_receipts,
                "source_phase_evidence_sha256": physical_row.get("source_task", {}).get("source_route", {}).get("source_phase_evidence_sha256"),
            },
            "conversion": {
                "attempt_status": attempt.get("attempt_status"),
                "returncode": attempt.get("returncode"),
                "stage_status": attempt.get("stage_status"),
                "source_adapter": attempt.get("source_adapter"),
                "source_identity_sha256": candidate_id,
                "captured_files": conversion_files,
            },
            "physical": {
                "status": physical_row.get("physical_disposition"),
                "route": physical_row.get("source_task", {}).get("source_route"),
                "map_support": physical_row.get("map_support"),
                "physical_measurements": physical_row.get("physical_measurements"),
                "actor_context": physical_row.get("input_actor_support"),
            },
        })

    native_rows = [row for row in rows if row["native_execution_status"] != "not_run_physical_route_reject"]
    supported = sum(row.get("native_assessment", {}).get("status") == SUPPORTED for row in native_rows)
    not_supported = sum(row.get("native_assessment", {}).get("status") == NOT_SUPPORTED for row in native_rows)
    unknown_exit = sum(row["native_execution_status"] == "runner_report_emitted_returncode_not_persisted_by_wrapper"
                       for row in native_rows)
    unsupported = [
        "GOAL_CONTINUE diagnostic fidelity is not the original evaluation or controller-policy outcome.",
        "Source task completion, legal/right-of-way/yielding interpretation, and research admission remain unassessed.",
        "Standard native offroad validation and default evaluation termination are not established by this runner.",
        "Traffic replay compatibility and signal/priority semantics are not established.",
        "Wall time and peak memory were not retained by the accepted runner schema; CPU-only one-thread caps are recorded.",
        "Rank 1 wrapper subprocess exit code was not persisted; the exact saved report was independently assessed without rerun.",
        "Rank 11 was not launched because its converter start-to-fixed-sample-85 directed route is unreachable.",
    ]
    return {
        "schema": SCHEMA,
        "mode": "offline_index_of_frozen_round_B1_native_diagnostic_runs",
        "dataset": "round", "batch": "B1", "candidate_namespace": "source_window_identity_sha256",
        "source_order": "all 12 rows in frozen batch_rank order; rank 11 remains a route-rejected row",
        "input_receipts": {
            "manifest": file_receipt(manifest_path, manifest_sha),
            "batch_report": file_receipt(batch_path),
            "native_input_binding": file_receipt(binding_path),
            "preflight": file_receipt(preflight_path),
            "source_scan_receipt": source_scan_receipt,
            "physical_stage": file_receipt(physical_path),
            "producer_fingerprints": preflight.get("producer_fingerprints"),
            "native_diagnostic_contract": native_contract,
            "native_contract_files_verified": pinned_native_files,
            "physical_native_stage_tool": file_receipt(Path(__file__).resolve().parent / "physical_native_stage.py"),
            "campaign_index_builder": file_receipt(Path(__file__).resolve()),
        },
        "counts": {
            "frozen_manifest_rows": len(rows),
            "source_conversion_captured": sum(row["conversion"]["attempt_status"] == "conversion_output_captured" for row in rows),
            "physical_ready": sum(row["physical"]["status"].get("native_readiness") == "ready_for_separate_native_diagnostic" for row in rows),
            "physical_route_rejected": sum(row["physical"]["status"].get("native_readiness") != "ready_for_separate_native_diagnostic" for row in rows),
            "native_reports_emitted": len(native_rows),
            "native_runner_exit_zero_persisted": len(native_rows) - unknown_exit,
            "native_runner_exit_unpersisted": unknown_exit,
            "native_diagnostic_supported": supported,
            "native_diagnostic_not_supported": not_supported,
            "research_admission": 0,
        },
        "execution_sequence": [row["batch_rank"] for row in native_rows],
        "unsupported_or_unmeasured": unsupported,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--batch-report", type=Path, required=True)
    parser.add_argument("--binding", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--physical-receipt", type=Path, required=True)
    parser.add_argument("--batch", choices=("B1", "B2"), default="B1")
    parser.add_argument("--native-root", type=Path)
    parser.add_argument("--b1-index", type=Path,
                        help="accepted B1 index; required with B2 native-root for a two-batch rollup")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.batch == "B1" and args.native_root is None:
        raise IndexError("--native-root is required to index B1 native diagnostic runs")
    if args.batch == "B1":
        args.native_root = args.native_root.resolve()
    elif args.native_root is not None:
        args.native_root = args.native_root.resolve()
    if args.output.exists():
        raise IndexError(f"refusing to overwrite campaign index: {args.output}")
    result = build_index(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps({"output": str(args.output.resolve()), "sha256": sha256(args.output),
                      "counts": result["counts"],
                      "execution_sequence": result.get("execution_sequence",
                                                        result.get("native_execution_sequence", []))},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
