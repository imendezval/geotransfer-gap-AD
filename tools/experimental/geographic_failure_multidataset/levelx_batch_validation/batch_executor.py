#!/usr/bin/env python3
"""Run the versioned LevelX v2 batch protocol without evaluating outcomes.

The executor verifies a frozen catalog and its source/provenance gates, then
invokes the isolated LevelX v1 converter for source conversion only. It never
launches the native runner or a model.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import shutil
from typing import Any


def resolve_main_project(project: Path, configured: str | None = None) -> Path:
    """Resolve the shared checkout from the worktree's git common directory."""
    if configured:
        root = Path(configured).expanduser().resolve()
    else:
        common = subprocess.check_output(
            ["git", "-C", str(project), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            text=True,
        ).strip()
        common_path = Path(common).resolve()
        root = common_path.parent if common_path.name == ".git" else project
    if not (root / "src/geotransfer_gap").is_dir():
        raise RuntimeError(f"shared project root is invalid: {root}")
    return root


PROJECT = Path(__file__).resolve().parents[4]
MAIN_PROJECT = resolve_main_project(PROJECT, os.environ.get("GEOTRANSFER_MAIN_PROJECT"))
sys.path.insert(0, str(PROJECT / "src"))
from geotransfer_gap.sources.levelx_task_selection import (  # noqa: E402
    independence_conflicts,
    source_mask_sha256,
    source_window_identity_sha256,
    source_window_rows_sha256,
)
from geotransfer_gap.sources.levelx import LevelXSource  # noqa: E402
OUTPUT_SCHEMA = "geotransfer-gap-w5-levelx-batch-preflight-v1"
EXECUTOR_PROTOCOL = "geotransfer-gap-levelx-batch-executor-v2"
EXECUTOR_PROTOCOL_DOCUMENT = Path(__file__).with_name("batch_executor_v2_protocol.md")
EXPECTED_EXECUTOR_PROTOCOL_SHA256 = "cb1045a38c9f82f5b376eb858f55525bef6b5d77c34d7341ef29a38b2e5d017f"
W4_BINDING_SHA256 = "c0563437dd024ba56f6f51c7d5d86f0133fa133f18b8bc283c64cbf2e148d090"
W5_SELECTION_HELPER_SHA256 = "a8f06ffca664537429f12cfe43cb780fe3e199062daf093c8dd64dae27ae9efd"
EXPECTED_BEHAVIORBENCH_COMMIT = "805fe04c6977b60c41c92c31f1a5211fbd704f44"
EXPECTED_NATIVE_DIAGNOSTIC_SHA256 = "f1dc541c83504839eeac5d85c59083387b14740c09bc9d42c10aa6d536669e1b"
EXPECTED_NATIVE_INI_SHA256 = "19193d42c7aed3f58a44c2201f1208c64d8db43be37d8c750f487332c07009c6"
EXPECTED_EVALUATION_INI_SHA256 = "afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e"
EXPECTED_NATIVE_RUNTIME_SOURCE = "beedf8f1b0e9c490"
EXPECTED_NATIVE_RUNTIME_BINARY_SHA256 = "bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58"
W4_NATIVE_SOURCE_PINS = {
    "late_spawn_runtime": "3e3a5667dcd7c38c95f33e32ef0c6ba8423303c715cd0efa3c73cf278bda0873",
    "runtime_session": "d2b6d86cd959e0f8fcd957d717e4429cd59d25a9301e7d7a04f92e78669506ba",
    "background_route_intent": "ec86b0d3ca303d3cd189715503f89abbe0b1ec66a03d33470051cb0feabf64fe",
}
PYTHON_BIN = MAIN_PROJECT / ".venv/bin/python"
ROUND_PROTOCOL_PATH = MAIN_PROJECT / "docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md"
ROUND_PROTOCOL_SCAN_COMMIT = "7eb00f6837a8f7bc7589d929e3f900e1d66dbc4f"
ROUND_PROTOCOL_SCAN_SHA256 = "33de41d9f461b2055e0e710a8fe00dc32e2e8f45157d5978de2c27b24548dbed"
ROUND_PROTOCOL_REPORT_COMMIT = "99f7d4216b7ae9ffabe33094272c60f07dca2ce6"
ROUND_PROTOCOL_REPORT_SHA256 = "553c5f463949039a651d23d646e015d99a2db9f33a0544adc9428022a23442f3"
ROUND_MANIFEST_SHA256 = "9501d7c7628bc3e1fe214d0e84c3915800190c5cc58c9aab48a626d65ddc74ee"
ROUND_SCAN_RECEIPT_SHA256 = "91760905da06fa10cda52e1f83fc42a004bfc7bc0bac501f0441f9967f8c450f"
MAX_TRACK_CSV_BYTES_PER_RECORDING = 256 * 1024 * 1024
MAX_TRACK_CSV_BYTES_TOTAL = 2 * 1024 * 1024 * 1024
MAX_TRACK_ROWS_PER_RECORDING = 600_000
MAX_TRACK_ROWS_TOTAL = 6_000_000
EXID_V4_PROTOCOL_RELATIVE_PATH = Path("docs/audits/w5a_exid_source_expansion_protocol_v4.json")
EXID_V4_PROTOCOL_SHA256 = "bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07"
EXID_V4_MANIFEST_RELATIVE_PATH = Path("runs/geographic_failure_multidataset/exid_batch_v4/candidate_manifest.json")
EXID_V4_MANIFEST_SHA256 = "fb8430418aa60ef897bcef1bb5117ffbb99b829463658ff4c19718a572466759"
EXID_V4_ROW_COUNT_PREFLIGHT_SHA256 = "f3a9d8c9558c883bee3e8352e0f494875348b0e78a93330c2d67242891926ec8"
EXID_V4_MAX_TRACK_ROWS_PER_RECORDING = 1_250_000
EXID_V4_MAX_TRACK_ROWS_TOTAL = 9_000_000
LEVELX_V1_PRODUCERS = {
    "levelx_converter": "8369b3f6ce4df9e26aaa1b57d2954b9afe02e3a41a0656ec2235dc767c6a2e95",
    "levelx_source_adapter": "b494ef69ead33db3e38668c6534b8b26cfc0b18948e9799cdcf5c98942f4b9c3",
    "source_interpolator": "07a0d7bce63bfab3f7a69f50446acc1a7c2f8334cdc043fb83005a92261c1cf1",
    "levelx_lanelet_map_producer": "c903563ae8853562c8862685afc394fde22e59b0defe8f262f0b08489527427d",
    "shared_scene_helpers": "68d659335b16475d10997ee830138a44a95c12af8353a4d556986f2d3f264b87",
    "shared_lanelet_geometry_helpers": "5e28d329d81a29e6355a194c204eca0e4f8d16f5f40de48c5b8c8b9da1729352",
    "configuration": "374a435783cb1739fc4ca6ac93594222be36c93e38efa252d3e3f7f3eef7f9ef",
    "binary_wrapper": "48838bd3d71165113e6d9fb286f30826b635fba3622ad258556b598e7205b439",
    "behaviorbench_writer": "501cb109cb63b18a17cbe3cebcdddf203a115983544e79111a545bbe13066c5f",
    "behaviorbench_reader": "b45ca756d6534c0e5ac315831142eb2b0345a4f16546c5380784cfdc8c952f65",
}
PRODUCER_PATHS = {
    "levelx_converter": PROJECT / "src/geotransfer_gap/conversion/levelx_pipeline_v1.py",
    "levelx_source_adapter": PROJECT / "src/geotransfer_gap/sources/levelx.py",
    "source_interpolator": PROJECT / "src/geotransfer_gap/sources/ind.py",
    "levelx_lanelet_map_producer": PROJECT / "src/geotransfer_gap/maps/levelx_lanelet_v1.py",
    "shared_scene_helpers": PROJECT / "src/geotransfer_gap/conversion/pipeline.py",
    "shared_lanelet_geometry_helpers": PROJECT / "src/geotransfer_gap/maps/lanelet.py",
    "configuration": PROJECT / "src/geotransfer_gap/config.py",
    "binary_wrapper": PROJECT / "src/geotransfer_gap/conversion/binary.py",
    "behaviorbench_writer": MAIN_PROJECT.parent / "behavior-bench/pufferlib/ocean/drive/drive.py",
    "behaviorbench_reader": MAIN_PROJECT.parent / "behavior-bench/pufferlib/prediction/binary_reader.py",
}
VALIDATION_PRODUCER_MAPPING = {
    "converter": "levelx_converter",
    "source_adapter": "levelx_source_adapter",
    "source_interpolator": "source_interpolator",
    "lanelet_map_producer": "levelx_lanelet_map_producer",
    "binary_wrapper": "binary_wrapper",
    "behaviorbench_writer": "behaviorbench_writer",
    "behaviorbench_reader": "behaviorbench_reader",
}


class PreflightError(ValueError):
    """A frozen source batch failed a required identity or integrity check."""


class BatchIntegrityError(PreflightError):
    """Stop the batch because source/output identity or producer integrity broke."""


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def producer_fingerprints_sha256(receipt: dict[str, dict[str, str]]) -> str:
    """Hash names and code identities only; omit machine-specific absolute paths."""
    return canonical_sha256({name: row["sha256"] for name, row in sorted(receipt.items())
                             if name != "batch_executor_v2"})


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise PreflightError(f"expected a JSON object: {path}")
    return value


def require_digest(path: Path, expected: str, label: str) -> str:
    if not path.is_file():
        raise PreflightError(f"{label} is missing: {path}")
    actual = digest(path)
    if actual != expected:
        raise PreflightError(f"{label} SHA-256 mismatch: {path}")
    return actual


def resolve_input_path(value: str, base: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path.resolve()
    repo_relative = (MAIN_PROJECT / path).resolve()
    if repo_relative.exists():
        return repo_relative
    return (base / path).resolve()


def _track_row_count_policy(dataset: str, manifest_sha256: str,
                            protocol_sha256: str | None) -> dict[str, Any]:
    """Keep legacy row caps unless this is the exact accepted exiD v4 packet."""
    claims_v4 = (
        manifest_sha256 == EXID_V4_MANIFEST_SHA256
        or protocol_sha256 == EXID_V4_PROTOCOL_SHA256
    )
    if not claims_v4:
        return {
            "contract": "existing_dataset_row_caps",
            "per_recording": MAX_TRACK_ROWS_PER_RECORDING,
            "total": MAX_TRACK_ROWS_TOTAL,
        }
    if (
        dataset != "exid"
        or manifest_sha256 != EXID_V4_MANIFEST_SHA256
        or protocol_sha256 != EXID_V4_PROTOCOL_SHA256
    ):
        raise PreflightError(
            "expanded exiD row caps require the exact v4 manifest and protocol hashes"
        )
    return {
        "contract": "exid_w5a_v4_exact_manifest_protocol",
        "manifest_sha256": EXID_V4_MANIFEST_SHA256,
        "protocol_sha256": EXID_V4_PROTOCOL_SHA256,
        "per_recording": EXID_V4_MAX_TRACK_ROWS_PER_RECORDING,
        "total": EXID_V4_MAX_TRACK_ROWS_TOTAL,
    }


def _validate_exid_v4_row_count_pins(
    protocol_pin: dict[str, Any], manifest_pin: dict[str, Any],
) -> dict[str, Any]:
    """Validate the protocol and manifest's distinct schemas for one row receipt."""
    shared = {
        "path": "runs/geographic_failure_multidataset/exid_batch_v2_preflight/selected_row_counts.json",
        "sha256": EXID_V4_ROW_COUNT_PREFLIGHT_SHA256,
        "selected_count": 21,
    }
    protocol_expected = {
        **shared,
        "track_csv_total_logical_rows": 6_760_945,
        "max_track_csv_logical_rows": 924_938,
        "csv_record_and_physical_line_counts_all_match": True,
    }
    manifest_expected = {
        **shared,
        "total_logical_rows": 6_760_945,
        "max_rows_per_recording": 924_938,
    }
    if any(protocol_pin.get(key) != value for key, value in protocol_expected.items()):
        raise PreflightError("exiD v4 protocol no longer pins the reviewed structural row-count receipt")
    if any(manifest_pin.get(key) != value for key, value in manifest_expected.items()):
        raise PreflightError("exiD v4 manifest does not bind the protocol's structural row-count receipt")
    return {
        "path": shared["path"],
        "sha256": shared["sha256"],
        "selected_count": shared["selected_count"],
        "total_logical_rows": manifest_expected["total_logical_rows"],
        "max_rows_per_recording": manifest_expected["max_rows_per_recording"],
    }


def _bind_exid_v4_row_budget(
    manifest: dict[str, Any], manifest_path: Path, protocol_path: Path,
    row_count_policy: dict[str, Any],
) -> dict[str, Any]:
    """Validate v4's signed resource declaration and its structural row receipt."""
    if row_count_policy.get("contract") != "exid_w5a_v4_exact_manifest_protocol":
        return row_count_policy
    expected_manifest_path = (MAIN_PROJECT / EXID_V4_MANIFEST_RELATIVE_PATH).resolve()
    expected_protocol_path = (MAIN_PROJECT / EXID_V4_PROTOCOL_RELATIVE_PATH).resolve()
    if manifest_path.resolve() != expected_manifest_path:
        raise PreflightError("exiD v4 row caps are only available for the frozen manifest path")
    if protocol_path.resolve() != expected_protocol_path:
        raise PreflightError("exiD v4 row caps are only available for the frozen protocol path")
    if digest(protocol_path) != EXID_V4_PROTOCOL_SHA256:
        raise PreflightError("exiD v4 source protocol hash changed")

    protocol = read_json(protocol_path)
    budget = protocol.get("resource_budget", {})
    expected_values = {
        "max_track_csv_bytes_per_recording": MAX_TRACK_CSV_BYTES_PER_RECORDING,
        "max_track_csv_bytes_total": MAX_TRACK_CSV_BYTES_TOTAL,
        "max_track_rows_per_recording": EXID_V4_MAX_TRACK_ROWS_PER_RECORDING,
        "max_track_rows_total": EXID_V4_MAX_TRACK_ROWS_TOTAL,
    }
    if any(budget.get(key) != value for key, value in expected_values.items()):
        raise PreflightError("exiD v4 protocol resource limits differ from the reviewed budget")
    if budget.get("no_native_or_model_execution") is not True:
        raise PreflightError("exiD v4 resource protocol does not preserve source-only scope")

    protocol_pin = manifest.get("protocol", {})
    if (
        manifest.get("schema") != "geotransfer-gap-w5a-exid-candidate-manifest-v1"
        or manifest.get("dataset_identity", {}).get("dataset") != "exid"
        or str(manifest.get("dataset_identity", {}).get("version")) != "2.1"
        or protocol_pin.get("path") != EXID_V4_PROTOCOL_RELATIVE_PATH.as_posix()
        or protocol_pin.get("sha256") != EXID_V4_PROTOCOL_SHA256
        or manifest.get("technical_status") != "not_run_source_only"
    ):
        raise PreflightError("exiD v4 manifest identity/protocol binding is invalid")
    selection = manifest.get("selection", {})
    if selection.get("source_scan_status") != "complete" or selection.get("no_outcome_reselection") is not True:
        raise PreflightError("exiD v4 selection is incomplete or outcome-dependent")

    expected_row_preflight = _validate_exid_v4_row_count_pins(
        budget.get("selected_row_count_preflight", {}),
        manifest.get("selected_row_count_preflight", {}),
    )
    row_preflight = budget["selected_row_count_preflight"]
    row_preflight_path = resolve_input_path(row_preflight["path"], manifest_path.parent)
    require_digest(row_preflight_path, EXID_V4_ROW_COUNT_PREFLIGHT_SHA256,
                   "exiD v4 selected row-count preflight")
    row_receipt = read_json(row_preflight_path)
    summary = row_receipt.get("summary", {})
    if (
        row_receipt.get("schema") != "geotransfer-gap-w5a-exid-selected-row-count-preflight-v1"
        or row_receipt.get("status") != "structural_row_count_only_no_candidate_discovery"
        or row_receipt.get("selected_count") != expected_row_preflight["selected_count"]
        or summary.get("track_csv_total_logical_rows") != expected_row_preflight["total_logical_rows"]
        or summary.get("max_track_csv_logical_rows") != expected_row_preflight["max_rows_per_recording"]
        or summary.get("csv_record_and_physical_line_counts_all_match") is not True
    ):
        raise PreflightError("exiD v4 selected row-count receipt failed its structural-only contract")
    return {
        **row_count_policy,
        "selected_row_count_preflight": {
            "path": str(row_preflight_path),
            "sha256": EXID_V4_ROW_COUNT_PREFLIGHT_SHA256,
            "selected_count": expected_row_preflight["selected_count"],
            "total_logical_rows": expected_row_preflight["total_logical_rows"],
            "max_rows_per_recording": expected_row_preflight["max_rows_per_recording"],
            "status": row_receipt["status"],
        },
    }


def verify_producers() -> dict[str, dict[str, str]]:
    receipt = {}
    for name, path in PRODUCER_PATHS.items():
        if not path.is_file():
            raise PreflightError(f"pinned producer is missing: {name}: {path}")
        actual = digest(path)
        expected = LEVELX_V1_PRODUCERS[name]
        if actual != expected:
            raise PreflightError(
                f"pinned LevelX v1 dependency changed: {name} expected={expected} actual={actual}"
            )
        receipt[name] = {"path": str(path), "sha256": actual}
    helper = PROJECT / "src/geotransfer_gap/sources/levelx_task_selection.py"
    actual_helper = digest(helper)
    if actual_helper != W5_SELECTION_HELPER_SHA256:
        raise PreflightError("shared LevelX source identity/independence helper changed")
    receipt["source_identity_independence_helper"] = {
        "path": str(helper), "sha256": actual_helper
    }
    executable = shutil.which("cs2cs")
    if not executable:
        raise PreflightError("required LevelX map projection executable cs2cs is missing")
    executable_path = Path(executable).resolve()
    version_result = subprocess.run(
        [str(executable_path), "--version"], text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    version = next((line.strip() for line in version_result.stdout.splitlines() if line.strip()), "")
    if not version.startswith("Rel. "):
        raise PreflightError("could not identify the cs2cs/PROJ runtime used by LevelX maps")
    receipt["map_projection_runtime"] = {
        "path": str(executable_path), "sha256": digest(executable_path),
        "version_line": version,
    }
    executor_path = Path(__file__).resolve()
    receipt["batch_executor_v2"] = {
        "path": str(executor_path), "sha256": digest(executor_path),
        "protocol": EXECUTOR_PROTOCOL,
    }
    return receipt


def verify_executor_protocol_document() -> dict[str, str]:
    actual = require_digest(
        EXECUTOR_PROTOCOL_DOCUMENT, EXPECTED_EXECUTOR_PROTOCOL_SHA256,
        "v2 executor protocol document",
    )
    return {"path": str(EXECUTOR_PROTOCOL_DOCUMENT.resolve()), "sha256": actual}


def verify_validation_provenance(validation: dict[str, Any],
                                 preflight: dict[str, Any]) -> dict[str, Any]:
    """Bind the converter's public seven-key provenance to this preflight pin set."""
    if (validation.get("levelx_entrypoint_version") != "v1"
            or validation.get("levelx_entrypoint_module")
            != "geotransfer_gap.conversion.levelx_pipeline_v1"):
        raise BatchIntegrityError("validation does not identify the pinned LevelX v1 entry point")
    reported = validation.get("producer_fingerprints")
    if not isinstance(reported, dict) or set(reported) != set(VALIDATION_PRODUCER_MAPPING):
        raise BatchIntegrityError("validation producer fingerprints do not match the seven-key LevelX v1 contract")
    pinned = preflight.get("producer_fingerprints", {})
    for report_name, pin_name in VALIDATION_PRODUCER_MAPPING.items():
        actual = reported.get(report_name)
        expected = pinned.get(pin_name)
        if not isinstance(actual, dict) or not isinstance(expected, dict):
            raise BatchIntegrityError(f"validation producer pin is missing: {report_name}")
        if (actual.get("sha256") != expected.get("sha256")
                or Path(str(actual.get("path", ""))).resolve()
                != Path(str(expected.get("path", ""))).resolve()):
            raise BatchIntegrityError(f"validation producer fingerprint mismatch: {report_name}")
    return {
        "entrypoint_version": validation["levelx_entrypoint_version"],
        "entrypoint_module": validation["levelx_entrypoint_module"],
        "producer_fingerprints": {
            name: reported[name] for name in VALIDATION_PRODUCER_MAPPING
        },
    }


def verify_native_diagnostic_contract() -> dict[str, Any]:
    """Pin the already accepted CPU diagnostic without loading native code."""
    runner = MAIN_PROJECT / "runs/geographic_failure_multidataset/levelx_native_pilot/scripts/run_source_aligned_continue_v1.py"
    native_ini = MAIN_PROJECT / "runs/geographic_failure_multidataset/native_birth/evaluation_full_horizon.ini"
    evaluation_ini = MAIN_PROJECT.parent / "behavior-bench/pufferlib/config/evaluation.ini"
    runtime_binary = Path("/tmp/geotransfer_late_beedf8f1b0e9c490/binding.cpython-311-x86_64-linux-gnu.so")
    expected_files = {
        "runner": (runner, EXPECTED_NATIVE_DIAGNOSTIC_SHA256),
        "termination_only_ini": (native_ini, EXPECTED_NATIVE_INI_SHA256),
        "evaluation_ini": (evaluation_ini, EXPECTED_EVALUATION_INI_SHA256),
        "runtime_binary": (runtime_binary, EXPECTED_NATIVE_RUNTIME_BINARY_SHA256),
    }
    files = {}
    for name, (path, expected) in expected_files.items():
        files[name] = {"path": str(path), "sha256": require_digest(path, expected, name)}
    w4_src = MAIN_PROJECT / "runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src/geotransfer_gap/runtime"
    for name, rel in (("late_spawn_runtime", "late_spawn_runtime.py"),
                      ("runtime_session", "session.py"),
                      ("background_route_intent", "background_route_intent.py")):
        path = w4_src / rel
        files[name] = {"path": str(path),
                       "sha256": require_digest(path, W4_NATIVE_SOURCE_PINS[name], name)}
    commit = subprocess.check_output(
        ["git", "-C", str(MAIN_PROJECT.parent / "behavior-bench"), "rev-parse", "HEAD"],
        text=True,
    ).strip()
    if commit != EXPECTED_BEHAVIORBENCH_COMMIT:
        raise PreflightError("BehaviorBench checkout differs from the accepted W4 CPU diagnostic")
    version = subprocess.check_output(
        [str(PYTHON_BIN), "-c", "import sys,numpy; print(sys.version.split()[0]+' '+numpy.__version__)"],
        text=True,
    ).strip()
    if version != "3.11.18 1.26.4":
        raise PreflightError(f"pinned W4 CPU Python/NumPy environment changed: {version}")
    return {
        "status": "pinned_not_run",
        "runner_sha256": files["runner"]["sha256"],
        "profile": "continue_goal4",
        "goal_behavior": 4,
        "dynamics_model": "classic",
        "collision_behavior_ini": 2,
        "offroad_behavior_ini": 2,
        "collision_shrink_ini": 1.0,
        "observations": 91,
        "transitions": 90,
        "termination_mode_diagnostic_ini": 0,
        "original_evaluation_ini_termination_mode": 1,
        "runtime_source_digest_expected_by_runner": EXPECTED_NATIVE_RUNTIME_SOURCE,
        "runtime_binary_sha256": files["runtime_binary"]["sha256"],
        "behaviorbench_commit": commit,
        "python_numpy": version,
        "thread_caps": {"OMP_NUM_THREADS": 1, "MKL_NUM_THREADS": 1,
                        "OPENBLAS_NUM_THREADS": 1, "NUMEXPR_NUM_THREADS": 1,
                        "CUDA_VISIBLE_DEVICES": ""},
        "files": files,
        "known_unmeasured": ["standard native offroad validator", "pre-entry observation/reward parity", "traffic compatibility", "research admission"],
    }


def _path_from_pin(row: dict[str, Any], path_key: str, hash_key: str, base: Path) -> tuple[Path, str]:
    path = row.get(path_key)
    expected = row.get(hash_key)
    if not isinstance(path, str) or not isinstance(expected, str):
        raise PreflightError(f"missing source file pin: {path_key}/{hash_key}")
    return resolve_input_path(path, base), expected


def _exid_rows(manifest: dict[str, Any], batch: str) -> list[dict[str, Any]]:
    if manifest.get("schema") != "geotransfer-gap-w5a-exid-candidate-manifest-v1":
        raise PreflightError("unsupported exiD catalog schema")
    selection = manifest.get("selection")
    batches = selection.get("batches") if isinstance(selection, dict) else None
    if isinstance(batches, dict):
        rows = batches.get(batch)
    elif isinstance(batches, list):
        match = [item for item in batches if item.get("batch") == batch]
        rows = match[0].get("rows") if len(match) == 1 else None
    else:
        rows = None
    if not isinstance(rows, list):
        raise PreflightError(f"manifest has no ordered {batch} row list")
    return rows


def _round_rows(manifest: dict[str, Any], batch: str) -> list[dict[str, Any]]:
    if manifest.get("schema") != "geotransfer-gap-round-source-primary-batches-v1":
        raise PreflightError("unsupported rounD catalog schema")
    primaries = manifest.get("primaries")
    if not isinstance(primaries, list):
        raise PreflightError("rounD manifest has no primary row list")
    rows = [row for row in primaries if row.get("batch") == batch]
    if not rows:
        raise PreflightError(f"manifest has no ordered {batch} primary rows")
    return rows


def _normalized_exid(row: dict[str, Any], base: Path) -> dict[str, Any]:
    return {
        "candidate_id": row.get("candidate_id"),
        "identity_sha256": row.get("candidate_id"),
        "dataset": row.get("dataset"),
        "version": str(row.get("version")),
        "site": row.get("site"),
        "recording": row.get("recording"),
        "ego_id": row.get("ego_source_id"),
        "family": row.get("task_family"),
        "phase": row.get("task_phase"),
        "event_frame": row.get("event_source_frame"),
        "first_frame": row.get("first_source_frame"),
        "last_frame": row.get("last_source_frame"),
        "source_rate_hz": row.get("source_rate_hz"),
        "output_sample_count": row.get("output_sample_count"),
        "batch": row.get("batch"),
        "selection_rank": row.get("selection_rank"),
        "source_status": row.get("source_status"),
        "technical_status": row.get("technical_status"),
        "context_ids": row.get("full_source_moving_context_track_ids"),
        "tracks": _path_from_pin(row, "tracks_csv_path", "tracks_csv_sha256", base),
        "tracks_meta": _path_from_pin(row, "tracks_meta_csv_path", "tracks_meta_csv_sha256", base),
        "recording_meta": _path_from_pin(row, "recording_meta_csv_path", "recording_meta_csv_sha256", base),
        "lanelet": _path_from_pin(row, "lanelet2_map_path", "lanelet2_map_sha256", base),
        "opendrive": _path_from_pin(row, "opendrive_map_path", "opendrive_map_sha256", base),
        "site_map_preflight": _path_from_pin(row, "site_map_preflight_path", "site_map_preflight_sha256", base),
        "evidence": _path_from_pin(row, "candidate_evidence_path", "candidate_evidence_sha256", base),
        "protocol_sha256": row.get("source_protocol_sha256"),
        "independence_sha256": row.get("cohort_independence_receipt_sha256"),
        "raw_window_sha256": row.get("source_window_raw_sha256"),
        "raw_window_row_count": 226,
        "source_eligible": row.get("source_status") == "source_eligible_primary",
        "ego_source_mask": row.get("ego_source_mask"),
        "ego_source_mask_sha256": row.get("ego_source_mask_sha256"),
    }


def _normalized_round(row: dict[str, Any], base: Path) -> dict[str, Any]:
    required = {
        "dataset", "version", "site", "recording", "ego_track_id", "family",
        "first_frame", "last_frame", "identity_sha256", "batch", "source_status",
        "source_eligibility_status", "source_window_rows_sha256",
        "source_window_raw_row_count", "source_files", "source_phase_evidence",
        "full_source_context_track_ids", "batch_rank", "global_selection_order",
        "dataset_identity", "native_status", "conversion_status",
    }
    missing = sorted(required - set(row))
    if missing:
        raise PreflightError(
            "rounD W5 manifest adapter requires explicit finalized path/hash keys; "
            f"missing {missing}"
        )
    def relative(path: str) -> Path:
        return resolve_input_path(path, base)

    file_specs = row["source_files"]
    file_keys = {
        "tracks": "tracks_csv", "tracks_meta": "tracks_meta_csv",
        "recording_meta": "recording_meta_csv", "lanelet": "lanelet2_map",
        "opendrive": "opendrive_map",
    }
    if set(file_keys.values()) - set(file_specs):
        raise PreflightError("rounD source_files is missing one or more pinned inputs")
    for pin in file_specs.values():
        if not isinstance(pin, dict) or not isinstance(pin.get("path"), str) or not isinstance(pin.get("sha256"), str):
            raise PreflightError("rounD source file pins must contain path and sha256")
    return {
        "candidate_id": row["identity_sha256"],
        "identity_sha256": row["identity_sha256"],
        "dataset": row["dataset"],
        "version": str(row["version"]),
        "site": row["site"],
        "recording": row["recording"],
        "ego_id": row["ego_track_id"],
        "family": row["family"],
        "phase": row.get("phase"),
        "event_frame": row.get("phase_event_frame"),
        "first_frame": row["first_frame"],
        "last_frame": row["last_frame"],
        "source_rate_hz": row.get("source_rate_hz", 25),
        "output_sample_count": row.get("output_sample_count", 91),
        "batch": row["batch"],
        "selection_rank": row["global_selection_order"],
        "source_status": row["source_status"],
        "source_eligibility_status": row["source_eligibility_status"],
        "native_status": row.get("native_status"),
        "conversion_status": row.get("conversion_status"),
        "technical_status": "not_run_source_only",
        "context_ids": row["full_source_context_track_ids"],
        "tracks": (relative(file_specs[file_keys["tracks"]]["path"]), file_specs[file_keys["tracks"]]["sha256"]),
        "tracks_meta": (relative(file_specs[file_keys["tracks_meta"]]["path"]), file_specs[file_keys["tracks_meta"]]["sha256"]),
        "recording_meta": (relative(file_specs[file_keys["recording_meta"]]["path"]), file_specs[file_keys["recording_meta"]]["sha256"]),
        "lanelet": (relative(file_specs[file_keys["lanelet"]]["path"]), file_specs[file_keys["lanelet"]]["sha256"]),
        "opendrive": (relative(file_specs[file_keys["opendrive"]]["path"]), file_specs[file_keys["opendrive"]]["sha256"]),
        "site_map_preflight": None,
        "evidence": None,
        "protocol_sha256": row.get("source_protocol_sha256"),
        "independence_sha256": row.get("independence_receipt_sha256"),
        "raw_window_sha256": row["source_window_rows_sha256"],
        "raw_window_row_count": row["source_window_raw_row_count"],
        "source_eligible": row["source_eligibility_status"] == "eligible_source_only",
        "batch_rank": int(row["batch_rank"]),
        "source_phase_evidence": row["source_phase_evidence"],
        "dataset_identity": row["dataset_identity"],
    }


def normalize_batch(manifest: dict[str, Any], dataset: str, batch: str,
                    manifest_dir: Path | None = None) -> list[dict[str, Any]]:
    base = (manifest_dir or Path.cwd()).resolve()
    if dataset == "exid":
        rows = [_normalized_exid(row, base) for row in _exid_rows(manifest, batch)]
        expected_version = "2.1"
    elif dataset == "round":
        rows = [_normalized_round(row, base) for row in _round_rows(manifest, batch)]
        expected_version = "1.1"
    else:
        raise PreflightError(f"unsupported dataset: {dataset}")
    if len(rows) != 12:
        raise PreflightError(f"expected exactly 12 frozen primary rows, found {len(rows)}")
    seen = set()
    previous_rank = 0
    prior_rows = []
    site_counts: dict[int, int] = {}
    recording_counts: dict[int, int] = {}
    for rank, row in enumerate(rows, 1):
        if row["dataset"] != dataset or row["version"] != expected_version:
            raise PreflightError(f"row {rank} dataset/version mismatch")
        if row["batch"] != batch:
            raise PreflightError(f"row {rank} belongs to {row['batch']!r}, not {batch!r}")
        is_primary = row.get("source_eligible", row["source_status"] == "source_eligible_primary")
        if not is_primary:
            raise PreflightError(f"row {rank} is not an eligible source primary")
        if row["technical_status"] != "not_run_source_only":
            raise PreflightError(f"row {rank} already has technical execution status")
        if dataset == "round" and (row.get("source_status") != "preregistered_source_candidate_only"
                                   or row.get("native_status") != "not_run"
                                   or row.get("conversion_status") != "not_run"):
            raise PreflightError(f"rounD row {rank} is not source-only/unexecuted")
        if dataset == "round" and int(row["batch_rank"]) != rank:
            raise PreflightError("rounD rows are not in frozen batch_rank order")
        candidate_id = row["candidate_id"]
        if not isinstance(candidate_id, str) or len(candidate_id) != 64:
            raise PreflightError(f"row {rank} has malformed candidate SHA-256")
        if candidate_id in seen:
            raise PreflightError(f"duplicate candidate identity at row {rank}")
        identity = {
            "dataset": row["dataset"], "version": row["version"],
            "site": row["site"], "recording": row["recording"],
            "ego_track_id": row["ego_id"], "family": row["family"],
            "first_frame": row["first_frame"], "last_frame": row["last_frame"],
        }
        actual_identity_sha = source_window_identity_sha256(identity)
        if actual_identity_sha != row.get("identity_sha256", candidate_id):
            raise PreflightError(f"row {rank} canonical candidate identity hash mismatch")
        dataset_identity = row.get("dataset_identity")
        if dataset_identity is not None and dataset == "round":
            if (dataset_identity.get("dataset") != dataset or
                    str(dataset_identity.get("version")) != expected_version):
                raise PreflightError(f"row {rank} dataset release identity mismatch")
        elif dataset_identity is not None:
            try:
                nested_sha = source_window_identity_sha256(dataset_identity)
            except (KeyError, TypeError, ValueError) as exc:
                raise PreflightError(f"row {rank} dataset_identity is incomplete: {exc}") from exc
            if nested_sha != actual_identity_sha:
                raise PreflightError(f"row {rank} nested dataset identity disagrees with row identity")
        seen.add(candidate_id)
        if row["selection_rank"] is not None:
            numeric_rank = int(row["selection_rank"])
            if numeric_rank <= previous_rank:
                raise PreflightError("batch rows are not in frozen ascending selection order")
            previous_rank = numeric_rank
        first, last = int(row["first_frame"]), int(row["last_frame"])
        rec = int(row["recording"])
        site = int(row["site"])
        site_counts[site] = site_counts.get(site, 0) + 1
        recording_counts[rec] = recording_counts.get(rec, 0) + 1
        if dataset == "exid" and (site_counts[site] > 4 or recording_counts[rec] > 2):
            raise PreflightError("exiD batch exceeds the frozen site/recording distribution cap")
        if int(row["last_frame"]) - int(row["first_frame"]) != 225:
            raise PreflightError(f"row {rank} is not the frozen 226-frame inclusive phase")
        if row["source_rate_hz"] != 25 or row["output_sample_count"] != 91:
            raise PreflightError(f"row {rank} has unsupported source/sampling rate")
        ids = row["context_ids"]
        if not isinstance(ids, list):
            raise PreflightError(f"row {rank} lacks its complete source context ID list")
        if len(set(map(int, ids))) != len(ids):
            raise PreflightError(f"row {rank} source context IDs contain duplicates")
        if dataset == "exid":
            mask = row.get("ego_source_mask")
            if not isinstance(mask, list) or len(mask) != 91 or any(int(x) != 1 for x in mask):
                raise PreflightError(f"exiD row {rank} ego source mask is not 91/91 valid")
            mask_digest = source_mask_sha256(mask)
            if mask_digest != row.get("ego_source_mask_sha256"):
                raise PreflightError(f"exiD row {rank} ego source mask digest mismatch")
        identity["full_source_context_track_ids"] = ids
        conflicts = independence_conflicts(identity, prior_rows)
        if conflicts:
            raise PreflightError(f"row {rank} violates source independence: {conflicts[0]}")
        identity["ego_track_id"] = int(row["ego_id"])
        prior_rows.append(identity)
        if not row["raw_window_sha256"]:
            raise PreflightError(f"row {rank} missing source-window hash")
        if dataset == "exid" and int(row["raw_window_row_count"]) != 226:
            raise PreflightError(f"row {rank} source-window ego row count is not 226")
        if dataset == "round" and int(row["raw_window_row_count"]) < 226:
            raise PreflightError(f"row {rank} source-window row count is smaller than its 226 ego frames")
    return rows


class _HashingTextLines:
    """Decode a CSV stream while hashing its exact original bytes."""

    def __init__(self, stream):
        self.stream = stream
        self.hasher = hashlib.sha256()
        self.first_line = True

    def __iter__(self):
        for raw in self.stream:
            self.hasher.update(raw)
            line = raw.decode("utf-8-sig" if self.first_line else "utf-8")
            self.first_line = False
            yield line


def _verify_tracks_and_raw_windows(
    rows: list[dict[str, Any]],
    max_rows_per_recording: int = MAX_TRACK_ROWS_PER_RECORDING,
    max_rows_total: int = MAX_TRACK_ROWS_TOTAL,
) -> list[dict[str, Any]]:
    by_path: dict[str, list[dict[str, Any]]] = {}
    expected_hash: dict[str, str] = {}
    for row in rows:
        path, sha = row["tracks"]
        key = str(path)
        if key in expected_hash and expected_hash[key] != sha:
            raise PreflightError(f"same tracks CSV has conflicting pinned hashes: {path}")
        expected_hash[key] = sha
        by_path.setdefault(key, []).append(row)
    checked = []
    total_bytes = 0
    total_rows = 0
    for key, grouped in by_path.items():
        path = Path(key)
        byte_count = path.stat().st_size
        total_bytes += byte_count
        if byte_count > MAX_TRACK_CSV_BYTES_PER_RECORDING:
            raise PreflightError(f"tracks CSV exceeds per-recording byte cap: {path}")
        if total_bytes > MAX_TRACK_CSV_BYTES_TOTAL:
            raise PreflightError("selected unique tracks CSVs exceed total byte cap")
        selected = {int(row["ego_id"]): row for row in grouped}
        raw_rows: dict[str, list[dict[str, str]]] = {row["candidate_id"]: [] for row in grouped}
        ego_rows: dict[str, list[dict[str, str]]] = {row["candidate_id"]: [] for row in grouped}
        round_dataset = grouped[0]["dataset"] == "round"
        csv_data_rows = 0
        with path.open("rb") as stream:
            line_source = _HashingTextLines(stream)
            reader = csv.DictReader(line_source)
            if not reader.fieldnames or not {"trackId", "frame"}.issubset(reader.fieldnames):
                raise PreflightError(f"tracks CSV lacks trackId/frame columns: {path}")
            for source_row in reader:
                csv_data_rows += 1
                if csv_data_rows > max_rows_per_recording:
                    raise PreflightError(f"tracks CSV exceeds per-recording row cap: {path}")
                try:
                    actor = int(source_row["trackId"])
                    frame = int(source_row["frame"])
                except (TypeError, ValueError):
                    continue
                if round_dataset:
                    for row in grouped:
                        if int(row["first_frame"]) <= frame <= int(row["last_frame"]):
                            raw_rows[row["candidate_id"]].append(source_row)
                            if actor == int(row["ego_id"]):
                                ego_rows[row["candidate_id"]].append(source_row)
                else:
                    row = selected.get(actor)
                    if row and int(row["first_frame"]) <= frame <= int(row["last_frame"]):
                        raw_rows[row["candidate_id"]].append(source_row)
                        ego_rows[row["candidate_id"]].append(source_row)
        actual_sha = line_source.hasher.hexdigest()
        total_rows += csv_data_rows
        if total_rows > max_rows_total:
            raise PreflightError("selected tracks CSVs exceed total row cap")
        if actual_sha != expected_hash[key]:
            raise PreflightError(f"tracks CSV SHA-256 mismatch: {path}")
        for row in grouped:
            candidate_rows = raw_rows[row["candidate_id"]]
            candidate_ego_rows = ego_rows[row["candidate_id"]]
            first, last = int(row["first_frame"]), int(row["last_frame"])
            actual_frames = [int(item["frame"]) for item in candidate_ego_rows]
            if actual_frames != list(range(first, last + 1)):
                raise PreflightError(f"candidate {row['candidate_id']} raw ego window has a duplicate or missing frame")
            identity = {
                "dataset": row["dataset"], "version": row["version"],
                "site": row["site"], "recording": row["recording"],
                "ego_track_id": row["ego_id"], "family": row["family"],
                "first_frame": row["first_frame"], "last_frame": row["last_frame"],
            }
            hash_rows = candidate_rows if round_dataset else candidate_ego_rows
            actual_window_sha = source_window_rows_sha256(identity, hash_rows)
            if actual_window_sha != row["raw_window_sha256"]:
                raise PreflightError(f"candidate {row['candidate_id']} raw source-window hash mismatch")
            if len(hash_rows) != int(row["raw_window_row_count"]):
                raise PreflightError(f"candidate {row['candidate_id']} raw source-window row count mismatch")
        checked.append({"path": key, "sha256": actual_sha,
                        "candidate_windows_verified": len(grouped),
                        "file_bytes": byte_count, "csv_data_rows": csv_data_rows})
    return checked


def _verify_recording_and_map_bindings(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, int]] = set()
    receipt = []
    for row in rows:
        rec = int(row["recording"])
        marker = (row["dataset"], rec)
        if marker in seen:
            continue
        seen.add(marker)
        tracks_path = row["tracks"][0]
        dataset_root = tracks_path.parent.parent
        source_root = dataset_root.parent
        adapter = LevelXSource(row["dataset"], source_root)
        expected_tracks = adapter._data_path(rec, "tracks").resolve()
        expected_tracks_meta = adapter._data_path(rec, "tracksMeta").resolve()
        expected_recording_meta = adapter._data_path(rec, "recordingMeta").resolve()
        for name, expected in (("tracks", expected_tracks),
                               ("tracks_meta", expected_tracks_meta),
                               ("recording_meta", expected_recording_meta)):
            if row[name][0] != expected:
                raise PreflightError(f"recording {rec} {name} path does not match LevelXSource identity")
        with row["recording_meta"][0].open(newline="") as stream:
            recording_rows = list(csv.DictReader(stream))
        if len(recording_rows) != 1:
            raise PreflightError(f"recording metadata is not one row: {row['recording_meta'][0]}")
        meta = recording_rows[0]
        if int(meta["locationId"]) != int(row["site"]):
            raise PreflightError(f"recording {rec} site differs from frozen source identity")
        if float(meta["frameRate"]) != 25.0:
            raise PreflightError(f"recording {rec} is not pinned at 25 Hz")
        expected_lanelet, expected_opendrive = adapter.map_paths(meta, rec)
        if row["lanelet"][0] != expected_lanelet.resolve() or row["opendrive"][0] != expected_opendrive.resolve():
            raise PreflightError(f"recording {rec} map paths do not match LevelXSource site identity")
        receipt.append({"dataset": row["dataset"], "version": row["version"],
                        "recording": rec, "site": int(row["site"]),
                        "source_frame_rate_hz": 25,
                        "tracks_path": str(expected_tracks),
                        "recording_meta_path": str(expected_recording_meta),
                        "lanelet_path": str(expected_lanelet.resolve()),
                        "opendrive_path": str(expected_opendrive.resolve())})
    return receipt


def source_root_from_track_path(path: Path, dataset: str) -> Path:
    """Derive LevelXSource's source_root from the release/data/recording shape."""
    path = path.resolve()
    expected_folder = {"exid": "exiD-dataset-v2.1", "round": "round-dataset-v1.1"}.get(dataset)
    if expected_folder is None:
        raise PreflightError(f"unsupported LevelX dataset path: {dataset}")
    if path.parent.name != "data" or path.parent.parent.name != expected_folder:
        raise PreflightError(f"tracks path is outside the pinned LevelX release/data layout: {path}")
    if not path.name.endswith("_tracks.csv"):
        raise PreflightError(f"tracks path has an unexpected filename: {path}")
    return path.parent.parent.parent.resolve()


def _manifest_pin(value: Any, base: Path, name: str) -> tuple[Path, str] | None:
    if isinstance(value, dict) and isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
        return resolve_input_path(value["path"], base), value["sha256"]
    if isinstance(value, dict) and isinstance(value.get("receipt_path"), str) and isinstance(value.get("sha256"), str):
        return resolve_input_path(value["receipt_path"], base), value["sha256"]
    return None


def verify_batch_files(
    rows: list[dict[str, Any]], protocol_path: Path, expected_protocol_sha: str | None,
    sidecars: list[tuple[str, Path, str]] | None = None,
    row_count_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    protocol_digest = digest(protocol_path)
    if expected_protocol_sha and protocol_digest != expected_protocol_sha:
        raise PreflightError("catalog protocol receipt hash mismatch")
    row_count_policy = row_count_policy or {
        "contract": "existing_dataset_row_caps",
        "per_recording": MAX_TRACK_ROWS_PER_RECORDING,
        "total": MAX_TRACK_ROWS_TOTAL,
    }
    checks = []
    source_paths: dict[str, tuple[Path, str, str]] = {}
    for row in rows:
        for name in ("tracks", "tracks_meta", "recording_meta", "lanelet", "opendrive", "site_map_preflight", "evidence"):
            if row[name] is None:
                continue
            path, expected = row[name]
            key = str(path)
            prior = source_paths.get(key)
            if prior and prior[1] != expected:
                raise PreflightError(f"same source path has conflicting pinned hashes: {path}")
            source_paths[key] = (path, expected, name)
    track_checks = _verify_tracks_and_raw_windows(
        rows,
        max_rows_per_recording=int(row_count_policy["per_recording"]),
        max_rows_total=int(row_count_policy["total"]),
    )
    for path, expected, name in source_paths.values():
        if name == "tracks":
            continue
        checks.append({"path": str(path), "role": name, "sha256": require_digest(path, expected, name)})
    checks.extend({"path": row["path"], "role": "tracks", "sha256": row["sha256"]} for row in track_checks)
    if any(row["protocol_sha256"] and row["protocol_sha256"] != protocol_digest for row in rows):
        raise PreflightError("a row protocol hash differs from the supplied frozen protocol")
    for name, path, expected in sidecars or []:
        checks.append({"path": str(path), "role": name,
                       "sha256": require_digest(path, expected, name)})
    row_preflight = row_count_policy.get("selected_row_count_preflight")
    if row_preflight:
        checks.append({"path": row_preflight["path"], "role": "exid_v4_selected_row_count_preflight",
                       "sha256": require_digest(Path(row_preflight["path"]), row_preflight["sha256"],
                                                "exiD v4 selected row-count preflight")})
    return {"protocol_path": str(protocol_path), "protocol_sha256": protocol_digest,
            "track_row_count_policy": row_count_policy,
            "unique_source_and_evidence_files_checked": len(checks), "files": checks}


def gate_receipts(acceptance_path: Path | None, launch_path: Path | None,
                  manifest_sha256: str, protocol_sha256: str, dataset: str, batch: str,
                  candidate_ids: list[str], scan_receipt_sha256: str | None = None,
                  scratch_limit: int | None = None,
                  executor_sha256: str | None = None,
                  producer_fingerprints_sha256: str | None = None,
                  executor_protocol_sha256: str | None = None,
                  source_preflight_sha256: str | None = None) -> dict[str, Any]:
    if scratch_limit is not None and not 1 <= int(scratch_limit) < len(candidate_ids):
        raise PreflightError("scratch limit must select a nonempty proper prefix of the frozen batch")
    selected_ids = candidate_ids if scratch_limit is None else candidate_ids[:int(scratch_limit)]
    scratch_scope = None if scratch_limit is None else {
        "kind": "ordered_prefix_source_conversion_scratch",
        "limit": int(scratch_limit),
        "candidate_ids": selected_ids,
        "full_frozen_order_retained": True,
        "native_execution": "not_authorized",
        "model_execution": "not_authorized",
    }
    state = {"cohort_acceptance": "not_supplied", "explicit_launch": "not_supplied",
             "may_execute": False, "executor_protocol": EXECUTOR_PROTOCOL,
             "scratch_scope": scratch_scope,
             "executor_protocol_sha256": executor_protocol_sha256,
             "source_preflight_sha256": source_preflight_sha256}
    if not executor_sha256 or not producer_fingerprints_sha256 or not executor_protocol_sha256 or not source_preflight_sha256:
        raise PreflightError("v2 execution requires executor, protocol, producer-set, and source-preflight fingerprints")
    if acceptance_path:
        acceptance = read_json(acceptance_path)
        if acceptance.get("status") != "accepted" or acceptance.get("manifest_sha256") != manifest_sha256:
            raise PreflightError("cohort acceptance does not accept this exact manifest")
        if not isinstance(acceptance.get("reviewer_id"), str) or not acceptance["reviewer_id"].strip():
            raise PreflightError("cohort acceptance must identify an independent reviewer")
        if acceptance.get("protocol_sha256") != protocol_sha256 or acceptance.get("dataset") != dataset or acceptance.get("batch") != batch:
            raise PreflightError("cohort acceptance protocol/dataset/batch mismatch")
        if scan_receipt_sha256 and acceptance.get("source_scan_receipt_sha256") != scan_receipt_sha256:
            raise PreflightError("cohort acceptance does not bind the exact source scan receipt")
        if acceptance.get("candidate_ids") != candidate_ids:
            raise PreflightError("cohort acceptance candidate order differs from frozen batch")
        if acceptance.get("executor_protocol") != EXECUTOR_PROTOCOL or acceptance.get("executor_sha256") != executor_sha256:
            raise PreflightError("cohort acceptance does not bind the v2 executable protocol")
        if acceptance.get("producer_fingerprints_sha256") != producer_fingerprints_sha256:
            raise PreflightError("cohort acceptance does not bind the LevelX v1 producer set")
        if acceptance.get("executor_protocol_sha256") != executor_protocol_sha256:
            raise PreflightError("cohort acceptance does not bind the v2 protocol document")
        if acceptance.get("source_preflight_sha256") != source_preflight_sha256:
            raise PreflightError("cohort acceptance does not bind the exact verified source preflight")
        if acceptance.get("scratch_scope") != scratch_scope:
            raise PreflightError("cohort acceptance scratch scope differs from the requested ordered prefix")
        state["cohort_acceptance"] = "accepted_exact_manifest_batch"
    if launch_path:
        launch = read_json(launch_path)
        if launch.get("status") != "authorized" or launch.get("manifest_sha256") != manifest_sha256:
            raise PreflightError("launch authorization does not authorize this exact manifest")
        if launch.get("stage_scope") != "source_conversion_only":
            raise PreflightError("this executor launch path is limited to source conversion")
        if launch.get("acceptance_sha256") != (digest(acceptance_path) if acceptance_path else None):
            raise PreflightError("launch receipt does not bind the supplied acceptance receipt")
        if launch.get("dataset") != dataset or launch.get("batch") != batch or launch.get("candidate_ids") != candidate_ids:
            raise PreflightError("launch authorization dataset/batch/candidate order mismatch")
        if launch.get("executor_protocol") != EXECUTOR_PROTOCOL or launch.get("executor_sha256") != executor_sha256:
            raise PreflightError("launch authorization does not bind the v2 executable protocol")
        if launch.get("producer_fingerprints_sha256") != producer_fingerprints_sha256:
            raise PreflightError("launch authorization does not bind the LevelX v1 producer set")
        if launch.get("executor_protocol_sha256") != executor_protocol_sha256:
            raise PreflightError("launch authorization does not bind the v2 protocol document")
        if launch.get("source_preflight_sha256") != source_preflight_sha256:
            raise PreflightError("launch authorization does not bind the exact verified source preflight")
        if launch.get("scratch_scope") != scratch_scope:
            raise PreflightError("launch scratch scope differs from the requested ordered prefix")
        if int(launch.get("worker_processes", 0)) != 1 or int(launch.get("numeric_threads", 0)) != 1:
            raise PreflightError("W5 batch launch must use one worker and one numeric thread")
        state["explicit_launch"] = "authorized_exact_manifest_batch"
        state["stage_scope"] = launch["stage_scope"]
    state["may_execute"] = state["cohort_acceptance"] == "accepted_exact_manifest_batch" and state["explicit_launch"] == "authorized_exact_manifest_batch"
    state["selected_candidate_ids"] = selected_ids
    return state


def status_ledger(row: dict[str, Any]) -> dict[str, Any]:
    def pin(pair):
        return None if pair is None else {"path": str(pair[0]), "sha256": pair[1]}

    return {
        "candidate_id": row["candidate_id"],
        "identity": {k: row[k] for k in ("dataset", "version", "site", "recording", "ego_id", "family", "phase", "first_frame", "last_frame")},
        "attempt_status": "not_started",
        "source_identity": "verified_source_only_manifest_and_file_pins",
        "trajectory_reconstruction": "not_run",
        "coordinate_and_map_registration": "not_run",
        "source_physical_consistency": "not_run",
        "directed_route_and_map_validity": "not_run",
        "binary_integrity": "not_run",
        "expert_source_replay": "not_run",
        "native_lifecycle_and_spawn": "not_run",
        "native_collision_offroad": "not_run",
        "traffic_compatibility": "not_assessed_fixed_expert_replay",
        "task_evidence_readiness": "not_assessed_source_evidence_only",
        "research_admission": "not_established",
        "evidence": {"source_window_sha256": row["raw_window_sha256"],
                     "moving_context_actor_ids": row["context_ids"],
                     "source_files": {name: pin(row[name]) for name in (
                         "tracks", "tracks_meta", "recording_meta", "lanelet", "opendrive",
                         "site_map_preflight", "evidence")},
                     "ego_source_mask_sha256": row.get("ego_source_mask_sha256"),
                     "source_phase_evidence": row.get("source_phase_evidence")},
    }


def _conversion_scene_files(candidate_root: Path) -> tuple[Path, Path, Path, Path]:
    testing = candidate_root / "testing"
    scenes = sorted(testing.glob("*.json"))
    scenes = [path for path in scenes if path.name != "validation.json"]
    if len(scenes) != 1:
        raise BatchIntegrityError(f"conversion must emit exactly one scene JSON, found {len(scenes)}")
    binary = testing / "map_000000.bin"
    validation = testing / "validation.json"
    manifest = testing / "manifest.csv"
    if not binary.is_file() or not validation.is_file() or not manifest.is_file():
        raise BatchIntegrityError("conversion did not emit the expected binary, manifest, and validation receipt")
    return scenes[0], binary, validation, manifest


def _preserve_integrity_abort(output: Path, preflight: dict[str, Any], dataset: str,
                              batch: str, row: dict[str, Any], batch_rank: int,
                              attempt: dict[str, Any], attempts: list[dict[str, Any]],
                              planned_count: int, exc: Exception) -> None:
    attempt["attempt_status"] = "batch_hard_stop_integrity_mismatch_partial_preserved"
    attempt["integrity_error"] = str(exc)
    attempt["technical_pass"] = False
    attempt_path = output / "candidates" / f"{batch_rank:02d}_{row['candidate_id'][:16]}.attempt.json"
    attempt_path.write_text(json.dumps(attempt, indent=2, sort_keys=True) + "\n")
    attempts.append(attempt)
    abort = {
        "schema": OUTPUT_SCHEMA, "status": "batch_hard_stop_integrity_mismatch",
        "executor_protocol": EXECUTOR_PROTOCOL,
        "executor_sha256": preflight["executor_sha256"],
        "executor_protocol_sha256": preflight["executor_protocol_sha256"],
        "producer_fingerprints_sha256": preflight["producer_fingerprints_sha256"],
        "source_preflight_sha256": preflight["source_preflight_sha256"],
        "failed_candidate_id": row["candidate_id"], "batch_rank": batch_rank,
        "reason": str(exc), "partial_attempts_preserved": len(attempts),
        "remaining_candidates_not_started": planned_count - batch_rank,
        "technical_pass_count": 0, "native_execution": "not_run",
    }
    (output / "batch_abort.json").write_text(json.dumps(abort, indent=2, sort_keys=True) + "\n")
    partial_report = {
        "schema": OUTPUT_SCHEMA, "mode": "source_conversion_aborted_integrity",
        "executor_protocol": EXECUTOR_PROTOCOL,
        "executor_sha256": preflight["executor_sha256"],
        "executor_protocol_sha256": preflight["executor_protocol_sha256"],
        "producer_fingerprints_sha256": preflight["producer_fingerprints_sha256"],
        "source_preflight_sha256": preflight["source_preflight_sha256"],
        "manifest_sha256": preflight["manifest_sha256"],
        "dataset": dataset, "batch": batch,
        "attempt_count": len(attempts), "planned_primary_count": planned_count,
        "execution_scope": preflight.get("execution_scope"),
        "hard_stop": abort, "attempts": attempts,
        "technical_pass_count": 0, "native_execution": "not_run",
    }
    (output / "batch_report.json").write_text(json.dumps(partial_report, indent=2, sort_keys=True) + "\n")


def _build_native_binding_row(row: dict[str, Any], candidate_root: Path,
                              scene_path: Path, binary_path: Path,
                              validation_path: Path, manifest_path: Path) -> dict[str, Any]:
    from geotransfer_gap.conversion.binary import read_binary

    scene = read_json(scene_path)
    validation = read_json(validation_path)
    binary = read_binary(binary_path)
    if [int(obj["id"]) for obj in scene["objects"]] != [int(obj["id"]) for obj in binary["objects"]]:
        raise BatchIntegrityError("converted scene/binary actor IDs or ordering differ")
    if int(binary["sdc_track_index"]) != 0 or int(scene["objects"][0]["id"]) != int(row["ego_id"]):
        raise BatchIntegrityError("converted binary ego index/identity differs from frozen row")
    if validation.get("binary_sha256") != digest(binary_path):
        raise BatchIntegrityError("converter binary hash differs from the exact output file")
    adapter_context = validation["source_adapter"]
    if adapter_context.get("dataset_identity") != {"dataset": row["dataset"], "version": row["version"]}:
        raise BatchIntegrityError("converted source adapter release identity differs from frozen row")
    map_registration = adapter_context["map_registration"]
    source_files = {
        "tracks_csv": row["tracks"], "tracks_meta_csv": row["tracks_meta"],
        "recording_meta_csv": row["recording_meta"],
        "source_lanelet2": row["lanelet"], "source_opendrive": row["opendrive"],
    }
    expected_source_hashes = {
        "tracks_csv_sha256": row["tracks"][1],
        "tracks_meta_csv_sha256": row["tracks_meta"][1],
        "recording_meta_csv_sha256": row["recording_meta"][1],
    }
    for key, expected in expected_source_hashes.items():
        if adapter_context.get("source_files", {}).get(key) != expected:
            raise BatchIntegrityError(f"converted adapter source identity differs from manifest: {key}")
    for key, pair in (("lanelet2_path", row["lanelet"]),
                      ("opendrive_path", row["opendrive"])):
        if map_registration.get(key) != str(pair[0]) or map_registration.get(key.replace("path", "sha256")) != pair[1]:
            raise BatchIntegrityError(f"converted adapter map identity differs from manifest: {key}")
    actors = []
    for index, (obj, encoded) in enumerate(zip(scene["objects"], binary["objects"])):
        mask = [int(bool(value)) for value in obj["valid"]]
        dim = validation["source_dimensions"]["per_actor"]
        source_dim = next(item for item in dim if int(item["id"]) == int(obj["id"]))
        mask_identity_equal = mask == [int(bool(v)) for v in encoded["traj_valid"]]
        if not mask_identity_equal:
            raise BatchIntegrityError(f"converted JSON/BIN source mask differs for actor {obj['id']}")
        actors.append({
            "source_id": int(obj["id"]), "binary_index": index,
            "source_class": source_dim["source_class"],
            "source_dimensions_m": source_dim["source_dimensions_m"],
            "source_dimensions_supported": bool(source_dim["source_dimensions_supported"]),
            "dimension_imputed": bool(source_dim["dimension_imputed"]),
            "converted_dimensions_m": {"length": float(obj["length"]), "width": float(obj["width"])},
            "binary_dimensions_m": {"length": float(encoded["length"]), "width": float(encoded["width"])},
            "source_valid_sample_count": sum(mask),
            "source_mask_sha256": source_mask_sha256(mask),
            "mask_identity_equal": mask_identity_equal,
        })
    files = {name: {"path": str(path), "sha256": sha} for name, (path, sha) in source_files.items()}
    files.update({
        "scene_json": {"path": str(scene_path), "sha256": digest(scene_path)},
        "binary": {"path": str(binary_path), "sha256": digest(binary_path)},
        "validation_json": {"path": str(validation_path), "sha256": digest(validation_path)},
        "manifest_csv": {"path": str(manifest_path), "sha256": digest(manifest_path)},
    })
    ego = scene["objects"][0]
    source_map = {
        "lane_count": validation["lanes"],
        "directed_link_count": validation["lane_connections"],
        "origin_registration_delta_m": map_registration["opendrive_offset_delta_m"],
        "source_start_lane": validation["ego_start_lane"],
        "source_goal_lane_sample85": validation["ego_goal_lane"],
        "source_directed_path_reachable": validation["ego_goal_lane_reachable_by_successors"],
        "source_ego_box_contained_all_valid_samples": "not_measured_by_converter",
        "conversion_physical_counts": "not_measured_by_converter",
    }
    return {
        "actors": actors,
        "identity": {
            "dataset": row["dataset"], "version": row["version"],
            "recording": int(row["recording"]), "site": int(row["site"]),
            "ego_source_id": int(row["ego_id"]), "ego_binary_index": 0,
            "first_source_frame": int(row["first_frame"]),
            "scene_root": str(candidate_root), "source_task": row["family"],
        },
        "files": files,
        "source_map": source_map,
        "native_scope": ("included_if_launched" if validation.get("ego_goal_lane_reachable_by_successors")
                         else "excluded_converted_goal_route_unreachable"),
        "source_task_identity_sha256": row["identity_sha256"],
        "source_window_raw_sha256": row["raw_window_sha256"],
        "ego_source": {
            "position_samples": len(ego["position"]),
            "valid_samples": sum(bool(x) for x in ego["valid"]),
            "goal_sample": validation["ego_goal_sample"],
        },
    }


def convert_batch(args: argparse.Namespace) -> dict[str, Any]:
    if args.output.exists():
        raise PreflightError(f"refusing to overwrite or resume: {args.output}")
    preflight = preflight_manifest(args)
    gates = preflight["gates"]
    if not gates["may_execute"] or gates.get("stage_scope") != "source_conversion_only":
        raise PreflightError("source conversion requires independent cohort acceptance and explicit launch")
    manifest = read_json(args.manifest.resolve())
    frozen_rows = normalize_batch(manifest, args.dataset, args.batch, args.manifest.resolve().parent)
    execution_scope = preflight["execution_scope"]
    full_ids = [row["candidate_id"] for row in frozen_rows]
    selected_ids = execution_scope["selected_candidate_ids"]
    if execution_scope["full_frozen_candidate_ids"] != full_ids or selected_ids != full_ids[:len(selected_ids)]:
        raise PreflightError("preflight execution scope is not an ordered prefix of the frozen batch")
    rows = frozen_rows[:len(selected_ids)]
    source_root = args.source_root.resolve()
    if not source_root.is_dir():
        raise PreflightError(f"LevelX source root is missing: {source_root}")
    expected_roots = {source_root_from_track_path(row["tracks"][0], args.dataset) for row in rows}
    if expected_roots != {source_root}:
        raise PreflightError("explicit source root differs from the frozen per-recording track file pins")
    env = dict(os.environ)
    bench = MAIN_PROJECT.parent / "behavior-bench"
    env.update({
        "GEOTRANSFER_PROJECT": str(PROJECT),
        "GEOTRANSFER_SOURCE": str(source_root),
        "GEOTRANSFER_BENCH": str(bench),
        "PYTHONPATH": str(PROJECT / "src") + os.pathsep + str(bench),
        "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
        "PYTHONHASHSEED": "0", "CUDA_VISIBLE_DEVICES": "",
    })
    os.environ.update(env)
    if str(bench) not in sys.path:
        sys.path.insert(0, str(bench))
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "preflight.json").write_text(json.dumps(preflight, indent=2, sort_keys=True) + "\n")
    attempts = []
    native_binding_rows = []
    fixed_converter_flags = [
        "--goal-sample", "85", "--edge-mode", "all", "--late-mode", "runtime_spawn",
        "--static-crop-radius", "1000000", "--parked-as-static-expert",
        "--background-goal-mode", "continue", "--background-goal-min-distance", "5",
        "--emit-crosswalks",
    ]
    for batch_rank, row in enumerate(rows, 1):
        cell_name = f"{batch_rank:02d}_{row['candidate_id'][:16]}"
        candidate_root = args.output / "candidates" / cell_name
        candidate_root.parent.mkdir(exist_ok=True)
        command = [str(PYTHON_BIN), str(PROJECT / "src/geotransfer_gap/conversion/levelx_pipeline_v1.py"),
                   "--recording", str(row["recording"]), "--ego", str(row["ego_id"]),
                   "--first-frame", str(row["first_frame"]), "--levelx-dataset", args.dataset,
                   "--source-root", str(source_root), "--output-root", str(candidate_root),
                   *fixed_converter_flags]
        stdout_path = candidate_root.with_suffix(".stdout.log")
        stderr_path = candidate_root.with_suffix(".stderr.log")
        attempt = {
            "executor_protocol": EXECUTOR_PROTOCOL,
            "executor_sha256": preflight["executor_sha256"],
            "executor_protocol_sha256": preflight["executor_protocol_sha256"],
            "producer_fingerprints_sha256": preflight["producer_fingerprints_sha256"],
            "source_preflight_sha256": preflight["source_preflight_sha256"],
            "candidate_id": row["candidate_id"], "batch_rank": batch_rank,
            "identity": {k: row[k] for k in ("dataset", "version", "site", "recording", "ego_id", "family", "first_frame", "last_frame")},
            "command": command, "returncode": None,
            "attempt_status": "started", "technical_pass": False,
            "stage_status": {"source_identity": "verified", "trajectory_reconstruction": "not_run",
                             "coordinate_and_map_registration": "not_run", "source_physical_consistency": "not_run",
                             "directed_route_and_map_validity": "not_run", "binary_integrity": "not_run",
                             "expert_source_replay": "not_run", "native_lifecycle_and_spawn": "not_run",
                             "native_collision_offroad": "not_run", "traffic_compatibility": "not_assessed",
                             "task_evidence_readiness": "not_assessed", "research_admission": "not_established"},
        }
        (candidate_root.parent / f"{cell_name}.attempt.json").write_text(json.dumps(attempt, indent=2) + "\n")
        process = subprocess.run(command, cwd=PROJECT, env=env, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stdout_path.write_text(process.stdout)
        stderr_path.write_text(process.stderr)
        attempt["returncode"] = process.returncode
        attempt["stdout_path"] = str(stdout_path)
        attempt["stderr_path"] = str(stderr_path)
        if process.returncode != 0:
            attempt["attempt_status"] = "conversion_process_failed_partial_preserved"
            attempt["stage_status"]["trajectory_reconstruction"] = "failed"
        else:
            try:
                scene_path, binary_path, validation_path, manifest_path = _conversion_scene_files(candidate_root)
                validation = read_json(validation_path)
                producer_provenance = verify_validation_provenance(validation, preflight)
                scene = read_json(scene_path)
                expected_ids = {int(row["ego_id"]), *(int(x) for x in row["context_ids"])}
                actual_ids = {int(obj["id"]) for obj in scene["objects"]}
                if not expected_ids.issubset(actual_ids):
                    raise BatchIntegrityError("converted scene lost a source-pinned ego/context actor")
                if len(scene["objects"][0]["valid"]) != 91 or not all(scene["objects"][0]["valid"]):
                    raise BatchIntegrityError("converted ego does not retain all 91 source-aligned samples")
                if validation.get("binary_round_trip") != "passed":
                    raise BatchIntegrityError("existing converter binary round-trip did not pass")
                adapter = validation.get("source_adapter", {})
                source_dims = validation.get("source_dimensions", {})
                source_validity = validation.get("source_validity", {})
                attempt.update({
                    "attempt_status": "conversion_output_captured",
                    "stage_status": {
                        **attempt["stage_status"],
                        "trajectory_reconstruction": "passed_91_sample_ego_and_context_identity",
                        "coordinate_and_map_registration": "passed_converter_origin_registration",
                        "directed_route_and_map_validity": (
                            "converter_goal_sample85_reachable" if validation.get("ego_goal_lane_reachable_by_successors")
                            else "converter_goal_sample85_unreachable"
                        ),
                        "binary_integrity": "passed_converter_binary_round_trip",
                    },
                    "source_adapter": adapter,
                    "levelx_producer_provenance": producer_provenance,
                    "source_validity": source_validity,
                    "source_dimensions": source_dims,
                    "scene_actor_ids_in_binary_order": [int(obj["id"]) for obj in scene["objects"]],
                    "scene_json": {"path": str(scene_path), "sha256": digest(scene_path)},
                    "binary": {"path": str(binary_path), "sha256": digest(binary_path)},
                    "validation_json": {"path": str(validation_path), "sha256": digest(validation_path)},
                    "manifest_csv": {"path": str(manifest_path), "sha256": digest(manifest_path)},
                    "technical_pass": False,
                    "technical_pass_note": "conversion completion is not the full W5 technical gate",
                })
                if row.get("ego_source_mask_sha256") and source_validity.get("per_actor"):
                    ego_mask = next((entry for entry in source_validity["per_actor"]
                                     if int(entry["id"]) == int(row["ego_id"])), None)
                    if not ego_mask or ego_mask.get("mask_sha256") != row["ego_source_mask_sha256"]:
                        raise BatchIntegrityError("converted ego interpolation mask differs from frozen catalog")
                binding_row = _build_native_binding_row(row, candidate_root,
                                                        scene_path, binary_path, validation_path,
                                                        manifest_path)
                native_binding_rows.append(binding_row)
            except Exception as exc:
                _preserve_integrity_abort(args.output, preflight, args.dataset, args.batch,
                                          row, batch_rank, attempt, attempts, len(frozen_rows), exc)
                raise BatchIntegrityError(f"batch stopped after preserving partial artifacts: {exc}") from exc
        attempt_path = candidate_root.parent / f"{cell_name}.attempt.json"
        attempt_path.write_text(json.dumps(attempt, indent=2, sort_keys=True) + "\n")
        attempts.append(attempt)
    binding_path = args.output / "native_input_binding.json"
    binding = {
        "schema": "geotransfer-gap-w5-levelx-source-native-binding-v1",
        "executor_protocol": EXECUTOR_PROTOCOL,
        "executor_sha256": preflight["executor_sha256"],
        "executor_protocol_sha256": preflight["executor_protocol_sha256"],
        "producer_fingerprints_sha256": preflight["producer_fingerprints_sha256"],
        "source_preflight_sha256": preflight["source_preflight_sha256"],
        "purpose": "provenance-bound diagnostic input for later, separately authorized existing W4 GOAL_CONTINUE Expert replay",
        "manifest_sha256": preflight["manifest_sha256"],
        "protocol_sha256": preflight["input_integrity"]["protocol_sha256"],
        "dataset": args.dataset, "batch": args.batch,
        "windows": native_binding_rows,
        "not_run": True,
        "frozen_candidate_ids": full_ids,
        "selected_candidate_ids": selected_ids,
        "execution_scope": execution_scope,
    }
    binding_path.write_text(json.dumps(binding, indent=2, sort_keys=True) + "\n")
    report = {
        "schema": OUTPUT_SCHEMA, "mode": "source_conversion_only",
        "executor_protocol": EXECUTOR_PROTOCOL,
        "executor_sha256": preflight["executor_sha256"],
        "executor_protocol_sha256": preflight["executor_protocol_sha256"],
        "producer_fingerprints_sha256": preflight["producer_fingerprints_sha256"],
        "source_preflight_sha256": preflight["source_preflight_sha256"],
        "manifest_sha256": preflight["manifest_sha256"],
        "dataset": args.dataset, "batch": args.batch,
        "planned_primary_count": len(frozen_rows),
        "execution_count": len(rows),
        "execution_scope": execution_scope,
        "attempt_count": len(attempts),
        "completed_conversion_count": sum(a["attempt_status"] == "conversion_output_captured" for a in attempts),
        "failed_or_review_blocked_count": sum(a["attempt_status"] != "conversion_output_captured" for a in attempts),
        "technical_pass_count": 0,
        "technical_pass_interpretation": "none; source conversion only does not complete the W5 technical gate",
        "native_execution": "not_run",
        "native_binding": {"path": str(binding_path), "sha256": digest(binding_path),
                           "row_count": len(native_binding_rows)},
        "attempts": attempts,
    }
    (args.output / "batch_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def preflight_manifest(args: argparse.Namespace) -> dict[str, Any]:
    if args.output.exists():
        raise PreflightError(f"refusing to overwrite or resume: {args.output}")
    manifest_path = args.manifest.resolve()
    manifest = read_json(manifest_path)
    manifest_sha = digest(manifest_path)
    if args.dataset == "round" and manifest_sha != ROUND_MANIFEST_SHA256:
        raise PreflightError("rounD primary manifest differs from the frozen source scan")
    rows = normalize_batch(manifest, args.dataset, args.batch, manifest_path.parent)
    protocol_pin = _manifest_pin(manifest.get("protocol"), manifest_path.parent, "protocol")
    protocol_expected = (protocol_pin[1] if protocol_pin else manifest.get("protocol_sha256"))
    protocol_path = args.protocol.resolve()
    scan_receipt = None
    if args.dataset == "round" and protocol_pin is None:
        if protocol_path != ROUND_PROTOCOL_PATH.resolve():
            raise PreflightError("rounD protocol path differs from frozen W5r protocol")
        if digest(protocol_path) != ROUND_PROTOCOL_REPORT_SHA256:
            raise PreflightError("rounD W5r report protocol differs from the report-only correction hash")
        historical = subprocess.check_output(
            ["git", "-C", str(MAIN_PROJECT), "show",
             f"{ROUND_PROTOCOL_SCAN_COMMIT}:docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md"],
        )
        revised = subprocess.check_output(
            ["git", "-C", str(MAIN_PROJECT), "show",
             f"{ROUND_PROTOCOL_REPORT_COMMIT}:docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md"],
        )
        if hashlib.sha256(historical).hexdigest() != ROUND_PROTOCOL_SCAN_SHA256:
            raise PreflightError("rounD prelaunch protocol history hash mismatch")
        if hashlib.sha256(revised).hexdigest() != ROUND_PROTOCOL_REPORT_SHA256:
            raise PreflightError("rounD report-only protocol history hash mismatch")
        protocol_expected = ROUND_PROTOCOL_REPORT_SHA256
        scan_receipt = verify_round_scan_receipt(args, manifest, manifest_sha)
    if protocol_pin and protocol_pin[0] != protocol_path:
        raise PreflightError("supplied protocol path differs from manifest protocol pin")
    row_count_policy = _track_row_count_policy(args.dataset, manifest_sha, protocol_expected)
    row_count_policy = _bind_exid_v4_row_budget(
        manifest, manifest_path, protocol_path, row_count_policy
    )
    sidecars = []
    for name in ("source_census", "independence_receipt"):
        pin = _manifest_pin(manifest.get(name), manifest_path.parent, name)
        if pin:
            sidecars.append((name, pin[0], pin[1]))
    inventory_pin = None
    if args.dataset == "exid":
        census_obj = manifest.get("source_census", {})
        if isinstance(census_obj, dict) and isinstance(census_obj.get("inventory_path"), str) and isinstance(census_obj.get("inventory_sha256"), str):
            inventory_pin = (resolve_input_path(census_obj["inventory_path"], manifest_path.parent), census_obj["inventory_sha256"])
            sidecars.append(("recording_inventory", inventory_pin[0], inventory_pin[1]))
    if args.dataset == "exid" and len(sidecars) < 2:
        raise PreflightError("exiD manifest lacks pinned source census and independence receipts")
    independence_pin = next((expected for name, _path, expected in sidecars if name == "independence_receipt"), None)
    if independence_pin and any(row["independence_sha256"] != independence_pin for row in rows):
        raise PreflightError("row independence receipt hashes differ from the manifest-pinned receipt")
    if args.dataset == "round":
        selection = manifest.get("selection", {})
        helper_pin = selection.get("selection_helper", {})
        helper_path = Path(helper_pin.get("path", ""))
        if not helper_path.is_absolute():
            helper_path = MAIN_PROJECT / helper_path
        if helper_pin.get("sha256") != W5_SELECTION_HELPER_SHA256 or digest(helper_path.resolve()) != W5_SELECTION_HELPER_SHA256:
            raise PreflightError("rounD selection receipt does not pin the shared selection helper")
        if selection.get("independence_pass") is not True:
            raise PreflightError("rounD whole-cohort independence receipt did not pass")
        batch_counts = selection.get("primary_count_by_batch", {})
        if batch_counts.get("B1") != 12 or batch_counts.get("B2") != 12:
            raise PreflightError("rounD manifest does not freeze two complete 12-row primary batches")
        all_primaries = manifest.get("primaries", [])
        pair_checks = manifest.get("independence_pairs", [])
        expected_pairs = len(all_primaries) * (len(all_primaries) - 1) // 2
        if len(all_primaries) != 24 or len(pair_checks) != expected_pairs or expected_pairs != 276:
            raise PreflightError("rounD whole-cohort independence pair accounting is incomplete")
        ids = {row.get("identity_sha256") for row in all_primaries}
        pair_ids = set()
        for check in pair_checks:
            if check.get("conflicts"):
                raise PreflightError("rounD whole-cohort independence receipt contains a conflict")
            pair = frozenset((check.get("left_identity_sha256"), check.get("right_identity_sha256")))
            if len(pair) != 2 or not pair.issubset(ids) or pair in pair_ids:
                raise PreflightError("rounD pairwise independence receipt identity coverage is invalid")
            pair_ids.add(pair)
    file_receipt = verify_batch_files(
        rows, protocol_path, protocol_expected, sidecars, row_count_policy
    )
    producer_receipt = verify_producers()
    protocol_document_receipt = verify_executor_protocol_document()
    executor_sha = digest(Path(__file__).resolve())
    producer_set_sha = producer_fingerprints_sha256(producer_receipt)
    recording_bindings = _verify_recording_and_map_bindings(rows)
    native_contract = verify_native_diagnostic_contract()
    catalog_receipts = verify_exid_receipts(manifest, sidecars, protocol_expected) if args.dataset == "exid" else scan_receipt
    full_candidate_ids = [row["candidate_id"] for row in rows]
    scratch_limit = getattr(args, "scratch_limit", None)
    selected_candidate_ids = full_candidate_ids if scratch_limit is None else full_candidate_ids[:int(scratch_limit)]
    execution_scope = {
        "kind": "full_frozen_batch" if scratch_limit is None else "ordered_prefix_source_conversion_scratch",
        "full_frozen_candidate_ids": full_candidate_ids,
        "selected_candidate_ids": selected_candidate_ids,
        "scratch_limit": scratch_limit,
    }
    denominators = {
        "dataset_primary_count": len(rows),
        "batch_primary_count": len(rows),
        "sites": {str(site): sum(int(row["site"]) == site for row in rows)
                  for site in sorted({int(row["site"]) for row in rows})},
        "recordings": {str(recording): sum(int(row["recording"]) == recording for row in rows)
                       for recording in sorted({int(row["recording"]) for row in rows})},
        "families": {family: sum(row["family"] == family for row in rows)
                     for family in sorted({row["family"] for row in rows})},
    }
    source_preflight = {
        "schema": OUTPUT_SCHEMA,
        "executor_protocol": EXECUTOR_PROTOCOL,
        "executor_protocol_sha256": protocol_document_receipt["sha256"],
        "executor_protocol_document": protocol_document_receipt,
        "executor_sha256": executor_sha,
        "producer_fingerprints_sha256": producer_set_sha,
        "mode": "preflight_only",
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha,
        "dataset": args.dataset,
        "batch": args.batch,
        "planned_primary_count": len(rows),
        "execution_count": len(selected_candidate_ids),
        "execution_scope": execution_scope,
        "denominators": denominators,
        "input_integrity": file_receipt,
        "catalog_receipts": catalog_receipts,
        "recording_map_bindings": recording_bindings,
        "producer_fingerprints": producer_receipt,
        "native_diagnostic_contract": native_contract,
        "rows": [status_ledger(row) for row in rows],
    }
    source_preflight_sha = canonical_sha256(source_preflight)
    acceptance = gate_receipts(args.acceptance.resolve() if args.acceptance else None,
                               args.launch.resolve() if args.launch else None,
                               manifest_sha, file_receipt["protocol_sha256"], args.dataset,
                               args.batch, full_candidate_ids,
                               scan_receipt.get("sha256") if isinstance(scan_receipt, dict) else None,
                               scratch_limit, executor_sha, producer_set_sha,
                               protocol_document_receipt["sha256"], source_preflight_sha)
    return {
        **source_preflight,
        "source_preflight_sha256": source_preflight_sha,
        "gates": acceptance,
        "technical_pass_count": 0,
        "technical_pass_interpretation": "not_run; preflight success is not a technical pass",
    }


def verify_exid_receipts(manifest: dict[str, Any], sidecars: list[tuple[str, Path, str]], protocol_sha256: str) -> dict[str, Any]:
    pins = {name: path for name, path, _sha in sidecars}
    census = read_json(pins["source_census"])
    independence = read_json(pins["independence_receipt"])
    primaries = manifest.get("selection", {}).get("primaries", [])
    manifest_ids = [row.get("candidate_id") for row in primaries]
    receipt_rows = independence.get("primary_rows", [])
    receipt_ids = [row.get("candidate_id") for row in receipt_rows]
    if census.get("protocol_sha256") != protocol_sha256 or independence.get("protocol_sha256") != protocol_sha256:
        raise PreflightError("exiD source census or independence receipt has a different protocol hash")
    if independence.get("pass") is not True or independence.get("conflicting_pair_count") != 0:
        raise PreflightError("exiD whole-cohort independence receipt is not conflict-free")
    expected_pairs = len(primaries) * (len(primaries) - 1) // 2
    if independence.get("primary_count") != len(primaries) or independence.get("pair_count") != expected_pairs:
        raise PreflightError("exiD whole-cohort independence denominator is incomplete")
    if receipt_ids != manifest_ids:
        raise PreflightError("exiD independence primary IDs/order differ from the candidate manifest")
    census_obj = manifest.get("source_census", {})
    if census_obj.get("sha256") and census.get("schema") is None:
        raise PreflightError("exiD source census lacks its schema")
    return {
        "source_census": {"path": str(pins["source_census"]), "schema": census.get("schema"),
                           "source_scan_status": census.get("source_scan_status")},
        "independence": {"path": str(pins["independence_receipt"]),
                         "primary_count": len(primaries), "pair_count": expected_pairs,
                         "conflicting_pair_count": 0, "pass": True},
    }


def verify_round_scan_receipt(args: argparse.Namespace, manifest: dict[str, Any], manifest_sha256: str) -> dict[str, Any]:
    receipt_path = getattr(args, "scan_receipt", None)
    if receipt_path is None:
        raise PreflightError("rounD preflight requires its source scan run_receipt.json")
    receipt_path = receipt_path.resolve()
    receipt = read_json(receipt_path)
    if digest(receipt_path) != ROUND_SCAN_RECEIPT_SHA256:
        raise PreflightError("rounD source scan run receipt differs from the frozen W5r receipt")
    outputs = receipt.get("output_sha256", {})
    if outputs.get("primary_batches.json") != manifest_sha256:
        raise PreflightError("rounD source scan receipt does not bind this primary_batches.json")
    if receipt.get("selection_helper_sha256") != W5_SELECTION_HELPER_SHA256:
        raise PreflightError("rounD scan receipt does not pin the shared selection helper")
    identity = receipt.get("dataset_identity", {})
    if identity.get("dataset") != "round" or str(identity.get("version")) != "1.1":
        raise PreflightError("rounD scan receipt release identity mismatch")
    return {"path": str(receipt_path), "sha256": digest(receipt_path),
            "primary_batches_sha256": manifest_sha256,
            "selection_helper_sha256": receipt["selection_helper_sha256"],
            "project_commit": receipt.get("project_commit"),
            "project_worktree_dirty": receipt.get("project_worktree_dirty"),
            "source_scan_protocol_sha256": ROUND_PROTOCOL_SCAN_SHA256,
            "report_only_protocol_sha256": ROUND_PROTOCOL_REPORT_SHA256,
            "report_only_protocol_commit": ROUND_PROTOCOL_REPORT_COMMIT,
            "primary_order_or_outcome_reselection": "unchanged; protocol amendment is reserve-explanation only"}


def fixture_w4(args: argparse.Namespace) -> dict[str, Any]:
    if args.output.exists():
        raise PreflightError(f"refusing to overwrite or resume: {args.output}")
    binding_path = args.binding.resolve()
    if digest(binding_path) != W4_BINDING_SHA256:
        raise PreflightError("W4 binding does not match the accepted source receipt")
    binding = read_json(binding_path)
    windows = binding.get("windows", [])
    if len(windows) != 8:
        raise PreflightError(f"W4 fixture count changed: expected 8, found {len(windows)}")
    fixture_rows = []
    for row in windows:
        identity = row["identity"]
        for file_key in ("scene_json", "binary", "validation_json"):
            pin = row["files"][file_key]
            require_digest(Path(pin["path"]), pin["sha256"], f"W4 {file_key}")
        fixture_rows.append({
            "dataset": identity["dataset"], "version": identity["version"],
            "recording": identity["recording"], "site": identity["site"],
            "ego_source_id": identity["ego_source_id"],
            "first_source_frame": identity["first_source_frame"],
            "scene_json_sha256": row["files"]["scene_json"]["sha256"],
            "binary_sha256": row["files"]["binary"]["sha256"],
            "native_scope": row["native_scope"],
            "technical_outcome": "historical_fixture_only_not_a_W5_candidate",
        })
    return {"schema": OUTPUT_SCHEMA, "mode": "offline_w4_fixture_dry_run",
            "binding_path": str(binding_path), "binding_sha256": digest(binding_path),
            "fixture_count": len(fixture_rows), "producer_fingerprints": verify_producers(),
            "native_diagnostic_contract": verify_native_diagnostic_contract(),
            "rows": fixture_rows,
            "interpretation": "verifies W4 fixture binding/read paths only; no new conversion, model, or native process"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    batch = sub.add_parser("preflight", help="verify one frozen 12-row batch; never execute")
    batch.add_argument("--manifest", type=Path, required=True)
    batch.add_argument("--protocol", type=Path, required=True)
    batch.add_argument("--dataset", choices=("exid", "round"), required=True)
    batch.add_argument("--batch", choices=("B1", "B2"), required=True)
    batch.add_argument("--acceptance", type=Path)
    batch.add_argument("--launch", type=Path)
    batch.add_argument("--scan-receipt", type=Path)
    batch.add_argument("--scratch-limit", type=int,
                       help="authorize only the exact ordered prefix bound by v2 scratch receipts")
    batch.add_argument("--output", type=Path, required=True)
    convert = sub.add_parser("convert-source", help="run an accepted frozen batch through the pinned LevelX v1 converter only")
    convert.add_argument("--manifest", type=Path, required=True)
    convert.add_argument("--protocol", type=Path, required=True)
    convert.add_argument("--dataset", choices=("exid", "round"), required=True)
    convert.add_argument("--batch", choices=("B1", "B2"), required=True)
    convert.add_argument("--acceptance", type=Path, required=True)
    convert.add_argument("--launch", type=Path, required=True)
    convert.add_argument("--scan-receipt", type=Path)
    convert.add_argument("--scratch-limit", type=int,
                         help="authorize only the exact ordered prefix bound by v2 scratch receipts")
    convert.add_argument("--source-root", type=Path, required=True)
    convert.add_argument("--output", type=Path, required=True)
    fixture = sub.add_parser("dry-run-w4", help="check existing accepted W4 fixtures offline")
    fixture.add_argument("--binding", type=Path, default=MAIN_PROJECT / "runs/geographic_failure_multidataset/levelx_native_pilot/native_input_binding_v1.json")
    fixture.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.command == "convert-source":
        result = convert_batch(args)
        target = args.output / "batch_report.json"
    else:
        result = preflight_manifest(args) if args.command == "preflight" else fixture_w4(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.mkdir(parents=False, exist_ok=False)
        target = args.output / "preflight.json"
        target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(target), "sha256": digest(target),
                      "mode": result["mode"],
                      "rows": result.get("execution_count", result.get("planned_primary_count", result.get("attempt_count", result.get("fixture_count"))))}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PreflightError as exc:
        raise SystemExit(f"preflight rejected: {exc}")
