#!/usr/bin/env python3
"""Bounded W3a scratch-only native registration/dispatch experiment."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

import numpy as np


DEFAULT_REPO = Path(__file__).resolve().parents[4]
REPO = Path(os.environ.get("GEOTRANSFER_PROJECT", DEFAULT_REPO)).resolve()
OUT = Path(os.environ.get(
    "GEOTRANSFER_W3A_OUT", REPO / "runs/geographic_failure_multidataset/native_birth"
)).resolve()
WORKTREE = Path(os.environ.get(
    "GEOTRANSFER_W3A_WORKTREE", REPO / "runs/geographic_failure_multidataset/worktrees/native-birth"
)).resolve()
BENCH = Path(os.environ.get("GEOTRANSFER_BENCH", REPO.parent / "behavior-bench")).resolve()
PYTHON = REPO / ".venv/bin/python"
CELLS = (
    "original_static_expert",
    "diagnostic_active_dynamics",
    "diagnostic_active_expert",
    "diagnostic_active_idm",
)
PROFILES = ("base_full_horizon", "eval_ini_guard", "eval_ini_full_horizon")
MODE_NUMBER = {
    "original_static_expert": 0,
    "diagnostic_active_dynamics": 0,
    "diagnostic_active_expert": 2,
    "diagnostic_active_idm": 1,
}
ACTIVE_REGISTRATION = {
    "original_static_expert": False,
    "diagnostic_active_dynamics": True,
    "diagnostic_active_expert": True,
    "diagnostic_active_idm": True,
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def git_output(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def tree_digest(root: Path) -> tuple[str, int, int]:
    digest = hashlib.sha256()
    files = sorted(p for p in root.rglob("*") if p.is_file())
    total = 0
    for path in files:
        relative = path.relative_to(root).as_posix().encode()
        data = path.read_bytes()
        total += len(data)
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest(), len(files), total


def first_valid(valid: list[int]) -> int | None:
    return next((i for i, value in enumerate(valid) if value), None)


def cell_patch(runtime_module, target_id: int, watched_ids: list[int], active: bool, mode: int):
    original = runtime_module.patched_header
    captured: dict[str, str] = {}
    watched_expr = " || ".join(f"e->id == {actor_id}" for actor_id in watched_ids)
    watched_entity_expr = " || ".join(
        f"env->entities[{{index}}].id == {actor_id}" for actor_id in watched_ids
    )

    def patch_once(text: str, old: str, new: str) -> str:
        count = text.count(old)
        if count != 1:
            raise RuntimeError(f"scratch anchor matched {count} times: {old[:100]!r}")
        return text.replace(old, new, 1)

    def wrapped(source: str, include_semantic_map: bool = False) -> str:
        source = original(source, include_semantic_map=include_semantic_map)

        target_preinit = (
            f"if (entity->id == {target_id}) {{\n"
            "            /* Preserve the original static path's should_control_agent size side effect in both arms. */\n"
            "            entity->mark_as_expert |= 1;\n"
            f"            entity->movement_mode = {mode};\n"
            "            if (env->collision_shrink > 0.0f && env->collision_shrink < 1.0f) {\n"
            "                entity->width *= env->collision_shrink;\n"
            "                entity->length *= env->collision_shrink;\n"
            "            }\n"
            "        }\n"
        )
        old_shrink = (
            "if (entity->mark_as_expert && env->collision_shrink > 0.0f && env->collision_shrink < 1.0f) {\n"
            "            entity->width *= env->collision_shrink;\n"
            "            entity->length *= env->collision_shrink;\n"
            "        }"
        )
        new_shrink = (
            f"if (entity->mark_as_expert && entity->id != {target_id} && "
            "env->collision_shrink > 0.0f && env->collision_shrink < 1.0f) {\n"
            "            entity->width *= env->collision_shrink;\n"
            "            entity->length *= env->collision_shrink;\n"
            "        }"
        )
        source = patch_once(source, old_shrink, target_preinit + new_shrink)

        old_control = (
            "bool is_controlled = entity->mark_as_expert ? false : "
            "should_control_agent(env, i, has_traffic_mix);"
        )
        target_control = "true" if active else "false"
        new_control = (
            f"bool is_controlled = (entity->id == {target_id}) ? {target_control} : "
            "(entity->mark_as_expert ? false : should_control_agent(env, i, has_traffic_mix));"
        )
        source = patch_once(source, old_control, new_control)

        old_active_flag = "entity->active_agent = 1;"
        new_active_flag = (
            old_active_flag
            + "\n            if (entity->id == "
            + str(target_id)
            + ") fprintf(stderr, \"GEO_REG|index=%d|track_id=%d|list=active|slot=%d|mark_as_expert=%d|mode=%d|width=%.6f|length=%.6f\\n\", i, entity->id, env->active_agent_count - 1, entity->mark_as_expert, entity->movement_mode, entity->width, entity->length);"
        )
        source = patch_once(source, old_active_flag, new_active_flag)

        old_static_flag = "entity->mark_as_expert = 1;"
        new_static_flag = (
            old_static_flag
            + "\n                if (entity->id == "
            + str(target_id)
            + ") fprintf(stderr, \"GEO_REG|index=%d|track_id=%d|list=static_expert|mark_as_expert=%d|mode=%d|width=%.6f|length=%.6f\\n\", i, entity->id, entity->mark_as_expert, entity->movement_mode, entity->width, entity->length);"
        )
        # The target's preinitialization assignment is distinct; only branch assignments are replaced.
        source = source.replace(old_static_flag, new_static_flag)

        old_birth = (
            "return !e->collided_before_goal && e->traj_valid[t] &&\n"
            "        (t == 0 || !e->traj_valid[t - 1]);"
        )
        new_birth = (
            "int geo_birth = !e->collided_before_goal && e->traj_valid[t] &&\n"
            "        (t == 0 || !e->traj_valid[t - 1]);\n"
            f"    if ({watched_expr}) fprintf(stderr, \"GEO_BIRTH_GATE|step=%d|track_id=%d|valid=%d|previous_valid=%d|collided_before_goal=%d|result=%d\\n\", t, e->id, e->traj_valid[t], (t > 0 ? e->traj_valid[t - 1] : -1), e->collided_before_goal, geo_birth);\n"
            "    return geo_birth;"
        )
        source = patch_once(source, old_birth, new_birth)

        old_retire = (
            "e->valid = 0; e->removed = 1; e->collision_state = 0;"
        )
        new_retire = (
            old_retire
            + f"\n    if ({watched_expr}) fprintf(stderr, \"GEO_RETIRE|track_id=%d|collided_before_goal=%d|event_step_unavailable_in_helper=1\\n\", e->id, e->collided_before_goal);"
        )
        source = patch_once(source, old_retire, new_retire)

        old_spawn = (
            "if (e->type == VEHICLE && !e->mark_as_expert && e->movement_mode == MOVEMENT_IDM)\n"
            "        build_route_for_agent(env, index);"
        )
        new_spawn = (
            old_spawn
            + f"\n    if ({watched_entity_expr.format(index='index')}) fprintf(stderr, \"GEO_SPAWN|step=%d|index=%d|track_id=%d|mode=%d|x=%.6f|y=%.6f|valid=%d|active=%d|mark_as_expert=%d|collided_before_goal=%d|route_size=%d\\n\", t, index, e->id, e->movement_mode, e->x, e->y, e->valid, e->active_agent, e->mark_as_expert, e->collided_before_goal, e->route_size);"
        )
        source = patch_once(source, old_spawn, new_spawn)

        old_static_dispatch = (
            "if (env->entities[expert_idx].type == VEHICLE &&\n"
            "            !env->entities[expert_idx].mark_as_expert &&\n"
            "            (env->entities[expert_idx].movement_mode == MOVEMENT_IDM || env->idm_others)) {\n"
            "            if (!geo_born) move_idm(env, expert_idx);\n"
            "        } else {\n"
            "            move_expert(env, env->actions, expert_idx);\n"
            "        }"
        )
        static_watched = watched_entity_expr.format(index="expert_idx")
        static_idm_condition = (
            "env->entities[expert_idx].type == VEHICLE && "
            "!env->entities[expert_idx].mark_as_expert && "
            "(env->entities[expert_idx].movement_mode == MOVEMENT_IDM || env->idm_others)"
        )
        new_static_dispatch = (
            f"if ({static_watched}) fprintf(stderr, \"GEO_DISPATCH|step=%d|index=%d|track_id=%d|loop=static|branch=%s|mode=%d|idm_others=%d|born=%d|controller_called=%d|route_size=%d|valid=%d|collided_before_goal=%d\\n\", env->timestep, expert_idx, env->entities[expert_idx].id, (({static_idm_condition}) ? \"move_idm\" : \"move_expert\"), env->entities[expert_idx].movement_mode, env->idm_others, geo_born, (({static_idm_condition}) ? !geo_born : 1), env->entities[expert_idx].route_size, env->entities[expert_idx].valid, env->entities[expert_idx].collided_before_goal);\n"
            "        if (env->entities[expert_idx].type == VEHICLE &&\n"
            "            !env->entities[expert_idx].mark_as_expert &&\n"
            "            (env->entities[expert_idx].movement_mode == MOVEMENT_IDM || env->idm_others)) {\n"
            "            if (!geo_born) move_idm(env, expert_idx);\n"
            "        } else {\n"
            "            move_expert(env, env->actions, expert_idx);\n"
            "        }"
        )
        source = patch_once(source, old_static_dispatch, new_static_dispatch)

        old_active_dispatch = (
            "if (env->entities[agent_idx].movement_mode == MOVEMENT_IDM) {\n"
            "            if (!geo_born) move_idm(env, agent_idx);\n"
            "        } else if (env->entities[agent_idx].movement_mode == MOVEMENT_EXPERT) {\n"
            "            move_expert(env, env->actions, agent_idx);\n"
            "        } else {\n"
            "            if (!geo_born) move_dynamics(env, i, agent_idx);\n"
            "        }"
        )
        active_watched = watched_entity_expr.format(index="agent_idx")
        new_active_dispatch = (
            f"if ({active_watched}) fprintf(stderr, \"GEO_DISPATCH|step=%d|index=%d|track_id=%d|loop=active|branch=%s|mode=%d|born=%d|controller_called=%d|route_size=%d|valid=%d|collided_before_goal=%d\\n\", env->timestep, agent_idx, env->entities[agent_idx].id, (env->entities[agent_idx].movement_mode == MOVEMENT_IDM ? \"move_idm\" : (env->entities[agent_idx].movement_mode == MOVEMENT_EXPERT ? \"move_expert\" : \"move_dynamics\")), env->entities[agent_idx].movement_mode, geo_born, (env->entities[agent_idx].movement_mode == MOVEMENT_EXPERT ? 1 : !geo_born), env->entities[agent_idx].route_size, env->entities[agent_idx].valid, env->entities[agent_idx].collided_before_goal);\n"
            "        if (env->entities[agent_idx].movement_mode == MOVEMENT_IDM) {\n"
            "            if (!geo_born) move_idm(env, agent_idx);\n"
            "        } else if (env->entities[agent_idx].movement_mode == MOVEMENT_EXPERT) {\n"
            "            move_expert(env, env->actions, agent_idx);\n"
            "        } else {\n"
            "            if (!geo_born) move_dynamics(env, i, agent_idx);\n"
            "        }"
        )
        source = patch_once(source, old_active_dispatch, new_active_dispatch)
        source = patch_once(
            source,
            "void c_step(Drive *env) {",
            "void c_step(Drive *env) {\n"
            "    if (env->timestep == env->init_steps) fprintf(stderr, \"GEO_CONFIG|termination_mode=%d|goal_behavior=%d|collision_behavior=%d|offroad_behavior=%d|collision_shrink=%.3f|episode_length=%d|idm_others=%d\\n\", env->termination_mode, env->goal_behavior, env->collision_behavior, env->offroad_behavior, env->collision_shrink, env->episode_length, env->idm_others);\n"
            "    fprintf(stderr, \"GEO_STEP|pre=%d\\n\", env->timestep);",
        )

        captured["header_sha256"] = sha256_bytes(source.encode())
        captured["header_bytes"] = str(len(source.encode()))
        return source

    runtime_module.patched_header = wrapped
    return captured


def actor_snapshot(state: dict, object_index: int, source_obj: dict, t: int, slot: int | None, env) -> dict:
    entity = state["entities"][object_index]
    sentinel_xy = float(entity["x"]) == -10000.0 and float(entity["y"]) == -10000.0
    source_pos = source_obj["position"][t]
    source_vel = source_obj["velocity"][t]
    native_traj = {
        "x": entity["traj_x"][t],
        "y": entity["traj_y"][t],
        "vx": entity["traj_vx"][t],
        "vy": entity["traj_vy"][t],
        "heading": entity["traj_heading"][t],
        "valid": entity["traj_valid"][t],
    }
    obs_nonzero = None
    raw_rewards = None
    terminal = None
    truncated = None
    if slot is not None:
        obs = env.observations[slot]
        obs_nonzero = bool(np.any(np.asarray(obs) != 0))
        rewards = getattr(env, "reward_components_raw", None)
        if rewards is not None:
            raw_rewards = np.asarray(rewards[slot, :3], dtype=float).tolist()
        terminals = getattr(env, "terminals", None)
        truncations = getattr(env, "truncations", None)
        if terminals is not None:
            terminal = int(np.asarray(terminals[slot]).item())
        if truncations is not None:
            truncated = int(np.asarray(truncations[slot]).item())
    return {
        "step": t,
        "source": {
            "valid": int(source_obj["valid"][t]),
            "width": float(source_obj.get("width", 0.0)),
            "length": float(source_obj.get("length", 0.0)),
            "position": {k: float(source_pos.get(k, 0.0)) for k in ("x", "y", "z")},
            "velocity": {k: float(source_vel.get(k, 0.0)) for k in ("x", "y", "z")},
            "heading": float(source_obj["heading"][t]),
        },
        "native": {
            "valid": int(entity["valid"]),
            "active_agent": int(entity["active_agent"]),
            "mark_as_expert": int(entity["mark_as_expert"]),
            "movement_mode": int(entity["movement_mode"]),
            "width": float(entity["width"]),
            "length": float(entity["length"]),
            "position": {k: float(entity[k]) for k in ("x", "y", "z")},
            "sentinel_xy": sentinel_xy,
            "velocity": {k: float(entity[k]) for k in ("vx", "vy", "vz")},
            "heading": float(entity["heading"]),
            "collision_state": int(entity["collision_state"]),
            "collided_before_goal": int(entity["collided_before_goal"]),
            "removed": int(entity["removed"]),
            "stopped": int(entity["stopped"]),
            "collided_with_index": int(entity["collided_with_index"]),
            "collision_position": [float(entity["collision_x"]), float(entity["collision_y"])],
            "other_collision_position": [float(entity["collision_other_x"]), float(entity["collision_other_y"])],
            "trajectory": native_traj,
        },
        "active_slot": slot,
        "observation_nonzero": obs_nonzero,
        "raw_reward_components_first3": raw_rewards,
        "terminal": terminal,
        "truncated": truncated,
    }


def run_one(case_name: str, cell: str, profile: str) -> int:
    if case_name not in ("B5_actor111", "B8_actors321_323"):
        raise ValueError(case_name)
    if cell not in CELLS:
        raise ValueError(cell)
    if profile not in PROFILES:
        raise ValueError(profile)
    if profile != "base_full_horizon" and cell != "original_static_expert":
        raise ValueError("evaluation INI guards are limited to original registration")
    receipt = json.loads((OUT / "input_receipt.json").read_text())[case_name]
    case_root = Path(receipt["case_root"])
    scenario_path = case_root / receipt["scenario"]
    scenario = json.loads(scenario_path.read_text())
    actors = receipt["actors"]
    target_id = int(receipt["registration_target_id"])
    watched_ids = [int(actor_id) for actor_id in actors]
    target_index = int(actors[str(target_id)]["binary_index"])
    expected_mode = MODE_NUMBER[cell]
    active_registration = ACTIVE_REGISTRATION[cell]
    cell_dir = OUT / "cells" / profile / case_name / cell
    cell_dir.mkdir(parents=True, exist_ok=True)
    status_path = cell_dir / "run_receipt.json"
    trace_path = cell_dir / "native_trace.jsonl"
    if status_path.exists() or trace_path.exists() or (cell_dir / "cell_evidence.json").exists():
        raise RuntimeError(f"refusing to overwrite prior cell artifacts in {cell_dir}")
    status = {
        "case": case_name,
        "cell": cell,
        "profile": profile,
        "target_id": target_id,
        "target_binary_index": target_index,
        "active_registration_requested": active_registration,
        "movement_mode_requested": expected_mode,
        "argv": sys.argv,
        "cwd": os.getcwd(),
        "status": "starting",
        "started": True,
    }
    status_path.write_text(json.dumps(status, indent=2) + "\n")

    try:
        if os.environ.get("GEOTRANSFER_PROJECT") != str(REPO):
            raise RuntimeError("GEOTRANSFER_PROJECT does not match frozen project root")
        if os.environ.get("GEOTRANSFER_BENCH") != str(BENCH):
            raise RuntimeError("GEOTRANSFER_BENCH does not match pinned benchmark root")
        for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            if os.environ.get(name) != "1":
                raise RuntimeError(f"{name} must be exactly 1")

        worktree_src = WORKTREE / "src"
        sys.path.insert(0, str(worktree_src))
        sys.path.insert(0, str(BENCH))
        from geotransfer_gap.runtime import late_spawn_runtime

        captures = cell_patch(
            late_spawn_runtime,
            target_id=target_id,
            watched_ids=watched_ids,
            active=active_registration,
            mode=expected_mode,
        )
        runtime_info = late_spawn_runtime.load()
        runtime_file = Path(runtime_info["runtime_binary"]).resolve()
        runtime_binary_sha = sha256_file(runtime_file)
        binding = sys.modules.get("pufferlib.ocean.drive.binding")
        if binding is None:
            raise RuntimeError("runtime loader did not register the binding module")
        binding_file = Path(binding.__file__).resolve()
        if binding_file != runtime_file:
            raise RuntimeError(
                f"loaded binding path {binding_file} differs from reported runtime path {runtime_file}"
            )

        drive_module = importlib.import_module("pufferlib.ocean.drive.drive")
        if drive_module.binding is not binding:
            raise RuntimeError("Drive imported a binding module different from the runtime loader")
        Drive = drive_module.Drive

        ini_names = {
            "base_full_horizon": "diagnostic_drive.ini",
            "eval_ini_full_horizon": "evaluation_full_horizon.ini",
        }
        if profile == "eval_ini_guard":
            ini_path = BENCH / "pufferlib/config/evaluation.ini"
        else:
            ini_path = OUT / ini_names[profile]
        if not ini_path.is_file():
            raise RuntimeError(f"profile INI must be frozen before native work: {ini_path}")
        ini_sha = sha256_file(ini_path)
        source_ini = (
            BENCH / "pufferlib/config/evaluation.ini"
            if profile.startswith("eval_ini")
            else BENCH / "pufferlib/config/ocean/drive.ini"
        )
        goal_behavior = 4 if profile == "base_full_horizon" else 3
        expected_termination_mode = 1 if profile == "eval_ini_guard" else 0

        alias = Path("/tmp") / ("geo_scene_" + hashlib.sha256(str(case_root).encode()).hexdigest()[:12])
        if alias.is_symlink():
            if alias.resolve() != case_root.resolve():
                raise RuntimeError(f"existing data alias points elsewhere: {alias}")
        elif alias.exists():
            raise RuntimeError(f"data alias path exists but is not a symlink: {alias}")
        else:
            alias.symlink_to(case_root, target_is_directory=True)

        env = Drive(
            data_root=str(alias),
            split="testing",
            num_maps=1,
            num_agents=128,
            episode_length=91,
            map_id=0,
            action_type="continuous",
            control_mode="control_evaluation",
            goal_behavior=goal_behavior,
            collision_behavior=0,
            offroad_behavior=0,
            resample_frequency=0,
            ini_file=str(ini_path),
            seed=1,
        )
        try:
            env.reset()
            state = env.get_state()[0]
            active_indices = [int(x) for x in (state.get("active_agent_indices") or [])]
            static_indices = [int(x) for x in (state.get("static_car_indices") or [])]
            if not (0 <= target_index < len(state["entities"])):
                raise RuntimeError(f"target index {target_index} is outside native entity list")
            if int(state["entities"][target_index]["type"]) != 3:
                raise RuntimeError("target entity index is not a native cyclist")
            target_slot = active_indices.index(target_index) if target_index in active_indices else None
            ego_slot = active_indices.index(0) if 0 in active_indices else None
            if ego_slot is None:
                raise RuntimeError("source ego entity 0 is not in active_agent_indices")

            membership = {
                "active_agent_indices": active_indices,
                "static_car_indices": static_indices,
                "target_index": target_index,
                "target_id_from_source_object_order": target_id,
                "target_active_slot": target_slot,
                "target_in_active_list": target_index in active_indices,
                "target_in_static_list": target_index in static_indices,
                "target_native_active_agent": int(state["entities"][target_index]["active_agent"]),
                "target_mark_as_expert": int(state["entities"][target_index]["mark_as_expert"]),
                "target_movement_mode_before_setter": int(state["entities"][target_index]["movement_mode"]),
                "target_native_width": float(state["entities"][target_index]["width"]),
                "target_native_length": float(state["entities"][target_index]["length"]),
                "ego_entity_index": 0,
                "ego_action_slot": ego_slot,
            }
            if active_registration:
                if target_slot is None or target_index in static_indices:
                    raise RuntimeError(f"controlled registration mismatch: {membership}")
            else:
                if target_slot is not None or target_index not in static_indices:
                    raise RuntimeError(f"original registration mismatch: {membership}")

            binding.vec_set_movement_mode(env.c_envs, [ego_slot], 2)
            if target_slot is not None:
                binding.vec_set_movement_mode(env.c_envs, [target_slot], expected_mode)

            state = env.get_state()[0]
            target_mode_observed = int(state["entities"][target_index]["movement_mode"])
            if target_slot is not None and target_mode_observed != expected_mode:
                raise RuntimeError(
                    f"movement mode setter did not assign expected mode: {target_mode_observed} != {expected_mode}"
                )
            if target_slot is None and target_mode_observed != 0:
                raise RuntimeError(f"static target's default mode changed unexpectedly: {target_mode_observed}")

            actor_states: dict[str, list[dict]] = {str(actor_id): [] for actor_id in watched_ids}
            offsets: dict[str, list[float]] = {}
            ego_native = state["entities"][0]
            ego_source = scenario["objects"][0]
            ego_offset = [
                float(ego_source["position"][0]["x"] - ego_native["traj_x"][0]),
                float(ego_source["position"][0]["y"] - ego_native["traj_y"][0]),
            ]
            for actor_id in watched_ids:
                idx = int(actors[str(actor_id)]["binary_index"])
                obj = scenario["objects"][idx]
                native = state["entities"][idx]
                offsets[str(actor_id)] = [
                    float(obj["position"][0]["x"] - native["traj_x"][0]),
                    float(obj["position"][0]["y"] - native["traj_y"][0]),
                ]

            dispatch_log = []
            with trace_path.open("w") as trace_file:
                for t in range(91):
                    state = env.get_state()[0]
                    frame = {"step": t, "actors": []}
                    for actor_id in watched_ids:
                        idx = int(actors[str(actor_id)]["binary_index"])
                        obj = scenario["objects"][idx]
                        slot = active_indices.index(idx) if idx in active_indices else None
                        sample = actor_snapshot(state, idx, obj, t, slot, env)
                        source_pos = sample["source"]["position"]
                        native_pos = sample["native"]["position"]
                        offset = offsets[str(actor_id)]
                        sample["native"]["frame_transformed_position"] = {
                            "x": native_pos["x"] + offset[0],
                            "y": native_pos["y"] + offset[1],
                        }
                        sample["native"]["transformed_xy_error_m"] = float(
                            np.hypot(
                                native_pos["x"] + offset[0] - source_pos["x"],
                                native_pos["y"] + offset[1] - source_pos["y"],
                            )
                        ) if sample["native"]["valid"] and sample["source"]["valid"] and not sample["native"]["sentinel_xy"] else None
                        actor_states[str(actor_id)].append(sample)
                        frame["actors"].append({"track_id": actor_id, **sample})
                    trace_file.write(json.dumps(frame, separators=(",", ":")) + "\n")
                    trace_file.flush()
                    if t < 90:
                        env.step(np.zeros((env.num_agents, 2), dtype=np.float32))

            result_actors = {}
            for actor_id in watched_ids:
                rows = actor_states[str(actor_id)]
                birth = int(actors[str(actor_id)]["birth"])
                idx = int(actors[str(actor_id)]["binary_index"])
                key_times = sorted({max(0, birth - 1), birth, min(90, birth + 1), 90})
                samples_by_step = {row["step"]: row for row in rows}
                native_valid_steps = [row["step"] for row in rows if row["native"]["valid"]]
                native_present_steps = [
                    row["step"] for row in rows
                    if row["native"]["valid"] and not row["native"]["sentinel_xy"]
                ]
                valid_native_xy = [
                    row["native"]["transformed_xy_error_m"]
                    for row in rows
                    if row["native"]["valid"] and row["native"]["transformed_xy_error_m"] is not None
                ]
                changed_collision = [
                    row["step"] for row in rows
                    if row["native"]["collision_state"] or row["native"]["collided_before_goal"]
                ]
                changed_removal = [
                    row["step"] for row in rows
                    if row["native"]["removed"] or row["native"]["stopped"]
                ]
                transform_errors = []
                for t, row in enumerate(rows):
                    source_pos = row["source"]["position"]
                    native_traj = row["native"]["trajectory"]
                    if row["source"]["valid"]:
                        transform_errors.append(
                            [source_pos["x"] - native_traj["x"], source_pos["y"] - native_traj["y"]]
                        )
                offset = offsets[str(actor_id)]
                transform_drift = max(
                    (float(np.hypot(delta[0] - offset[0], delta[1] - offset[1])) for delta in transform_errors),
                    default=0.0,
                )
                actor_minus_ego_offset = [offset[0] - ego_offset[0], offset[1] - ego_offset[1]]
                result_actors[str(actor_id)] = {
                    "binary_index": idx,
                    "type": actors[str(actor_id)]["type"],
                    "source_birth_step": birth,
                    "first_native_valid_step": min(native_valid_steps) if native_valid_steps else None,
                    "last_native_valid_step": max(native_valid_steps) if native_valid_steps else None,
                    "native_valid_sample_count": len(native_valid_steps),
                    "first_native_present_step": min(native_present_steps) if native_present_steps else None,
                    "last_native_present_step": max(native_present_steps) if native_present_steps else None,
                    "native_present_sample_count": len(native_present_steps),
                    "observed_steps": len(rows),
                    "native_collision_or_collided_before_goal_steps": changed_collision,
                    "native_removed_or_stopped_steps": changed_removal,
                    "collision_state_values": sorted({row["native"]["collision_state"] for row in rows}),
                    "collided_before_goal_values": sorted({row["native"]["collided_before_goal"] for row in rows}),
                    "removed_values": sorted({row["native"]["removed"] for row in rows}),
                    "stopped_values": sorted({row["native"]["stopped"] for row in rows}),
                    "source_to_native_frame_offset_xy": offset,
                    "actor_minus_ego_frame_offset_xy": actor_minus_ego_offset,
                    "actor_minus_ego_frame_offset_error_m": float(np.hypot(*actor_minus_ego_offset)),
                    "max_source_minus_native_trajectory_transform_drift_m": transform_drift,
                    "max_valid_current_position_error_m": max(valid_native_xy) if valid_native_xy else None,
                    "key_samples": [samples_by_step[t] for t in key_times],
                }

            tree_after, file_count, total_bytes = tree_digest(case_root)
            if tree_after != receipt["candidate_tree_sha256_before"]:
                raise RuntimeError(f"candidate tree changed during run: {tree_after}")
            dispatch_log_path = cell_dir / "native_dispatch.log"
            if not dispatch_log_path.is_file():
                raise RuntimeError(
                    "native_dispatch.log is missing; launch command must redirect stderr there"
                )
            log_lines = dispatch_log_path.read_text(errors="replace").splitlines()
            native_pre_steps = []
            effective_config_lines = []
            for line in log_lines:
                if line.startswith("GEO_STEP|"):
                    for field in line.split("|")[1:]:
                        if field.startswith("pre="):
                            native_pre_steps.append(int(field.split("=", 1)[1]))
                elif line.startswith("GEO_CONFIG|"):
                    effective_config_lines.append(line)
            expected_pre_steps = list(range(90))
            native_timeline_contiguous = native_pre_steps == expected_pre_steps
            if profile != "eval_ini_guard" and not native_timeline_contiguous:
                raise RuntimeError(
                    f"unexpected native timestep reset/censoring: {native_pre_steps}"
                )

            run_data = {
                "status": "complete",
                "case": case_name,
                "cell": cell,
                "profile": profile,
                "registration_target": {
                    "track_id": target_id,
                    "binary_index": target_index,
                    "requested_registration": "active" if active_registration else "original_static_expert",
                    "observed_membership": membership,
                    "requested_active_mode": expected_mode if target_slot is not None else None,
                    "observed_active_mode": target_mode_observed,
                },
                "protocol": {
                    "steps": [0, 90],
                    "episode_length": 91,
                    "goal_behavior": goal_behavior,
                    "termination_mode": expected_termination_mode,
                    "collision_behavior_from_ini": 2,
                    "offroad_behavior_from_ini": 2,
                    "collision_shrink_from_ini": 1.0 if profile.startswith("eval_ini") else 0.7,
                    "python_collision_behavior_kwarg": 0,
                    "python_offroad_behavior_kwarg": 0,
                    "native_step_pre_values": native_pre_steps,
                    "native_timeline_contiguous_0_to_90": native_timeline_contiguous,
                    "effective_config_log_lines": effective_config_lines,
                    "resample_frequency": 0,
                    "zero_actions": True,
                    "thread_caps": {name: os.environ[name] for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")},
                    "ini_sha256": ini_sha,
                    "source_ini_sha256": sha256_file(source_ini),
                },
                "provenance": {
                    "argv": sys.argv,
                    "cwd": os.getcwd(),
                    "thread_environment": {name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")},
                    "repo_head": git_output(WORKTREE, "rev-parse", "HEAD"),
                    "worktree_branch": git_output(WORKTREE, "branch", "--show-current"),
                    "behavior_bench_head": git_output(BENCH, "rev-parse", "HEAD"),
                    "behavior_bench_drive_h_sha256": sha256_file(BENCH / "pufferlib/ocean/drive/drive.h"),
                    "behavior_bench_binding_c_sha256": sha256_file(BENCH / "pufferlib/ocean/drive/binding.c"),
                    "behavior_bench_drive_py_sha256": sha256_file(BENCH / "pufferlib/ocean/drive/drive.py"),
                    "late_spawn_runtime_source_sha256": sha256_file(WORKTREE / "src/geotransfer_gap/runtime/late_spawn_runtime.py"),
                    "instrumented_patched_header_sha256": captures["header_sha256"],
                    "instrumented_patched_header_bytes": int(captures["header_bytes"]),
                    "runtime_loader_digest": runtime_info["runtime_source_sha256"],
                    "runtime_reported_binary_path": runtime_info["runtime_binary"],
                    "runtime_reported_binary_sha256": runtime_binary_sha,
                    "binding_module_file": str(binding_file),
                    "binding_module_file_sha256": sha256_file(binding_file),
                    "binding_path_matches_reported_runtime_path": binding_file == runtime_file,
                    "drive_binding_is_loaded_runtime_binding": drive_module.binding is binding,
                    "python_version": sys.version,
                    "numpy_version": np.__version__,
                    "runner_sha256": sha256_file(Path(__file__).resolve()),
                    "protocol_sha256": sha256_file(OUT / "PROTOCOL.md"),
                    "input_receipt_sha256": sha256_file(OUT / "input_receipt.json"),
                    "ini_receipt_sha256": sha256_file(OUT / "ini_receipt.json"),
                },
                "inputs": {
                    "case_root": str(case_root),
                    "candidate_tree_sha256_before": receipt["candidate_tree_sha256_before"],
                    "candidate_tree_sha256_after": tree_after,
                    "candidate_file_count": file_count,
                    "candidate_bytes": total_bytes,
                    "scenario_path": str(scenario_path),
                    "scenario_sha256": sha256_file(scenario_path),
                    "map_binary_sha256": sha256_file(case_root / "testing/map_000000.bin"),
                },
                "frame_transforms": {
                    "ego_track_id": int(ego_source["id"]),
                    "ego_binary_index": 0,
                    "ego_source_to_native_offset_xy": ego_offset,
                    "by_actor": offsets,
                },
                "actors": result_actors,
                "native_trace_jsonl": str(trace_path),
                "native_trace_jsonl_sha256": sha256_file(trace_path),
                "native_dispatch_log": str(dispatch_log_path),
                "native_dispatch_log_sha256": sha256_file(dispatch_log_path),
            }
            status.update({"status": "complete", "runtime_source_digest": runtime_info["runtime_source_sha256"]})
            status_path.write_text(json.dumps(status, indent=2) + "\n")
            (cell_dir / "cell_evidence.json").write_text(json.dumps(run_data, indent=2) + "\n")
            print(json.dumps(run_data, indent=2))
        finally:
            env.close()
    except Exception as exc:
        status.update({
            "status": "failed",
            "exception_type": type(exc).__name__,
            "exception": str(exc),
            "traceback": traceback.format_exc(),
        })
        status_path.write_text(json.dumps(status, indent=2) + "\n")
        raise
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    return run_one(args.case, args.cell, args.profile)


if __name__ == "__main__":
    raise SystemExit(main())
