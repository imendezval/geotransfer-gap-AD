"""Canonical single-scene runtime setup and read-only observation capture."""

import math
import hashlib
from pathlib import Path
from geotransfer_gap.config import settings, ensure_bench
from geotransfer_gap.runtime.goal_profiles import DEFAULT_PROFILE, get_profile


def short_alias(root):
    root = Path(root).resolve()
    alias = Path("/tmp") / (
        "geo_scene_" + hashlib.sha256(str(root).encode()).hexdigest()[:12]
    )
    if alias.is_symlink() and alias.resolve() != root:
        raise RuntimeError(f"Unexpected scene alias: {alias}")
    if not alias.exists():
        alias.symlink_to(root, target_is_directory=True)
    return alias


def evaluation_env(root, goal_profile=DEFAULT_PROFILE, **overrides):
    ensure_bench()
    from . import late_spawn_runtime

    late_spawn_runtime.load()
    from pufferlib.ocean.drive.drive import Drive

    options = dict(
        data_root=str(short_alias(root)),
        split="testing",
        num_maps=1,
        num_agents=128,
        episode_length=91,
        map_id=0,
        action_type="continuous",
        control_mode="control_evaluation",
        goal_behavior=3,
        **get_profile(goal_profile),
        ini_file=str(settings().bench / "pufferlib/config/evaluation.ini"),
        resample_frequency=0,
    )
    options.update(overrides)
    return Drive(**options)


def frame(state, binary, step):
    """Use an observed source anchor, including for late actors and nonzero SDCs."""
    anchor = next((i for i, o in enumerate(binary["objects"]) if o["traj_valid"][0]))
    obj = binary["objects"][anchor]
    entity = state["entities"][anchor]
    ox = float(obj["traj_x"][0]) - float(entity["traj_x"][0])
    oy = float(obj["traj_y"][0]) - float(entity["traj_y"][0])
    actors = []

    def number(value, present):
        if not present:
            return None
        value = float(value)
        if math.isfinite(value):
            return value
        if present:
            raise ValueError("Nonfinite present actor state in trace")
        return None

    for i, obj in enumerate(binary["objects"]):
        e = state["entities"][i]
        present = e["x"] != -10000.0 and (not e["removed"])
        actors.append(
            dict(
                id=int(obj["id"]),
                binary_index=i,
                type=int(obj["type"]),
                present=present,
                x=float(e["x"]) + ox if present else None,
                y=float(e["y"]) + oy if present else None,
                heading=number(e["heading"], present),
                width=number(e["width"], present),
                length=number(e["length"], present),
                vx=number(e["vx"], present),
                vy=number(e["vy"], present),
                removed=bool(e["removed"]),
                collision_state=int(e["collision_state"]),
                movement_mode=int(e["movement_mode"]),
                reached_goal=(
                    bool(e["reached_goal_this_episode"])
                    if i == binary["sdc_track_index"]
                    else False
                ),
            )
        )
    return dict(step=step, time_s=step * 0.1, actors=actors)
