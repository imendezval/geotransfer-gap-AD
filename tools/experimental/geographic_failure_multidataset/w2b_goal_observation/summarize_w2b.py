#!/usr/bin/env python3
"""Compare accepted baseline with the bounded one-input PPO diagnostic."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path):
    return json.loads(path.read_text())


def ego_state(frame):
    return next((actor for actor in frame["state"]["actors"] if actor["id"] == 39), None)


def ego_action(frame):
    return next((actor for actor in frame["actors"]
                 if actor["role"] == "ego" and actor["effective_owner"] == "ego:ppo"), None)


def goal_by_step(capture):
    result = {}
    for observation in capture["observations"]:
        row = next((actor for actor in observation["actors"] if actor["source_id"] == 39), None)
        if row is not None and row.get("navigation_goal_world_xy") is not None:
            result[int(observation["step"])] = row["navigation_goal_world_xy"]
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--counterfactual", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--gate", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    base, cf, protocol_path, gate_path, output = (p.resolve() for p in
        (args.baseline, args.counterfactual, args.protocol, args.gate, args.out))
    gate = load(gate_path)
    if gate.get("status") != "passed" or gate.get("counterfactual_authorized_by_gate") is not True:
        raise SystemExit("baseline parity gate did not pass")
    protocol = load(protocol_path)
    baseline, counter = load(base / "trace.json"), load(cf / "trace.json")
    base_audit, cf_audit = load(base / "observation_audit.json"), load(cf / "observation_audit.json")
    if base_audit.get("mode") != "baseline" or cf_audit.get("mode") != "counterfactual":
        raise SystemExit("observation audit mode mismatch")
    if not all(row.get("tail_bitwise_equal") and row.get("simulator_row_unchanged")
               for row in cf_audit["calls"]):
        raise SystemExit("counterfactual changed an unregistered observation value")
    by_step_base = {row["step"]: row for row in base_audit["calls"]}
    by_step_cf = {row["step"]: row for row in cf_audit["calls"]}
    if len(by_step_base) != len(base_audit["calls"]) or len(by_step_cf) != len(cf_audit["calls"]):
        raise SystemExit("repeated PPO observation step in audit")
    if by_step_base[10]["original_row_sha256"] != by_step_cf[10]["original_row_sha256"]:
        raise SystemExit("initial PPO observation differs at first controlled frame")
    if by_step_base[10]["tail_sha256"] != by_step_cf[10]["tail_sha256"]:
        raise SystemExit("initial non-goal PPO observation columns differ")
    if len(baseline["frames"]) < 11 or len(counter["frames"]) < 11:
        raise SystemExit("trace ends before first PPO-controlled action")
    initial_states_equal = all(
        baseline["frames"][step]["state"] == counter["frames"][step]["state"]
        for step in range(11)
    )
    if not initial_states_equal:
        raise SystemExit("simulator state differs before first PPO-controlled action")

    actions = {}
    base_frames = {frame["step"]: frame for frame in baseline["frames"]}
    cf_frames = {frame["step"]: frame for frame in counter["frames"]}
    action_steps = []
    for step in sorted(set(base_frames) & set(cf_frames)):
        base_actor, cf_actor = ego_action(base_frames[step]), ego_action(cf_frames[step])
        if base_actor is None or cf_actor is None:
            continue
        action_steps.append(step)
        if base_actor["action"] != cf_actor["action"]:
            actions = {"step": step, "baseline_action": base_actor["action"],
                       "counterfactual_action": cf_actor["action"],
                       "baseline_observation_audit": by_step_base.get(step),
                       "counterfactual_observation_audit": by_step_cf.get(step)}
            break

    trajectory = None
    for step in sorted(set(base_frames) & set(cf_frames)):
        b, c = ego_state(base_frames[step]), ego_state(cf_frames[step])
        if b is None or c is None or not b.get("present") or not c.get("present"):
            continue
        if (b["x"], b["y"]) != (c["x"], c["y"]):
            previous = step - 1
            trajectory = {"step": step, "time_s": step * 0.1,
                          "baseline_xy": [b["x"], b["y"]],
                          "counterfactual_xy": [c["x"], c["y"]],
                          "previous_step": previous,
                          "baseline_prior_action": ego_action(base_frames[previous]) if previous in base_frames else None,
                          "counterfactual_prior_action": ego_action(cf_frames[previous]) if previous in cf_frames else None}
            break

    base_goals = goal_by_step(load(base / "evaluation_capture.json"))
    cf_goals = goal_by_step(load(cf / "evaluation_capture.json"))
    common_goal_steps = sorted(set(base_goals) & set(cf_goals))
    same_native_goal = all(base_goals[step] == cf_goals[step] for step in common_goal_steps)
    if not common_goal_steps or not same_native_goal:
        raise SystemExit("simulator navigation goal changed or was not captured across conditions")

    summary = {
        "schema_version": 1,
        "design": protocol["purpose"],
        "interpretation_bound": "Within-PPO input counterfactual on one scene only; zero is a synthetic goal-at-ego signal. No SMART, route-choice, geographic, source-rule, or general safety attribution.",
        "protocol_sha256": sha(protocol_path),
        "baseline_gate_sha256": sha(gate_path),
        "baseline_trace_sha256": sha(base / "trace.json"),
        "counterfactual_trace_sha256": sha(cf / "trace.json"),
        "baseline_audit_sha256": sha(base / "observation_audit.json"),
        "counterfactual_audit_sha256": sha(cf / "observation_audit.json"),
        "initial_observable_state": {
            "full_pre_step_state_equal_frames_0_through_10": initial_states_equal,
            "first_controlled_step": 10,
            "original_observation_sha256_equal_at_step_10": True,
            "non_goal_columns_sha256_equal_at_step_10": True,
        },
        "mask_integrity": {
            "counterfactual_inference_calls": len(cf_audit["calls"]),
            "all_columns_2_through_1150_bitwise_unchanged": True,
            "simulator_observation_buffer_never_mutated": True,
            "zeroed_columns": [0, 1],
        },
        "simulator_goal_integrity": {
            "source_goal_xy": protocol["source_goal_contract"]["source_goal_position_world_xy"],
            "common_captured_steps": common_goal_steps,
            "navigation_goal_world_xy_equal": same_native_goal,
        },
        "first_action_divergence": actions or None,
        "first_trajectory_divergence": trajectory,
        "controlled_action_steps_compared": action_steps,
        "native_execution_performed": True,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    receipt = {"schema_version": 1, "summary_sha256": sha(output),
               "protocol_sha256": sha(protocol_path), "baseline_gate_sha256": sha(gate_path),
               "files": {str(path.relative_to(output.parent.parent)): sha(path)
                         for path in sorted([base / name for name in
                             ("trace.json", "evaluation_capture.json", "ppo_provenance.json", "verification.json", "observation_audit.json")]
                             + [cf / name for name in
                             ("trace.json", "evaluation_capture.json", "ppo_provenance.json", "verification.json", "observation_audit.json")]
                             + [gate_path, output])}}
    receipt_path = output.parent / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"summary": str(output), "summary_sha256": sha(output),
                      "receipt": str(receipt_path), "first_action_divergence": actions or None,
                      "first_trajectory_divergence": trajectory}, sort_keys=True))


if __name__ == "__main__":
    main()
