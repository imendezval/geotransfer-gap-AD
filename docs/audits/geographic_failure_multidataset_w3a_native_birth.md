# W3a native late-birth diagnostic

**Status:** execution closed; independent review requested. This report records a bounded two-scene diagnostic, not a production fix or an evaluation result.

## Result

The focal late cyclists appeared at their source birth frames under original registration when the native timeline was allowed to reach those frames. They also appeared under each explicitly checked active registration and controller dispatch. The two runs with the original `evaluation.ini` did not reach the source birth frames: native `c_step` reset before the focal births, so their apparent absence is censored by source/native time misalignment. Changing only `[env] termination_mode` from 1 to 0 in a copied evaluation INI gave a contiguous 0–89 native step sequence and the late births appeared. This strongly supports a termination/reset explanation for the prior late-birth nonpass in these examples; it does not establish that every historical run used an identical effective runtime or episode state.

The validator's outer “Dynamics” label must not be read as the cyclist's actual controller. In original registration the focal cyclists are in the static expert list, and instrumented C dispatch shows `move_expert` at birth. Under explicit active registration, C dispatch is verified separately as `move_dynamics`, `move_expert`, or `move_idm`. The experiment therefore distinguishes registration and actual dispatch instead of inferring them from labels or mode fields.

| Scene and focal actor | Source birth | Original static, full horizon | Active registration, full horizon | Original `evaluation.ini` guard | Evaluation INI, termination-only full horizon |
| --- | ---: | --- | --- | --- | --- |
| B5: cyclist 111 (entity index 22) | 62 | Static membership; actual `move_expert`; present 29/29 source-valid frames, t62–90 | Active slot 2; D/E/IDM dispatch each verified; present 29/29 in every mode | Native steps reset at outer calls 27, 54, 81; source birth is not reached on a source-aligned native timeline | Static `move_expert`; present 29/29, t62–90 |
| B8: cyclist 323 (entity index 24) | 89 | Static membership; actual `move_expert`; present 2/2 source-valid frames, t89–90 | Active slot 3; D/E/IDM dispatch each verified; present 2/2 in every mode | Native steps reset at outer call 53; source births 73 and 89 are censored | Static `move_expert`; present 2/2, t89–90 |

In both cases, birth passed with source-valid and native-valid set, `collided_before_goal=0`, and no focal collision, removal, or stop through t90. Active Dynamics and IDM suppress their controller call on the spawn step and call it on the next step; active Expert calls at birth. B5 active mode position error at t90 was 1.166 m for Dynamics, 2.123 m for IDM, and under 0.00001 m for Expert. These are short diagnostic runs with zero ego actions, not comparative controller scores.

The B8 companion cyclist 322 (entity index 23, birth 73) remained in static expert registration and appeared from t73 through t90 in every source-aligned B8 run. Vehicle 321 (entity index 22, birth 17) is a positive active Dynamics control. It collided with ego and was removed at t55 under the base geometry and t52 under the evaluation INI geometry; `collided_before_goal` then remained set and the existing birth gate prevented reappearance. This collision/removal is observed lifecycle behavior for a different actor, separate from the censored cyclist births.

## Evidence and limits

- The campaign contains 12 fresh serial cells: eight base full-horizon cells (four registration/dispatch cells for each scene), two original evaluation-INI guards, and two termination-only full-horizon evaluation-INI cells. All 12 runner receipts say `complete`. Ten full-horizon cells have exactly 90 native `c_step` pre-values, 0 through 89; the two normal evaluation guards reset and are not source-aligned through t90.
- In the B5 evaluation guard, C pre-step time restarts 26→0 at outer call indices 27, 54, and 81. The source label t62 therefore cannot be interpreted as native source t62. In B8 it restarts 52→0 at outer call 53; source labels t73 and t89 occur after the reset at native pre-step values 20 and 36, respectively. Neither trace contains a native actor at the requested source birth. Do not count this as a failed spawn or a collision removal.
- In all ten source-aligned full-horizon cells, loaded source-valid trajectories and native trajectory buffers agree under a stable XY transform to within 6.4e-6 m maximum transform drift for the checked actors. Focal actor state is absent before birth; the capture's prebirth observation and raw collision/offroad/goal-reward counters are zero. This is a scoped instrumentation result, not a general proof that no other environment channel can reveal future source data.
- Actual C registration lists, target slot, movement mode, and the C dispatch branch are captured per cell. Focal cyclists are marked expert in both registration arms. In static registration, their mode field being zero does not mean Dynamics dispatch: the static loop selects `move_expert` for these cyclists. Original-registration Dynamics/IDM cells are structurally unavailable; no static index is passed to the active-mode setter. The scratch active path uses B5 slot 2 and B8 slot 3 after reading back the active list.
- The active mode-2 check exercised the existing C `MOVEMENT_EXPERT` dispatch. The binding setter's documentation mentions only modes 0 and 1; the report and receipt record that limitation. No range-unsafe index was used.
- Base configuration uses `GOAL_CONTINUE`, termination mode 0, collision/offroad behavior 2, and collision shrink 0.7. The evaluation guard uses goal behavior 3, termination mode 1, and collision shrink 1.0. The termination-only evaluation copy changes only the first `[env] termination_mode`; other evaluation settings remain pinned. The native runtime, binding module, and reported loader path/hash matched in all 12 cells. Each source case tree remained unchanged.
- The two evaluation guard traces include source labels after internal resets. Only C pre-step logs establish the native timeline; outer Python iteration indices must not be substituted for native source time. The termination-only comparisons support the reset explanation in these cases, but the old E3 extension/cache is not the same binary as the freshly built scratch extensions. The historical cache SHA and each W3 extension SHA are recorded in the receipts.
- This diagnostic does not infer yielding, traffic-rule compliance, or general actor registration behavior. It does not justify a generic runtime fix. Any change should wait for independent acceptance and a separate narrowly scoped implementation decision.

