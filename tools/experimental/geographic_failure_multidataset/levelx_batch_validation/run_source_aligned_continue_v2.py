#!/usr/bin/env python3
"""Fixed-clock native source replay diagnostic for a censored LevelX case.

This scratch runner uses the W3-prepared evaluation INI copy whose only [env]
change is termination_mode=0. It never edits the source scene or original INI.
The GOAL_CONTINUE profile is explicitly diagnostic, not an evaluation result.
"""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

def project_root() -> Path:
    configured = os.environ.get("GEOTRANSFER_PROJECT")
    if configured:
        return Path(configured).resolve()
    worktree_root = Path(__file__).resolve().parents[4]
    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=worktree_root, text=True).strip()
    common_path = Path(common).resolve()
    return common_path.parent if common_path.name == ".git" else worktree_root


PROJECT = project_root()
W3_ROOT = PROJECT / "runs/geographic_failure_multidataset/native_birth"
W3_INI = W3_ROOT / "evaluation_full_horizon.ini"
EXPECTED_W3_INI = "19193d42c7aed3f58a44c2201f1208c64d8db43be37d8c750f487332c07009c6"
EXPECTED_EVALUATION_INI = "afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e"
EXPECTED_RUNTIME_SOURCE = "beedf8f1b0e9c490"
EXPECTED_RUNTIME_BINARY = "bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58"
sys.path.insert(0, str(PROJECT / "runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src"))
from geotransfer_gap.artifacts import read_json, sha256, write_json  # noqa: E402
from geotransfer_gap.conversion.binary import read_binary  # noqa: E402
from geotransfer_gap.runtime import late_spawn_runtime  # noqa: E402
from geotransfer_gap.runtime.session import evaluation_env  # noqa: E402


def heading_error(a: float, b: float) -> float:
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def identity_key(row: dict) -> str:
    identity = row["identity"]
    return ":".join((identity["dataset"], str(identity["recording"]),
                     str(identity["ego_source_id"]), str(identity["first_source_frame"])))


