#!/usr/bin/env python3
"""Freeze inputs and decision rules for the W2b goal-observation probe."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

OUT_DEFAULT = Path(__file__).resolve().parent
EXPECTED = {
    "artifacts/oriented_v3/r00_e39_f3000/testing/ind_00_track_39_frame_3000.json": "0fdfa9d24bed6a8a385ce8c3c383f83a5c3cc89358ee600fd98ff07cfc669f5e",
    "artifacts/oriented_v3/r00_e39_f3000/testing/map_000000.bin": "55e0e8d2cbbeb9684cb435c7dd7da116e1886737d0c4e437f03d1b7ed8521edf",
    "runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/trace.json": "7ae8a105cf8be26f5b0716eb6c4fa7419e628b032afed7a277712550facb1fa0",
    "runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/evaluation_capture.json": "a3dcf421d90b7a5112b748f4d3ce6d967a320769b268453cb93de242282a54fe",
    "runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/ppo_provenance.json": "7cda4fb776dab4ce67d1ac08671ac2e58a8ba9145af688c31421443e9f197fb6",
    "runs/geographic_failure_multidataset/failure_analysis/paired_analysis_w2a.json": "5cc6a15f805d7ad432e81ba326eaed255a9d65d8bf8500b0b220949f93c7552c",
    "runs/geographic_failure_multidataset/failure_analysis/input_manifest_w2a.json": "4467a79b1ecee8b3f5101b90ebf28909c57ebf99ab87be3530872479f659560a",
    "runs/geographic_failure_multidataset/failure_analysis/analysis_protocol_w2a.json": "4414159eba18ccd8fc95ded5b4e991f2d3d864499c0f71639ed80b845d82e715",
}
CODE_FILES = (
    "docs/audits/w2a_smart_ppo_offline_failure_analysis.md",
    "docs/audits/w2b_goal_observation_preregistration.md",
    "src/geotransfer_gap/runtime/episode_worker.py",
    "src/geotransfer_gap/runtime/actor_index.py",
    "src/geotransfer_gap/runtime/scheduler.py",
    "src/geotransfer_gap/runtime/session.py",
    "src/geotransfer_gap/runtime/step_snapshot.py",
    "src/geotransfer_gap/runtime/matrix_inputs.py",
    "src/geotransfer_gap/runtime/run_trace.py",
    "src/geotransfer_gap/runtime/trace_io.py",
    "src/geotransfer_gap/runtime/late_spawn_runtime.py",
    "src/geotransfer_gap/runtime/background_route_intent.py",
    "src/geotransfer_gap/planners/ppo_controller.py",
    "src/geotransfer_gap/planners/ppo_policy.py",
    "src/geotransfer_gap/planners/expert_controller.py",
    "src/geotransfer_gap/evaluation/capture.py",
    "src/geotransfer_gap/config.py",
)
BENCH_FILES = (
    "pufferlib/ocean/drive/drive.h",
    "pufferlib/ocean/drive/binding.c",
    "pufferlib/ocean/drive/drive.py",
    "pufferlib/ocean/env_binding.h",
    "pufferlib/ocean/env_config.h",
    "inih-r62/ini.c",
    "pufferlib/config/evaluation.ini",
    "weights/simple_ppo.pt",
)
BENCH_EXPECTED = {
    "pufferlib/ocean/drive/drive.h": "15c6c0892e26909e0ecb9dfef3cc53b1da768574dbca8f09a322c2d3bf5ab830",
    "pufferlib/config/evaluation.ini": "afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e",
    "weights/simple_ppo.pt": "50a9a580cca905fc3dae47b5847b4edf408de3b7fe7517bd4f3a781fa140e3b3",
}
RUNTIME_BINARY = Path("/tmp/geotransfer_late_beedf8f1b0e9c490/binding.cpython-311-x86_64-linux-gnu.so")
RUNTIME_BINARY_SHA256 = "bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58"
W2B_FILES = (
    "prepare_protocol.py",
    "verify_inputs.py",
    "run_goal_mask.py",
    "verify_baseline.py",
    "summarize_w2b.py",
    "run_w2b_pair.sh",
    "commands.txt",
)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--code-root", type=Path, required=True)
    parser.add_argument("--behavior-bench", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args()
    repo, code, bench, out = (p.resolve() for p in (args.repo, args.code_root, args.behavior_bench, args.out))

    source_hashes = {}
    for relative, expected in EXPECTED.items():
        path = repo / relative
        actual = sha(path)
        if actual != expected:
            raise SystemExit(f"pinned W2a input changed: {relative} {actual}")
        source_hashes[f"repo:{relative}"] = actual
    for relative in CODE_FILES:
        path = code / relative
        source_hashes[f"code:{relative}"] = sha(path)
    for relative in BENCH_FILES:
        path = bench / relative
        actual = sha(path)
        expected = BENCH_EXPECTED.get(relative)
        if expected is not None and actual != expected:
            raise SystemExit(f"pinned BehaviorBench input changed: {relative} {actual}")
        source_hashes[f"behavior-bench:{relative}"] = actual
    for relative in W2B_FILES:
        source_hashes[f"w2b:{relative}"] = sha(OUT_DEFAULT / relative)
    if sha(RUNTIME_BINARY) != RUNTIME_BINARY_SHA256:
        raise SystemExit("pinned native runtime binary changed")
    source_hashes["runtime_binary:/tmp/geotransfer_late_beedf8f1b0e9c490/binding.cpython-311-x86_64-linux-gnu.so"] = RUNTIME_BINARY_SHA256

    bench_commit = subprocess.check_output(
        ["git", "-C", str(bench), "rev-parse", "HEAD"], text=True
    ).strip()
    expected_bench_commit = "805fe04c6977b60c41c92c31f1a5211fbd704f44"
    if bench_commit != expected_bench_commit:
        raise SystemExit(f"BehaviorBench revision differs: {bench_commit}")

    scene_path = repo / "artifacts/oriented_v3/r00_e39_f3000/testing/ind_00_track_39_frame_3000.json"
    scene = json.loads(scene_path.read_text())
    ego = next(row for row in scene["objects"] if int(row["id"]) == 39)
    goal = ego["goalPosition"]
    capture_path = repo / "runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/evaluation_capture.json"
    capture = json.loads(capture_path.read_text())
    capture_goal = next(row for row in capture["observations"][0]["actors"] if row["source_id"] == 39)["navigation_goal_world_xy"]
    source_goal_xy = [float(goal["x"]), float(goal["y"])]
    if any(abs(a - b) > 0.0001 for a, b in zip(source_goal_xy, capture_goal, strict=True)):
        raise SystemExit("source goal and accepted native capture are not bound")

    code_head = subprocess.check_output(["git", "-C", str(code), "rev-parse", "HEAD"], text=True).strip()
    protocol = {
        "schema_version": 1,
        "milestone": "W2b single-scene PPO goal-observation counterfactual",
        "preregistered_before_native_run": True,
        "native_lane_released": False,
        "native_execution_performed": False,
        "code_commit": code_head,
        "behavior_bench_commit": bench_commit,
        "purpose": "Estimate the within-PPO effect of replacing only the two relative-goal observation values with zero on r00_e39_f3000. No SMART comparison, geographic attribution, route-choice claim, or source-rule claim.",
        "source_goal_contract": {
            "scene": "artifacts/oriented_v3/r00_e39_f3000",
            "scene_json_path": str(scene_path),
            "scene_json_sha256": source_hashes["repo:artifacts/oriented_v3/r00_e39_f3000/testing/ind_00_track_39_frame_3000.json"],
            "scene_binary_path": str(repo / "artifacts/oriented_v3/r00_e39_f3000/testing/map_000000.bin"),
            "scene_binary_sha256": source_hashes["repo:artifacts/oriented_v3/r00_e39_f3000/testing/map_000000.bin"],
            "sdc_source_id": 39,
            "sdc_binary_index": 0,
            "source_goal_position_world_xy": source_goal_xy,
            "accepted_native_capture_goal_world_xy_step0": capture_goal,
            "accepted_capture_goal_match_max_error_m": 0.0001,
            "accepted_capture_goal_binding": "W2a input manifest verifies the original source goal was bound at first observation; terminal binding is absent after ego removal.",
            "route_certificate": "unavailable in W2a; no route or branch interpretation is licensed by this probe.",
        },
        "controller_and_environment": {
            "ego_controller": "PPO with pinned checkpoint; CPU, deterministic argmax, one Torch thread, seed 0, recurrent state reset",
            "traffic_controller": "unchanged Expert replay, immediate startup; fixed trajectories, not reactive",
            "episode_worker": "existing EpisodeWorker, 91 requested observation frames, unchanged environment and native goal",
            "expected_runtime_source_digest": "beedf8f1b0e9c490",
            "expected_runtime_binary_sha256": "bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58",
            "ppo_checkpoint_sha256": source_hashes["behavior-bench:weights/simple_ppo.pt"],
            "ppo_observation_shape": [1151],
            "ppo_action_grid": "unchanged pinned 91-way argmax action mapping",
        },
        "verified_drive_observation_layout": {
            "drive_h_path": str(bench / "pufferlib/ocean/drive/drive.h"),
            "drive_h_sha256": source_hashes["behavior-bench:pufferlib/ocean/drive/drive.h"],
            "layout": "obs[0] = ego-local relative-goal longitudinal coordinate * 0.005; obs[1] = ego-local relative-goal lateral coordinate * 0.005; obs[2] begins signed speed.",
            "implementation_lines": [2244, 2253],
            "mask": "On each PPO ego inference only, copy the float32 observation row and set copied columns 0 and 1 to 0.0. Pass the copy to the same pinned policy. Never write to the simulator observation buffer or native goal fields.",
            "interpretation": "The policy receives a synthetic goal-at-ego signal. The simulator retains its original goal for environment dynamics, reward, termination, and native goal counter.",
        },
        "comparisons_and_gates": {
            "baseline_output": "baseline/trace.json",
            "counterfactual_output": "counterfactual/trace.json",
            "baseline_must_exactly_match_archived_trace_sha256": "7ae8a105cf8be26f5b0716eb6c4fa7419e628b032afed7a277712550facb1fa0",
            "baseline_capture_must_exactly_match_archived_sha256": "a3dcf421d90b7a5112b748f4d3ce6d967a320769b268453cb93de242282a54fe",
            "baseline_failure_behavior": "If either baseline hash or pinned provenance differs, save diagnostics and stop before running the masked condition. Diagnose the discrepancy; never relabel or bypass the gate.",
            "initial_state_parity": "Require exact PPO original-input hash and exact full pre-step state equality for all warmup frames 0-10 before the first PPO action.",
            "mask_integrity": "For every counterfactual PPO decision, assert only columns 0-1 changed; compare columns 2-1150 bitwise and record their equality/hash. Baseline wrapper must preserve all 1151 columns bitwise.",
            "native_goal_integrity": "Compare source-bound navigation_goal_world_xy in baseline and counterfactual captures for every common observed step; it must remain identical.",
            "first_action_divergence": "Earliest frame with a bitwise-different two-component recorded ego action, with both actions and corresponding observation-audit rows saved.",
            "first_trajectory_divergence": "Earliest common post-step frame whose ego source ID 39 native trace position (x,y) differs; save both positions, step/time, and the prior applied actions.",
        },
        "output_path": str(out),
        "source_sha256": dict(sorted(source_hashes.items())),
    }
    protocol_path = out / "predeclared_protocol.json"
    protocol_path.write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n")
    protocol_digest = sha(protocol_path)
    (out / "predeclared_protocol.sha256").write_text(protocol_digest + "  predeclared_protocol.json\n")
    receipt = {
        "schema_version": 1,
        "status": "prepared_only_native_not_run",
        "native_execution_performed": False,
        "code_commit": code_head,
        "protocol_sha256": protocol_digest,
        "source_files_verified": len(source_hashes),
        "source_sha256": dict(sorted(source_hashes.items())),
        "output_sha256": {
            name: sha(out / name)
            for name in ("predeclared_protocol.json", "predeclared_protocol.sha256",
                         "commands.txt", "run_w2b_pair.sh")
        },
        "expected_baseline": {
            "trace_sha256": EXPECTED["runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/trace.json"],
            "capture_sha256": EXPECTED["runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/evaluation_capture.json"],
            "ppo_provenance_sha256": EXPECTED["runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/ppo_provenance.json"],
        },
    }
    receipt_path = out / "preflight_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    (out / "preflight_receipt.sha256").write_text(sha(receipt_path) + "  preflight_receipt.json\n")
    print(json.dumps({
        "protocol": str(protocol_path),
        "protocol_sha256": protocol_digest,
        "source_files_hashed": len(source_hashes),
        "preflight_receipt": str(receipt_path),
        "preflight_receipt_sha256": sha(receipt_path),
        "source_goal_xy": source_goal_xy,
        "native_execution_performed": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
