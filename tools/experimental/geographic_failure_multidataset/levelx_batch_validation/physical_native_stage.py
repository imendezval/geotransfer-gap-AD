#!/usr/bin/env python3
"""W5 downstream physical audit and one-row W4 source-aligned diagnostic.

This consumes a frozen source manifest, source-conversion batch report, and its
native-input binding. It never converts candidates. Native execution is a
separate explicit command for one candidate and reuses the accepted W4 runner.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from typing import Any


PROJECT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT / "src"))


def _main_project() -> Path:
    configured = os.environ.get("GEOTRANSFER_PROJECT")
    if configured:
        return Path(configured).resolve()
    marker = PROJECT / ".git"
    if marker.is_file():
        common = subprocess.check_output(
            ["git", "-C", str(PROJECT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            text=True,
        ).strip()
        common_path = Path(common).resolve()
        if common_path.name == ".git":
            return common_path.parent
    return PROJECT


MAIN_PROJECT = _main_project()
OUTPUT_SCHEMA = "geotransfer-gap-w5-levelx-physical-native-stage-v3"
RULESET = "w5-levelx-physical-native-rules-v3"
PHYSICAL_AUDIT_SHA256 = "a66c70f4fe9fa66ba6e4f0bdd29132a04ffdbbeeb8358e0fa07f3fc90e993bd6"
W4_RUNNER = MAIN_PROJECT / "runs/geographic_failure_multidataset/levelx_native_pilot/scripts/run_source_aligned_continue_v1.py"
W4_RUNNER_SHA256 = "f1dc541c83504839eeac5d85c59083387b14740c09bc9d42c10aa6d536669e1b"
EXID_CAPTURE_V2_RUNNER = PROJECT / "tools/experimental/geographic_failure_multidataset/levelx_batch_validation/run_source_aligned_continue_v2.py"
EXID_CAPTURE_V2_RUNNER_SHA256 = "c8e5dcd4161ff5dc157f959dd6db17b199d2f82a83ef1e9845a08717b4039ecc"
W4_WORKTREE = MAIN_PROJECT / "runs/geographic_failure_multidataset/worktrees/levelx-native-pilot"
PYTHON_BIN = MAIN_PROJECT / ".venv/bin/python"
BEHAVIOR_BENCH = MAIN_PROJECT.parent / "behavior-bench"
LEVELX_SOURCE_ROOT = MAIN_PROJECT.parent / "data/levelxdata"
EXPECTED_EVALUATION_INI_SHA256 = "afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e"
EXPECTED_DIAGNOSTIC_INI_SHA256 = "19193d42c7aed3f58a44c2201f1208c64d8db43be37d8c750f487332c07009c6"
EXPECTED_RUNTIME_SOURCE = "beedf8f1b0e9c490"
EXPECTED_RUNTIME_BINARY_SHA256 = "bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58"
POSITION_TOLERANCE_M = 1e-4
HEADING_TOLERANCE_RAD = 1e-4
DIMENSION_TOLERANCE_M = 1e-4

os.environ.setdefault("GEOTRANSFER_PROJECT", str(MAIN_PROJECT))
os.environ.setdefault("GEOTRANSFER_BENCH", str(BEHAVIOR_BENCH))

from geotransfer_gap.conversion.binary import read_binary  # noqa: E402
from geotransfer_gap.maps.lanelet import lanelet_polygon  # noqa: E402
from geotransfer_gap.maps.levelx_lanelet_v1 import (  # noqa: E402
    make_roads_from_path,
    project_nodes,
)
from geotransfer_gap.sources.levelx_task_selection import (  # noqa: E402
    source_mask_sha256,
    source_window_identity_sha256,
    source_window_rows_sha256,
)
from geotransfer_gap.validation.audit_parked_contacts import segment_hits_box  # noqa: E402
from geotransfer_gap.validation.audit_physical_source import (  # noqa: E402
    boxes_overlap,
    corners,
    overlap_penetration_m,
    polygon_gap,
)


class StageError(ValueError):
    """Frozen input identity, output, or stage contract failed."""


_HASH_CACHE: dict[str, tuple[int, int, str]] = {}
MAX_TRACK_CSV_BYTES_PER_RECORDING = 256 * 1024 * 1024
MAX_TRACK_CSV_BYTES_TOTAL = 2 * 1024 * 1024 * 1024
MAX_TRACK_ROWS_PER_RECORDING = 600_000
MAX_TRACK_ROWS_TOTAL = 6_000_000


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_batch_executor_policy_module():
    path = PROJECT / "tools/experimental/geographic_failure_multidataset/levelx_batch_validation/batch_executor.py"
    spec = importlib.util.spec_from_file_location("w5_batch_executor_resource_policy", path)
    if spec is None or spec.loader is None:
        raise StageError(f"cannot load accepted batch executor policy: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, path


def _executor_row_count_policy(manifest_path: Path, manifest: dict[str, Any],
                               dataset: str, manifest_sha256: str,
                               protocol_path: Path,
                               protocol_sha256: str | None) -> dict[str, Any]:
    """Reuse the batch executor's exact manifest/protocol-bound row budget."""
    executor, executor_path = _load_batch_executor_policy_module()
    protocol_pin = executor._manifest_pin(manifest.get("protocol"), manifest_path.parent, "protocol")
    protocol_path = protocol_path.resolve()
    if protocol_pin and (protocol_path != protocol_pin[0] or protocol_sha256 != protocol_pin[1]):
        raise StageError("physical stage protocol differs from the manifest protocol pin")
    if dataset == "round" and (
        protocol_path != executor.ROUND_PROTOCOL_PATH.resolve()
        or protocol_sha256 != executor.ROUND_PROTOCOL_REPORT_SHA256
    ):
        raise StageError("rounD physical stage protocol differs from the accepted W5r report protocol")
    if not protocol_sha256 or sha256(protocol_path) != protocol_sha256:
        raise StageError("physical stage protocol pin differs from the conversion binding")
    policy = executor._track_row_count_policy(dataset, manifest_sha256, protocol_sha256)
    policy = executor._bind_exid_v4_row_budget(
        manifest, manifest_path, protocol_path, policy
    )
    return {
        "policy": policy,
        "effective_caps": {
            "per_recording_bytes": executor.MAX_TRACK_CSV_BYTES_PER_RECORDING,
            "total_bytes": executor.MAX_TRACK_CSV_BYTES_TOTAL,
            "per_recording_rows": int(policy["per_recording"]),
            "total_rows": int(policy["total"]),
        },
        "executor_path": str(executor_path),
        "executor_sha256": sha256(executor_path),
        "protocol_path": str(protocol_path),
        "protocol_sha256": protocol_sha256,
    }


def verify_v2_executor_provenance(preflight: dict[str, Any], report: dict[str, Any],
                                  binding: dict[str, Any], executor: Any,
                                  executor_path: Path,
                                  expected_candidate_ids: list[str]) -> dict[str, str] | None:
    """Check v2 protocol/executor pins while keeping archived v1 receipts readable."""
    protocol_values = [
        preflight.get("executor_protocol"), report.get("executor_protocol"),
        binding.get("executor_protocol"),
    ]
    if all(value is None for value in protocol_values):
        return None
    if any(value is None for value in protocol_values) or any(
        value != protocol_values[0] for value in protocol_values[1:]
    ):
        raise StageError("executor protocol provenance is missing or inconsistent across v2 receipts")
    protocol = protocol_values[0]
    if protocol != "geotransfer-gap-levelx-batch-executor-v2":
        raise StageError(f"unsupported source executor protocol: {protocol}")
    protocol_path = executor_path.with_name("batch_executor_v2_protocol.md")
    executor_sha = sha256(executor_path)
    protocol_sha = sha256(protocol_path) if protocol_path.is_file() else None
    protocol_document = preflight.get("executor_protocol_document", {})
    producer_set_sha = executor.producer_fingerprints_sha256(
        preflight.get("producer_fingerprints", {})
    )
    current_producers = executor.verify_producers()
    current_producer_set_sha = executor.producer_fingerprints_sha256(current_producers)
    if (preflight.get("executor_sha256") != executor_sha
            or preflight.get("executor_protocol_sha256") != protocol_sha
            or protocol_document.get("sha256") != protocol_sha
            or preflight.get("producer_fingerprints_sha256") != producer_set_sha
            or current_producer_set_sha != producer_set_sha):
        raise StageError("v2 preflight executor/protocol/producer pins do not match current files")
    source_fields = {
        key: value for key, value in preflight.items()
        if key not in {
            "source_preflight_sha256", "gates", "technical_pass_count",
            "technical_pass_interpretation",
        }
    }
    source_preflight_sha = executor.canonical_sha256(source_fields)
    if preflight.get("source_preflight_sha256") != source_preflight_sha:
        raise StageError("v2 canonical source preflight digest is invalid")
    gate = preflight.get("gates", {})
    shared = {
        "executor_protocol": protocol,
        "executor_sha256": executor_sha,
        "executor_protocol_sha256": protocol_sha,
        "producer_fingerprints_sha256": producer_set_sha,
        "source_preflight_sha256": source_preflight_sha,
    }
    # The v2 executor records the protocol/document/source-preflight pins on
    # its summarized gate state. Acceptance and launch receipts bind the
    # executor and producer-set hashes, while the preflight, report, and
    # binding carry those values for direct verification here.
    for label, receipt in (("batch report", report), ("native binding", binding)):
        if any(receipt.get(key) != value for key, value in shared.items()):
            raise StageError(f"v2 {label} provenance differs from preflight")
    gate_fields = {
        "executor_protocol": protocol,
        "executor_protocol_sha256": protocol_sha,
        "source_preflight_sha256": source_preflight_sha,
    }
    if any(gate.get(key) != value for key, value in gate_fields.items()):
        raise StageError("v2 launch/acceptance gate does not bind the protocol and source preflight")
    if (gate.get("cohort_acceptance") != "accepted_exact_manifest_batch"
            or gate.get("explicit_launch") != "authorized_exact_manifest_batch"
            or gate.get("may_execute") is not True
            or gate.get("stage_scope") != "source_conversion_only"):
        raise StageError("v2 launch/acceptance gate does not grant the exact source-conversion stage")
    if report.get("execution_scope") != preflight.get("execution_scope") or binding.get("execution_scope") != preflight.get("execution_scope"):
        raise StageError("v2 execution scope differs across preflight, report, and binding")
    scope = preflight.get("execution_scope", {})
    full_ids = scope.get("full_frozen_candidate_ids")
    selected_ids = scope.get("selected_candidate_ids")
    if full_ids != expected_candidate_ids or not isinstance(selected_ids, list):
        raise StageError("v2 execution scope does not retain the exact full frozen candidate order")
    if selected_ids != full_ids[:len(selected_ids)] or not selected_ids:
        raise StageError("v2 selected candidates are not a nonempty prefix of the full frozen order")
    if (report.get("execution_count") != len(selected_ids)
            or binding.get("selected_candidate_ids") != selected_ids
            or binding.get("frozen_candidate_ids") != expected_candidate_ids):
        raise StageError("v2 selected candidate scope differs across report, binding, and manifest")
    attempt_ids = [item.get("candidate_id") for item in report.get("attempts", [])]
    if attempt_ids != selected_ids[:len(attempt_ids)]:
        raise StageError("v2 attempts are not an ordered prefix of the authorized selection")
    return shared


