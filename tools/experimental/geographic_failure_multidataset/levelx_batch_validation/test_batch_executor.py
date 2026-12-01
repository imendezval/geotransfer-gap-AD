"""Bounded synthetic tests for the frozen LevelX batch preflight boundary."""

from __future__ import annotations

import importlib.util
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("batch_executor", HERE / "batch_executor.py")
batch_executor = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(batch_executor)
HELPER = importlib.util.spec_from_file_location(
    "levelx_task_selection",
    HERE.parents[3] / "src/geotransfer_gap/sources/levelx_task_selection.py",
)
levelx_task_selection = importlib.util.module_from_spec(HELPER)
assert HELPER.loader is not None
HELPER.loader.exec_module(levelx_task_selection)


def fake_row(rank: int, context: list[int] | None = None, recording: int | None = None) -> dict:
    identity = {
        "dataset": "exid",
        "version": "2.1",
        "site": rank % 7,
        "recording": rank if recording is None else recording,
        "ego_source_id": 10_000 + rank,
        "task_family": "longitudinal_following",
        "first_source_frame": 1000 + rank * 500,
        "last_source_frame": 1225 + rank * 500,
    }
    return {
        "candidate_id": levelx_task_selection.source_window_identity_sha256({
            "dataset": identity["dataset"], "version": identity["version"],
            "site": identity["site"], "recording": identity["recording"],
            "ego_track_id": identity["ego_source_id"], "family": identity["task_family"],
            "first_frame": identity["first_source_frame"], "last_frame": identity["last_source_frame"],
        }),
        "dataset": identity["dataset"],
        "version": identity["version"],
        "site": identity["site"],
        "recording": identity["recording"],
        "ego_source_id": identity["ego_source_id"],
        "task_family": identity["task_family"],
        "first_source_frame": identity["first_source_frame"],
        "last_source_frame": identity["last_source_frame"],
        "task_phase": "phase",
        "event_source_frame": None,
        "source_rate_hz": 25,
        "output_sample_count": 91,
        "batch": "B1",
        "selection_rank": rank,
        "source_status": "source_eligible_primary",
        "technical_status": "not_run_source_only",
        "full_source_moving_context_track_ids": context or [10_000 + rank, 20_000 + rank],
        "tracks_csv_path": f"/source/{rank}_tracks.csv",
        "tracks_csv_sha256": "a" * 64,
        "tracks_meta_csv_path": f"/source/{rank}_tracksMeta.csv",
        "tracks_meta_csv_sha256": "b" * 64,
        "recording_meta_csv_path": f"/source/{rank}_recordingMeta.csv",
        "recording_meta_csv_sha256": "c" * 64,
        "lanelet2_map_path": f"/source/map{rank}.osm",
        "lanelet2_map_sha256": "d" * 64,
        "opendrive_map_path": f"/source/map{rank}.xodr",
        "opendrive_map_sha256": "e" * 64,
        "site_map_preflight_path": f"/source/site{rank}.json",
        "site_map_preflight_sha256": "9" * 64,
        "candidate_evidence_path": f"/source/evidence{rank}.json",
        "candidate_evidence_sha256": "f" * 64,
        "source_protocol_sha256": "1" * 64,
        "cohort_independence_receipt_sha256": "2" * 64,
        "source_window_raw_sha256": "3" * 64,
        "ego_source_mask": [1] * 91,
        "ego_source_mask_sha256": levelx_task_selection.source_mask_sha256([1] * 91),
    }


def manifest(rows: list[dict]) -> dict:
    return {
        "schema": "geotransfer-gap-w5a-exid-candidate-manifest-v1",
        "protocol_sha256": "1" * 64,
        "selection": {"batches": {"B1": rows}},
    }


