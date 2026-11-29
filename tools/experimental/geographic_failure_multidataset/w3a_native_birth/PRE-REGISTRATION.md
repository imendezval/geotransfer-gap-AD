# W3a controlled native late-birth protocol (frozen before execution)

Version 2 frozen 2026-11-29 before any W3a environment reset or `c_step`. It supersedes `PROTOCOL_v1.superseded.md` after a pre-execution review clarified that the full-horizon `drive.ini` arm is distinct from the previous `evaluation.ini` run. Inputs for the completed run are fresh copies of accepted E3a B5/B8 candidate trees under the ignored output directory `runs/geographic_failure_multidataset/native_birth/cases/`; no source data is included in this tracked capsule. The original E3a run and the copied source JSON/binary files are immutable. The only native-source changes are scratch wrappers around `late_spawn_runtime.patched_header`, compiled into isolated `/tmp/geotransfer_late_<digest>` extensions.

## Questions and factors

The registration targets are B5 cyclist track 111 (binary entity index 22, first source-valid at t=62) and B8 cyclist track 323 (index 24, first source-valid at t=89). B8 track 322 (index 23, t=73) remains an unmodified original-registration negative control; B8 vehicle 321 (index 22, t=17) remains the positive active Dynamics control.

For each case, the core protocol runs four cells in this order:

1. `original_static_expert`: current patched registration with `control_mode=control_evaluation`. The focal cyclist must be in the static/expert list. Its observed `movement_mode` can remain 0; a C dispatch log must prove the actual `move_expert` call.
2. `diagnostic_active_dynamics`: explicitly add only the focal source actor to the active-agent list and set its mode to 0.
3. `diagnostic_active_expert`: same active registration, mode 2 (`MOVEMENT_EXPERT`).
4. `diagnostic_active_idm`: same active registration, mode 1 (`MOVEMENT_IDM`).

This is one factor at a time. The first contrast holds the actual `move_expert` function fixed while changing static vs active membership. The next contrasts hold active registration fixed and vary the actual C branch. No source actors, source validity masks, trajectories, map data, IDs, or episode length are changed. The registration override is keyed to the verified serialized track ID and source object index, not an assumed active slot. At reset, read back actual active/static lists; derive the focal action slot from `active_agent_indices` and assign only that slot. The target is marked `mark_as_expert=1` in both registration arms so the post-registration flag agrees. In the original path `should_control_agent` scales this target's dimensions once before rejecting its cyclist type; the scratch path applies that same configured scale once in either registration arm, then excludes the target from a second shrink. This keeps focal dimensions equal across the registration contrast and preserves the original effective geometry. It does not change source data or other actors.

For the focal VRUs, the static branch's IDM condition requires both `type==VEHICLE` and `!mark_as_expert`; therefore the focal cyclist is dispatched to `move_expert` in the static list regardless of its mode field. The static loop also has no Dynamics branch. Original-registration × Dynamics/IDM cells are structurally unavailable for these focal cyclists. No static list is force-indexed as an active slot. Active Expert mode 2 is exercised only after confirming C's `MOVEMENT_EXPERT` constant and active dispatch branch. The binding setter has no range check and its docstring mentions only modes 0/1, so the report will state that mode 2 is an implemented C branch exercised through a checked active slot, with the setter-doc limitation explicit.

## Configuration arms

Three INI paths are prepared and hashed before execution:

- `base_full_horizon`: `diagnostic_drive.ini`, copied from the pinned base `drive.ini` with only `termination_mode` changed 1→0. `goal_behavior=4` (`GOAL_CONTINUE`) is passed as in the prior spawn validator. Collision/offroad behavior and collision shrink are read from the base INI (2, 2, and 0.7); the validator's Python keyword values do not override these C INI values. Record the effective C config, not just Python kwargs.
- `eval_ini_guard`: exact pinned `evaluation.ini` SHA `afdf157...f5e4e`, with `goal_behavior=3`, as in the prior `--eval-config` spawn validator. It retains the normal evaluation `termination_mode=1`; capture whether any actor birth is censored. This separate two-case guard runs after the two core original-static cells, before causal interpretation.
- `eval_ini_full_horizon`: prepared copy of `evaluation.ini` changing only the first `[env] termination_mode` 1→0; the later `[eval]` copy stays 1 because this direct native runner reads `[env]`. Run only for any evaluation-INI guard whose native episode terminates before a focal birth.

The `base_full_horizon` arm is not a reproduction of the earlier evaluation-INI Dynamics nonpass, even if all actors appear. The guard retains the original evaluation INI and current native registration; it can determine whether the saved E3 nonpass is reproducible under its actual configuration. Any guard ending before a late birth is censored, and only then use the termination-only full-horizon copy. Verify actual loaded extension module path, binary hash, and actual dispatch in every configuration path before interpreting differences.