def cached_sha256(path: Path) -> str:
    path = path.resolve()
    stat = path.stat()
    key = str(path)
    cached = _HASH_CACHE.get(key)
    if cached and cached[:2] == (stat.st_size, stat.st_mtime_ns):
        return cached[2]
    value = sha256(path)
    _HASH_CACHE[key] = (stat.st_size, stat.st_mtime_ns, value)
    return value


def read_json(path: Path | str) -> dict[str, Any]:
    path = Path(path)
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise StageError(f"expected JSON object: {path}")
    return value


def json_default(value: Any) -> Any:
    if isinstance(value, set):
        return sorted(value)
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, default=json_default, allow_nan=False) + "\n")


def identity_from_manifest_row(row: dict[str, Any], dataset: str) -> dict[str, Any]:
    if dataset == "round":
        identity = {
            "dataset": str(row["dataset"]), "version": str(row["version"]),
            "site": int(row["site"]), "recording": int(row["recording"]),
            "ego_track_id": int(row["ego_track_id"]), "family": str(row["family"]),
            "first_frame": int(row["first_frame"]), "last_frame": int(row["last_frame"]),
        }
    elif dataset == "exid":
        identity = {
            "dataset": str(row["dataset"]), "version": str(row["version"]),
            "site": int(row["site"]), "recording": int(row["recording"]),
            "ego_track_id": int(row["ego_source_id"]), "family": str(row["task_family"]),
            "first_frame": int(row["first_source_frame"]), "last_frame": int(row["last_source_frame"]),
        }
    else:
        raise StageError(f"unsupported dataset namespace: {dataset}")
    return identity


def ordered_manifest_rows(manifest: dict[str, Any], dataset: str, batch: str) -> list[dict[str, Any]]:
    if dataset == "round":
        rows = [row for row in manifest.get("primaries", []) if row.get("batch") == batch]
        rows.sort(key=lambda row: int(row["batch_rank"]))
    else:
        rows = list(manifest.get("selection", {}).get("batches", {}).get(batch, []))
        rows.sort(key=lambda row: int(row["selection_rank"]))
    if not rows:
        raise StageError(f"source manifest has no primary rows for {dataset}/{batch}")
    identities = []
    for index, row in enumerate(rows, 1):
        identity = identity_from_manifest_row(row, dataset)
        expected = source_window_identity_sha256(identity)
        candidate_id = row.get("identity_sha256", row.get("candidate_id"))
        if candidate_id != expected:
            raise StageError(f"manifest candidate identity hash mismatch at batch rank {index}")
        if dataset == "round" and int(row["batch_rank"]) != index:
            raise StageError("rounD manifest batch rank is not contiguous from one")
        if dataset == "exid" and int(row["selection_rank"]) <= 0:
            raise StageError("exiD manifest selection rank is invalid")
    return rows


def _attempt_identity(attempt: dict[str, Any], dataset: str) -> dict[str, Any]:
    item = attempt["identity"]
    return {
        "dataset": str(item["dataset"]), "version": str(item["version"]),
        "site": int(item["site"]), "recording": int(item["recording"]),
        "ego_track_id": int(item["ego_id"]), "family": str(item["family"]),
        "first_frame": int(item["first_frame"]), "last_frame": int(item["last_frame"]),
    }


def _binding_identity(binding_row: dict[str, Any]) -> dict[str, Any]:
    item = binding_row["identity"]
    return {
        "dataset": str(item["dataset"]), "version": str(item["version"]),
        "site": int(item["site"]), "recording": int(item["recording"]),
        "ego_track_id": int(item["ego_source_id"]), "family": str(item["source_task"]),
        "first_frame": int(item["first_source_frame"]),
        "last_frame": int(item["first_source_frame"]) + 225,
    }


def _manifest_source_files(row: dict[str, Any], dataset: str, base: Path) -> dict[str, tuple[Path, str]]:
    names = {
        "tracks_csv": ("tracks_csv", "tracks_csv_path", "tracks_csv_sha256"),
        "tracks_meta_csv": ("tracks_meta_csv", "tracks_meta_csv_path", "tracks_meta_csv_sha256"),
        "recording_meta_csv": ("recording_meta_csv", "recording_meta_csv_path", "recording_meta_csv_sha256"),
        "source_lanelet2": ("lanelet2_map", "lanelet2_map_path", "lanelet2_map_sha256"),
        "source_opendrive": ("opendrive_map", "opendrive_map_path", "opendrive_map_sha256"),
    }
    result = {}
    nested = row.get("source_files", {})
    for binding_name, (nested_name, path_key, sha_key) in names.items():
        if dataset == "round":
            item = nested.get(nested_name, {})
            value, expected = item.get("path"), item.get("sha256")
        else:
            value, expected = row.get(path_key), row.get(sha_key)
            if not value and isinstance(nested.get(nested_name), dict):
                value, expected = nested[nested_name].get("path"), nested[nested_name].get("sha256")
        if not isinstance(value, str) or not isinstance(expected, str):
            raise StageError(f"manifest source pin is missing: {binding_name}")
        path = Path(value)
        if not path.is_absolute():
            candidate = (MAIN_PROJECT / path).resolve()
            path = candidate if candidate.exists() else (base / path).resolve()
        result[binding_name] = (path.resolve(), expected)
    return result


class _HashingTextLines:
    """Decode CSV lines while hashing the exact source bytes in the same pass."""

    def __init__(self, stream: Any):
        self.stream = stream
        self.hasher = hashlib.sha256()

    def __iter__(self) -> "_HashingTextLines":
        return self

    def __next__(self) -> str:
        line = self.stream.readline()
        if not line:
            raise StopIteration
        self.hasher.update(line)
        return line.decode("utf-8")


