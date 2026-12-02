"""Fresh-process entry point for a supported controller pair."""

import argparse
import math
from pathlib import Path

from geotransfer_gap.artifacts import read_json, reference, sha256, write_json
from geotransfer_gap.config import ensure_bench
from geotransfer_gap.planners.expert_controller import ExpertController
from geotransfer_gap.planners.idm_controller import IDMController
from geotransfer_gap.runtime.actor_index import ActorIndex
from geotransfer_gap.runtime.goal_profiles import DEFAULT_PROFILE, PROFILES, profile_record
from geotransfer_gap.runtime.scheduler import EpisodeScheduler
from geotransfer_gap.runtime.startup_policy import StartupPolicy
from geotransfer_gap.runtime.matrix_inputs import binary_path, load_binary, load_source_hold


def run_episode(
    env,
    binary,
    binding,
    ego_controller,
    traffic_controller,
    *,
    steps=91,
    runtime=None,
    scene_reference=None,
    binary_sha256=None,
    frame_fn=None,
    startup=None,
    capture_lifecycle=None,
    capture_evaluation=None,
):
    """Capture each pre-step frame and advance at most ``steps - 1`` times."""
    if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= 91:
        raise ValueError("steps must request 1 through 91 observation frames")
    if frame_fn is None:
        from .session import frame as frame_fn

    index = ActorIndex(binary)
    scheduler = EpisodeScheduler(binding, ego_controller, traffic_controller, startup=startup)
    scheduler.reset(
        {
            "ego_binary_index": int(binary["sdc_track_index"]),
            "scene": scene_reference,
        }
    )
    frames = []
    transitions = 0
    terminal_reason = None

    for step in range(steps):
        native = env.get_state()
        state = native[0] if isinstance(native, list) else native
        snapshot = index.capture_pre_step(step, state, env.observations)
        if capture_lifecycle is not None:
            capture_lifecycle(snapshot, state)
        if capture_evaluation is not None:
            capture_evaluation(snapshot, state)
        ego = snapshot.actor_for(snapshot.ego_id)
        if ego.removed:
            terminal_reason = "ego_removed"
        elif not ego.native_present:
            terminal_reason = "ego_absent"
        elif ego.permanently_removed:
            terminal_reason = f"ego_{ego.removal_reason.value}"
        advances = terminal_reason is None and step < steps - 1
        plan = scheduler.decide(snapshot, advances_simulation=advances)
        # Drive's state serializer can expose fields backed by buffers that the
        # next native step mutates. Capture the trace frame before the single
        # write/step so state and controller decisions refer to the same tick.
        state_frame = frame_fn(state, binary, step)
        if advances:
            scheduler.advance(env, plan)
            transitions += 1
        actors = []
        for assignment in plan.assignments:
            record = assignment.trace_record(applied=advances)
            if scheduler.startup.mode == "source_hold":
                record.update(scheduler.startup_record(
                    snapshot.actor_for(assignment.source_id), step, advances,
                ))
            actors.append(record)
        frames.append(
            {
                "step": step,
                "state": state_frame,
                "actors": actors,
                "transition_applied": advances,
            }
        )
        if terminal_reason is not None:
            break

    return {
        "schema_version": 3,
        "planner": "controller_matrix",
        "ego_controller": ego_controller.name,
        "traffic_controller": traffic_controller.name,
        "traffic_startup": scheduler.startup.mode,
        "warmup_replay_frames": 10,
        "steps_semantics": "observation_frames",
        "requested_observation_frames": steps,
        "observation_frames": len(frames),
        "transitions": transitions,
        "terminal_reason": terminal_reason or "horizon",
        "scene": scene_reference,
        "binary_sha256": binary_sha256,
        "runtime": runtime,
        "ego_binary_index": int(binary["sdc_track_index"]),
        "idm_global_parameters": (
            vars(scheduler.idm_parameters)
            if scheduler.idm_parameters is not None
            else None
        ),
        "frames": frames,
    }


