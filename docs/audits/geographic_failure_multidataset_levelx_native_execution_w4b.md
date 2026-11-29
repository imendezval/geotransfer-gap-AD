# Geographic failure multi-dataset: LevelX native execution W4b

This is a bounded, diagnostic-only report for the eight frozen W4b rows: three route-supported exiD rows and four rounD crosswalk rows, with the exiD site-2 off-ramp retained as a structural route negative. It does not claim research admission, task success, policy compatibility, or acceptance. The fixed input binding is `runs/geographic_failure_multidataset/levelx_native_pilot/native_input_binding_v1.json` (SHA-256 `c0563437dd024ba56f6f51c7d5d86f0133fa133f18b8bc283c64cbf2e148d090`). Original Expert/Expert attempt trees, source JSON, binaries, configs, and map files remain unchanged.

## Runtime and evidence pins

- Project worktree: `geographic/levelx-native-pilot`, report commit base `ce34535372cfdf9962c4641b8524feafd070d3dd`.
- BehaviorBench: `805fe04c6977b60c41c92c31f1a5211fbd704f44`; pinned `evaluation.ini` SHA-256 `afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e`.
- Native source digest `beedf8f1b0e9c490`; loaded binding/binary SHA-256 `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`.
- Continuing diagnostics used the existing W3 termination-only copy `runs/geographic_failure_multidataset/native_birth/evaluation_full_horizon.ini` (SHA-256 `19193d42c7aed3f58a44c2201f1208c64d8db43be37d8c750f487332c07009c6`): only `[env] termination_mode` differs from the pinned evaluation file (`1` to `0`). `goal_behavior` was passed explicitly as `3` or `4`; effective collision/off-road behaviors and shrink were read from the INI (`2`, `2`, `1.0`). The runner checks the INI setting because `Drive.termination_mode` remains `None` when the constructor is given an INI path.
- One thread was used (`OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`). The checked-in W4b contract and source adapter were not changed.

The exact fully expanded commands, original-run hashes, per-run report hashes, copied config and map receipts, and log hashes are recorded in the ignored machine receipt `runs/geographic_failure_multidataset/levelx_native_pilot/reports/round_native_completion_v1.json` (SHA-256 `6edefeaa8f794e9144e93e892061e001456a6d16478672034439193a9cac757e`). The diagnostic runner is `runs/geographic_failure_multidataset/levelx_native_pilot/scripts/run_source_aligned_continue_v1.py` (SHA-256 `f1dc541c83504839eeac5d85c59083387b14740c09bc9d42c10aa6d536669e1b`). It records identity-keyed actor state, masks, clocks, source parity, per-actor removal/collision flags, and the full per-active-agent terminal/truncation arrays. Its `wrapper_terminal_flag_nonzero_transitions` count is not a scene-level terminal result.

One preserved setup attempt stopped after constructing `Drive` but before `env.reset()` or `c_step`: an early runner preflight incorrectly expected the Python `termination_mode` attribute to reflect INI state. It produced no trajectory or diagnostic report. The corrected runner records that Python attribute separately and checks the effective INI; the failed attempt logs and incomplete output directory are retained.

## Dataset-specific native observations

The original exact Expert/Expert matrix results are the baseline. All three exiD route-supported windows reached 91/91 observations, had no source-mask mismatch or missing/invalid presence, and had maximum position error `3.34e-5 m` and heading error `2.39e-7 rad`. A fresh exiD site-1 repeat had an identical trace SHA-256 `d06478d49bfdff26c18a472d0b7ad2eb49158ef2e0bfb23284b8e57f682e4532`. ExiD site 2 remains a structural source-route negative, not a native technical failure. Its machine receipt is `runs/geographic_failure_multidataset/levelx_native_pilot/reports/exid_native_completion_v1.json` (SHA-256 `6279a52c495c5bd489c7d40fd690a70e3ef5a739566a32406ee7a7e825945a1b`).

For rounD, the first table gives the frozen Expert/Expert matrix endpoint. The “source goal distance” is a direct measurement from the corresponding source-valid sample to its recorded source goal. Native removal and `collision_state` are direct binding observations. No human task-success label is inferred.