## Fixed native protocol

- `control_mode=control_evaluation`, one map, `num_agents=128`, `map_id=0`, `episode_length=91`, and deterministic all-zero actions.
- Base arm: t=0..90 inclusive, `goal_behavior=4`, `termination_mode=0`, `resample_frequency=0`. Do not step after state t=90. This intentionally disables early all-agent termination so B8 t=89 and t=90 are observed; it is not an evaluation result.
- Evaluation guard: original `evaluation.ini`, `goal_behavior=3`, `termination_mode=1`; only if birth is censored run its copy with `[env] termination_mode=0`.
- `collision_behavior`, `offroad_behavior`, and `collision_shrink` come from the active INI and are recorded as effective values (the Python constructor also receives the prior validator's keyword values, but C initialization takes these from the INI).
- One CPU thread: `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`.
- Before execution, fingerprint repo/runtime source, BehaviorBench commit and native source files, diagnostic/evaluation INIs, candidate tree, source JSON/map, instrumented header, compiled binary, `binding.__file__`, actual module hash, Python and NumPy versions. Abort if imported binding path differs from runtime loader's reported path.

## Captures and decision rules

For each focal/companion actor capture state for all t=0..90: source `valid`, native `valid`, `active_agent`, static/active membership, slot, `mark_as_expert`, observed `movement_mode`, native current XY/heading/velocity, collision/removal/stopped and `collided_before_goal`, collision partner/position fields. At each actor's birth−1, birth, birth+1 and t=90 also preserve source/native trajectory-buffer XY, velocity and heading. Record source-to-native XY transform from t=0 and transform drift over source-valid frames. Instrument actual static/active branch selection with actor index/ID, time, loop, branch, mode, route size, birth suppression flag and whether the controller function was called. The current active Expert branch calls `move_expert` on the birth step; active Dynamics and IDM suppress their first controller call after `geo_spawn_actor`. Log native C timestep before each step and the effective native goal/collision/termination configuration; require a contiguous 0..89 step sequence for full-horizon arms and mark any repeated/reset sequence as censored. Preserve each trial's stdout/stderr and full traces.

Classify birth from source-valid birth time and native `valid` plus sentinel/current state; never report sentinel distance as physical error. Record whether `collided_before_goal` is zero at the birth gate and any actual removal/collision transition. A change in appearance in the controlled active-registration arm is evidence for registration dependence only in these cases; mode effects are attributed only within identical active registration. Treat a failed membership or branch check as an invalid cell, preserve it, and stop for review. No generic fix is proposed unless cross-cell evidence isolates a mechanism.

## Execution order and invocation

First run the two `base_full_horizon/original_static_expert` cells. Then run both `eval_ini_guard/original_static_expert` cells to check the previous E3 configuration. If either guard censors a focal birth, run that case under `eval_ini_full_horizon/original_static_expert`. Then run the remaining six base active-registration cells in Dynamics, Expert, IDM order for B5 then B8. All are fresh serial commands; no retries or resumes are planned.

```bash
PROJECT_ROOT="$(git rev-parse --show-toplevel)"
WORKTREE="$PROJECT_ROOT/runs/geographic_failure_multidataset/worktrees/native-birth"
OUTPUT_ROOT="$PROJECT_ROOT/runs/geographic_failure_multidataset/native_birth"
BENCH_ROOT="$(cd "$PROJECT_ROOT/.." && pwd)/behavior-bench"
cd "$WORKTREE"
GEOTRANSFER_PROJECT="$PROJECT_ROOT" \
GEOTRANSFER_BENCH="$BENCH_ROOT" \
GEOTRANSFER_W3A_WORKTREE="$WORKTREE" \
GEOTRANSFER_W3A_OUT="$OUTPUT_ROOT" \
PYTHONPATH="$WORKTREE/src" \
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
MPLCONFIGDIR="/tmp/mpl_geographic_native_birth" \
"$PROJECT_ROOT/.venv/bin/python" \
"$PROJECT_ROOT/tools/experimental/geographic_failure_multidataset/w3a_native_birth/run_native_birth.py" \
  --case B5_actor111 \
  --cell original_static_expert \
  --profile base_full_horizon \
  > "$OUTPUT_ROOT/cells/base_full_horizon/B5_actor111/original_static_expert/runner.stdout" \
  2> "$OUTPUT_ROOT/cells/base_full_horizon/B5_actor111/original_static_expert/native_dispatch.log"
```

Expand each alternative into separate invocations. Precreate the fresh per-profile/per-cell directory, then redirect stdout to `runner.stdout` and stderr to `native_dispatch.log` there. The machine trace and receipt are written by the runner. Any failed invocation is preserved and classified before a separately justified retry.