def supported_native_pose(entity: dict, offset_x: float, offset_y: float) -> dict:
    """Expose pose numbers only when the native state is physically supported."""
    x, y = float(entity["x"]), float(entity["y"])
    valid_flag = bool(entity.get("valid", False))
    sentinel = x == -10000.0 or y == -10000.0
    removed = bool(entity.get("removed", False))
    finite_xy = math.isfinite(x) and math.isfinite(y)
    supported = valid_flag and finite_xy and not sentinel and not removed
    return {
        "native_valid_flag": valid_flag,
        "native_invalid_position_sentinel": sentinel,
        "native_xy_finite": finite_xy,
        "native_removed": removed,
        "native_pose_supported": supported,
        "native_xy_local": [x, y] if supported else None,
        "native_xy_source_frame": [x + offset_x, y + offset_y] if supported else None,
        "native_heading_rad": float(entity["heading"]) if supported else None,
        "native_velocity_mps": [float(entity["vx"]), float(entity["vy"])] if supported else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binding", type=Path, required=True)
    parser.add_argument("--identity", required=True)
    parser.add_argument("--profile", choices=("termination_only_goal3", "continue_goal4"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.output.exists():
        raise SystemExit(f"refusing to overwrite diagnostic output: {args.output}")
    row = next((item for item in read_json(args.binding)["windows"]
                if identity_key(item) == args.identity), None)
    if row is None or row["native_scope"] != "included_if_launched":
        raise SystemExit(f"identity is not an included frozen row: {args.identity}")
    scene_path = Path(row["files"]["scene_json"]["path"])
    binary_path = Path(row["files"]["binary"]["path"])
    if sha256(scene_path) != row["files"]["scene_json"]["sha256"]:
        raise SystemExit("scene JSON differs from frozen binding")
    if sha256(binary_path) != row["files"]["binary"]["sha256"]:
        raise SystemExit("binary differs from frozen binding")
    if sha256(W3_INI) != EXPECTED_W3_INI:
        raise SystemExit("W3 termination-only INI copy differs from its accepted hash")
    evaluation_ini = PROJECT.parent / "behavior-bench/pufferlib/config/evaluation.ini"
    if sha256(evaluation_ini) != EXPECTED_EVALUATION_INI:
        raise SystemExit("original evaluation.ini differs from the pinned baseline")
    if args.profile == "termination_only_goal3":
        goal_behavior = 3
        profile_description = "Only [env] termination_mode is changed 1->0; evaluation.ini goal_behavior=3 is held. Diagnostic loop continues advancing after an ego terminal so clock/reset behavior is observed."
    else:
        goal_behavior = 4
        profile_description = "Same termination-only INI copy and all other evaluation settings; explicit goal_behavior=4 (GOAL_CONTINUE) prevents goal removal for a source-aligned full 91-frame diagnostic."

    scene = read_json(scene_path)
    binary = read_binary(binary_path)
    objects = binary["objects"]
    if [int(obj["id"]) for obj in objects] != [int(obj["id"]) for obj in scene["objects"]]:
        raise SystemExit("scene JSON and binary actor ID/order differ")
    if int(binary["sdc_track_index"]) != int(row["identity"]["ego_binary_index"]):
        raise SystemExit("binary ego index differs from frozen binding")
    config = configparser.ConfigParser(inline_comment_prefixes=("#", ";"))
    config.read(W3_INI)
    if config.getint("env", "termination_mode") != 0:
        raise SystemExit("W3 diagnostic INI does not set [env] termination_mode=0")
    native_ini_copy = args.output / "inputs/evaluation_full_horizon.ini"
    native_ini_copy.parent.mkdir(parents=True, exist_ok=True)
    native_ini_copy.write_bytes(W3_INI.read_bytes())
    runtime = late_spawn_runtime.load()
    if runtime["runtime_source_sha256"] != EXPECTED_RUNTIME_SOURCE:
        raise SystemExit("native runtime source digest differs from the exact baseline")
    if sha256(runtime["runtime_binary"]) != EXPECTED_RUNTIME_BINARY:
        raise SystemExit("native runtime binary differs from the exact baseline")
    from pufferlib.ocean.drive import binding

    env = evaluation_env(Path(row["identity"]["scene_root"]),
                         ini_file=str(native_ini_copy), goal_behavior=goal_behavior)
    effective_ini = configparser.ConfigParser(inline_comment_prefixes=("#", ";"))
    effective_ini.read(native_ini_copy)
    output_rows = []
    try:
        if (env.episode_length != 91 or env.map_id != 0
                or effective_ini.getint("env", "termination_mode") != 0):
            raise SystemExit("native environment settings differ from the frozen diagnostic")
        np.random.seed(0)
        env.reset(seed=0)
        initial = env.get_state()[0]
        ego_index = int(binary["sdc_track_index"])
        ego_source = scene["objects"][ego_index]
        ego_native = initial["entities"][ego_index]
        if not ego_source["valid"][0] or not ego_native["traj_valid"][0]:
            raise SystemExit("ego is not source-valid at frame 0")
        offset_x = float(ego_source["position"][0]["x"]) - float(ego_native["traj_x"][0])
        offset_y = float(ego_source["position"][0]["y"]) - float(ego_native["traj_y"][0])
        first_terminal = {}
        max_errors = {"position_m": 0.0, "heading_rad": 0.0, "velocity_mps": 0.0}
        position_count = heading_count = velocity_count = 0
        missing_valid = []
        invalid_presence = []
        births = []
        exits = []
        clock = []
        step_terminals = []
        max_actors = len(objects)
        for step in range(91):
            if int(env.tick) != step:
                raise RuntimeError(f"native wrapper clock mismatch: expected {step}, got {env.tick}")
            state = env.get_state()[0]
            if int(state["num_entities"]) < max_actors:
                raise RuntimeError("native state entity list is shorter than the source actor list")
            active = list(state.get("active_agent_indices") or [])
            slots = list(range(len(active)))
            if slots:
                binding.vec_set_movement_mode(env.c_envs, slots, 2)
            clock.append({"source_step": step, "source_time_s": step * 0.1,
                          "native_wrapper_tick_before_observation": int(env.tick),
                          "native_state_entity_count": int(state["num_entities"]),
                          "active_agent_indices": [int(x) for x in active],
                          "expert_replay_action_slots": slots,
                          "expert_replay_mode": 2})
            for index, (source, obj) in enumerate(zip(scene["objects"], objects)):
                sid = int(obj["id"])
                e = state["entities"][index]
                source_valid = bool(source["valid"][step])
                pose = supported_native_pose(e, offset_x, offset_y)
                native_valid = pose["native_valid_flag"]
                removed = bool(e.get("removed", False))
                present = pose["native_pose_supported"]
                if source_valid and not present:
                    missing_valid.append({"source_id": sid, "step": step,
                                          "collision_state": int(e["collision_state"]),
                                          "removed": removed, "stopped": bool(e["stopped"])})
                if not source_valid and present:
                    invalid_presence.append({"source_id": sid, "step": step})
                if source_valid and present:
                    expected = source["position"][step]
                    pos_err = math.dist((float(e["x"]) + offset_x, float(e["y"]) + offset_y),
                                        (float(expected["x"]), float(expected["y"])))
                    h_err = heading_error(float(e["heading"]), float(source["heading"][step]))
                    velocity = source["velocity"][step]
                    v_err = math.dist((float(e["vx"]), float(e["vy"])),
                                      (float(velocity["x"]), float(velocity["y"])))
                    max_errors["position_m"] = max(max_errors["position_m"], pos_err)
                    max_errors["heading_rad"] = max(max_errors["heading_rad"], h_err)
                    max_errors["velocity_mps"] = max(max_errors["velocity_mps"], v_err)
                    position_count += 1
                    heading_count += 1
                    velocity_count += 1
                prior_valid = bool(source["valid"][step - 1]) if step else False
                next_valid = bool(source["valid"][step + 1]) if step < 90 else False
                if source_valid and not prior_valid:
                    births.append({"source_id": sid, "step": step, "native_present": present,
                                   "late_birth": step > 0,
                                   "native_xy_source_frame": ([float(e["x"]) + offset_x,
                                                                 float(e["y"]) + offset_y] if present else None),
                                   "native_heading_rad": float(e["heading"]) if present else None,
                                   "native_velocity_mps": ([float(e["vx"]), float(e["vy"])] if present else None)})
                if source_valid and not next_valid:
                    exits.append({"source_id": sid, "last_source_valid_step": step,
                                  "native_present_at_last_valid": present})
                if (removed or int(e["collision_state"]) or bool(e["stopped"])) and sid not in first_terminal:
                    source_goal = source.get("goalPosition")
                    source_goal_distance = (math.dist((float(source["position"][step]["x"]),
                                                       float(source["position"][step]["y"])),
                                                      (float(source_goal["x"]), float(source_goal["y"])))
                                           if source_goal is not None else None)
                    first_terminal[sid] = {
                        "step": step, "source_valid": source_valid,
                        "native_valid": bool(e.get("valid", False)),
                        "native_present": present, "removed": removed,
                        "stopped": bool(e["stopped"]),
                        "collision_state": int(e["collision_state"]),
                        "collided_before_goal": bool(e["collided_before_goal"]),
                        "reached_goal_this_episode": bool(e["reached_goal_this_episode"]),
                        "source_distance_to_goal_m": source_goal_distance,
                    }
            output_rows.append({"step": step, "source_time_s": step * 0.1,
                            "native_wrapper_tick": int(env.tick),
                            "active_agent_count": len(active),
                            "actors": [{
                                "source_id": int(obj["id"]), "binary_index": index,
                                "source_valid": bool(scene["objects"][index]["valid"][step]),
                                **supported_native_pose(state["entities"][index], offset_x, offset_y),
                                "collision_state": int(state["entities"][index]["collision_state"]),
                                "stopped": bool(state["entities"][index]["stopped"]),
                                "collided_before_goal": bool(state["entities"][index]["collided_before_goal"]),
                                "reached_goal_this_episode": bool(state["entities"][index]["reached_goal_this_episode"]),
                                "movement_mode": int(state["entities"][index]["movement_mode"]),
                            } for index, obj in enumerate(objects)]})
            if step < 90:
                env.step(np.zeros((env.num_agents, 2), dtype=np.float32))
                step_terminals.append({"after_source_step": step,
                                       "native_wrapper_tick_after_transition": int(env.tick),
                                       "terminal_flags": [float(x) for x in env.terminals],
                                       "truncation_flags": [float(x) for x in env.truncations]})
        if len(clock) != 91 or [r["source_step"] for r in clock] != list(range(91)):
            raise RuntimeError("source clock did not cover the explicit 0..90 grid")
        if [r["native_wrapper_tick_after_transition"] for r in step_terminals] != list(range(1, 91)):
            raise RuntimeError("native wrapper clock reset or skipped a transition")
        if any(r["terminal_flags"] for r in step_terminals):
            # Persist the flags as a result; do not mask or retry a terminal.
            terminal_flags_nonzero = sum(any(v != 0.0 for v in r["terminal_flags"]) for r in step_terminals)
        else:
            terminal_flags_nonzero = 0
    finally:
        env.close()
    actual_binding = Path(binding.__file__).resolve()
    config_parser = effective_ini
    native_settings = {
        "dynamics_model": env.dynamics_model,
        "action_type_flag": env._action_type_flag,
        "episode_length": env.episode_length,
        "goal_behavior": goal_behavior,
        "termination_mode_from_effective_env_ini": config_parser.getint("env", "termination_mode"),
        "python_termination_mode_argument": env.termination_mode,
        "collision_behavior_ini": config_parser.getint("env", "collision_behavior"),
        "offroad_behavior_ini": config_parser.getint("env", "offroad_behavior"),
        "collision_shrink_ini": config_parser.getfloat("env", "collision_shrink"),
        "map_ids": [int(x) for x in env.map_ids],
        "resample_frequency": env.resample_frequency,
    }
    result = {
        "schema": "geotransfer-gap-levelx-source-aligned-continue-v1",
        "diagnostic_only": True,
        "research_admission": "not_established",
        "source_task_result": "not_assessed",
        "profile": args.profile,
        "profile_description": profile_description,
        "identity": row["identity"],
        "inputs": {
            "binding_sha256": sha256(args.binding),
            "scene_json_path": str(scene_path), "scene_json_sha256": sha256(scene_path),
            "binary_path": str(binary_path), "binary_sha256": sha256(binary_path),
            "tracks_csv_sha256": row["files"]["tracks_csv"]["sha256"],
            "tracks_meta_csv_sha256": row["files"]["tracks_meta_csv"]["sha256"],
            "recording_meta_csv_sha256": row["files"]["recording_meta_csv"]["sha256"],
            "lanelet2_sha256": row["files"]["source_lanelet2"]["sha256"],
            "opendrive_sha256": row["files"]["source_opendrive"]["sha256"],
            "evaluation_ini_sha256": EXPECTED_EVALUATION_INI,
            "termination_only_ini_path": str(native_ini_copy),
            "termination_only_ini_sha256": sha256(native_ini_copy),
        },
        "runtime": {
            "behaviorbench_commit": subprocess.check_output(
                ["git", "-C", str(PROJECT.parent / "behavior-bench"), "rev-parse", "HEAD"], text=True).strip(),
            "runtime_source_digest": runtime["runtime_source_sha256"],
            "runtime_binary_path": runtime["runtime_binary"],
            "runtime_binary_sha256": sha256(runtime["runtime_binary"]),
            "binding_path": str(actual_binding), "binding_sha256": sha256(actual_binding),
            "python": sys.version.split()[0], "numpy": np.__version__,
            "thread_environment": {key: os.getenv(key) for key in
                                   ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
        },
        "native_settings": native_settings,
        "native_clock": {
            "source_observation_steps": [r["source_step"] for r in clock],
            "source_time_s": [r["source_time_s"] for r in clock],
            "native_wrapper_ticks_before_observation": [r["native_wrapper_tick_before_observation"] for r in clock],
            "native_wrapper_ticks_after_transition": [r["native_wrapper_tick_after_transition"] for r in step_terminals],
            "observations": len(clock), "transitions": len(step_terminals),
            "contiguous_0_through_90": len(clock) == 91 and [r["source_step"] for r in clock] == list(range(91)),
            "clock_resets_or_skips": False,
            "nonzero_native_terminal_flag_transition_count": terminal_flags_nonzero,
            "terminal_and_truncation_flags_by_transition": step_terminals,
        },
        "source_support": {
            "binary_actor_count": len(objects),
            "binary_ego_index": ego_index,
            "source_ego_valid_samples": sum(bool(x) for x in ego_source["valid"]),
            "late_birth_events": births,
            "source_exit_events": exits,
            "source_valid_missing_native_presence_count": len(missing_valid),
            "invalid_source_native_presence_count": len(invalid_presence),
            "first_missing_valid_samples": missing_valid[:100],
            "first_invalid_presence_samples": invalid_presence[:100],
            "max_source_aligned_errors": max_errors,
            "compared_source_valid_positions": position_count,
            "compared_source_valid_headings": heading_count,
            "compared_source_valid_velocities": velocity_count,
            "first_native_terminal_fact_by_source_actor": first_terminal,
            "source_actor_mask_and_dimensions_sha256": row["actors"],
            "origin_translation_json_to_native_xy": {"x": offset_x, "y": offset_y},
        },
        "frames": output_rows,
        "interpretation_limits": [
            "This explicit GOAL_CONTINUE or termination-only profile is diagnostic and is not the original evaluation.ini matrix protocol.",
            "A zero collision_state with native removal is a recorded native fact; it is not adjudicated as success.",
            "The trace records source-aligned state only; it does not include observation/reward vectors or native policy compatibility.",
            "Source invalidity and native absence are reported separately; no source actor or mask was edited."
        ],
    }
    target = args.output / "report.json"
    write_json(target, result)
    digest = sha256(target)
    (args.output / "stdout_summary.json").write_text(json.dumps({
        "report": str(target), "report_sha256": digest,
        "identity": args.identity, "profile": args.profile,
        "observations": len(clock), "transitions": len(step_terminals),
        "terminal_flags_nonzero": terminal_flags_nonzero,
        "missing_source_valid_native_presence": len(missing_valid),
        "invalid_source_native_presence": len(invalid_presence),
        "max_source_aligned_errors": max_errors,
        "first_native_terminal_fact_by_ego": first_terminal.get(int(ego_source["id"])),
    }, indent=2) + "\n")
    print((args.output / "stdout_summary.json").read_text(), end="")


if __name__ == "__main__":
    main()