| Frozen identity | Original observed frames | Native endpoint | Source goal distance at last observed valid sample |
|---|---:|---|---:|
| `round:0:245:17605` | 85 / 91 | removed, collision state 0, `native_removed` | 1.004 m |
| `round:0:239:17828` | 84 / 91 | removed, collision state 0, `native_removed` | 1.541 m |
| `round:1:53:4070` | 84 / 91 | removed, collision state 0, `native_removed` | 1.712 m |
| `round:1:197:19543` | 31 / 91 | removed, collision state 2, lifecycle `offroad` | 32.273 m |

The three generic `native_removed` endpoints were tested with two diagnostic profiles, keeping the accepted binary, map, expert mode, source timeline, collision settings, and other evaluation INI settings fixed. With `termination_mode=0` and `goal_behavior=3`, the same removals recur at source steps 84, 83, and 83; collision state stays 0 and `collided_before_goal` stays false. With only the goal behavior changed to `GOAL_CONTINUE=4`, all three rows cover 91/91 observations and 90/90 transitions, have zero missing source-valid actor states, and have no ego removal or collision. Across these profiles the maximum source-aligned errors are at most `1.19e-5 m`, `2.39e-7 rad`, and `6.31e-7 m/s` for position, heading, and velocity. This controlled contrast supports evaluation goal-removal behavior as the reason these three matrix traces are censored. It does not establish human task completion or make the altered GOAL_CONTINUE profile an evaluation pass.

The `round:1:197:19543` row remains distinct under `GOAL_CONTINUE=4`: the ego is removed at source step 30 with collision state 2, `collided_before_goal=true`, and 32.273 m from the source goal; 61 subsequent source-valid ego samples are absent. This is direct evidence for the already observed offroad/collision event in this row. It is not explained by the generic goal-removal contrast.

A fresh repeat of `round:0:245:17605` under `GOAL_CONTINUE=4` reproduced the full frame, native clock, and settings sections exactly. The canonical frame-section SHA-256 is `f8c2d03790e2b3cd7733902b12ca86ff1598d51dc1604f66c4a420a6b35b823c`; the repeat comparison receipt is `continue_diag_v1/repeat_parity_round_0_245_v1.json` (hash recorded in the machine receipt). Different output paths make the complete report files differ.

## Native map load and limits

Each map was loaded at reset with zero native steps. After applying the measured binary-float32 ego-anchor translation, native road entity type and point counts match the serialized map counts at every site, with maximum coordinate error no greater than `1.526e-5 m`:

| Dataset site | Native loaded roads | Type matches | Point-count matches | Maximum geometry error |
|---|---:|---:|---:|---:|
| exiD 1 | 73 | 73 | 73 | `7.63e-6 m` |
| exiD 4 | 69 | 69 | 69 | `7.63e-6 m` |
| exiD 6 | 42 | 42 | 42 | `1.53e-5 m` |
| rounD 1 | 186 | 186 | 186 | `3.82e-6 m` |
| rounD 2 | 191 | 191 | 191 | `1.91e-6 m` |

Per-site SHA-256 receipts are in `native_map_v3/{exid_site1,exid_site4,exid_site6,round_site1,round_site2}.json`; their hashes are included in the machine receipt. `binding.c`'s getter exposes loaded road type and geometry but omits `Entity.id` and `exit_lanes`. The diagnostic binds serialized road identity/order to binary entities and verifies geometry; it does not verify native lane-graph traversal, route planning, direction choice, or traffic compatibility. Expert replay must not be read as an IDM route test.

## Reproduction and review

The runner and exact expanded commands are in the machine receipt. The diagnostic invocation form is:

```bash
GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
GEOTRANSFER_RUNS=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/continue_diag_v1/runs \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src \
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONHASHSEED=0 CUDA_VISIBLE_DEVICES= \
MPLCONFIGDIR=/tmp/mpl_levelx_continue \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
runs/geographic_failure_multidataset/levelx_native_pilot/scripts/run_source_aligned_continue_v1.py \
  --binding runs/geographic_failure_multidataset/levelx_native_pilot/native_input_binding_v1.json \
  --identity round:0:245:17605 --profile continue_goal4 \
  --output runs/geographic_failure_multidataset/levelx_native_pilot/continue_diag_v1/round_0_245_continue_goal4
```

The remaining row/profile arguments are recorded exactly in `round_native_completion_v1.json`. All original exact matrix, diagnostic, repeat, and map outputs remain available under the ignored W4b output directory. These captures establish bounded mechanics and parity only; source task quality, policy-observation events, lane routing, and dataset-level acceptance remain open for independent review.