def verify_raw_source_windows(rows: list[dict[str, Any]], dataset: str,
                              base: Path,
                              effective_caps: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Recompute source-window pins from the selected raw tracks files only.

    rounD's frozen digest includes every raw actor row in the inclusive crop;
    exiD's frozen digest includes the 226 ego rows. Both require one ego row
    for every source frame. This bounded pass also checks the complete selected
    tracks-file SHA against its catalog pin.
    """
    caps = effective_caps or {
        "per_recording_bytes": MAX_TRACK_CSV_BYTES_PER_RECORDING,
        "total_bytes": MAX_TRACK_CSV_BYTES_TOTAL,
        "per_recording_rows": MAX_TRACK_ROWS_PER_RECORDING,
        "total_rows": MAX_TRACK_ROWS_TOTAL,
    }
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        candidate_id = source_window_identity_sha256(identity_from_manifest_row(row, dataset))
        pins = _manifest_source_files(row, dataset, base)
        tracks_path, tracks_sha = pins["tracks_csv"]
        key = str(tracks_path.resolve())
        group = grouped.setdefault(key, {"path": tracks_path.resolve(), "sha256": tracks_sha, "rows": []})
        if group["sha256"] != tracks_sha:
            raise StageError(f"selected tracks-file pins disagree for {tracks_path}")
        group["rows"].append((candidate_id, row))

    receipt: list[dict[str, Any]] = []
    total_bytes = 0
    total_rows = 0
    for group in grouped.values():
        path = group["path"]
        if not path.is_file():
            raise StageError(f"pinned source tracks CSV is missing: {path}")
        byte_count = path.stat().st_size
        if byte_count > caps["per_recording_bytes"]:
            raise StageError(f"tracks CSV exceeds physical-stage per-recording byte cap: {path}")
        total_bytes += byte_count
        if total_bytes > caps["total_bytes"]:
            raise StageError("selected physical-stage tracks CSVs exceed total byte cap")

        selected = []
        for candidate_id, row in group["rows"]:
            identity = identity_from_manifest_row(row, dataset)
            expected_raw = row.get("source_window_rows_sha256", row.get("source_window_raw_sha256"))
            if not isinstance(expected_raw, str):
                raise StageError(f"candidate lacks a raw source-window hash: {candidate_id}")
            expected_count = int(row.get("source_window_raw_row_count", 226))
            selected.append({"candidate_id": candidate_id, "row": row, "identity": identity,
                             "expected_raw_sha256": expected_raw, "expected_raw_row_count": expected_count,
                             "raw_rows": [], "ego_frames": []})

        with path.open("rb") as raw_stream:
            line_source = _HashingTextLines(raw_stream)
            reader = csv.DictReader(line_source)
            if not reader.fieldnames or not {"trackId", "frame"}.issubset(reader.fieldnames):
                raise StageError(f"tracks CSV lacks trackId/frame columns: {path}")
            csv_data_rows = 0
            for source_row in reader:
                csv_data_rows += 1
                if csv_data_rows > caps["per_recording_rows"]:
                    raise StageError(f"tracks CSV exceeds physical-stage per-recording row cap: {path}")
                try:
                    actor_id = int(source_row["trackId"])
                    frame = int(source_row["frame"])
                except (TypeError, ValueError):
                    continue
                for item in selected:
                    identity = item["identity"]
                    if not int(identity["first_frame"]) <= frame <= int(identity["last_frame"]):
                        continue
                    if dataset == "round" or actor_id == int(identity["ego_track_id"]):
                        item["raw_rows"].append(source_row)
                    if actor_id == int(identity["ego_track_id"]):
                        item["ego_frames"].append(frame)
            actual_file_sha = line_source.hasher.hexdigest()
        total_rows += csv_data_rows
        if total_rows > caps["total_rows"]:
            raise StageError("selected physical-stage tracks CSVs exceed total row cap")
        if actual_file_sha != group["sha256"]:
            raise StageError(f"pinned tracks CSV SHA mismatch during raw-window verification: {path}")
        stat = path.stat()
        _HASH_CACHE[str(path.resolve())] = (stat.st_size, stat.st_mtime_ns, actual_file_sha)

        for item in selected:
            identity = item["identity"]
            expected_frames = list(range(int(identity["first_frame"]), int(identity["last_frame"]) + 1))
            if item["ego_frames"] != expected_frames:
                raise StageError(f"candidate ego raw window has a duplicate or missing source frame: {item['candidate_id']}")
            actual_count = len(item["raw_rows"])
            if actual_count != item["expected_raw_row_count"]:
                raise StageError(f"candidate raw source-window row count mismatch: {item['candidate_id']}")
            actual_raw_sha = source_window_rows_sha256(identity, item["raw_rows"])
            if actual_raw_sha != item["expected_raw_sha256"]:
                raise StageError(f"candidate raw source-window SHA mismatch: {item['candidate_id']}")
            receipt.append({"candidate_id": item["candidate_id"],
                            "raw_window_sha256": actual_raw_sha,
                            "raw_window_row_count": actual_count,
                            "ego_frame_count": len(item["ego_frames"]),
                            "selected_tracks_csv_sha256": actual_file_sha})
    receipt.sort(key=lambda item: next(i for i, row in enumerate(rows)
                                       if source_window_identity_sha256(identity_from_manifest_row(row, dataset))
                                       == item["candidate_id"]))
    return receipt


def verify_stage_inputs(manifest_path: Path, batch_report_path: Path,
                        binding_path: Path) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    batch_report_path = batch_report_path.resolve()
    binding_path = binding_path.resolve()
    manifest = read_json(manifest_path)
    report = read_json(batch_report_path)
    binding = read_json(binding_path)
    dataset, batch = str(report["dataset"]), str(report["batch"])
    manifest_sha = sha256(manifest_path)
    if report.get("manifest_sha256") != manifest_sha or binding.get("manifest_sha256") != manifest_sha:
        raise StageError("manifest SHA differs across source report/binding/manifest")
    if binding.get("dataset") != dataset or binding.get("batch") != batch:
        raise StageError("binding dataset/batch namespace differs from source report")
    if binding.get("schema") != "geotransfer-gap-w5-levelx-source-native-binding-v1":
        raise StageError("source binding schema is not the frozen W5 batch binding")
    report_binding = report.get("native_binding", {})
    successful_report_rows = [item for item in report.get("attempts", [])
                              if item.get("attempt_status") == "conversion_output_captured"]
    if successful_report_rows and not report_binding:
        raise StageError("successful source report is missing its native-input binding pin")
    if report_binding and (report_binding.get("sha256") != sha256(binding_path)
                          or Path(report_binding.get("path", "")).resolve() != binding_path):
        raise StageError("batch report does not pin this native-input binding")
    if successful_report_rows and (binding.get("not_run") is not True
                                   or report.get("native_execution") != "not_run"):
        raise StageError("source conversion artifacts are not an immutable not-run native input")
    if report.get("planned_primary_count", report.get("attempt_count")) != 12:
        raise StageError("source report does not declare the frozen 12-row batch size")
    expected_rows = ordered_manifest_rows(manifest, dataset, batch)
    if len(expected_rows) != 12:
        raise StageError("manifest batch does not contain exactly 12 frozen primaries")
    conversion_preflight_path = batch_report_path.parent / "preflight.json"
    if not conversion_preflight_path.is_file():
        raise StageError("conversion output is missing the executor-generated preflight receipt")
    conversion_preflight = read_json(conversion_preflight_path)
    preflight_integrity = conversion_preflight.get("input_integrity", {})
    protocol_path = Path(preflight_integrity.get("protocol_path", ""))
    resource_policy = _executor_row_count_policy(
        manifest_path, manifest, dataset, manifest_sha, protocol_path,
        binding.get("protocol_sha256"),
    )
    expected_candidate_ids = [
        source_window_identity_sha256(identity_from_manifest_row(row, dataset))
        for row in expected_rows
    ]
    executor_module, executor_module_path = _load_batch_executor_policy_module()
    executor_provenance = verify_v2_executor_provenance(
        conversion_preflight, report, binding, executor_module,
        executor_module_path, expected_candidate_ids,
    )
    preflight_gates = conversion_preflight.get("gates", {})
    if (conversion_preflight.get("manifest_sha256") != manifest_sha
            or conversion_preflight.get("dataset") != dataset
            or conversion_preflight.get("batch") != batch
            or preflight_integrity.get("protocol_path") != resource_policy["protocol_path"]
            or preflight_integrity.get("protocol_sha256") != resource_policy["protocol_sha256"]
            or preflight_integrity.get("track_row_count_policy") != resource_policy["policy"]
            or [row.get("candidate_id") for row in conversion_preflight.get("rows", [])]
            != expected_candidate_ids
            or preflight_gates.get("cohort_acceptance") != "accepted_exact_manifest_batch"
            or preflight_gates.get("explicit_launch") != "authorized_exact_manifest_batch"
            or preflight_gates.get("may_execute") is not True
            or preflight_gates.get("stage_scope") != "source_conversion_only"):
        raise StageError("conversion preflight receipt differs from the executor's exact manifest/protocol policy")
    source_resource_cap_policy = {
        **resource_policy,
        "conversion_preflight_path": str(conversion_preflight_path.resolve()),
        "conversion_preflight_sha256": sha256(conversion_preflight_path),
    }
    raw_window_receipt = verify_raw_source_windows(
        expected_rows, dataset, manifest_path.parent,
        resource_policy["effective_caps"],
    )
    expected_by_candidate = {
        source_window_identity_sha256(identity_from_manifest_row(row, dataset)): row
        for row in expected_rows
    }
    attempts = report.get("attempts")
    if not isinstance(attempts, list) or report.get("attempt_count") != len(attempts):
        raise StageError("source report attempt count is inconsistent")
    if len(attempts) > len(expected_rows):
        raise StageError("source report contains extra attempts beyond the frozen batch")
    for index, attempt in enumerate(attempts):
        expected_row = expected_rows[index]
        expected_id = source_window_identity_sha256(identity_from_manifest_row(expected_row, dataset))
        if attempt.get("candidate_id") != expected_id or int(attempt.get("batch_rank", -1)) != index + 1:
            raise StageError(f"source report order/identity mismatch at batch rank {index + 1}")
        if _attempt_identity(attempt, dataset) != identity_from_manifest_row(expected_row, dataset):
            raise StageError(f"source report identity fields mismatch at batch rank {index + 1}")
        attempt_phase = attempt["identity"].get("phase")
        expected_phase = expected_row.get("phase", expected_row.get("task_phase"))
        if attempt_phase is not None and attempt_phase != expected_phase:
            raise StageError(f"source report phase differs from manifest at batch rank {index + 1}")
    binding_rows = binding.get("windows")
    if not isinstance(binding_rows, list):
        raise StageError("source binding windows are missing")
    successful = [item for item in attempts if item.get("attempt_status") == "conversion_output_captured"]
    if [item.get("source_task_identity_sha256") for item in binding_rows] != [item.get("candidate_id") for item in successful]:
        raise StageError("binding rows are not the ordered successful-conversion subsequence")
    by_candidate = {item["source_task_identity_sha256"]: item for item in binding_rows}
    for attempt in successful:
        candidate_id = attempt["candidate_id"]
        expected_row = expected_by_candidate[candidate_id]
        row = by_candidate[candidate_id]
        if _binding_identity(row) != _attempt_identity(attempt, dataset):
            raise StageError(f"binding identity differs from conversion attempt: {candidate_id}")
        for field, binding_key in (("scene_json", "scene_json"), ("binary", "binary"),
                                   ("validation_json", "validation_json")):
            pin = row["files"].get(binding_key)
            recorded = attempt.get(field)
            if not pin or not recorded or pin.get("path") != recorded.get("path") or pin.get("sha256") != recorded.get("sha256"):
                raise StageError(f"binding/output pin mismatch for {candidate_id}: {field}")
        source_pins = _manifest_source_files(expected_row, dataset, manifest_path.parent)
        for key, (expected_path, expected_sha) in source_pins.items():
            actual = row["files"].get(key, {})
            if (not actual or Path(actual.get("path", "")).resolve() != expected_path
                    or actual.get("sha256") != expected_sha):
                raise StageError(f"binding/source-manifest pin mismatch for {candidate_id}: {key}")
        expected_raw_sha = expected_row.get("source_window_rows_sha256", expected_row.get("source_window_raw_sha256"))
        if expected_raw_sha != row.get("source_window_raw_sha256"):
            raise StageError(f"binding/source-window row hash mismatch for {candidate_id}")
    return {
        "manifest": manifest, "report": report, "binding": binding,
        "manifest_path": manifest_path, "batch_report_path": batch_report_path,
        "binding_path": binding_path, "manifest_sha256": manifest_sha,
        "batch_report_sha256": sha256(batch_report_path),
        "binding_sha256": sha256(binding_path), "dataset": dataset, "batch": batch,
        "rows": expected_rows, "attempts": attempts,
        "executor_provenance": executor_provenance,
        "raw_window_receipt": raw_window_receipt,
        "source_resource_cap_policy": source_resource_cap_policy,
        "binding_by_candidate": by_candidate,
    }


def point_inside(point: tuple[float, float], polygon: list[tuple[float, float]]) -> bool:
    x, y = point
    inside = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        if ((a[1] > y) != (b[1] > y)) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1] + 1e-30) + a[0]:
            inside = not inside
    return inside


def actor_road_coverage(obj: dict[str, Any], polygons: list[list[tuple[float, float]]]) -> list[int]:
    outside = []
    for step, valid in enumerate(obj["valid"]):
        if not valid:
            continue
        if any(not any(point_inside(corner, polygon) for polygon in polygons) for corner in corners(obj, step)):
            outside.append(step)
    return outside


def source_route_rule(manifest_row: dict[str, Any], dataset: str,
                      lane_edges: dict[int, set[int]], crosswalk_ids: set[int],
                      actor_classes: dict[int, str]) -> dict[str, Any]:
    family = (manifest_row.get("family") if dataset == "round" else manifest_row.get("task_family"))
    if dataset == "exid":
        eligibility = manifest_row.get("source_eligibility_evidence", {})
        eligibility = eligibility if isinstance(eligibility, dict) else {}
        measurements = eligibility.get("source_gate_measurements", {})
        measurements = measurements if isinstance(measurements, dict) else {}
        route_support = measurements.get("route_support", {})
        route_support = route_support if isinstance(route_support, dict) else {}
        raw_transitions = route_support.get("transitions", [])
        transitions_valid = isinstance(raw_transitions, list)
        transitions = raw_transitions if transitions_valid else []
        following = measurements.get("following", {})
        following = following if isinstance(following, dict) else {}
        event_frame = manifest_row.get("event_source_frame")
        transition_checks = []
        for transition in transitions:
            if not isinstance(transition, dict):
                transition_checks.append({"transition": transition, "supported": False,
                                          "reason": "transition_is_not_an_object"})
                continue
            try:
                source = int(transition["from"])
                target = int(transition["to"])
            except (KeyError, TypeError, ValueError):
                transition_checks.append({"transition": transition, "supported": False,
                                          "reason": "missing_lane_ids"})
                continue
            lanes_present = source in lane_edges and target in lane_edges
            if transition.get("dashed_lateral") is True:
                supported = (family == "lane_change_interaction"
                             and transition.get("directed_successor") is False
                             and event_frame is not None and lanes_present)
                reason = None if supported else "dashed_lateral_not_allowed_by_frozen_family_or_map"
            else:
                supported = (transition.get("directed_successor") is True
                             and target in lane_edges.get(source, set()) and lanes_present)
                reason = None if supported else "directed_successor_not_present_in_converted_map"
            transition_checks.append({"from_lane": source, "to_lane": target,
                                      "dashed_lateral": bool(transition.get("dashed_lateral")),
                                      "directed_successor": bool(transition.get("directed_successor")),
                                      "source_lane_ids_present_in_converted_map": lanes_present,
                                      "supported": supported, "reason": reason})
        all_transitions_supported = (transitions_valid
                                     and all(item["supported"] for item in transition_checks))
        evidence_pin_matches = (
            isinstance(eligibility.get("sha256"), str)
            and eligibility.get("sha256") == manifest_row.get("candidate_evidence_sha256")
        )
        route_accepted = evidence_pin_matches and route_support.get("accepted") is True
        if family == "longitudinal_following":
            family_accepted = following.get("accepted") is True
            status = ("supported_exid_v4_longitudinal_following"
                      if route_accepted and family_accepted and all_transitions_supported
                      else "exid_v4_following_or_directed_route_not_supported")
        elif family == "lane_change_interaction":
            has_lateral_phase = any(item.get("dashed_lateral") for item in transition_checks)
            family_accepted = has_lateral_phase
            status = ("supported_exid_v4_lane_change_interaction"
                      if route_accepted and family_accepted and all_transitions_supported
                      else "exid_v4_lane_change_route_evidence_not_supported")
        else:
            family_accepted = False
            status = "exid_v4_family_route_rule_not_supported"
        whole_window_graph_reachable = bool(
            route_accepted and all_transitions_supported
            and not any(item.get("dashed_lateral") for item in transition_checks)
            and family == "longitudinal_following"
        )
        lateral = next((item for item in transition_checks if item.get("dashed_lateral")), None)
        route_evidence_sha = hashlib.sha256(json.dumps({
            "task_phase": manifest_row.get("task_phase"),
            "source_gate_measurements": measurements,
        }, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
           allow_nan=False).encode("utf-8")).hexdigest()
        return {
            "family": family,
            "rule": "accepted exiD v4 source eligibility route evidence; converter goal sample 85 is reported separately",
            "required_rule_status": status,
            "source_family_route_rule_supported": status in (
                "supported_exid_v4_longitudinal_following",
                "supported_exid_v4_lane_change_interaction",
            ),
            "source_phase_supported_by_frozen_catalog": route_accepted and family_accepted and all_transitions_supported,
            "source_whole_window_start_to_last_reachable": whole_window_graph_reachable,
            "source_whole_window_directed_graph_reachable": whole_window_graph_reachable,
            "source_start_lane_id": (int(transitions[0]["from"])
                                      if transitions and isinstance(transitions[0], dict)
                                      and "from" in transitions[0] else None),
            "source_last_sample_lane_id": (int(transitions[-1]["to"])
                                           if transitions and isinstance(transitions[-1], dict)
                                           and "to" in transitions[-1] else None),
            "source_route_transition_count": len(transitions) if transitions_valid else None,
            "source_route_transition_checks": transition_checks,
            "source_route_support_accepted": route_accepted,
            "family_gate_accepted": family_accepted,
            "source_eligibility_evidence_sha256": eligibility.get("sha256"),
            "source_phase_evidence_sha256": route_evidence_sha,
            "phase_edge": ({"from_lane": lateral["from_lane"], "to_lane": lateral["to_lane"],
                            "dashed_lateral": True,
                            "present_in_converted_source_map": lateral["source_lane_ids_present_in_converted_map"]}
                           if lateral else None),
            "designated_actor_ids": list(manifest_row.get("designated_actor_ids", [])),
        }
    evidence = manifest_row.get("source_phase_evidence", {})
    whole = evidence.get("directed_start_goal_route_reachable")
    result: dict[str, Any] = {
        "family": family,
        "source_whole_window_start_to_last_reachable": whole,
        "source_start_lane_id": evidence.get("ego_start_lane_id"),
        "source_last_sample_lane_id": evidence.get("ego_goal_lane_id"),
        "rule": "family-specific W5 source phase support; preserve whole-window route separately",
        "required_rule_status": "not_established",
        "phase_edge": None,
        "designated_target_track_id": evidence.get("target_track_id", evidence.get("designated_target_track_id")),
        "crosswalk_id": evidence.get("crosswalk_id"),
    }
    if family in ("mapped_entry", "mapped_exit"):
        before, after = evidence.get("lane_before"), evidence.get("lane_after")
        edge_ok = before is not None and after is not None and int(after) in lane_edges.get(int(before), set())
        result.update({
            "rule": "W5 mapped entry/exit direct directed phase edge",
            "phase_edge": {"from_lane": before, "to_lane": after, "present_in_converted_source_map": edge_ok},
            "required_rule_status": "supported_phase_edge_whole_window_route_limited" if edge_ok and whole is False
                                    else ("supported_phase_edge" if edge_ok else "missing_required_directed_phase_edge"),
        })
    elif family == "vru_crosswalk_transit_copresence":
        crosswalk = result["crosswalk_id"]
        target_id = result["designated_target_track_id"]
        target_class = evidence.get("target_source_class", evidence.get("designated_target_class"))
        target_present = target_id is not None and int(target_id) in actor_classes
        class_matches = target_present and (target_class is None or actor_classes[int(target_id)] == target_class)
        result["rule"] = "W5 crosswalk transit/co-presence; no right-of-way or yielding claim"
        result["target_actor_present"] = target_present
        result["target_source_class_expected"] = target_class
        result["target_source_class_captured"] = actor_classes.get(int(target_id)) if target_present else None
        result["required_rule_status"] = (
            "supported_crosswalk_feature" if crosswalk is not None and int(crosswalk) in crosswalk_ids and class_matches
            else ("designated_vru_identity_or_class_mismatch" if not class_matches else "crosswalk_feature_unavailable")
        )
    elif family == "mapped_circulation":
        cycle_supported = (int(evidence.get("core_sample_count", 0)) >= 30
                           and float(evidence.get("angular_span_deg", 0.0)) >= 90.0)
        sequence = [int(x) for x in evidence.get("ego_lane_sequence", [])]
        sequence_supported = bool(sequence) and all(x in lane_edges for x in sequence)
        result["rule"] = "W5 mapped cycle-lane angular-travel phase: >=30 core samples and >=90 degrees"
        result["source_core_sample_count"] = int(evidence.get("core_sample_count", 0))
        result["source_angular_span_deg"] = float(evidence.get("angular_span_deg", 0.0))
        result["source_lane_sequence_ids"] = sequence
        result["source_lane_sequence_present_in_converted_map"] = sequence_supported
        result["required_rule_status"] = "supported_cycle_phase" if cycle_supported and sequence_supported else "cycle_phase_not_supported"
    elif whole is True:
        result["required_rule_status"] = "supported_whole_window_directed_route"
    elif whole is False:
        result["required_rule_status"] = "unsupported_whole_window_directed_route"
    return result


def _recording_meta(path: Path) -> dict[str, str]:
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 1:
        raise StageError(f"recording metadata must contain one row: {path}")
    return rows[0]


def _map_support(binding_row: dict[str, Any], validation: dict[str, Any],
                 scene: dict[str, Any], meta: dict[str, str]) -> dict[str, Any]:
    from xml.etree import ElementTree as ET

    files = binding_row["files"]
    map_info = validation["source_adapter"]["map_registration"]
    osm_path = Path(files["source_lanelet2"]["path"])
    origin_x = float(meta["xUtmOrigin"])
    origin_y = float(meta["yUtmOrigin"])
    road_subtypes = tuple(map_info["road_subtypes_used"])
    source_roads, lanes = make_roads_from_path(
        osm_path, meta, edge_mode="all", emit_crosswalks=True,
        road_subtypes=road_subtypes, utm_zone=32,
    )
    osm = ET.parse(osm_path).getroot()
    node_xy = project_nodes(osm, origin_x, origin_y, utm_zone=32)
    ways = {
        int(way.get("id")): [int(node.get("ref")) for node in way.findall("nd")]
        for way in osm.findall("way")
    }
    polygons = []
    for lane in lanes.values():
        polygons.append(lanelet_polygon(
            [node_xy[node_id] for node_id in lane["left_nodes"]],
            [node_xy[node_id] for node_id in lane["right_nodes"]],
        ))
    expected_map_ids = {(road["type"], int(road["id"])) for road in source_roads}
    converted_map_ids = {(road["type"], int(road["id"])) for road in scene["roads"]}
    if expected_map_ids != converted_map_ids:
        raise StageError("converted scene map feature IDs/types differ from pinned Lanelet2 producer output")
    source_lane_edges = {int(road["id"]): set(int(target) for target in road["exit_lanes"])
                         for road in source_roads if road["type"] == "lane"}
    converted_lane_edges = {int(road["id"]): set(int(x) for x in road["exit_lanes"])
                            for road in scene["roads"] if road["type"] == "lane"}
    if source_lane_edges != converted_lane_edges:
        raise StageError("converted directed lane links differ from the source-map producer")
    edge_by_id = {int(road["id"]): road for road in source_roads if road["type"] == "road_edge"}
    crosswalk_ids = {int(road["id"]) for road in scene["roads"] if road["type"] == "crosswalk"}
    return {
        "polygons": polygons, "lane_edges": source_lane_edges,
        "crosswalk_ids": crosswalk_ids, "edge_by_id": edge_by_id,
        "lane_count": len(lanes), "directed_link_count": sum(len(v) for v in source_lane_edges.values()),
        "road_edge_count": len(edge_by_id), "road_subtypes": list(road_subtypes),
        "origin_utm_m": {"x": origin_x, "y": origin_y},
        "origin_registration_delta_m": map_info.get("opendrive_offset_delta_m"),
        "feature_id_type_match": True, "directed_link_match": True,
        "coverage_scope": "vehicle oriented-box corners vs union of supported road/bus-lane polygons",
        "unsupported_route_classes": ["pedestrian walkway", "bicycle lane"] if "road" in road_subtypes else [],
    }


def _physical_metrics(scene: dict[str, Any], map_support: dict[str, Any],
                      pixel_scale_m: float | None) -> dict[str, Any]:
    objects = scene["objects"]
    by_id = {int(obj["id"]): obj for obj in objects}
    vehicle_objects = [obj for obj in objects if obj["type"] == "vehicle"]
    outside: dict[str, list[int]] = {}
    moving_outside: dict[str, list[int]] = {}
    parked_outside: dict[str, list[int]] = {}
    edge_contacts: dict[str, list[dict[str, int]]] = {}
    for obj in vehicle_objects:
        outside_steps = actor_road_coverage(obj, map_support["polygons"])
        actor_id = str(int(obj["id"]))
        if outside_steps:
            outside[actor_id] = outside_steps
            (parked_outside if obj.get("mark_as_expert") else moving_outside)[actor_id] = outside_steps
        contacts = []
        for step, valid in enumerate(obj["valid"]):
            if not valid:
                continue
            p = obj["position"][step]
            center = (float(p["x"]), float(p["y"]))
            for edge_id, edge in map_support["edge_by_id"].items():
                geometry = [(float(q["x"]), float(q["y"])) for q in edge["geometry"]]
                if any(segment_hits_box(a, b, center, obj["heading"][step], obj["length"], obj["width"])
                       for a, b in zip(geometry, geometry[1:])):
                    contacts.append({"step": step, "edge_id": edge_id})
        if contacts:
            edge_contacts[actor_id] = contacts

    overlap_pairs: list[dict[str, Any]] = []
    overlap_sample_count = 0
    maximum_penetration = 0.0
    for index, first in enumerate(objects):
        for second in objects[index + 1:]:
            if first["type"] != "vehicle" and second["type"] != "vehicle":
                continue
            common = [step for step, (a, b) in enumerate(zip(first["valid"], second["valid"])) if a and b]
            steps = [step for step in common if boxes_overlap(first, second, step)]
            if not steps:
                continue
            overlap_sample_count += len(steps)
            penetration = max(overlap_penetration_m(first, second, step) for step in steps)
            maximum_penetration = max(maximum_penetration, penetration)
            stationary_expert = all(
                float(obj.get("source_window_path_length_m", math.inf)) <= 0.5
                and float(obj.get("source_window_max_speed_mps", math.inf)) <= 0.1
                and bool(obj.get("mark_as_expert"))
                for obj in (first, second)
            )
            ego = objects[0]
            ego_gaps = [
                min(polygon_gap(corners(ego, step), corners(obj, step)) for obj in (first, second))
                for step in common
            ]
            ego_gap = min(ego_gaps) if ego_gaps else None
            tolerance = 3.0 * pixel_scale_m if pixel_scale_m is not None else None
            reviewable = bool(stationary_expert and tolerance is not None
                              and penetration <= tolerance and ego_gap is not None and ego_gap >= 3.0)
            overlap_pairs.append({
                "track_ids": [int(first["id"]), int(second["id"])],
                "overlap_steps": steps[:32], "overlap_sample_count": len(steps),
                "maximum_penetration_m": penetration, "minimum_ego_box_gap_m": ego_gap,
                "both_stationary_expert": stationary_expert,
                "stationary_annotation_tolerance_m": tolerance,
                "reviewable_annotation_overlap_requires_external_review": reviewable,
                "classification": ("stationary_expert_review_blocked" if reviewable else
                                   ("stationary_expert_review_blocked_threshold_unavailable" if stationary_expert and tolerance is None else
                                    ("reject_stationary_overlap_outside_annotation_screen" if stationary_expert else
                                     "reject_observed_moving_or_ego_overlap"))),
                "source_path_length_m": [first.get("source_window_path_length_m"), second.get("source_window_path_length_m")],
                "source_max_speed_mps": [first.get("source_window_max_speed_mps"), second.get("source_window_max_speed_mps")],
            })
    ego_id = int(objects[0]["id"])
    ego_outside = outside.get(str(ego_id), [])
    moving_overlaps = [x for x in overlap_pairs if x["classification"] == "reject_observed_moving_or_ego_overlap"]
    stationary_overlaps = [x for x in overlap_pairs if x["classification"].startswith("stationary_")]
    severe_stationary = [x for x in overlap_pairs if x["classification"] == "reject_stationary_overlap_outside_annotation_screen"]
    return {
        "rule": RULESET,
        "actor_count": len(objects),
        "actor_type_counts": {kind: sum(obj["type"] == kind for obj in objects)
                              for kind in sorted({obj["type"] for obj in objects})},
        "expert_static_actor_ids": [int(obj["id"]) for obj in objects if obj.get("mark_as_expert")],
        "active_source_actor_ids": [int(obj["id"]) for obj in objects if not obj.get("mark_as_expert")],
        "vehicle_footprint_samples_outside_supported_road_union": sum(len(v) for v in outside.values()),
        "moving_vehicle_footprint_samples_outside_supported_road_union": sum(len(v) for v in moving_outside.values()),
        "parked_expert_footprint_samples_outside_supported_road_union": sum(len(v) for v in parked_outside.values()),
        "ego_footprint_samples_outside_supported_road_union": len(ego_outside),
        "outside_road_sample_indices_by_vehicle": outside,
        "moving_outside_road_sample_indices_by_vehicle": moving_outside,
        "parked_outside_road_sample_indices_by_vehicle": parked_outside,
        "vehicle_box_road_boundary_contact_sample_count": sum(len(v) for v in edge_contacts.values()),
        "road_boundary_contacts_by_vehicle": edge_contacts,
        "overlap_pair_count": len(overlap_pairs),
        "overlap_sample_count": overlap_sample_count,
        "maximum_overlap_penetration_m": maximum_penetration,
        "overlap_pairs": overlap_pairs,
        "moving_or_ego_overlap_count": len(moving_overlaps),
        "stationary_expert_overlap_count": len(stationary_overlaps),
        "stationary_overlap_reject_count": len(severe_stationary),
        "stationary_pixel_scale_m": pixel_scale_m,
        "annotation_rule": {
            "source_pixel_scale": "recordingMeta.orthoPxToMeter * 12 when present",
            "penetration_limit_m": 3.0 * pixel_scale_m if pixel_scale_m is not None else None,
            "minimum_ego_box_gap_m": 3.0,
            "effect": "small stationary Expert overlaps are review candidates but remain blocked pending external review",
        },
        "road_coverage_scope_limit": "pedestrian/cyclist boxes are not certified against omitted walkway/bicycle-lane networks",
    }


def assess_physical_readiness(route_status: str, converter_goal_reachable: bool,
                              dimensions_supported: bool, mask_and_binary_supported: bool,
                              ego_outside_count: int, moving_overlap_count: int,
                              stationary_review_count: int, stationary_reject_count: int,
                              actor_context_match: bool = True) -> dict[str, Any]:
    blockers = []
    if route_status not in ("supported_phase_edge", "supported_phase_edge_whole_window_route_limited",
                            "supported_whole_window_directed_route", "supported_cycle_phase",
                            "supported_crosswalk_feature",
                            "supported_exid_v4_longitudinal_following",
                            "supported_exid_v4_lane_change_interaction"):
        blockers.append("source_phase_route_rule_not_supported")
    if not converter_goal_reachable:
        blockers.append("converter_goal_sample85_route_unreachable")
    if not dimensions_supported:
        blockers.append("source_dimensions_missing_or_imputed")
    if not mask_and_binary_supported:
        blockers.append("scene_binary_mask_or_round_trip_mismatch")
    if not actor_context_match:
        blockers.append("converted_actor_context_differs_from_frozen_source_context")
    if ego_outside_count:
        blockers.append("ego_box_outside_supported_drivable_union")
    if moving_overlap_count:
        blockers.append("observed_moving_or_ego_overlap")
    if stationary_review_count:
        blockers.append("stationary_expert_overlap_requires_external_review")
    if stationary_reject_count:
        blockers.append("stationary_overlap_exceeds_annotation_screen")
    disposition = "ready_for_separate_native_diagnostic" if not blockers else "blocked_by_physical_or_route_gate"
    return {"native_readiness": disposition, "blocker_codes": blockers,
            "research_admission": "not_established"}


def assess_actor_context(expected_actor_ids: set[int], actors: list[dict[str, Any]],
                         *, moving_path_threshold_m: float = 1.0) -> dict[str, Any]:
    """Check frozen context coverage while retaining measured subthreshold actors."""
    actor_by_id = {int(obj["id"]): obj for obj in actors}
    actual_actor_ids = set(actor_by_id)
    missing_ids = sorted(expected_actor_ids - actual_actor_ids)
    extra_ids = sorted(actual_actor_ids - expected_actor_ids)
    parked_expert_ids = sorted(sid for sid in extra_ids if bool(actor_by_id[sid].get("mark_as_expert")))
    active_extra_ids = sorted(sid for sid in extra_ids if not bool(actor_by_id[sid].get("mark_as_expert")))
    subthreshold_ids = []
    overthreshold_ids = []
    for sid in active_extra_ids:
        path = actor_by_id[sid].get("source_window_path_length_m")
        try:
            path = float(path)
        except (TypeError, ValueError):
            path = math.inf
        if math.isfinite(path) and path < moving_path_threshold_m:
            subthreshold_ids.append(sid)
        else:
            overthreshold_ids.append(sid)
    return {
        "expected_actor_ids": sorted(expected_actor_ids),
        "actual_actor_ids": sorted(actual_actor_ids),
        "missing_expected_actor_ids": missing_ids,
        "extra_actor_ids": extra_ids,
        "extra_parked_expert_actor_ids": parked_expert_ids,
        "extra_active_actor_ids": active_extra_ids,
        "extra_subthreshold_active_actor_ids": subthreshold_ids,
        "extra_over_threshold_or_unmeasured_active_actor_ids": overthreshold_ids,
        "moving_path_threshold_m": moving_path_threshold_m,
        "context_supported": not missing_ids and not overthreshold_ids,
    }


def _verify_pinned_files(binding_row: dict[str, Any]) -> dict[str, str]:
    verified = {}
    for name, pin in binding_row["files"].items():
        path = Path(pin["path"]).resolve()
        if not path.is_file():
            raise StageError(f"binding file is missing ({name}): {path}")
        actual = cached_sha256(path)
        if actual != pin["sha256"]:
            raise StageError(f"binding file SHA mismatch ({name}): {path}")
        verified[name] = actual
    return verified


def _one_converted_row(inputs: dict[str, Any], manifest_row: dict[str, Any],
                       attempt: dict[str, Any], binding_row: dict[str, Any]) -> dict[str, Any]:
    file_hashes = _verify_pinned_files(binding_row)
    files = binding_row["files"]
    scene_path = Path(files["scene_json"]["path"])
    validation_path = Path(files["validation_json"]["path"])
    scene = read_json(scene_path)
    validation = read_json(validation_path)
    binary = read_binary(files["binary"]["path"])
    actors = scene.get("objects", [])
    binary_actors = binary.get("objects", [])
    if [int(x["id"]) for x in actors] != [int(x["id"]) for x in binary_actors]:
        raise StageError("scene/binary actor IDs or order differ after conversion")
    if int(binary["sdc_track_index"]) != 0 or not actors or int(actors[0]["id"]) != int(binding_row["identity"]["ego_source_id"]):
        raise StageError("binary ego index or scene ego identity differs from binding")
    if validation.get("binary_round_trip") != "passed":
        raise StageError("converter binary round-trip receipt did not pass")
    masks_match = True
    mask_rows = []
    dimensions_supported = True
    imputed_ids = []
    for index, (obj, encoded) in enumerate(zip(actors, binary_actors)):
        source_mask = [int(bool(x)) for x in obj["valid"]]
        binary_mask = [int(bool(x)) for x in encoded["traj_valid"]]
        actor_ok = source_mask == binary_mask and len(source_mask) == 91
        masks_match = masks_match and actor_ok
        actor_dim_supported = bool(obj.get("source_dimensions_supported", True)) and not bool(obj.get("dimension_imputed", False))
        dimensions_supported = dimensions_supported and actor_dim_supported
        if not actor_dim_supported:
            imputed_ids.append(int(obj["id"]))
        dims_delta = max(abs(float(obj["length"]) - float(encoded["length"])),
                         abs(float(obj["width"]) - float(encoded["width"])))
        masks_match = masks_match and dims_delta <= DIMENSION_TOLERANCE_M
        mask_rows.append({"source_id": int(obj["id"]), "binary_index": index,
                          "source_class": obj.get("source_class"), "serialized_actor_type": obj.get("type"),
                          "mark_as_expert": bool(obj.get("mark_as_expert")),
                          "source_window_path_length_m": obj.get("source_window_path_length_m"),
                          "source_window_max_speed_mps": obj.get("source_window_max_speed_mps"),
                          "source_mask_sha256": source_mask_sha256(source_mask),
                          "binary_mask_sha256": source_mask_sha256(binary_mask),
                          "valid_sample_count": sum(source_mask), "mask_equal": source_mask == binary_mask,
                          "dimension_imputed": bool(obj.get("dimension_imputed", False)),
                          "source_dimensions_supported": bool(obj.get("source_dimensions_supported", True)),
                          "dimension_max_delta_m": dims_delta})
    if len(actors) != len(binding_row.get("actors", [])):
        raise StageError("converted actor count differs from native binding")
    for index, actor in enumerate(binding_row["actors"]):
        measured = mask_rows[index]
        if int(actor["source_id"]) != measured["source_id"] or actor.get("source_mask_sha256") != measured["source_mask_sha256"]:
            raise StageError("converted actor identity/mask differs from native binding")
    context_key = "full_source_context_track_ids" if inputs["dataset"] == "round" else "full_source_moving_context_track_ids"
    ego_id = int(binding_row["identity"]["ego_source_id"])
    expected_actor_ids = {int(ego_id), *(int(x) for x in manifest_row.get(context_key, []))}
    phase_evidence = manifest_row.get("source_phase_evidence", {})
    designated_target = phase_evidence.get("target_track_id", phase_evidence.get("designated_target_track_id"))
    if designated_target is None:
        designated_target = manifest_row.get("target_track_id", manifest_row.get("designated_target_track_id"))
    if designated_target is not None:
        expected_actor_ids.add(int(designated_target))
    context_audit = assess_actor_context(expected_actor_ids, actors)
    actor_context_match = context_audit["context_supported"]
    actual_actor_ids = set(context_audit["actual_actor_ids"])
    actor_by_id = {int(obj["id"]): obj for obj in actors}

    source_files = files
    meta = _recording_meta(Path(source_files["recording_meta_csv"]["path"]))
    if int(meta["locationId"]) != int(binding_row["identity"]["site"]):
        raise StageError("recording metadata site differs from source manifest identity")
    map_support = _map_support(binding_row, validation, scene, meta)
    actor_classes = {int(obj["id"]): str(obj.get("source_class", "unknown")) for obj in actors}
    route = source_route_rule(manifest_row, inputs["dataset"], map_support["lane_edges"],
                              map_support["crosswalk_ids"], actor_classes)
    if route["required_rule_status"] == "supported_phase_edge_whole_window_route_limited":
        route_status = route["required_rule_status"]
    else:
        route_status = route["required_rule_status"]
    source_map = binding_row.get("source_map", {})
    validation_route = bool(validation.get("ego_goal_lane_reachable_by_successors"))
    if bool(source_map.get("source_directed_path_reachable")) != validation_route:
        raise StageError("binding and converter disagree on sample-85 directed route status")
    pixel_scale = None
    if meta.get("orthoPxToMeter") not in (None, ""):
        value = float(meta["orthoPxToMeter"])
        if value > 0 and math.isfinite(value):
            pixel_scale = value * 12.0
    physical = _physical_metrics(scene, map_support, pixel_scale)
    if not actors[0].get("valid") or len(actors[0]["valid"]) != 91 or sum(bool(x) for x in actors[0]["valid"]) != 91:
        masks_match = False
    if route_status == "supported_phase_edge_whole_window_route_limited":
        route_ok = True
    else:
        route_ok = route_status in ("supported_phase_edge", "supported_whole_window_directed_route",
                                    "supported_cycle_phase", "supported_crosswalk_feature",
                                    "supported_exid_v4_longitudinal_following",
                                    "supported_exid_v4_lane_change_interaction")
    readiness = assess_physical_readiness(
        route_status, validation_route, dimensions_supported, masks_match,
        physical["ego_footprint_samples_outside_supported_road_union"],
        physical["moving_or_ego_overlap_count"],
        sum(x["classification"].startswith("stationary_") for x in physical["overlap_pairs"]),
        physical["stationary_overlap_reject_count"], actor_context_match,
    )
    family_evidence = phase_evidence
    route["source_family_route_rule_supported"] = route_ok
    route["converter_goal"] = {
        "start_lane_id": source_map.get("source_start_lane"),
        "goal_sample_index": validation.get("ego_goal_sample"),
        "goal_lane_id": validation.get("ego_goal_lane"),
        "start_to_goal_reachable_by_converted_successors": validation_route,
        "binding_native_scope": binding_row.get("native_scope"),
    }
    if inputs["dataset"] == "round":
        route["source_phase_evidence_sha256"] = hashlib.sha256(
            json.dumps(family_evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False).encode("utf-8")
        ).hexdigest()
    if not route_ok and "source_phase_route_rule_not_supported" not in readiness["blocker_codes"]:
        readiness["blocker_codes"].append("source_phase_route_rule_not_supported")
        readiness["native_readiness"] = "blocked_by_physical_or_route_gate"
    if binding_row.get("native_scope") != "included_if_launched":
        if "converter_native_scope_excluded" not in readiness["blocker_codes"]:
            readiness["blocker_codes"].append("converter_native_scope_excluded")
        readiness["native_readiness"] = "blocked_by_physical_or_route_gate"
    return {
        "candidate_id": attempt["candidate_id"],
        "batch_rank": int(attempt["batch_rank"]),
        "identity": binding_row["identity"],
        "source_task": {"family": route["family"], "phase": manifest_row.get("phase", manifest_row.get("task_phase")),
                        "source_window_identity_sha256": attempt["candidate_id"],
                        "source_window_rows_sha256": manifest_row.get("source_window_rows_sha256", manifest_row.get("source_window_raw_sha256")),
                        "source_route": route},
        "input_hashes": file_hashes,
        "input_actor_support": {"actor_count": len(actors), "ego_sample_count": sum(bool(x) for x in actors[0]["valid"]),
                                "frozen_context_actor_ids": context_audit["expected_actor_ids"],
                                "converted_actor_ids": context_audit["actual_actor_ids"],
                                "missing_frozen_context_actor_ids": context_audit["missing_expected_actor_ids"],
                                "converter_extra_actor_ids": context_audit["extra_actor_ids"],
                                "converter_extra_parked_expert_actor_ids": context_audit["extra_parked_expert_actor_ids"],
                                "converter_extra_active_actor_ids": context_audit["extra_active_actor_ids"],
                                "converter_extra_subthreshold_active_actor_ids": context_audit["extra_subthreshold_active_actor_ids"],
                                "converter_extra_over_threshold_or_unmeasured_active_actor_ids": context_audit["extra_over_threshold_or_unmeasured_active_actor_ids"],
                                "moving_path_threshold_m": context_audit["moving_path_threshold_m"],
                                "frozen_context_supported_with_subthreshold_active_extras": actor_context_match,
                                "dimension_supported_actor_count": sum(bool(x["source_dimensions_supported"]) for x in mask_rows),
                                "dimension_imputed_actor_ids": imputed_ids,
                                "class_counts": {name: sum(obj.get("source_class") == name for obj in actors)
                                                 for name in sorted({str(obj.get("source_class")) for obj in actors})},
                                "actors": mask_rows},
        "map_support": {k: v for k, v in map_support.items() if k not in ("polygons", "lane_edges", "edge_by_id")},
        "physical_measurements": physical,
        "physical_disposition": readiness,
        "unsupported_or_unmeasured": [
            "source task/legal outcome and right-of-way are not assessed",
            "pedestrian/cyclist behavioral dynamics and source route network are not certified",
            "native pre-entry observation/reward parity and traffic compatibility are not measured",
            "native stage uses the W4 diagnostic GOAL_CONTINUE profile, not the original matrix evaluation protocol",
        ],
    }


def physical_stage(args: argparse.Namespace) -> dict[str, Any]:
    if args.output.exists():
        raise StageError(f"refusing to overwrite stage output: {args.output}")
    inputs = verify_stage_inputs(args.manifest, args.batch_report, args.binding)
    attempt_by_id = {item["candidate_id"]: item for item in inputs["attempts"]}
    rows = []
    for rank, manifest_row in enumerate(inputs["rows"], 1):
        identity = identity_from_manifest_row(manifest_row, inputs["dataset"])
        candidate_id = source_window_identity_sha256(identity)
        attempt = attempt_by_id.get(candidate_id)
        if attempt is None:
            rows.append({"candidate_id": candidate_id, "batch_rank": rank,
                         "identity": identity, "conversion_status": "not_attempted_after_batch_stop",
                         "physical_disposition": {"native_readiness": "blocked_no_conversion_attempt",
                                                   "blocker_codes": ["conversion_attempt_not_present"]}})
            continue
        if attempt.get("attempt_status") != "conversion_output_captured":
            rows.append({"candidate_id": candidate_id, "batch_rank": rank,
                         "identity": identity, "conversion_status": attempt.get("attempt_status"),
                         "physical_disposition": {"native_readiness": "blocked_conversion_not_captured",
                                                   "blocker_codes": ["converted_scene_and_binary_unavailable"]}})
            continue
        binding_row = inputs["binding_by_candidate"][candidate_id]
        item = _one_converted_row(inputs, manifest_row, attempt, binding_row)
        item["conversion_status"] = attempt["attempt_status"]
        item["conversion_producer_status"] = attempt.get("stage_status", {})
        rows.append(item)
    counts: dict[str, int] = {}
    for row in rows:
        status = row["physical_disposition"]["native_readiness"]
        counts[status] = counts.get(status, 0) + 1
    receipt = {
        "schema": OUTPUT_SCHEMA, "mode": "offline_physical_audit_only",
        "ruleset": RULESET, "dataset": inputs["dataset"], "batch": inputs["batch"],
        "candidate_namespace": "source_window_identity_sha256",
        "manifest_sha256": inputs["manifest_sha256"],
        "batch_report_sha256": inputs["batch_report_sha256"],
        "native_binding_sha256": inputs["binding_sha256"],
        "verified_source_raw_windows": inputs["raw_window_receipt"],
        "source_resource_cap_policy": inputs["source_resource_cap_policy"],
        "physical_audit_source_sha256": sha256(PROJECT / "src/geotransfer_gap/validation/audit_physical_source.py"),
        "expected_physical_audit_source_sha256": PHYSICAL_AUDIT_SHA256,
        "stage_status_counts": counts,
        "physical_stage_rows": rows,
        "native_execution": "not_run",
        "technical_pass_count": 0,
        "research_admission": "not_established",
    }
    if receipt["physical_audit_source_sha256"] != PHYSICAL_AUDIT_SHA256:
        raise StageError("reused W4 physical geometry source differs from its accepted fingerprint")
    args.output.mkdir(parents=True, exist_ok=False)
    target = args.output / "physical_stage.json"
    write_json(target, receipt)
    return {"receipt": str(target), "sha256": sha256(target), "rows": len(rows), "counts": counts}


def identity_key(binding_row: dict[str, Any]) -> str:
    identity = binding_row["identity"]
    return ":".join((str(identity["dataset"]), str(identity["recording"]),
                     str(identity["ego_source_id"]), str(identity["first_source_frame"])))


def select_native_runner(dataset: str, capture: str = "accepted-w4-v1") -> dict[str, Any]:
    """Keep frozen W4 as default; expose the one-frame capture runner for exiD only."""
    if capture == "accepted-w4-v1":
        return {"capture": capture, "path": W4_RUNNER, "sha256": W4_RUNNER_SHA256}
    if capture == "exid-frame-once-v2":
        if str(dataset).lower() != "exid":
            raise StageError("exid-frame-once-v2 is scoped to exiD batches")
        return {"capture": capture, "path": EXID_CAPTURE_V2_RUNNER,
                "sha256": EXID_CAPTURE_V2_RUNNER_SHA256}
    raise StageError(f"unsupported native report capture: {capture}")


def assess_native_report(native: dict[str, Any], binding_row: dict[str, Any],
                         scene: dict[str, Any], binding_sha256: str) -> dict[str, Any]:
    expected_id = identity_key(binding_row)
    if native.get("schema") != "geotransfer-gap-levelx-source-aligned-continue-v1":
        raise StageError("native runner report schema mismatch")
    if native.get("profile") != "continue_goal4" or identity_key({"identity": native["identity"]}) != expected_id:
        raise StageError("native runner profile or identity mismatch")
    if native["inputs"].get("binding_sha256") is None:
        raise StageError("native report lacks binding identity")
    settings = native.get("native_settings", {})
    settings_ok = (
        settings.get("dynamics_model") == "classic"
        and settings.get("episode_length") == 91
        and settings.get("goal_behavior") == 4
        and settings.get("termination_mode_from_effective_env_ini") == 0
        and settings.get("collision_behavior_ini") == 2
        and settings.get("offroad_behavior_ini") == 2
        and abs(float(settings.get("collision_shrink_ini", -1)) - 1.0) < 1e-12
        and settings.get("action_type_flag") == 1
        and settings.get("map_ids") == [0]
        and settings.get("resample_frequency") == 0
    )
    expected_input_hashes = {
        "scene_json_sha256": binding_row["files"]["scene_json"]["sha256"],
        "binary_sha256": binding_row["files"]["binary"]["sha256"],
        "tracks_csv_sha256": binding_row["files"]["tracks_csv"]["sha256"],
        "tracks_meta_csv_sha256": binding_row["files"]["tracks_meta_csv"]["sha256"],
        "recording_meta_csv_sha256": binding_row["files"]["recording_meta_csv"]["sha256"],
        "lanelet2_sha256": binding_row["files"]["source_lanelet2"]["sha256"],
        "opendrive_sha256": binding_row["files"]["source_opendrive"]["sha256"],
    }
    native_inputs = native.get("inputs", {})
    inputs_ok = (native_inputs.get("binding_sha256") == binding_sha256
                 and all(native_inputs.get(key) == value for key, value in expected_input_hashes.items())
                 and native_inputs.get("evaluation_ini_sha256") == EXPECTED_EVALUATION_INI_SHA256
                 and native_inputs.get("termination_only_ini_sha256") == EXPECTED_DIAGNOSTIC_INI_SHA256)
    runtime = native.get("runtime", {})
    runtime_ok = (runtime.get("behaviorbench_commit") == "805fe04c6977b60c41c92c31f1a5211fbd704f44"
                  and runtime.get("runtime_source_digest") == EXPECTED_RUNTIME_SOURCE
                  and runtime.get("runtime_binary_sha256") == EXPECTED_RUNTIME_BINARY_SHA256
                  and runtime.get("binding_sha256") == EXPECTED_RUNTIME_BINARY_SHA256
                  and runtime.get("python") == "3.11.18"
                  and runtime.get("numpy") == "1.26.4"
                  and all(runtime.get("thread_environment", {}).get(key) == "1"
                          for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")))
    clock = native.get("native_clock", {})
    raw_frames = native.get("frames", [])
    frames_by_step: dict[int, dict[str, Any]] = {}
    frame_snapshots_identical = True
    raw_frame_steps = []
    for frame in raw_frames:
        step = int(frame["step"])
        raw_frame_steps.append(step)
        prior = frames_by_step.get(step)
        if prior is None:
            frames_by_step[step] = frame
        elif prior != frame:
            frame_snapshots_identical = False
    unique_frames = [frames_by_step[step] for step in sorted(frames_by_step)]
    frame_sequence_ok = (sorted(frames_by_step) == list(range(91))
                         and raw_frame_steps == sorted(raw_frame_steps))
    clock_ok = (clock.get("source_observation_steps") == list(range(91))
                and clock.get("source_time_s") == [step * 0.1 for step in range(91)]
                and clock.get("native_wrapper_ticks_before_observation") == list(range(91))
                and clock.get("native_wrapper_ticks_after_transition") == list(range(1, 91))
                and clock.get("observations") == 91 and clock.get("transitions") == 90
                and clock.get("contiguous_0_through_90") is True
                and clock.get("clock_resets_or_skips") is False
                and frame_sequence_ok and frame_snapshots_identical)
    source_masks = {int(obj["id"]): [bool(x) for x in obj["valid"]] for obj in scene["objects"]}
    frame_mask_mismatches = []
    ego_id = int(binding_row["identity"]["ego_source_id"])
    ego_collision_states = {"vehicle_collision": 0, "offroad": 0, "other_nonzero": 0}
    all_actor_states = {"vehicle_collision": 0, "offroad": 0, "removed_or_stopped": 0}
    ego_collision_events = []
    ego_lifecycle_events = []
    ego_goal_fact_steps = []
    other_actor_events = []
    for frame in unique_frames:
        step = int(frame["step"])
        actor_rows = frame.get("actors", [])
        if [int(x["source_id"]) for x in actor_rows] != [int(x["id"]) for x in scene["objects"]]:
            frame_mask_mismatches.append({"step": step, "reason": "actor_order_or_identity"})
            continue
        for actor in actor_rows:
            sid = int(actor["source_id"])
            source_valid = bool(source_masks[sid][step])
            native_supported = bool(actor["native_pose_supported"])
            if bool(actor["source_valid"]) != source_valid or source_valid != native_supported:
                frame_mask_mismatches.append({"step": step, "source_id": sid,
                                              "source_valid": source_valid,
                                              "captured_source_valid": actor.get("source_valid"),
                                              "native_pose_supported": native_supported})
            collision = int(actor.get("collision_state", 0))
            if collision == 1:
                all_actor_states["vehicle_collision"] += 1
            elif collision == 2:
                all_actor_states["offroad"] += 1
            elif collision != 0:
                all_actor_states["removed_or_stopped"] += 1
            if bool(actor.get("native_removed")) or bool(actor.get("stopped")):
                all_actor_states["removed_or_stopped"] += 1
            if sid == ego_id:
                if collision == 1:
                    ego_collision_states["vehicle_collision"] += 1
                elif collision == 2:
                    ego_collision_states["offroad"] += 1
                elif collision != 0:
                    ego_collision_states["other_nonzero"] += 1
                if collision != 0 or bool(actor.get("native_removed")) or bool(actor.get("stopped")):
                    event = {"step": step, "source_time_s": step * 0.1,
                             "collision_state": collision,
                             "native_removed": bool(actor.get("native_removed")),
                             "stopped": bool(actor.get("stopped")),
                             "collided_before_goal": bool(actor.get("collided_before_goal", False)),
                             "reached_goal_this_episode": bool(actor.get("reached_goal_this_episode", False)),
                             "source_valid": source_valid,
                             "native_pose_supported": native_supported}
                    ego_collision_events.append(event)
                    ego_lifecycle_events.append(event)
                elif bool(actor.get("collided_before_goal", False)):
                    ego_lifecycle_events.append({"step": step, "source_time_s": step * 0.1,
                                                 "collision_state": collision,
                                                 "native_removed": False, "stopped": False,
                                                 "collided_before_goal": bool(actor.get("collided_before_goal", False)),
                                                 "reached_goal_this_episode": False,
                                                 "source_valid": source_valid,
                                                 "native_pose_supported": native_supported})
                if bool(actor.get("reached_goal_this_episode", False)):
                    ego_goal_fact_steps.append(step)
            elif collision != 0 or bool(actor.get("native_removed")) or bool(actor.get("stopped")):
                other_actor_events.append({"step": step, "source_id": sid,
                                           "collision_state": collision,
                                           "native_removed": bool(actor.get("native_removed")),
                                           "stopped": bool(actor.get("stopped"))})
    support = native.get("source_support", {})
    ego_terminal_fact = support.get("first_native_terminal_fact_by_source_actor", {}).get(str(ego_id))
    ego_terminal_fact_active = bool(ego_terminal_fact and (
        ego_terminal_fact.get("removed") or ego_terminal_fact.get("stopped")
        or int(ego_terminal_fact.get("collision_state", 0)) != 0
    ))
    if ego_terminal_fact_active and not ego_lifecycle_events:
        ego_lifecycle_events.append({"source": "source_support.first_native_terminal_fact_by_source_actor",
                                     **ego_terminal_fact})
    max_errors = support.get("max_source_aligned_errors", {})
    expected_masks = [
        {"source_id": int(obj["id"]),
         "source_mask_sha256": source_mask_sha256([int(bool(x)) for x in obj["valid"]])}
        for obj in scene["objects"]
    ]
    binding_masks = [
        {"source_id": int(obj["source_id"]), "source_mask_sha256": obj.get("source_mask_sha256")}
        for obj in binding_row.get("actors", [])
    ]
    runner_masks = [
        {"source_id": int(obj["source_id"]), "source_mask_sha256": obj.get("source_mask_sha256")}
        for obj in support.get("source_actor_mask_and_dimensions_sha256", [])
    ]
    mask_hashes_match = expected_masks == binding_masks == runner_masks
    position_ok = (support.get("compared_source_valid_positions", 0) > 0
                   and float(max_errors.get("position_m", math.inf)) < POSITION_TOLERANCE_M)
    heading_ok = (support.get("compared_source_valid_headings", 0) > 0
                  and float(max_errors.get("heading_rad", math.inf)) < HEADING_TOLERANCE_RAD)
    expected_comparisons = sum(sum(mask) for mask in source_masks.values())
    masks_ok = (mask_hashes_match and not frame_mask_mismatches
                and support.get("source_valid_missing_native_presence_count") == 0
                and support.get("invalid_source_native_presence_count") == 0
                and support.get("compared_source_valid_positions") == expected_comparisons
                and support.get("compared_source_valid_headings") == expected_comparisons
                and support.get("binary_actor_count") == len(scene["objects"])
                and support.get("binary_ego_index") == 0
                and support.get("source_ego_valid_samples") == 91)
    masks_ok = masks_ok and frame_sequence_ok and frame_snapshots_identical
    no_ego_collision_offroad = not any(ego_collision_states.values())
    no_ego_terminal_or_removal = not ego_lifecycle_events
    comparison_counts = {"expected_source_valid_observations": sum(sum(mask) for mask in source_masks.values()),
                         "position_comparisons": support.get("compared_source_valid_positions"),
                         "heading_comparisons": support.get("compared_source_valid_headings"),
                         "mask_mismatch_rows": len(frame_mask_mismatches)}
    blockers = []
    if not inputs_ok: blockers.append("native_runner_input_hash_binding_mismatch")
    if not runtime_ok: blockers.append("native_runtime_provenance_mismatch")
    if not settings_ok: blockers.append("effective_native_profile_or_public_settings_mismatch")
    if not clock_ok: blockers.append("native_observation_transition_clock_mismatch")
    if not position_ok: blockers.append("position_fidelity_at_or_above_1e-4m_or_missing")
    if not heading_ok: blockers.append("heading_fidelity_at_or_above_1e-4rad_or_missing")
    if not masks_ok: blockers.append("source_native_actor_mask_or_presence_mismatch")
    if not no_ego_collision_offroad: blockers.append("observed_ego_collision_or_offroad")
    if not no_ego_terminal_or_removal: blockers.append("observed_ego_terminal_or_removal")
    status = "source_aligned_native_fidelity_supported_diagnostic_only" if not blockers else "native_diagnostic_not_technically_supported"
    return {
        "native_status": status,
        "blocker_codes": blockers,
        "effective_settings_supported": settings_ok,
        "runner_inputs_match_binding": inputs_ok,
        "runtime_provenance_supported": runtime_ok,
        "fixed_clock_supported": clock_ok,
        "native_frame_snapshot_structure": {
            "raw_frame_rows": len(raw_frames), "unique_observation_steps": len(unique_frames),
            "contiguous_steps_0_through_90": frame_sequence_ok,
            "duplicate_snapshots_identical": frame_snapshots_identical,
        },
        "aggregate_nonzero_native_terminal_flag_transition_count_recorded_not_used_as_clock_gate": clock.get("nonzero_native_terminal_flag_transition_count"),
        "source_masks_and_presence_supported": masks_ok,
        "source_mask_comparison": {**comparison_counts, "binding_hashes_match_scene_and_capture": mask_hashes_match},
        "max_position_error_m": max_errors.get("position_m"),
        "max_heading_error_rad": max_errors.get("heading_rad"),
        "position_tolerance_m_strict_less_than": POSITION_TOLERANCE_M,
        "heading_tolerance_rad_strict_less_than": HEADING_TOLERANCE_RAD,
        "ego_collision_offroad_observations": ego_collision_states,
        "ego_collision_offroad_or_removal_events": ego_collision_events[:64],
        "ego_terminal_or_removal_events": ego_lifecycle_events[:64],
        "ego_goal_fact_steps_continue_profile_nonblocking": ego_goal_fact_steps,
        "ego_first_native_terminal_fact": ego_terminal_fact,
        "all_actor_collision_offroad_and_removal_observations": all_actor_states,
        "other_actor_collision_offroad_or_removal_events": other_actor_events[:64],
        "births": support.get("late_birth_events"),
        "exits": support.get("source_exit_events"),
        "missing_valid_actor_samples": support.get("source_valid_missing_native_presence_count"),
        "invalid_source_native_presence_count": support.get("invalid_source_native_presence_count"),
        "unresolved_mask_examples": frame_mask_mismatches[:64],
        "native_report_identity": native.get("identity"),
        "first_native_terminal_fact_for_ego": support.get("first_native_terminal_fact_by_source_actor", {}).get(str(ego_id)),
        "research_admission": "not_established",
    }


def native_stage(args: argparse.Namespace) -> dict[str, Any]:
    if args.output.exists():
        raise StageError(f"refusing to overwrite native diagnostic output: {args.output}")
    inputs = verify_stage_inputs(args.manifest, args.batch_report, args.binding)
    physical_path = args.physical_receipt.resolve()
    physical = read_json(physical_path)
    if physical.get("schema") != OUTPUT_SCHEMA or physical.get("ruleset") != RULESET:
        raise StageError("physical-stage receipt schema/ruleset mismatch")
    if (physical.get("manifest_sha256") != inputs["manifest_sha256"]
            or physical.get("batch_report_sha256") != inputs["batch_report_sha256"]
            or physical.get("native_binding_sha256") != inputs["binding_sha256"]):
        raise StageError("physical-stage receipt is not bound to these source artifacts")
    candidates = {row["candidate_id"]: row for row in physical.get("physical_stage_rows", [])}
    stage_row = candidates.get(args.candidate_id)
    if stage_row is None:
        raise StageError("candidate ID is absent from the physical-stage receipt")
    readiness = stage_row.get("physical_disposition", {}).get("native_readiness")
    if readiness != "ready_for_separate_native_diagnostic":
        raise StageError(f"candidate is not physically ready for native diagnostic: {readiness}")
    binding_row = inputs["binding_by_candidate"].get(args.candidate_id)
    if not binding_row or binding_row.get("native_scope") != "included_if_launched":
        raise StageError("candidate is excluded from the converter's sample-85 route scope")
    current_attempt = next((x for x in inputs["attempts"] if x["candidate_id"] == args.candidate_id), None)
    if not current_attempt or current_attempt.get("attempt_status") != "conversion_output_captured":
        raise StageError("candidate lacks a captured conversion attempt")
    physical_path_digest = sha256(physical_path)
    runner = select_native_runner(inputs["dataset"], getattr(args, "runner_capture", "accepted-w4-v1"))
    if sha256(runner["path"]) != runner["sha256"]:
        raise StageError(f"native source-aligned runner fingerprint mismatch: {runner['capture']}")
    if not PYTHON_BIN.is_file() or not W4_WORKTREE.is_dir():
        raise StageError("pinned W4 Python or source worktree is unavailable")
    if args.output.exists():
        raise StageError(f"refusing to overwrite native diagnostic output: {args.output}")
    args.output.mkdir(parents=True, exist_ok=False)
    identity = identity_key(binding_row)
    runner_output = args.output / "runner_output"
    command = [str(PYTHON_BIN), str(runner["path"]), "--binding", str(inputs["binding_path"]),
               "--identity", identity, "--profile", "continue_goal4", "--output", str(runner_output)]
    env = dict(os.environ)
    env.update({
        "GEOTRANSFER_PROJECT": str(MAIN_PROJECT),
        "GEOTRANSFER_RUNS": str(args.output / "runs"),
        "GEOTRANSFER_BENCH": str(BEHAVIOR_BENCH),
        "GEOTRANSFER_SOURCE": str(LEVELX_SOURCE_ROOT / "inD-dataset-v1.1"),
        "PYTHONPATH": str(W4_WORKTREE / "src"),
        "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
        "PYTHONHASHSEED": "0", "CUDA_VISIBLE_DEVICES": "",
        "MPLCONFIGDIR": str(args.output / "mplconfig"),
    })
    Path(env["GEOTRANSFER_RUNS"]).mkdir(parents=True, exist_ok=True)
    Path(env["MPLCONFIGDIR"]).mkdir(parents=True, exist_ok=True)
    (args.output / "native_stdout.log").write_text("")
    (args.output / "native_stderr.log").write_text("")
    process = subprocess.run(command, cwd=MAIN_PROJECT, env=env, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    stdout_path, stderr_path = args.output / "native_stdout.log", args.output / "native_stderr.log"
    stdout_path.write_text(process.stdout)
    stderr_path.write_text(process.stderr)
    runner_report_path = runner_output / "report.json"
    runner_report = read_json(runner_report_path) if runner_report_path.is_file() else None
    scene = read_json(binding_row["files"]["scene_json"]["path"])
    native_assessment = assess_native_report(runner_report, binding_row, scene, inputs["binding_sha256"]) if runner_report else {
        "native_status": "native_process_failed_without_report", "blocker_codes": ["runner_report_not_emitted"],
        "research_admission": "not_established",
    }
    if process.returncode != 0 and "native_process_nonzero_exit" not in native_assessment["blocker_codes"]:
        native_assessment["blocker_codes"].append("native_process_nonzero_exit")
        native_assessment["native_status"] = "native_diagnostic_not_technically_supported"
    receipt = {
        "schema": OUTPUT_SCHEMA, "mode": "one_candidate_w4_source_aligned_native_diagnostic",
        "runner_capture": runner["capture"],
        "ruleset": RULESET, "candidate_id": args.candidate_id,
        "candidate_rank": stage_row["batch_rank"], "identity": binding_row["identity"],
        "input_receipts": {
            "manifest_sha256": inputs["manifest_sha256"],
            "batch_report_sha256": inputs["batch_report_sha256"],
            "native_binding_sha256": inputs["binding_sha256"],
            "physical_stage_path": str(physical_path), "physical_stage_sha256": physical_path_digest,
            "scene_json_sha256": binding_row["files"]["scene_json"]["sha256"],
            "binary_sha256": binding_row["files"]["binary"]["sha256"],
        },
        "runner": {"path": str(runner["path"]), "sha256": runner["sha256"],
                   "capture": runner["capture"],
                   "command": command, "returncode": process.returncode,
                   "stdout_log": {"path": str(stdout_path), "sha256": sha256(stdout_path)},
                   "stderr_log": {"path": str(stderr_path), "sha256": sha256(stderr_path)},
                   "report": ({"path": str(runner_report_path), "sha256": sha256(runner_report_path)}
                              if runner_report_path.is_file() else None),
                   "profile": "continue_goal4", "threads": 1, "cpu_only": True},
        "native_assessment": native_assessment,
        "source_task_result": "not_assessed", "research_admission": "not_established",
    }
    write_json(args.output / "native_stage.json", receipt)
    return {"receipt": str(args.output / "native_stage.json"),
            "sha256": sha256(args.output / "native_stage.json"),
            "native_status": native_assessment["native_status"], "returncode": process.returncode}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("physical", "native"):
        sub = subparsers.add_parser(name)
        sub.add_argument("--manifest", type=Path, required=True)
        sub.add_argument("--batch-report", type=Path, required=True)
        sub.add_argument("--binding", type=Path, required=True)
        if name == "physical":
            sub.add_argument("--output", type=Path, required=True)
        else:
            sub.add_argument("--physical-receipt", type=Path, required=True)
            sub.add_argument("--candidate-id", required=True)
            sub.add_argument("--runner-capture", choices=("accepted-w4-v1", "exid-frame-once-v2"),
                             default="accepted-w4-v1")
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = physical_stage(args) if args.command == "physical" else native_stage(args)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
