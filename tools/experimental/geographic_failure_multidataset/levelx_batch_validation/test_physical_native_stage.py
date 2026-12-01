"""Focused offline tests for W5 physical and W4-native stage boundaries."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("physical_native_stage", HERE / "physical_native_stage.py")
stage = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(stage)

HELPER_SPEC = importlib.util.spec_from_file_location(
    "levelx_task_selection", HERE.parents[3] / "src/geotransfer_gap/sources/levelx_task_selection.py"
)
helper = importlib.util.module_from_spec(HELPER_SPEC)
assert HELPER_SPEC.loader is not None
HELPER_SPEC.loader.exec_module(helper)


def actor(actor_id: int, x: float, *, expert: bool = False, path: float = 10.0, speed: float = 2.0) -> dict:
    return {
        "id": actor_id, "type": "vehicle", "length": 4.0, "width": 2.0,
        "position": [{"x": x, "y": 0.0}], "heading": [0.0], "valid": [True],
        "mark_as_expert": expert, "source_window_path_length_m": path,
        "source_window_max_speed_mps": speed,
    }


class PhysicalReadinessTests(unittest.TestCase):
    def test_read_json_normalizes_string_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bound_scene.json"
            path.write_text('{"objects": []}\n')
            self.assertEqual(stage.read_json(str(path)), {"objects": []})

    def test_measured_subthreshold_active_extra_is_retained_but_not_a_context_failure(self) -> None:
        audit = stage.assess_actor_context(
            {20}, [actor(20, 0), actor(46, 4, expert=False,
                                     path=0.1668419545231712, speed=0.617551981617742)]
        )
        self.assertTrue(audit["context_supported"])
        self.assertEqual(audit["extra_subthreshold_active_actor_ids"], [46])
        self.assertEqual(audit["extra_over_threshold_or_unmeasured_active_actor_ids"], [])

    def test_omitted_named_or_overthreshold_active_context_remains_blocked(self) -> None:
        over = stage.assess_actor_context({20}, [actor(20, 0), actor(46, 4, path=1.01)])
        self.assertFalse(over["context_supported"])
        self.assertEqual(over["extra_over_threshold_or_unmeasured_active_actor_ids"], [46])
        missing = stage.assess_actor_context({20, 46}, [actor(20, 0)])
        self.assertFalse(missing["context_supported"])
        self.assertEqual(missing["missing_expected_actor_ids"], [46])

    def test_mapped_entry_phase_edge_can_be_supported_with_limited_full_window_route(self) -> None:
        row = {"family": "mapped_entry", "source_phase_evidence": {
            "directed_start_goal_route_reachable": False,
            "ego_start_lane_id": 10, "ego_goal_lane_id": 19,
            "lane_before": 10, "lane_after": 11,
        }}
        route = stage.source_route_rule(row, "round", {10: {11}, 11: {19}}, set(), {})
        self.assertEqual(route["required_rule_status"], "supported_phase_edge_whole_window_route_limited")
        self.assertIs(route["source_whole_window_start_to_last_reachable"], False)
        readiness = stage.assess_physical_readiness(
            route["required_rule_status"], True, True, True, 0, 0, 0, 0,
        )
        self.assertEqual(readiness["native_readiness"], "ready_for_separate_native_diagnostic")
        self.assertNotIn("ready", readiness)
        self.assertEqual(readiness["research_admission"], "not_established")

    def test_moving_overlap_is_rejected_and_stationary_expert_overlap_is_blocked_for_review(self) -> None:
        big_polygon = [(-100.0, -100.0), (100.0, -100.0), (100.0, 100.0), (-100.0, 100.0)]
        map_support = {"polygons": [big_polygon], "edge_by_id": {}}
        moving = stage._physical_metrics({"objects": [actor(1, 0), actor(2, 1.5)]}, map_support, 0.1)
        self.assertEqual(moving["moving_or_ego_overlap_count"], 1)
        rejected = stage.assess_physical_readiness("supported_whole_window_directed_route", True, True, True, 0,
                                                    moving["moving_or_ego_overlap_count"], 0, 0)
        self.assertEqual(rejected["native_readiness"], "blocked_by_physical_or_route_gate")
        self.assertIn("observed_moving_or_ego_overlap", rejected["blocker_codes"])

        parked = stage._physical_metrics({"objects": [
            actor(10, 0, expert=True, path=0.0, speed=0.0),
            actor(20, 20, expert=True, path=0.0, speed=0.0),
            actor(21, 23.8, expert=True, path=0.0, speed=0.0),
        ]}, map_support, 0.1)
        self.assertEqual(parked["stationary_expert_overlap_count"], 1)
        self.assertTrue(parked["overlap_pairs"][0]["reviewable_annotation_overlap_requires_external_review"])
        blocked = stage.assess_physical_readiness("supported_whole_window_directed_route", True, True, True, 0,
                                                  0, parked["stationary_expert_overlap_count"], 0)
        self.assertIn("stationary_expert_overlap_requires_external_review", blocked["blocker_codes"])

    def test_source_native_assessment_is_statused_not_a_pass_boolean(self) -> None:
        mask = [True] * 91
        mask_sha = helper.source_mask_sha256([1] * 91)
        scene = {"objects": [{"id": 7, "valid": [True] * 91}]}
        binding = {"identity": {"dataset": "round", "recording": 2, "ego_source_id": 7,
                                "first_source_frame": 100},
                   "actors": [{"source_id": 7, "source_mask_sha256": mask_sha}],
                   "files": {key: {"sha256": f"{index}" * 64} for index, key in enumerate((
                       "scene_json", "binary", "tracks_csv", "tracks_meta_csv", "recording_meta_csv",
                       "source_lanelet2", "source_opendrive"), 1)}}
        frames = [{"step": step, "actors": [{
            "source_id": 7, "source_valid": True, "native_pose_supported": True,
            "native_removed": False, "stopped": False, "collision_state": 0,
        }]} for step in range(91)]
        report = {
            "schema": "geotransfer-gap-levelx-source-aligned-continue-v1", "profile": "continue_goal4",
            "identity": {"dataset": "round", "recording": 2, "ego_source_id": 7, "first_source_frame": 100},
            "inputs": {"binding_sha256": "a" * 64, "scene_json_sha256": binding["files"]["scene_json"]["sha256"],
                       "binary_sha256": binding["files"]["binary"]["sha256"],
                       "tracks_csv_sha256": binding["files"]["tracks_csv"]["sha256"],
                       "tracks_meta_csv_sha256": binding["files"]["tracks_meta_csv"]["sha256"],
                       "recording_meta_csv_sha256": binding["files"]["recording_meta_csv"]["sha256"],
                       "lanelet2_sha256": binding["files"]["source_lanelet2"]["sha256"],
                       "opendrive_sha256": binding["files"]["source_opendrive"]["sha256"],
                       "evaluation_ini_sha256": stage.EXPECTED_EVALUATION_INI_SHA256,
                       "termination_only_ini_sha256": stage.EXPECTED_DIAGNOSTIC_INI_SHA256},
            "runtime": {"behaviorbench_commit": "805fe04c6977b60c41c92c31f1a5211fbd704f44",
                        "runtime_source_digest": stage.EXPECTED_RUNTIME_SOURCE,
                        "runtime_binary_sha256": stage.EXPECTED_RUNTIME_BINARY_SHA256,
                        "binding_sha256": stage.EXPECTED_RUNTIME_BINARY_SHA256,
                        "python": "3.11.18", "numpy": "1.26.4",
                        "thread_environment": {key: "1" for key in (
                            "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")}},
            "native_settings": {"dynamics_model": "classic", "episode_length": 91, "goal_behavior": 4,
                                "termination_mode_from_effective_env_ini": 0, "collision_behavior_ini": 2,
                                "offroad_behavior_ini": 2, "collision_shrink_ini": 1.0,
                                "map_ids": [0], "resample_frequency": 0, "action_type_flag": 1},
            "native_clock": {"source_observation_steps": list(range(91)),
                             "source_time_s": [step * 0.1 for step in range(91)],
                             "native_wrapper_ticks_before_observation": list(range(91)),
                             "native_wrapper_ticks_after_transition": list(range(1, 91)),
                             "observations": 91, "transitions": 90, "contiguous_0_through_90": True,
                             "clock_resets_or_skips": False, "nonzero_native_terminal_flag_transition_count": 90},
            "source_support": {"compared_source_valid_positions": 91, "compared_source_valid_headings": 91,
                                "max_source_aligned_errors": {"position_m": 0.00001, "heading_rad": 0.000001},
                                "source_valid_missing_native_presence_count": 0,
                                "invalid_source_native_presence_count": 0,
                                "binary_actor_count": 1, "binary_ego_index": 0,
                                "source_ego_valid_samples": 91,
                                "source_actor_mask_and_dimensions_sha256": [{"source_id": 7,
                                                                             "source_mask_sha256": mask_sha}],
                                "late_birth_events": [], "source_exit_events": []},
            "frames": frames,
        }
        assessment = stage.assess_native_report(report, binding, scene, "a" * 64)
        self.assertEqual(assessment["native_status"], "source_aligned_native_fidelity_supported_diagnostic_only")
        self.assertEqual(assessment["aggregate_nonzero_native_terminal_flag_transition_count_recorded_not_used_as_clock_gate"], 90)
        duplicated = dict(report)
        duplicated["frames"] = [frame for step_frame in report["frames"] for frame in (step_frame, dict(step_frame))]
        duplicate_assessment = stage.assess_native_report(duplicated, binding, scene, "a" * 64)
        self.assertEqual(duplicate_assessment["native_status"], "source_aligned_native_fidelity_supported_diagnostic_only")
        self.assertEqual(duplicate_assessment["native_frame_snapshot_structure"]["unique_observation_steps"], 91)
        self.assertNotIn("technical_pass", assessment)
        report["frames"][5]["actors"][0]["native_removed"] = True
        removed = stage.assess_native_report(report, binding, scene, "a" * 64)
        self.assertEqual(removed["native_status"], "native_diagnostic_not_technically_supported")
        self.assertIn("observed_ego_terminal_or_removal", removed["blocker_codes"])
        report["frames"][5]["actors"][0]["native_removed"] = False
        report["frames"][5]["actors"][0]["collision_state"] = 2
        failed = stage.assess_native_report(report, binding, scene, "a" * 64)
        self.assertEqual(failed["native_status"], "native_diagnostic_not_technically_supported")
        self.assertIn("observed_ego_collision_or_offroad", failed["blocker_codes"])


class NativeRunnerSelectionTests(unittest.TestCase):
    def test_frozen_w4_runner_remains_the_default_for_round(self) -> None:
        runner = stage.select_native_runner("round")
        self.assertEqual(runner["capture"], "accepted-w4-v1")
        self.assertEqual(runner["path"], stage.W4_RUNNER)
        self.assertEqual(runner["sha256"], stage.W4_RUNNER_SHA256)
        self.assertEqual(stage.select_native_runner("exid"), runner)

    def test_exid_frame_once_runner_requires_explicit_exid_selection(self) -> None:
        runner = stage.select_native_runner("exid", "exid-frame-once-v2")
        self.assertEqual(runner["capture"], "exid-frame-once-v2")
        self.assertEqual(runner["path"], stage.EXID_CAPTURE_V2_RUNNER)
        self.assertEqual(stage.sha256(runner["path"]), runner["sha256"])
        with self.assertRaisesRegex(stage.StageError, "scoped to exiD"):
            stage.select_native_runner("round", "exid-frame-once-v2")

    def test_binding_and_attempts_must_keep_manifest_namespace_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows, attempts, binding_rows = [], [], []
            for rank in range(1, 13):
                identity = {"dataset": "round", "version": "1.1", "site": 0, "recording": rank,
                            "ego_track_id": 100 + rank, "family": "site0_mapped_control",
                            "first_frame": rank * 500, "last_frame": rank * 500 + 225}
                candidate = helper.source_window_identity_sha256(identity)
                source_pins = {
                    key: {"path": f"/source/{rank}/{key}", "sha256": f"{8}" * 64}
                    for key in ("tracks_csv", "tracks_meta_csv", "recording_meta_csv", "lanelet2_map", "opendrive_map")
                }
                rows.append({**identity, "identity_sha256": candidate, "batch": "B1", "batch_rank": rank,
                             "phase": "moving_vehicle_on_supported_map_at_site_without_cycle_component",
                             "source_phase_evidence": {}, "source_window_rows_sha256": "9" * 64,
                             "source_files": source_pins,
                             "full_source_context_track_ids": [200 + rank]})
                attempt_files = {}
                for key, filename in (("scene_json", "scene.json"), ("binary", "map.bin"),
                                      ("validation_json", "validation.json")):
                    attempt_files[key] = {"path": f"/capture/{rank}/{filename}", "sha256": str(rank) * 64}
                attempts.append({"candidate_id": candidate, "batch_rank": rank,
                                 "identity": {"dataset": "round", "version": "1.1", "site": 0,
                                              "recording": rank, "ego_id": 100 + rank,
                                              "family": "site0_mapped_control", "phase": rows[-1]["phase"],
                                              "first_frame": rank * 500, "last_frame": rank * 500 + 225},
                                 "attempt_status": "conversion_output_captured", **attempt_files})
                binding_rows.append({"source_task_identity_sha256": candidate,
                                     "identity": {"dataset": "round", "version": "1.1", "site": 0,
                                                  "recording": rank, "ego_source_id": 100 + rank,
                                                  "source_task": "site0_mapped_control", "ego_binary_index": 0,
                                                  "first_source_frame": rank * 500},
                                     "files": {**attempt_files,
                                               **{({"lanelet2_map": "source_lanelet2",
                                                    "opendrive_map": "source_opendrive"}.get(key, key)):
                                                  {"path": value["path"], "sha256": value["sha256"]}
                                                  for key, value in source_pins.items()}},
                                     "source_window_raw_sha256": "9" * 64,
                                     "actors": [{"source_id": 100 + rank,
                                                 "source_mask_sha256": helper.source_mask_sha256([1] * 91)}]})
            manifest = {"schema": "geotransfer-gap-round-source-primary-batches-v1", "primaries": rows}
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            manifest_sha = stage.sha256(manifest_path)
            binding = {"schema": "geotransfer-gap-w5-levelx-source-native-binding-v1",
                       "manifest_sha256": manifest_sha, "dataset": "round", "batch": "B1",
                       "protocol_sha256": stage.sha256(stage.MAIN_PROJECT / "docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md"),
                       "windows": binding_rows, "not_run": True}
            binding_path = root / "binding.json"
            binding_path.write_text(json.dumps(binding))
            report = {"dataset": "round", "batch": "B1", "manifest_sha256": manifest_sha,
                      "planned_primary_count": 12, "attempt_count": 12, "attempts": attempts,
                      "native_execution": "not_run",
                      "native_binding": {"path": str(binding_path), "sha256": stage.sha256(binding_path)}}
            report_path = root / "batch_report.json"
            report_path.write_text(json.dumps(report))
            protocol_path = stage.MAIN_PROJECT / "docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md"
            policy = stage._executor_row_count_policy(
                manifest_path, manifest, "round", manifest_sha, protocol_path,
                binding["protocol_sha256"],
            )
            (root / "preflight.json").write_text(json.dumps({
                "manifest_sha256": manifest_sha, "dataset": "round", "batch": "B1",
                "input_integrity": {"protocol_path": str(protocol_path),
                                    "protocol_sha256": binding["protocol_sha256"],
                                    "track_row_count_policy": policy["policy"]},
                "rows": [{"candidate_id": row["candidate_id"]} for row in attempts],
                "gates": {"cohort_acceptance": "accepted_exact_manifest_batch",
                          "explicit_launch": "authorized_exact_manifest_batch",
                          "may_execute": True, "stage_scope": "source_conversion_only"},
            }))
            with mock.patch.object(stage, "verify_raw_source_windows", return_value=[]):
                checked = stage.verify_stage_inputs(manifest_path, report_path, binding_path)
            self.assertEqual(len(checked["rows"]), 12)
            self.assertEqual(checked["source_resource_cap_policy"]["effective_caps"]["per_recording_rows"], 600_000)
            self.assertEqual(checked["source_resource_cap_policy"]["effective_caps"]["total_rows"], 6_000_000)
            binding_rows.reverse()
            binding_path.write_text(json.dumps(binding))
            report["native_binding"]["sha256"] = stage.sha256(binding_path)
            report_path.write_text(json.dumps(report))
            with self.assertRaisesRegex(stage.StageError, "ordered successful-conversion subsequence"):
                with mock.patch.object(stage, "verify_raw_source_windows", return_value=[]):
                    stage.verify_stage_inputs(manifest_path, report_path, binding_path)


class ExecutorResourcePolicyTests(unittest.TestCase):
    def test_v2_executor_receipts_bind_protocol_producers_and_prefix_order(self) -> None:
        executor, executor_path = stage._load_batch_executor_policy_module()
        producer_receipt = executor.verify_producers()
        producer_set_sha = executor.producer_fingerprints_sha256(producer_receipt)
        protocol_document = executor.verify_executor_protocol_document()
        executor_sha = stage.sha256(executor_path)
        self.assertIsNone(
            stage.verify_v2_executor_provenance(
                {}, {}, {}, executor, executor_path, ["a" * 64]
            )
        )
        full_ids = ["a" * 64, "b" * 64, "c" * 64]
        selected_ids = full_ids[:1]
        scope = {
            "kind": "ordered_prefix_source_conversion_scratch",
            "full_frozen_candidate_ids": full_ids,
            "selected_candidate_ids": selected_ids,
            "scratch_limit": 1,
        }
        preflight = {
            "schema": executor.OUTPUT_SCHEMA,
            "executor_protocol": executor.EXECUTOR_PROTOCOL,
            "executor_protocol_sha256": protocol_document["sha256"],
            "executor_protocol_document": {
                **protocol_document,
                "path": "/archived/isolated-worktree/batch_executor_v2_protocol.md",
            },
            "executor_sha256": executor_sha,
            "producer_fingerprints_sha256": producer_set_sha,
            "mode": "preflight_only", "manifest_path": "/frozen/manifest.json",
            "manifest_sha256": "1" * 64, "dataset": "round", "batch": "B1",
            "planned_primary_count": len(full_ids), "execution_count": len(selected_ids),
            "execution_scope": scope, "denominators": {}, "input_integrity": {},
            "catalog_receipts": {}, "recording_map_bindings": [],
            "producer_fingerprints": producer_receipt,
            "native_diagnostic_contract": {}, "rows": [],
        }
        preflight["source_preflight_sha256"] = executor.canonical_sha256(preflight)
        shared = {
            "executor_protocol": executor.EXECUTOR_PROTOCOL,
            "executor_sha256": executor_sha,
            "executor_protocol_sha256": protocol_document["sha256"],
            "producer_fingerprints_sha256": producer_set_sha,
            "source_preflight_sha256": preflight["source_preflight_sha256"],
        }
        preflight["gates"] = {
            "executor_protocol": executor.EXECUTOR_PROTOCOL,
            "executor_protocol_sha256": protocol_document["sha256"],
            "source_preflight_sha256": preflight["source_preflight_sha256"],
            "cohort_acceptance": "accepted_exact_manifest_batch",
            "explicit_launch": "authorized_exact_manifest_batch",
            "may_execute": True, "stage_scope": "source_conversion_only",
            "scratch_scope": {
                "kind": "ordered_prefix_source_conversion_scratch", "limit": 1,
                "candidate_ids": selected_ids, "full_frozen_order_retained": True,
                "native_execution": "not_authorized", "model_execution": "not_authorized",
            },
        }
        report = {
            **shared, "execution_scope": scope, "execution_count": len(selected_ids),
            "attempts": [{"candidate_id": selected_ids[0]}],
        }
        binding = {
            **shared, "execution_scope": scope, "selected_candidate_ids": selected_ids,
            "frozen_candidate_ids": full_ids,
        }
        self.assertEqual(
            stage.verify_v2_executor_provenance(
                preflight, report, binding, executor, executor_path, full_ids
            ),
            shared,
        )
        report.pop("executor_protocol")
        with self.assertRaisesRegex(stage.StageError, "missing or inconsistent"):
            stage.verify_v2_executor_provenance(
                preflight, report, binding, executor, executor_path, full_ids
            )
        report["executor_protocol"] = executor.EXECUTOR_PROTOCOL
        preflight["gates"]["may_execute"] = False
        with self.assertRaisesRegex(stage.StageError, "does not grant the exact source-conversion stage"):
            stage.verify_v2_executor_provenance(
                preflight, report, binding, executor, executor_path, full_ids
            )
        preflight["gates"]["may_execute"] = True

        full_scope = {
            "kind": "full_frozen_batch",
            "full_frozen_candidate_ids": full_ids,
            "selected_candidate_ids": full_ids,
            "scratch_limit": None,
        }
        preflight["execution_scope"] = full_scope
        preflight["gates"]["scratch_scope"] = None
        preflight["source_preflight_sha256"] = executor.canonical_sha256({
            key: value for key, value in preflight.items()
            if key not in {
                "source_preflight_sha256", "gates", "technical_pass_count",
                "technical_pass_interpretation",
            }
        })
        shared["source_preflight_sha256"] = preflight["source_preflight_sha256"]
        preflight["gates"]["source_preflight_sha256"] = preflight["source_preflight_sha256"]
        report["source_preflight_sha256"] = preflight["source_preflight_sha256"]
        binding["source_preflight_sha256"] = preflight["source_preflight_sha256"]
        report["execution_scope"] = full_scope
        report["execution_count"] = len(full_ids)
        report["attempts"] = [{"candidate_id": candidate_id} for candidate_id in full_ids]
        binding["execution_scope"] = full_scope
        binding["selected_candidate_ids"] = full_ids
        self.assertEqual(
            stage.verify_v2_executor_provenance(
                preflight, report, binding, executor, executor_path, full_ids
            ),
            shared,
        )
        binding["executor_sha256"] = "0" * 64
        with self.assertRaisesRegex(stage.StageError, "native binding provenance"):
            stage.verify_v2_executor_provenance(
                preflight, report, binding, executor, executor_path, full_ids
            )

    def test_exid_v4_caps_come_from_the_pinned_executor_preflight_policy(self) -> None:
        manifest_path = stage.MAIN_PROJECT / "runs/geographic_failure_multidataset/exid_batch_v4/candidate_manifest.json"
        if not manifest_path.is_file():
            self.skipTest("accepted exiD v4 source packet is not mounted")
        manifest = stage.read_json(manifest_path)
        protocol_path = stage.MAIN_PROJECT / "docs/audits/w5a_exid_source_expansion_protocol_v4.json"
        policy = stage._executor_row_count_policy(
            manifest_path, manifest, "exid", stage.sha256(manifest_path), protocol_path,
            stage.sha256(protocol_path),
        )
        self.assertEqual(policy["policy"]["contract"], "exid_w5a_v4_exact_manifest_protocol")
        self.assertEqual(policy["effective_caps"]["per_recording_rows"], 1_250_000)
        self.assertEqual(policy["effective_caps"]["total_rows"], 9_000_000)
        self.assertEqual(policy["policy"]["selected_row_count_preflight"]["sha256"],
                         "f3a9d8c9558c883bee3e8352e0f494875348b0e78a93330c2d67242891926ec8")


class ExidV4RouteEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest_path = stage.MAIN_PROJECT / "runs/geographic_failure_multidataset/exid_batch_v4/candidate_manifest.json"
        cls.binding_path = stage.MAIN_PROJECT / "runs/geographic_failure_multidataset/levelx_batch_validation/exid_B1_conversion_v1/native_input_binding.json"
        if not cls.manifest_path.is_file() or not cls.binding_path.is_file():
            raise unittest.SkipTest("accepted exiD v4 conversion artifacts are not mounted")
        cls.manifest = stage.read_json(cls.manifest_path)
        cls.rows = cls.manifest["selection"]["batches"]["B1"]
        binding = stage.read_json(cls.binding_path)
        cls.bindings = {row["source_task_identity_sha256"]: row for row in binding["windows"]}
        cls.edges_by_map: dict[str, dict[int, set[int]]] = {}

    @classmethod
    def _lane_edges(cls, manifest_row: dict) -> dict[int, set[int]]:
        binding_row = cls.bindings[manifest_row["candidate_id"]]
        map_path = binding_row["files"]["source_lanelet2"]["path"]
        if map_path not in cls.edges_by_map:
            scene = stage.read_json(binding_row["files"]["scene_json"]["path"])
            validation = stage.read_json(binding_row["files"]["validation_json"]["path"])
            meta = stage._recording_meta(Path(binding_row["files"]["recording_meta_csv"]["path"]))
            support = stage._map_support(binding_row, validation, scene, meta)
            cls.edges_by_map[map_path] = support["lane_edges"]
        return cls.edges_by_map[map_path]

    def test_real_b1_source_route_evidence_is_bound_to_converted_map(self) -> None:
        self.assertEqual(len(self.rows), 12)
        statuses = {"longitudinal_following": 0, "lane_change_interaction": 0}
        for row in self.rows:
            route = stage.source_route_rule(row, "exid", self._lane_edges(row), set(), {})
            statuses[row["task_family"]] += 1
            self.assertTrue(route["source_phase_supported_by_frozen_catalog"], row["candidate_id"])
            self.assertTrue(route["source_family_route_rule_supported"], row["candidate_id"])
            self.assertTrue(route["source_eligibility_evidence_sha256"], row["candidate_id"])
            if row["task_family"] == "longitudinal_following":
                self.assertEqual(route["required_rule_status"], "supported_exid_v4_longitudinal_following")
                self.assertTrue(route["source_whole_window_directed_graph_reachable"])
            else:
                self.assertEqual(row["task_family"], "lane_change_interaction")
                self.assertEqual(route["required_rule_status"], "supported_exid_v4_lane_change_interaction")
                self.assertFalse(route["source_whole_window_directed_graph_reachable"])
                self.assertTrue(route["phase_edge"]["dashed_lateral"])
        self.assertEqual(statuses, {"longitudinal_following": 10, "lane_change_interaction": 2})

    def test_missing_unpinned_and_map_invalid_route_evidence_stays_blocked(self) -> None:
        row = next(row for row in self.rows if row["task_family"] == "longitudinal_following"
                   and row["source_eligibility_evidence"]["source_gate_measurements"]["route_support"]["transitions"])
        edges = self._lane_edges(row)
        missing = dict(row)
        missing.pop("source_eligibility_evidence")
        self.assertFalse(stage.source_route_rule(missing, "exid", edges, set(), {})[
            "source_family_route_rule_supported"])

        unpinned = dict(row)
        unpinned["candidate_evidence_sha256"] = "0" * 64
        self.assertFalse(stage.source_route_rule(unpinned, "exid", edges, set(), {})[
            "source_family_route_rule_supported"])

        invalid = json.loads(json.dumps(row))
        transition = invalid["source_eligibility_evidence"]["source_gate_measurements"]["route_support"]["transitions"][0]
        transition["to"] = 2**31 - 1
        self.assertFalse(stage.source_route_rule(invalid, "exid", edges, set(), {})[
            "source_family_route_rule_supported"])

        lane_change = next(row for row in self.rows if row["task_family"] == "lane_change_interaction")
        lateral_as_following = json.loads(json.dumps(lane_change))
        lateral_as_following["task_family"] = "longitudinal_following"
        self.assertFalse(stage.source_route_rule(lateral_as_following, "exid", self._lane_edges(lane_change), set(), {})[
            "source_family_route_rule_supported"])

    def test_round_raw_window_hash_binds_all_crop_actors_and_exact_ego_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            identity = {"dataset": "round", "version": "1.1", "site": 2, "recording": 8,
                        "ego_track_id": 20, "family": "mapped_entry", "first_frame": 100,
                        "last_frame": 325}
            raw_rows = [{"trackId": "20", "frame": str(frame), "x": str(frame / 10)}
                        for frame in range(100, 326)]
            raw_rows.insert(12, {"trackId": "46", "frame": "112", "x": "4.2"})
            tracks = root / "tracks.csv"
            tracks.write_text("trackId,frame,x\n" + "".join(
                f"{row['trackId']},{row['frame']},{row['x']}\n" for row in raw_rows))
            tracks_sha = stage.sha256(tracks)
            source_files = {
                "tracks_csv": {"path": str(tracks), "sha256": tracks_sha},
                "tracks_meta_csv": {"path": str(root / "tracks_meta.csv"), "sha256": "a" * 64},
                "recording_meta_csv": {"path": str(root / "recording_meta.csv"), "sha256": "b" * 64},
                "lanelet2_map": {"path": str(root / "map.osm"), "sha256": "c" * 64},
                "opendrive_map": {"path": str(root / "map.xodr"), "sha256": "d" * 64},
            }
            row = {**identity, "source_files": source_files,
                   "identity_sha256": helper.source_window_identity_sha256(identity),
                   "source_window_rows_sha256": helper.source_window_rows_sha256(identity, raw_rows),
                   "source_window_raw_row_count": len(raw_rows)}
            result = stage.verify_raw_source_windows([row], "round", root)
            self.assertEqual(result[0]["raw_window_row_count"], 227)
            self.assertEqual(result[0]["ego_frame_count"], 226)
            row["source_window_rows_sha256"] = "e" * 64
            with self.assertRaisesRegex(stage.StageError, "raw source-window SHA mismatch"):
                stage.verify_raw_source_windows([row], "round", root)


if __name__ == "__main__":
    unittest.main()