def build_parser():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ego", choices=("expert", "idm", "ppo", "smart"), required=True)
    parser.add_argument("--traffic", choices=("expert", "idm", "ppo", "smart"), required=True)
    parser.add_argument("--traffic-startup", choices=("immediate", "source_hold"), default="immediate")
    parser.add_argument("--steps", type=int, default=91)
    parser.add_argument("--goal-profile", choices=sorted(PROFILES), default=DEFAULT_PROFILE,
                        help="Named native goal parameters (default: urban_v1)")
    parser.add_argument("--capture-evaluation", action="store_true",
                        help="Write optional hash-bound native evaluation evidence")
    parser.add_argument("--output", type=Path, required=True)
    return parser


def _traffic_ppo_provenance(report, observation):
    lifetimes = {}
    for frame in report["frames"]:
        for actor in frame["actors"]:
            if actor["role"] != "traffic" or actor["declared_controller"] != "ppo":
                continue
            key = (actor["source_id"], actor["lifetime_generation"])
            entry = lifetimes.setdefault(key, {
                "source_id": key[0],
                "lifetime_generation": key[1],
                "binary_index": actor["binary_index"],
                "observation_shape": [observation["width"]],
                "observations": [],
            })
            entry["observations"].append({"step": frame["step"], "slot": actor["slot"]})
    return {
        "input": "Actor-centric row from the shared native pre-step snapshot",
        "state_scope": "Traffic ActorKey, independent of ego PPO",
        "live_slot_discontinuity": "abort episode",
        "lifetimes": list(lifetimes.values()),
    }