class BatchContractTests(unittest.TestCase):
    def test_exid_catalog_receipt_validator_accepts_matching_primary_order(self) -> None:
        protocol_sha = "1" * 64
        with tempfile.TemporaryDirectory() as tmp:
            census_path = Path(tmp) / "census.json"
            independence_path = Path(tmp) / "independence.json"
            ids = ["a" * 64, "b" * 64]
            census_path.write_text(json.dumps({"schema": "census-v1", "protocol_sha256": protocol_sha}))
            independence_path.write_text(json.dumps({
                "protocol_sha256": protocol_sha,
                "pass": True,
                "conflicting_pair_count": 0,
                "primary_count": 2,
                "pair_count": 1,
                "primary_rows": [{"candidate_id": candidate_id} for candidate_id in ids],
            }))
            result = batch_executor.verify_exid_receipts(
                {"selection": {"primaries": [{"candidate_id": candidate_id} for candidate_id in ids]},
                 "source_census": {}},
                [("source_census", census_path, "c" * 64),
                 ("independence_receipt", independence_path, "d" * 64)],
                protocol_sha,
            )
            self.assertEqual(result["independence"]["primary_count"], 2)
            self.assertEqual(result["independence"]["pair_count"], 1)

    def test_row_count_caps_expand_only_for_the_exact_exid_v4_packet(self) -> None:
        v4 = batch_executor._track_row_count_policy(
            "exid", batch_executor.EXID_V4_MANIFEST_SHA256,
            batch_executor.EXID_V4_PROTOCOL_SHA256,
        )
        self.assertEqual(v4["contract"], "exid_w5a_v4_exact_manifest_protocol")
        self.assertEqual(v4["per_recording"], 1_250_000)
        self.assertEqual(v4["total"], 9_000_000)

        legacy_exid = batch_executor._track_row_count_policy(
            "exid", "a" * 64, "0df566c1822159d192a2b9208124b544775a50a15f12c8fdb385c1543d30036c"
        )
        round_limits = batch_executor._track_row_count_policy(
            "round", batch_executor.ROUND_MANIFEST_SHA256,
            batch_executor.ROUND_PROTOCOL_REPORT_SHA256,
        )
        for policy in (legacy_exid, round_limits):
            self.assertEqual(policy["per_recording"], 600_000)
            self.assertEqual(policy["total"], 6_000_000)

    def test_row_count_caps_reject_partial_v4_identity_matches(self) -> None:
        with self.assertRaisesRegex(batch_executor.PreflightError, "exact v4 manifest and protocol"):
            batch_executor._track_row_count_policy(
                "exid", "a" * 64, batch_executor.EXID_V4_PROTOCOL_SHA256
            )
        with self.assertRaisesRegex(batch_executor.PreflightError, "exact v4 manifest and protocol"):
            batch_executor._track_row_count_policy(
                "exid", batch_executor.EXID_V4_MANIFEST_SHA256, "b" * 64
            )
        with self.assertRaisesRegex(batch_executor.PreflightError, "exact v4 manifest and protocol"):
            batch_executor._track_row_count_policy(
                "round", "a" * 64, batch_executor.EXID_V4_PROTOCOL_SHA256
            )

    def test_v4_row_count_pins_follow_protocol_and_manifest_schemas(self) -> None:
        protocol_pin = {
            "path": "runs/geographic_failure_multidataset/exid_batch_v2_preflight/selected_row_counts.json",
            "sha256": batch_executor.EXID_V4_ROW_COUNT_PREFLIGHT_SHA256,
            "selected_count": 21,
            "track_csv_total_logical_rows": 6_760_945,
            "max_track_csv_logical_rows": 924_938,
            "csv_record_and_physical_line_counts_all_match": True,
        }
        manifest_pin = {
            "path": protocol_pin["path"],
            "sha256": protocol_pin["sha256"],
            "selected_count": 21,
            "total_logical_rows": 6_760_945,
            "max_rows_per_recording": 924_938,
        }
        verified = batch_executor._validate_exid_v4_row_count_pins(protocol_pin, manifest_pin)
        self.assertEqual(verified["total_logical_rows"], 6_760_945)
        self.assertEqual(verified["max_rows_per_recording"], 924_938)
        bad_protocol = {**protocol_pin, "max_track_csv_logical_rows": 924_939}
        with self.assertRaisesRegex(batch_executor.PreflightError, "protocol no longer pins"):
            batch_executor._validate_exid_v4_row_count_pins(bad_protocol, manifest_pin)
        bad_manifest = {**manifest_pin, "max_rows_per_recording": 924_939}
        with self.assertRaisesRegex(batch_executor.PreflightError, "manifest does not bind"):
            batch_executor._validate_exid_v4_row_count_pins(protocol_pin, bad_manifest)

    def test_tracks_scanner_applies_explicit_row_caps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tracks.csv"
            ego_rows = [{"trackId": "17", "frame": str(frame), "xCenter": str(frame / 10)}
                        for frame in range(226)]
            context_rows = [
                {"trackId": "99", "frame": "0", "xCenter": "100"},
                {"trackId": "99", "frame": "1", "xCenter": "101"},
            ]
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["trackId", "frame", "xCenter"])
                writer.writeheader()
                writer.writerows([*ego_rows, *context_rows])
            identity = {"dataset": "exid", "version": "2.1", "site": 1,
                        "recording": 1, "ego_track_id": 17, "family": "longitudinal_following",
                        "first_frame": 0, "last_frame": 225}
            row = {
                "candidate_id": levelx_task_selection.source_window_identity_sha256(identity),
                "dataset": "exid", "version": "2.1", "site": 1, "recording": 1,
                "ego_id": 17, "family": "longitudinal_following", "first_frame": 0,
                "last_frame": 225, "tracks": (path, hashlib.sha256(path.read_bytes()).hexdigest()),
                "raw_window_sha256": levelx_task_selection.source_window_rows_sha256(identity, ego_rows),
                "raw_window_row_count": 226,
            }
            checked = batch_executor._verify_tracks_and_raw_windows(
                [row], max_rows_per_recording=228, max_rows_total=228
            )
            self.assertEqual(checked[0]["candidate_windows_verified"], 1)
            with self.assertRaisesRegex(batch_executor.PreflightError, "per-recording row cap"):
                batch_executor._verify_tracks_and_raw_windows(
                    [row], max_rows_per_recording=227, max_rows_total=228
                )
            with self.assertRaisesRegex(batch_executor.PreflightError, "total row cap"):
                batch_executor._verify_tracks_and_raw_windows(
                    [row], max_rows_per_recording=228, max_rows_total=227
                )

    def test_accepts_exact_ordered_twelve_eligible_primaries(self) -> None:
        rows = batch_executor.normalize_batch(manifest([fake_row(i) for i in range(1, 13)]), "exid", "B1")
        self.assertEqual(len(rows), 12)
        self.assertEqual([row["selection_rank"] for row in rows], list(range(1, 13)))

    def test_rejects_wrong_batch_size(self) -> None:
        with self.assertRaisesRegex(batch_executor.PreflightError, "exactly 12"):
            batch_executor.normalize_batch(manifest([fake_row(i) for i in range(1, 12)]), "exid", "B1")

    def test_rejects_order_change(self) -> None:
        rows = [fake_row(i) for i in range(1, 13)]
        rows[1], rows[2] = rows[2], rows[1]
        with self.assertRaisesRegex(batch_executor.PreflightError, "ascending selection order"):
            batch_executor.normalize_batch(manifest(rows), "exid", "B1")

    def test_rejects_reused_recording_actor_context(self) -> None:
        rows = [fake_row(i) for i in range(1, 13)]
        rows[1] = fake_row(2, context=[10_001, 20_002], recording=1)
        with self.assertRaisesRegex(batch_executor.PreflightError, "source independence"):
            batch_executor.normalize_batch(manifest(rows), "exid", "B1")

    def test_reserve_cannot_enter_primary_batch(self) -> None:
        rows = [fake_row(i) for i in range(1, 13)]
        rows[4]["source_status"] = "source_eligible_reserve"
        with self.assertRaisesRegex(batch_executor.PreflightError, "eligible source primary"):
            batch_executor.normalize_batch(manifest(rows), "exid", "B1")

    def test_round_adapter_checks_shared_identity_and_row_order(self) -> None:
        rows = []
        for rank in range(1, 13):
            identity = {
                "dataset": "round", "version": "1.1", "site": rank % 3,
                "recording": rank, "ego_track_id": 30_000 + rank,
                "family": "site0_mapped_control", "first_frame": rank * 500,
                "last_frame": rank * 500 + 225,
            }
            rows.append({
                "dataset": "round", "version": "1.1", "site": identity["site"],
                "recording": rank, "ego_track_id": identity["ego_track_id"],
                "family": identity["family"], "first_frame": identity["first_frame"],
                "last_frame": identity["last_frame"],
                "identity_sha256": levelx_task_selection.source_window_identity_sha256(identity),
                "dataset_identity": {"dataset": "round", "version": "1.1"},
                "batch": "B1", "batch_rank": rank, "global_selection_order": rank,
                "source_status": "preregistered_source_candidate_only",
                "source_eligibility_status": "eligible_source_only",
                "native_status": "not_run", "conversion_status": "not_run",
                "source_window_rows_sha256": "4" * 64,
                "source_window_raw_row_count": 226,
                "source_files": {
                    key: {"path": f"/source/{rank}_{key}", "sha256": "5" * 64}
                    for key in ("tracks_csv", "tracks_meta_csv", "recording_meta_csv", "lanelet2_map", "opendrive_map")
                },
                "source_phase_evidence": {},
                "full_source_context_track_ids": [40_000 + rank],
            })
        source_manifest = {"schema": "geotransfer-gap-round-source-primary-batches-v1", "primaries": rows}
        normalized = batch_executor.normalize_batch(source_manifest, "round", "B1")
        self.assertEqual(len(normalized), 12)
        self.assertEqual([row["batch_rank"] for row in normalized], list(range(1, 13)))
        bad_identity = json.loads(json.dumps(source_manifest))
        bad_identity["primaries"][0]["dataset_identity"]["version"] = "9.0"
        with self.assertRaisesRegex(batch_executor.PreflightError, "release identity mismatch"):
            batch_executor.normalize_batch(bad_identity, "round", "B1")
        bad_order = json.loads(json.dumps(source_manifest))
        bad_order["primaries"][0], bad_order["primaries"][1] = (
            bad_order["primaries"][1], bad_order["primaries"][0]
        )
        with self.assertRaisesRegex(batch_executor.PreflightError, "batch_rank order"):
            batch_executor.normalize_batch(bad_order, "round", "B1")

    def test_verifies_source_window_digest_from_original_csv_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tracks.csv"
            raw_rows = [{"trackId": "17", "frame": str(frame), "xCenter": str(frame / 10)}
                        for frame in range(226)]
            context_rows = [{"trackId": "18", "frame": str(frame), "xCenter": str(frame / 5)}
                            for frame in range(0, 226, 2)]
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["trackId", "frame", "xCenter"])
                writer.writeheader()
                writer.writerows([*raw_rows, *context_rows])
            identity = {"dataset": "exid", "version": "2.1", "site": 1,
                        "recording": 1, "ego_track_id": 17, "family": "longitudinal_following",
                        "first_frame": 0, "last_frame": 225}
            row = {
                "candidate_id": levelx_task_selection.source_window_identity_sha256(identity),
                "dataset": "exid", "version": "2.1", "site": 1, "recording": 1,
                "ego_id": 17, "family": "longitudinal_following", "first_frame": 0,
                "last_frame": 225, "tracks": (path, hashlib.sha256(path.read_bytes()).hexdigest()),
                "raw_window_sha256": levelx_task_selection.source_window_rows_sha256(identity, raw_rows),
                "raw_window_row_count": 226,
            }
            before_stat = path.stat()
            before_bytes = path.read_bytes()
            checked = batch_executor._verify_tracks_and_raw_windows([row])
            self.assertEqual(checked[0]["candidate_windows_verified"], 1)
            after_stat = path.stat()
            self.assertEqual(path.read_bytes(), before_bytes)
            self.assertEqual(after_stat.st_mtime_ns, before_stat.st_mtime_ns)
            row["raw_window_sha256"] = "0" * 64
            with self.assertRaisesRegex(batch_executor.PreflightError, "raw source-window hash mismatch"):
                batch_executor._verify_tracks_and_raw_windows([row])

    @staticmethod
    def _round_window_fixture(path: Path) -> tuple[dict, list[dict], list[dict]]:
        identity = {"dataset": "round", "version": "1.1", "site": 1,
                    "recording": 0, "ego_track_id": 17, "family": "mapped_entry",
                    "first_frame": 0, "last_frame": 225}
        ego_rows = [{"trackId": "17", "frame": str(frame), "xCenter": str(frame / 10),
                     "yCenter": "0"} for frame in range(226)]
        context_rows = [{"trackId": "18", "frame": str(frame), "xCenter": str(frame / 5),
                         "yCenter": "1"} for frame in range(0, 226, 2)]
        raw_rows = [*ego_rows, *context_rows]
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["trackId", "frame", "xCenter", "yCenter"])
            writer.writeheader()
            writer.writerows(raw_rows)
        return identity, ego_rows, raw_rows

    def test_round_hashes_every_source_row_and_separately_checks_ego_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "round_tracks.csv"
            identity, ego_rows, raw_rows = self._round_window_fixture(path)
            row = {
                "candidate_id": levelx_task_selection.source_window_identity_sha256(identity),
                **identity,
                "ego_id": identity["ego_track_id"],
                "tracks": (path, hashlib.sha256(path.read_bytes()).hexdigest()),
                "raw_window_sha256": levelx_task_selection.source_window_rows_sha256(identity, raw_rows),
                "raw_window_row_count": len(raw_rows),
            }
            checked = batch_executor._verify_tracks_and_raw_windows([row])
            self.assertEqual(checked[0]["candidate_windows_verified"], 1)
            self.assertEqual(len(ego_rows), 226)
            self.assertGreater(row["raw_window_row_count"], len(ego_rows))

    def test_round_rejects_ego_only_digest_for_full_source_crop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "round_tracks.csv"
            identity, ego_rows, raw_rows = self._round_window_fixture(path)
            row = {
                "candidate_id": levelx_task_selection.source_window_identity_sha256(identity),
                **identity,
                "ego_id": identity["ego_track_id"],
                "tracks": (path, hashlib.sha256(path.read_bytes()).hexdigest()),
                "raw_window_sha256": levelx_task_selection.source_window_rows_sha256(identity, ego_rows),
                "raw_window_row_count": len(raw_rows),
            }
            with self.assertRaisesRegex(batch_executor.PreflightError, "raw source-window hash mismatch"):
                batch_executor._verify_tracks_and_raw_windows([row])

    def test_round_rejects_duplicate_ego_frame_even_with_matching_full_crop_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "round_tracks.csv"
            identity, _ego_rows, raw_rows = self._round_window_fixture(path)
            duplicate = dict(raw_rows[10])
            raw_rows.insert(11, duplicate)
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["trackId", "frame", "xCenter", "yCenter"])
                writer.writeheader()
                writer.writerows(raw_rows)
            row = {
                "candidate_id": levelx_task_selection.source_window_identity_sha256(identity),
                **identity,
                "ego_id": identity["ego_track_id"],
                "tracks": (path, hashlib.sha256(path.read_bytes()).hexdigest()),
                "raw_window_sha256": levelx_task_selection.source_window_rows_sha256(identity, raw_rows),
                "raw_window_row_count": len(raw_rows),
            }
            with self.assertRaisesRegex(batch_executor.PreflightError, "duplicate or missing frame"):
                batch_executor._verify_tracks_and_raw_windows([row])

    def test_launch_receipt_requires_exact_acceptance_and_single_worker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            executor_sha = "e" * 64
            producer_sha = "f" * 64
            acceptance_path = temp / "acceptance.json"
            acceptance_path.write_text(json.dumps({
                "status": "accepted", "manifest_sha256": "a" * 64,
                "protocol_sha256": "b" * 64, "dataset": "exid", "batch": "B1",
                "candidate_ids": ["c" * 64], "reviewer_id": "independent-reviewer",
                "executor_protocol": batch_executor.EXECUTOR_PROTOCOL,
                "executor_sha256": executor_sha,
                "executor_protocol_sha256": "9" * 64,
                "producer_fingerprints_sha256": producer_sha,
                "source_preflight_sha256": "8" * 64,
                "scratch_scope": None,
            }))
            launch_path = temp / "launch.json"
            launch_path.write_text(json.dumps({
                "status": "authorized", "manifest_sha256": "a" * 64,
                "acceptance_sha256": batch_executor.digest(acceptance_path),
                "dataset": "exid", "batch": "B1", "candidate_ids": ["c" * 64],
                "executor_protocol": batch_executor.EXECUTOR_PROTOCOL,
                "executor_sha256": executor_sha,
                "executor_protocol_sha256": "9" * 64,
                "producer_fingerprints_sha256": producer_sha,
                "source_preflight_sha256": "8" * 64,
                "scratch_scope": None,
                "worker_processes": 1, "numeric_threads": 1,
                "stage_scope": "source_conversion_only",
            }))
            gates = batch_executor.gate_receipts(acceptance_path, launch_path,
                "a" * 64, "b" * 64, "exid", "B1", ["c" * 64],
                executor_sha256=executor_sha,
                producer_fingerprints_sha256=producer_sha,
                executor_protocol_sha256="9" * 64,
                source_preflight_sha256="8" * 64)
            self.assertTrue(gates["may_execute"])
            launch = json.loads(launch_path.read_text())
            launch["worker_processes"] = 2
            launch_path.write_text(json.dumps(launch))
            with self.assertRaisesRegex(batch_executor.PreflightError, "one worker"):
                batch_executor.gate_receipts(acceptance_path, launch_path,
                    "a" * 64, "b" * 64, "exid", "B1", ["c" * 64],
                    executor_sha256=executor_sha,
                    producer_fingerprints_sha256=producer_sha,
                    executor_protocol_sha256="9" * 64,
                    source_preflight_sha256="8" * 64)

    def test_scratch_gate_binds_the_exact_frozen_order_and_prefix(self) -> None:
        candidate_ids = ["a" * 64, "b" * 64, "c" * 64]
        selected_ids = candidate_ids[:1]
        scope = {
            "kind": "ordered_prefix_source_conversion_scratch",
            "limit": 1,
            "candidate_ids": selected_ids,
            "full_frozen_order_retained": True,
            "native_execution": "not_authorized",
            "model_execution": "not_authorized",
        }
        executor_sha = "e" * 64
        producer_sha = "f" * 64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            acceptance_path = root / "acceptance.json"
            acceptance_path.write_text(json.dumps({
                "status": "accepted", "manifest_sha256": "1" * 64,
                "protocol_sha256": "2" * 64, "dataset": "round", "batch": "B1",
                "candidate_ids": candidate_ids, "reviewer_id": "independent-reviewer",
                "executor_protocol": batch_executor.EXECUTOR_PROTOCOL,
                "executor_sha256": executor_sha,
                "executor_protocol_sha256": "9" * 64,
                "producer_fingerprints_sha256": producer_sha,
                "source_preflight_sha256": "8" * 64,
                "scratch_scope": scope,
            }))
            launch_path = root / "launch.json"
            launch_path.write_text(json.dumps({
                "status": "authorized", "manifest_sha256": "1" * 64,
                "protocol_sha256": "2" * 64,
                "acceptance_sha256": batch_executor.digest(acceptance_path),
                "dataset": "round", "batch": "B1", "candidate_ids": candidate_ids,
                "executor_protocol": batch_executor.EXECUTOR_PROTOCOL,
                "executor_sha256": executor_sha,
                "executor_protocol_sha256": "9" * 64,
                "producer_fingerprints_sha256": producer_sha,
                "source_preflight_sha256": "8" * 64,
                "scratch_scope": scope,
                "worker_processes": 1, "numeric_threads": 1,
                "stage_scope": "source_conversion_only",
            }))
            gates = batch_executor.gate_receipts(
                acceptance_path, launch_path, "1" * 64, "2" * 64,
                "round", "B1", candidate_ids, scratch_limit=1,
                executor_sha256=executor_sha,
                producer_fingerprints_sha256=producer_sha,
                executor_protocol_sha256="9" * 64,
                source_preflight_sha256="8" * 64,
            )
            self.assertTrue(gates["may_execute"])
            self.assertEqual(gates["selected_candidate_ids"], selected_ids)
            self.assertEqual(gates["scratch_scope"], scope)

            launch = json.loads(launch_path.read_text())
            launch["candidate_ids"] = list(reversed(candidate_ids))
            launch_path.write_text(json.dumps(launch))
            with self.assertRaisesRegex(batch_executor.PreflightError, "candidate order"):
                batch_executor.gate_receipts(
                    acceptance_path, launch_path, "1" * 64, "2" * 64,
                    "round", "B1", candidate_ids, scratch_limit=1,
                    executor_sha256=executor_sha,
                    producer_fingerprints_sha256=producer_sha,
                    executor_protocol_sha256="9" * 64,
                    source_preflight_sha256="8" * 64,
                )

            with self.assertRaisesRegex(batch_executor.PreflightError, "proper prefix"):
                batch_executor.gate_receipts(
                    acceptance_path, launch_path, "1" * 64, "2" * 64,
                    "round", "B1", candidate_ids, scratch_limit=3,
                    executor_sha256=executor_sha,
                    producer_fingerprints_sha256=producer_sha,
                    executor_protocol_sha256="9" * 64,
                    source_preflight_sha256="8" * 64,
                )

    def test_executor_roots_resolve_main_and_nested_worktree(self) -> None:
        worktree_root = Path(__file__).resolve().parents[4]
        main_script = batch_executor.MAIN_PROJECT / Path(
            "tools/experimental/geographic_failure_multidataset/levelx_batch_validation/batch_executor.py"
        )
        self.assertEqual(batch_executor.PROJECT, worktree_root)
        self.assertEqual(main_script.resolve().parents[4], batch_executor.MAIN_PROJECT)
        self.assertEqual(batch_executor.resolve_main_project(worktree_root), batch_executor.MAIN_PROJECT)
        self.assertEqual(
            batch_executor.resolve_main_project(batch_executor.MAIN_PROJECT),
            batch_executor.MAIN_PROJECT,
        )

    def test_versioned_producers_pin_levelx_and_reject_stale_shared_entrypoint(self) -> None:
        receipt = batch_executor.verify_producers()
        self.assertEqual(
            receipt["levelx_converter"]["sha256"],
            batch_executor.LEVELX_V1_PRODUCERS["levelx_converter"],
        )
        self.assertEqual(
            receipt["levelx_lanelet_map_producer"]["sha256"],
            batch_executor.LEVELX_V1_PRODUCERS["levelx_lanelet_map_producer"],
        )
        self.assertEqual(
            receipt["shared_lanelet_geometry_helpers"]["sha256"],
            batch_executor.LEVELX_V1_PRODUCERS["shared_lanelet_geometry_helpers"],
        )
        original = batch_executor.PRODUCER_PATHS["levelx_converter"]
        try:
            batch_executor.PRODUCER_PATHS["levelx_converter"] = (
                batch_executor.PROJECT / "src/geotransfer_gap/conversion/pipeline.py"
            )
            with self.assertRaisesRegex(batch_executor.PreflightError, "levelx_converter"):
                batch_executor.verify_producers()
        finally:
            batch_executor.PRODUCER_PATHS["levelx_converter"] = original

    def test_levelx_source_missing_release_and_unsupported_dataset_fail_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported LevelX dataset"):
            batch_executor.LevelXSource("highd", Path("/not-used"))
        with tempfile.TemporaryDirectory() as tmp:
            adapter = batch_executor.LevelXSource("round", Path(tmp))
            with self.assertRaisesRegex(FileNotFoundError, "Missing round source file"):
                adapter.load_tracks(SimpleNamespace(recording=2, ego=70), [0.0])

    def test_levelx_source_rejects_unsupported_actor_class(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "round-dataset-v1.1" / "data"
            release.mkdir(parents=True)
            (release / "02_tracks.csv").write_text("trackId,frame\n")
            (release / "02_tracksMeta.csv").write_text(
                "trackId,class,length,width\n70,hovercraft,4.0,2.0\n"
            )
            (release / "02_recordingMeta.csv").write_text("frameRate,locationId\n25,0\n")
            adapter = batch_executor.LevelXSource("round", Path(tmp))
            with self.assertRaisesRegex(ValueError, "Unsupported round actor classes"):
                adapter.load_tracks(SimpleNamespace(recording=2, ego=70), [0.0])

    def test_refuses_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "already-used"
            output.mkdir()
            args = type("Args", (), {"output": output, "binding": Path("unused")})()
            with self.assertRaisesRegex(batch_executor.PreflightError, "overwrite or resume"):
                batch_executor.fixture_w4(args)

    def test_convert_source_refuses_existing_output_before_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "already-used"
            output.mkdir()
            args = SimpleNamespace(output=output)
            with patch.object(batch_executor, "preflight_manifest") as preflight:
                with self.assertRaisesRegex(batch_executor.PreflightError, "overwrite or resume"):
                    batch_executor.convert_batch(args)
                preflight.assert_not_called()

    def test_converter_failure_preserves_a_bounded_partial_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_root = root / "source"
            source_root.mkdir()
            output = root / "output"
            manifest_path = root / "manifest.json"
            manifest_path.write_text("{}")
            ids = ["a" * 64, "b" * 64]
            rows = []
            for rank, candidate_id in enumerate(ids, 1):
                rows.append({
                    "candidate_id": candidate_id, "dataset": "round", "version": "1.1",
                    "site": 0, "recording": rank, "ego_id": 70 + rank,
                    "family": "site0_mapped_control", "phase": None,
                    "first_frame": 1000, "last_frame": 1225,
                    "context_ids": [70 + rank], "tracks": (root / f"{rank}_tracks.csv", "c" * 64),
                })
            scope = {
                "kind": "ordered_prefix_source_conversion_scratch",
                "full_frozen_candidate_ids": ids,
                "selected_candidate_ids": ids[:1], "scratch_limit": 1,
            }
            preflight = {
                "gates": {"may_execute": True, "stage_scope": "source_conversion_only"},
                "execution_scope": scope,
                "manifest_sha256": "d" * 64,
                "input_integrity": {"protocol_sha256": "e" * 64},
                "executor_sha256": "f" * 64,
                "executor_protocol_sha256": "9" * 64,
                "producer_fingerprints_sha256": "1" * 64,
                "source_preflight_sha256": "8" * 64,
            }
            args = SimpleNamespace(
                output=output, manifest=manifest_path, protocol=root / "protocol.md",
                dataset="round", batch="B1", acceptance=root / "acceptance.json",
                launch=root / "launch.json", scan_receipt=None,
                source_root=source_root, scratch_limit=1,
            )
            process = SimpleNamespace(returncode=23, stdout="partial stdout", stderr="conversion failed")
            with patch.object(batch_executor, "preflight_manifest", return_value=preflight), \
                    patch.object(batch_executor, "read_json", return_value={}), \
                    patch.object(batch_executor, "normalize_batch", return_value=rows), \
                    patch.object(batch_executor, "source_root_from_track_path", return_value=source_root), \
                    patch.object(batch_executor.subprocess, "run", return_value=process):
                report = batch_executor.convert_batch(args)
            self.assertEqual(report["attempt_count"], 1)
            self.assertEqual(report["attempts"][0]["candidate_id"], ids[0])
            self.assertEqual(report["attempts"][0]["attempt_status"], "conversion_process_failed_partial_preserved")
            self.assertEqual(report["planned_primary_count"], 2)
            self.assertEqual(report["execution_count"], 1)
            self.assertEqual(report["native_execution"], "not_run")
            self.assertTrue((output / "candidates/01_aaaaaaaaaaaaaaaa.attempt.json").is_file())
            self.assertTrue((output / "batch_report.json").is_file())
            self.assertEqual(json.loads((output / "native_input_binding.json").read_text())["windows"], [])

    def test_validation_producer_mismatch_hard_stops_and_preserves_partial(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_root = root / "source"
            source_root.mkdir()
            output = root / "output"
            manifest_path = root / "manifest.json"
            manifest_path.write_text("{}")
            ids = ["a" * 64, "b" * 64]
            rows = [{
                "candidate_id": candidate_id, "dataset": "round", "version": "1.1",
                "site": 0, "recording": rank, "ego_id": 70 + rank,
                "family": "site0_mapped_control", "phase": None,
                "first_frame": 1000, "last_frame": 1225,
                "context_ids": [70 + rank], "tracks": (root / f"{rank}_tracks.csv", "c" * 64),
            } for rank, candidate_id in enumerate(ids, 1)]
            pin_names = set(batch_executor.VALIDATION_PRODUCER_MAPPING.values())
            pins = {
                name: {"path": str(root / f"{name}.py"), "sha256": "d" * 64}
                for name in pin_names
            }
            reported = {
                report_name: dict(pins[pin_name])
                for report_name, pin_name in batch_executor.VALIDATION_PRODUCER_MAPPING.items()
            }
            reported["converter"]["sha256"] = "0" * 64
            validation = {
                "levelx_entrypoint_version": "v1",
                "levelx_entrypoint_module": "geotransfer_gap.conversion.levelx_pipeline_v1",
                "producer_fingerprints": reported,
            }
            scope = {
                "kind": "ordered_prefix_source_conversion_scratch",
                "full_frozen_candidate_ids": ids,
                "selected_candidate_ids": ids[:1], "scratch_limit": 1,
            }
            preflight = {
                "gates": {"may_execute": True, "stage_scope": "source_conversion_only"},
                "execution_scope": scope,
                "manifest_sha256": "e" * 64,
                "input_integrity": {"protocol_sha256": "f" * 64},
                "executor_sha256": "1" * 64,
                "executor_protocol_sha256": "9" * 64,
                "producer_fingerprints_sha256": "2" * 64,
                "source_preflight_sha256": "8" * 64,
                "producer_fingerprints": pins,
            }
            args = SimpleNamespace(
                output=output, manifest=manifest_path, protocol=root / "protocol.md",
                dataset="round", batch="B1", acceptance=root / "acceptance.json",
                launch=root / "launch.json", scan_receipt=None,
                source_root=source_root, scratch_limit=1,
            )
            process = SimpleNamespace(returncode=0, stdout="", stderr="")
            scene_path = root / "candidate/testing/scene.json"
            binary_path = root / "candidate/testing/map_000000.bin"
            validation_path = root / "candidate/testing/validation.json"
            manifest_csv = root / "candidate/testing/manifest.csv"
            with patch.object(batch_executor, "preflight_manifest", return_value=preflight), \
                    patch.object(batch_executor, "read_json", side_effect=lambda path: validation if Path(path) == validation_path else {}), \
                    patch.object(batch_executor, "normalize_batch", return_value=rows), \
                    patch.object(batch_executor, "source_root_from_track_path", return_value=source_root), \
                    patch.object(batch_executor, "_conversion_scene_files", return_value=(scene_path, binary_path, validation_path, manifest_csv)), \
                    patch.object(batch_executor.subprocess, "run", return_value=process):
                with self.assertRaisesRegex(batch_executor.BatchIntegrityError, "preserving partial artifacts"):
                    batch_executor.convert_batch(args)
            abort = json.loads((output / "batch_abort.json").read_text())
            self.assertIn("validation producer fingerprint mismatch: converter", abort["reason"])
            self.assertEqual(abort["status"], "batch_hard_stop_integrity_mismatch")
            self.assertEqual(abort["partial_attempts_preserved"], 1)
            report = json.loads((output / "batch_report.json").read_text())
            self.assertEqual(report["technical_pass_count"], 0)
            self.assertEqual(len(report["attempts"]), 1)

    def test_integrity_mismatch_stops_batch_and_preserves_partial_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output / "candidates").mkdir()
            attempts = [{"candidate_id": "prior", "attempt_status": "conversion_process_failed_partial_preserved"}]
            row = {"candidate_id": "a" * 64}
            attempt = {"candidate_id": "a" * 64, "attempt_status": "started"}
            batch_executor._preserve_integrity_abort(
                output, {"manifest_sha256": "b" * 64, "executor_sha256": "e" * 64,
                         "executor_protocol_sha256": "9" * 64,
                         "producer_fingerprints_sha256": "f" * 64,
                         "source_preflight_sha256": "8" * 64}, "round", "B1", row, 2,
                attempt, attempts, 12, batch_executor.BatchIntegrityError("binary SHA mismatch"),
            )
            abort = json.loads((output / "batch_abort.json").read_text())
            report = json.loads((output / "batch_report.json").read_text())
            self.assertEqual(abort["status"], "batch_hard_stop_integrity_mismatch")
            self.assertEqual(abort["remaining_candidates_not_started"], 10)
            self.assertEqual(abort["partial_attempts_preserved"], 2)
            self.assertEqual(report["technical_pass_count"], 0)
            self.assertEqual(len(report["attempts"]), 2)
            self.assertEqual(
                json.loads((output / "candidates/02_aaaaaaaaaaaaaaaa.attempt.json").read_text())["attempt_status"],
                "batch_hard_stop_integrity_mismatch_partial_preserved",
            )

    def test_source_root_derivation_uses_release_data_packet_layout(self) -> None:
        round_tracks = Path(
            "/home/inigo/data/git/repo/student-project/data/levelxdata/"
            "round-dataset-v1.1/data/02_tracks.csv"
        )
        self.assertEqual(
            batch_executor.source_root_from_track_path(round_tracks, "round"),
            round_tracks.parent.parent.parent.resolve(),
        )
        exid_tracks = Path(
            "/home/inigo/data/git/repo/student-project/data/levelxdata/"
            "exiD-dataset-v2.1/data/28_tracks.csv"
        )
        self.assertEqual(
            batch_executor.source_root_from_track_path(exid_tracks, "exid"),
            exid_tracks.parent.parent.parent.resolve(),
        )
        with self.assertRaisesRegex(batch_executor.PreflightError, "release/data layout"):
            batch_executor.source_root_from_track_path(Path("/tmp/data/02_tracks.csv"), "round")


if __name__ == "__main__":
    unittest.main()