## Reproduction and review

The pre-execution protocol fixed the cases, order, scratch instrumentation, native horizon, INI arms, and comparison rules before reset or `c_step`. The runner was syntax-checked and its instrumentation anchors dry-checked before execution. The frozen protocol, preflight, copied input receipts, campaign index, and actual execution index are preserved in the ignored output directory at `runs/geographic_failure_multidataset/native_birth/` in the repository root. The actual execution index lists each argv, cwd, thread cap, stdout/stderr path and SHA-256, per-cell evidence/trace hashes, effective config, binding identity, target registration and branch, and actor lifecycle. Process exit codes and wall runtimes were not recorded by the runner.

A tracked experimental capsule contains the pre-registration, portable runner, and its embedded native instrumentation: [capsule README](../../tools/experimental/geographic_failure_multidataset/w3a_native_birth/README.md), [PRE-REGISTRATION](../../tools/experimental/geographic_failure_multidataset/w3a_native_birth/PRE-REGISTRATION.md), and [runner](../../tools/experimental/geographic_failure_multidataset/w3a_native_birth/run_native_birth.py). The tracked runner changes only the executed runner's five path constants; the instrumentation and capture body are byte-identical. Its portable SHA-256 is `133f6519507cde98b08102dd696e45685bff89c941aa3a5e3c87b1ef49b2716a`. The capsule does not include any scenario, map, trace, binary, or run output.

Portable one-cell command template (expand the frozen matrix into the twelve separate invocations; actual effective argv and paths are in `actual_execution_index.json`):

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
MPLCONFIGDIR=/tmp/mpl_geographic_native_birth \
"$PROJECT_ROOT/.venv/bin/python" \
"$PROJECT_ROOT/tools/experimental/geographic_failure_multidataset/w3a_native_birth/run_native_birth.py" \
  --case B5_actor111 --cell original_static_expert --profile base_full_horizon \
  > "$OUTPUT_ROOT/cells/base_full_horizon/B5_actor111/original_static_expert/runner.stdout" \
  2> "$OUTPUT_ROOT/cells/base_full_horizon/B5_actor111/original_static_expert/native_dispatch.log"
```

Key frozen hashes:

| Artifact | SHA-256 |
| --- | --- |
| Protocol v2 | `1fa7d1eeb14f5e85f33d99d8e0633754784745682213b48b74cb01748294ba71` |
| Preflight freeze | `1f56e4f3305a824453bd4596f7dcaec3b5891185149c191b054898907664f758` |
| Runner | `30d49b8195ec0b9a47962be5b29b71f0334f07967247b662aedab224dbbbff2c` |
| Input receipt | `bc9240415795b0a4cfdc270e8edf73d613031822c90bdd9ab685e44d3414f8d8` |
| INI receipt | `30f0cfc0cb642095ccaa5f8dfbdac10dea70845cc707e1da8d036c16153aaa52` |
| B5 scenario `ind_28_track_110_frame_5780.json` | `8a46393f953b884ffec4041c954c9a6437f00848d52b1461ac21a1fa9369e48b` |
| B5 map binary | `8bea9ce61abc0831506e9fb4662c1396a58182f4aba32ae0456bf2d68ea0167b` |
| B8 scenario `ind_24_track_320_frame_15749.json` | `4959a1299acafdebe34d6f771758415fb39704d99b03e160b671dc1705cb901f` |
| B8 map binary | `1083be0696762cdaaf26e68b706aeef0b391137cfcb786361deebe066b203b6d` |
| Campaign index | `e1d02f446c7ad245740c147c77ce7ea31c36161894dbdc8ea5c1b9226d1ae4d4` |
| Actual execution index | `1e73d496da46e8d3cdba9cd8cf8c9411d14ecd10882956b650ed07582896eef2` |

For independent review, verify the index and cell hashes against the saved files, check `GEO_STEP` resets and `GEO_DISPATCH`/`GEO_BIRTH_GATE` entries in each `native_dispatch.log`, then inspect birth and terminal samples in `native_trace.jsonl`. The original E3a report and accepted artifacts remain unchanged; this W3a campaign is supplemental evidence only.