def _read_ego_goal_counter(env, snapshot):
    """Read the native cumulative goal count through its current mapped slot.

    The slot-to-binary identity check is performed against this immutable
    snapshot before calling the native per-agent log API. A failed read is
    preserved as unavailable; zero remains an observed counter value.
    """
    ego = snapshot.actor_for(snapshot.ego_id)
    slot = ego.current_active_slot
    if type(slot) is not int:
        return {"status": "unavailable", "slot": None,
                "slot_mapping_verified": False, "value": None,
                "reason": "ego_slot_absent"}
    active = snapshot.active_agent_indices
    if (slot < 0 or slot >= len(active)
            or type(active[slot]) is not int
            or active[slot] != ego.fixed_binary_index):
        return {"status": "unavailable", "slot": slot,
                "slot_mapping_verified": False, "value": None,
                "reason": "ego_slot_mapping_unverified"}
    try:
        log = env.get_agent_log(slot)
    except Exception:
        return {"status": "unavailable", "slot": slot,
                "slot_mapping_verified": True, "value": None,
                "reason": "native_agent_log_unavailable"}
    if not isinstance(log, dict) or "goals_reached_this_episode" not in log:
        return {"status": "unavailable", "slot": slot,
                "slot_mapping_verified": True, "value": None,
                "reason": "native_goal_counter_missing"}
    value = log["goals_reached_this_episode"]
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return {"status": "unavailable", "slot": slot,
                "slot_mapping_verified": True, "value": None,
                "reason": "native_goal_counter_invalid"}
    return {"status": "observed", "slot": slot,
            "slot_mapping_verified": True, "value": float(value),
            "reason": None}


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not 1 <= args.steps <= 91:
        raise SystemExit("--steps must request 1 through 91 observation frames")
    if args.traffic_startup == "source_hold" and args.traffic == "expert":
        raise SystemExit("source_hold requires non-expert traffic")

    ensure_bench()
    from geotransfer_gap.runtime import late_spawn_runtime
    from geotransfer_gap.runtime.session import evaluation_env
    root = args.root.resolve()
    binary_file = binary_path(root)
    binary = load_binary(root)
    startup = StartupPolicy()
    source = None
    if args.traffic_startup == "source_hold":
        source, startup = load_source_hold(root, binary, args.steps)
    runtime = late_spawn_runtime.load()
    # Load the corrected extension before importing the package's binding
    # attribute; an earlier import would stay attached to the stock module even
    # after late_spawn_runtime replaces sys.modules.
    from pufferlib.ocean.drive import binding

    if Path(binding.__file__).resolve() != Path(runtime["runtime_binary"]).resolve():
        raise RuntimeError("episode worker loaded a different native binding than the runtime")

    import numpy as np

    from geotransfer_gap.runtime.run_trace import lifecycle_frame, run_provenance
    if args.capture_evaluation:
        from geotransfer_gap.evaluation.capture import EvaluationCapture

    np.random.seed(0)
    lifecycle = []
    evaluation_capture = None
    env = evaluation_env(root, goal_profile=args.goal_profile)
    native_settings = {
        "ini": env.ini_file, "dynamics_model": env.dynamics_model,
        "action_type_flag": env._action_type_flag,
        "episode_length": env.episode_length,
        "observation_width": env.single_observation_space.shape[0],
        "goal_behavior": env.goal_behavior,
    }
    if args.capture_evaluation:
        evaluation_capture = EvaluationCapture(binary, native_settings)
    try:
        provenance = None
        factories = {"expert": ExpertController, "idm": IDMController}
        if "ppo" in (args.ego, args.traffic):
            from geotransfer_gap.planners.ppo_controller import PPOController
            from geotransfer_gap.planners.ppo_policy import load_pinned_ego_policy

            policy, provenance = load_pinned_ego_policy(env)
            factories["ppo"] = lambda role: PPOController(policy, role=role)
        if "smart" in (args.ego, args.traffic):
            from geotransfer_gap.planners.smart_controller import load_smart_controller

            factories["smart"] = lambda role: load_smart_controller(
                env, binary["sdc_track_index"], role
            )
        # Drive initializes the native vector during construction but exposes
        # ``tick`` only after reset(); keep this in lockstep with the legacy
        # replay runner's reset boundary.
        env.reset()
        ego_controller = factories[args.ego]("ego")
        traffic_controller = factories[args.traffic]("traffic")

        def capture_evaluation_frame(snapshot, native):
            evaluation_capture.capture_pre_step(
                snapshot, native,
                goal_counter=_read_ego_goal_counter(env, snapshot),
            )

        report = run_episode(
            env,
            binary,
            binding,
            ego_controller,
            traffic_controller,
            steps=args.steps,
            runtime=runtime,
            scene_reference=reference(root),
            binary_sha256=sha256(binary_file),
            startup=startup,
            capture_lifecycle=lambda snapshot, native: lifecycle.append(lifecycle_frame(snapshot, native)),
            capture_evaluation=(capture_evaluation_frame
                                if evaluation_capture is not None else None),
        )
    finally:
        env.close()
    if source is not None:
        report["startup_policy"] = {
            "source": reference(source),
            "source_sha256": sha256(source),
            "window_observations": startup.window,
            "release_schedule": [
                {"binary_index": index, "source_id": int(binary["objects"][index]["id"]),
                 "step": step}
                for index, step in sorted(startup.releases.items())
            ],
            "information_access": "Release timing uses recorded future source motion. The schedule is scheduler input only.",
            "diagnostic_only": True,
            "research_admission_status": "not_established",
        }
    write_json(args.output, report)
    write_json(args.output.with_name("goal_profile.json"), profile_record(args.goal_profile))
    if evaluation_capture is not None:
        from geotransfer_gap.evaluation.capture import CAPTURE_FILENAME

        write_json(args.output.with_name(CAPTURE_FILENAME),
                   evaluation_capture.build(report, sha256(args.output)))
    if provenance is not None:
        if args.traffic == "ppo":
            provenance["traffic_ppo"] = _traffic_ppo_provenance(report, provenance["observation"])
        write_json(args.output.with_name("ppo_provenance.json"), provenance)
    smart_roles = {
        controller.role: controller.refreshes
        for controller in (ego_controller, traffic_controller)
        if controller.name == "smart"
    }
    if smart_roles:
        from geotransfer_gap.config import settings
        from geotransfer_gap.planners.protocol import input_paths

        write_json(args.output.with_name("smart_provenance.json"), {
            "checkpoint_sha256": sha256(settings().weights),
            "input_hashes": {name: sha256(path) for name, path in input_paths().items()},
            "binary_sha256": report["binary_sha256"],
            "seed": 0,
            "device": "cpu",
            "greedy": True,
            "diagnostic_only": True,
            "research_admission_status": "not_established",
            "information_access": "Static map, observed joint histories and observed-birth velocity",
            "refreshes": smart_roles,
        })
    write_json(args.output.with_name("verification.json"),
               run_provenance(report, lifecycle, native_settings, binary_file, source))
    print(args.output.resolve(), flush=True)
    return args.output


if __name__ == "__main__":
    main()
