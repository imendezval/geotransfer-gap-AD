"""Bounded synthetic tests for the frozen LevelX batch preflight boundary."""

from __future__ import annotations

import importlib.util
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest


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
            checked = batch_executor._verify_tracks_and_raw_windows([row])
            self.assertEqual(checked[0]["candidate_windows_verified"], 1)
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
            acceptance_path = temp / "acceptance.json"
            acceptance_path.write_text(json.dumps({
                "status": "accepted", "manifest_sha256": "a" * 64,
                "protocol_sha256": "b" * 64, "dataset": "exid", "batch": "B1",
                "candidate_ids": ["c" * 64], "reviewer_id": "independent-reviewer",
            }))
            launch_path = temp / "launch.json"
            launch_path.write_text(json.dumps({
                "status": "authorized", "manifest_sha256": "a" * 64,
                "acceptance_sha256": batch_executor.digest(acceptance_path),
                "dataset": "exid", "batch": "B1", "candidate_ids": ["c" * 64],
                "worker_processes": 1, "numeric_threads": 1,
                "stage_scope": "source_conversion_only",
            }))
            gates = batch_executor.gate_receipts(acceptance_path, launch_path,
                "a" * 64, "b" * 64, "exid", "B1", ["c" * 64])
            self.assertTrue(gates["may_execute"])
            launch = json.loads(launch_path.read_text())
            launch["worker_processes"] = 2
            launch_path.write_text(json.dumps(launch))
            with self.assertRaisesRegex(batch_executor.PreflightError, "one worker"):
                batch_executor.gate_receipts(acceptance_path, launch_path,
                    "a" * 64, "b" * 64, "exid", "B1", ["c" * 64])

    def test_refuses_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "already-used"
            output.mkdir()
            args = type("Args", (), {"output": output, "binding": Path("unused")})()
            with self.assertRaisesRegex(batch_executor.PreflightError, "overwrite or resume"):
                batch_executor.fixture_w4(args)

    def test_integrity_mismatch_stops_batch_and_preserves_partial_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output / "candidates").mkdir()
            attempts = [{"candidate_id": "prior", "attempt_status": "conversion_process_failed_partial_preserved"}]
            row = {"candidate_id": "a" * 64}
            attempt = {"candidate_id": "a" * 64, "attempt_status": "started"}
            batch_executor._preserve_integrity_abort(
                output, {"manifest_sha256": "b" * 64}, "round", "B1", row, 2,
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
