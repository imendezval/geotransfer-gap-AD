#!/usr/bin/env python3
"""Gated scratch wrapper for a normal or goal-observation-masked PPO run."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("baseline", "counterfactual"), required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--code-root", type=Path, required=True)
    parser.add_argument("--behavior-bench", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get("GEOTRANSFER_W2B_NATIVE_LANE_RELEASE") != "granted":
        raise SystemExit("native lane is not released; no runner was invoked")

    repo, code, bench, protocol_path, out = (
        path.resolve() for path in (args.repo, args.code_root, args.behavior_bench, args.protocol, args.out)
    )
    sys.path.insert(0, str(code / "src"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_inputs import verify

    verified = verify(protocol_path, repo, code, bench)
    expected_files = ("trace.json", "evaluation_capture.json", "ppo_provenance.json",
                      "verification.json", "observation_audit.json")
    if any((out / name).exists() for name in expected_files):
        raise SystemExit(f"refusing to overwrite an existing {args.mode} output")
    out.mkdir(parents=True, exist_ok=True)

    import numpy as np
    from geotransfer_gap.planners import ppo_controller, ppo_policy

    audit = {"schema_version": 1, "mode": args.mode, "status": "running", "calls": []}

    class AuditedPolicy:
        def __init__(self, delegate):
            self.delegate = delegate
            self.step = None

        def infer(self, row, state):
            if self.step is None:
                raise RuntimeError("PPO observation step was not bound to inference")
            original = np.asarray(row)
            if original.shape != (1151,) or original.dtype != np.float32:
                raise RuntimeError("PPO row must be float32[1151]")
            before = original.tobytes()
            if args.mode == "counterfactual":
                offered = original.copy()
                offered[0:2] = 0.0
            else:
                offered = original
            offered_bytes = offered.tobytes()
            if offered[2:1151].tobytes() != before[2 * 4:]:
                raise RuntimeError("observation columns 2:1151 changed")
            if args.mode == "counterfactual" and offered[0:2].tobytes() != np.zeros(2, dtype=np.float32).tobytes():
                raise RuntimeError("counterfactual goal fields were not zeroed exactly")
            result = self.delegate.infer(offered, state)
            if original.tobytes() != before:
                raise RuntimeError("scratch wrapper mutated the simulator observation buffer")
            action = [float(value) for value in result[0]]
            audit["calls"].append({
                "step": int(self.step),
                "original_row_sha256": sha_bytes(before),
                "offered_row_sha256": sha_bytes(offered_bytes),
                "original_goal_values": [float(value) for value in original[0:2]],
                "offered_goal_values": [float(value) for value in offered[0:2]],
                "tail_sha256": sha_bytes(before[2 * 4:]),
                "tail_bitwise_equal": offered[2:1151].tobytes() == before[2 * 4:],
                "simulator_row_unchanged": original.tobytes() == before,
                "policy_action": action,
            })
            return result

    audited_policy = None
    original_loader = ppo_policy.load_pinned_ego_policy

    def load_audited_policy(env):
        nonlocal audited_policy
        delegate, provenance = original_loader(env)
        audited_policy = AuditedPolicy(delegate)
        return audited_policy, provenance

    original_observe = ppo_controller.PPOController.observe

    def observe_with_step(controller, snapshot, visible_targets):
        if controller.role == "ego" and isinstance(controller.policy, AuditedPolicy):
            controller.policy.step = snapshot.step
        return original_observe(controller, snapshot, visible_targets)

    ppo_policy.load_pinned_ego_policy = load_audited_policy
    ppo_controller.PPOController.observe = observe_with_step
    failure = None
    try:
        from geotransfer_gap.runtime.episode_worker import main as episode_main
        episode_main([
            "--root", str(repo / "artifacts/oriented_v3/r00_e39_f3000"),
            "--ego", "ppo", "--traffic", "expert", "--traffic-startup", "immediate",
            "--steps", "91", "--capture-evaluation", "--output", str(out / "trace.json"),
        ])
        audit["status"] = "completed"
    except BaseException as error:
        failure = error
        audit["status"] = "failed"
        audit["error"] = f"{type(error).__name__}: {error}"
    finally:
        audit["protocol_sha256"] = verified["protocol_sha256"]
        audit["code_commit"] = verified["code_commit"]
        audit["source_files_verified"] = verified["source_files_verified"]
        audit["native_execution_performed"] = bool(audited_policy is not None)
        (out / "observation_audit.json").write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
        ppo_policy.load_pinned_ego_policy = original_loader
        ppo_controller.PPOController.observe = original_observe
    if failure is not None:
        raise failure
    if audited_policy is None or not audit["calls"]:
        raise SystemExit("expected PPO observations were not captured")
    if not all(row["tail_bitwise_equal"] and row["simulator_row_unchanged"] for row in audit["calls"]):
        raise SystemExit("observation integrity check failed")
    print(json.dumps({"mode": args.mode, "observations": len(audit["calls"]),
                      "trace": str(out / "trace.json"), "native_execution_performed": True}, sort_keys=True))


if __name__ == "__main__":
    main()
