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


def _native_row(native_root: Path, rank: int, candidate_id: str,
                physical_row: dict[str, Any], binding_row: dict[str, Any]) -> dict[str, Any]:
    row_dir = _path_by_rank(native_root, rank)
    if rank == 1:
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


def build_index(args: argparse.Namespace) -> dict[str, Any]:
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
    parser.add_argument("--native-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise IndexError(f"refusing to overwrite campaign index: {args.output}")
    result = build_index(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps({"output": str(args.output.resolve()), "sha256": sha256(args.output),
                      "counts": result["counts"], "execution_sequence": result["execution_sequence"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
