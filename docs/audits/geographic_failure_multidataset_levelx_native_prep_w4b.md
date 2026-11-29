# Geographic failure multi-dataset: LevelX native feasibility prep W4b

## Scope and status

This note prepares the offline evidence contract for W4b from integrated W4a base `9318e55a2b0cb229ef846b90cab701d381538461`. It does not run the simulator, build the patched native runtime, change a source scene, or alter a validation threshold. Native work remains pending the parent launch signal.

W4 calls for separate exiD and rounD feasibility decisions, with source identity, coordinate/map fidelity, Expert replay, late actor lifecycle, and unsupported checks reported separately. This preparation reuses W4a's eight source-only selected windows and existing matrix episode worker/trace reader. The versioned machine contract is [geographic_failure_multidataset_levelx_native_contract_v1.json](geographic_failure_multidataset_levelx_native_contract_v1.json). The complete per-actor, binary-index, mask, dimension, source-map, and scene-file binding is in the ignored run receipt `runs/geographic_failure_multidataset/levelx_native_pilot/native_input_binding_v1.json`.

## Frozen native scope

The v2 selection was frozen from source-only criteria before any conversion result or native outcome was available. The earlier adapter smoke `exiD rec18 / ego32 / frame242` remains separate; it is not part of the eight-window pilot. W4a's independent source/map checks and conversions already cover all eight:

| Dataset | Recording / site | Ego / first frame | Source example | Actor count | Late births / exits in 91 source samples | Native scope |
|---|---:|---:|---|---:|---:|---|
| exiD 2.1 | 28 / 1 | 39 / 416 | Highway following | 28 | 8 / 12 | Include if launched |
| exiD 2.1 | 50 / 2 | 48 / 946 | Tagged off-ramp | 19 | 3 / 13 | Keep as structural route negative; do not spend the native slot |
| exiD 2.1 | 70 / 4 | 268 / 2272 | Highway following; ego class truck | 53 | 14 / 27 | Include if launched |
| exiD 2.1 | 83 / 6 | 56 / 1311 | Highway following | 17 | 2 / 9 | Include if launched |
| rounD 1.1 | 0 / 1 | 245 / 17605 | Pedestrian 10 at crosswalk; 4.86 m ego-target center distance | 24 | 6 / 4 | Include if launched |
| rounD 1.1 | 0 / 1 | 239 / 17828 | Bicycle 8 at crosswalk; 11.39 m ego-target center distance | 21 | 1 / 5 | Include if launched |
| rounD 1.1 | 1 / 2 | 53 / 4070 | Pedestrian 7 at crosswalk; 5.86 m ego-target center distance | 13 | 5 / 4 | Include if launched |
| rounD 1.1 | 1 / 2 | 197 / 19543 | Bicycle 1 at crosswalk; 14.64 m ego-target center distance | 8 | 3 / 2 | Include if launched |

The native feasibility set is three exiD windows at sites 1, 4, and 6 and all four rounD crosswalk windows at sites 1 and 2. These are separate dataset results, not a pooled pass rate. The exiD site 2 row remains in the evidence denominator as a structural negative: source route lane 1471 to 1563 is disconnected, and the ego footprint is outside the supported `highway` polygon union at samples 12–25. That row is not classified as an adapter or simulator technical failure.

In the included windows, the offline binding found 98 exiD actors and 66 rounD actors. Their source JSON order and binary reader order agree by ID; every one of 183 actor masks matches the accepted W4a SHA-256; every ego has 91/91 source-valid samples. The binding includes each actor's complete source-valid segment intervals; no source-valid re-entry gap occurs among these 183 actors. It also records actor class, raw and converted dimensions, mask counts, source files, both source map hashes, lane/source-route data, task target identity, and the converted binary hash. No selected actor uses imputed dimensions.

W4a measured zero source vehicle-pair overlap samples across these eight windows. Source moving-vehicle footprint samples outside the supported drivable lane union occur in the exiD and some rounD windows; parked actors are kept separate. Those are source-map support measurements, not automatic physical rejection. All four rounD event actors are source-valid at the event sample and have their centers in emitted crosswalk polygons. The selected exiD source actors are motor vehicles; the pilot does not test VRU behavior on exiD.

## Threshold and evidence contract

The contract keeps evidence layers distinct. Existing values are applied only with the same protocol they were defined for:

| Layer | Status before native authorization | Acceptance evidence and exact limits |
|---|---|---|
| Source geometry and physical evidence | Verified in pinned W4a receipts | Exact source CSV and Lanelet2/OpenDRIVE hashes, source IDs/classes/dimensions/masks, source-only directed route, oriented-box coverage and overlap. This says nothing about the native loader or right-of-way. |
| Binary identity and conversion | Verified in W4a and the new offline binding | W4a binary round-trip and max field errors are retained; source/binary IDs, order and validity masks are rebound. No binary is rebuilt or changed. |
| Expert native replay | Not run | The existing strict `validate_replay` limits remain `<0.0001 m` maximum position error, `<0.0001 rad` heading error, zero missing source-valid samples, zero premature appearances, and ego raw collision/off-road counts of zero. Velocity is measured but that existing gate has no velocity threshold. Full-window claims require an uncensored complete comparison. |
| Actor registration and lifecycle | Not run | Preserve source ID, fixed binary index, per-frame source-valid mask, native presence, lifetime generation, active slot, birth, and exit. The existing `validate_spawn` limits remain unchanged where applicable: zero premature appearances, post-exit appearances, and pre-entry events; position, heading, and velocity error each `<0.01` in its existing units. `first_step_displacement` remains a reported measurement. |
| Terminal and horizon | Not run | Record requested/observed frames, transitions, exact worker terminal reason, and last ego lifecycle state. A 91-frame observation set covers the requested source-time window even if an ego terminal is observed on frame 90; only 91 frames with terminal reason `horizon` is a full-horizon episode. Fewer than 91 frames is right-censored before source end. No driving-success or failure conclusion follows from `ego_removed`. |
| Native map loader and lane route | Not assessed | A successful expert source replay does not exercise IDM lane routing. W4a source-map connectivity and origin registration are not promoted to native map-loader evidence. |
| Traffic compatibility | Not assessed | Expert/Expert is source replay, not a traffic interaction test. No IDM, SMART, PPO, admission, or policy-performance claim is in this pilot. |

The matrix worker trace records actor-centric lifecycle and is validated by `runtime.run_trace`; `runtime.trace_io.load_saved_trace` is the saved trace reader. These preserve IDs, masks, active slots, and terminal facts. The ignored helper `scripts/read_matrix_source_parity_v1.py` is prepared to compare a passed, hash-bound worker trace against the exact source JSON via this reader, with masks, births, exits, and raw parity measurements keyed by source ID. It does not load the simulator. It is diagnostic: it cannot establish native observation/reward pre-entry events or re-compute the existing replay validator's raw ego collision/off-road counts. The existing replay/spawn validators also select the inD filename glob `ind_*.json`; no LevelX file is renamed to satisfy that assumption. The contract marks these fields unsupported rather than passing them.

## Offline binding and reproducibility

The new binding was generated without a simulator import or runtime load:

```sh
GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
PYTHONPATH=src \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/scripts/build_native_input_binding_v1.py
```

The script reads the accepted W4a metadata, v2 selection, source-only audit, conversion evidence, scene JSONs, and BehaviorBench binary reader. It aborts if any pinned receipt digest changes, if source and binary actor order differs, or if one of the 183 source/binary masks differs. It writes only `native_input_binding_v1.json` under the dedicated ignored output root; source conversion roots remain untouched.

| Input / output | SHA-256 |
|---|---|
| W4a `native_ready_pilot_metadata_v1.json` | `1ccefea8be5b14eab955606c42e8be2a598f83302006c13799505cafec11e2eb` |
| W4a `pilot_selection_v2.json` | `5ef16ee16c14718eb49db656066e638926c5ab6606f623b3f7cae80506e6609f` |
| W4a `source_selection_audit_v2.json` | `2311d0590df942d43eba3150a2288a8cf15b0249ee361bc583d03dc9ef53044b` |
| W4a `conversion_evidence_v2.json` | `7f16b040909457496dc989a4047380332d86d3c7b6279983eacbdfd2efe908f4` |
| `native_input_binding_v1.json` | `c0563437dd024ba56f6f51c7d5d86f0133fa133f18b8bc283c64cbf2e148d090` |
| binding generator | `4482a877ba50612fe742bad944e3d79f3447f40413ae31c3a06bff49f479d1e8` |
| trace/source readout helper | `8b933aba2b39f3e3720d670bd8d7d462098f337ad3ddd967598dde99f74b4761` |

At preparation time the worktree is based on `9318e55a2b0cb229ef846b90cab701d381538461`; BehaviorBench is clean at `805fe04c6977b60c41c92c31f1a5211fbd704f44`; `evaluation.ini` matches the existing worker pin `afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e`; and the existing worker expects runtime source digest `beedf8f1b0e9c490`. The actual patched runtime binary is intentionally not built or fingerprinted yet; an authorized worker attempt must capture it.

## Native command prepared, not executed

After the parent opens the native lane, run one matrix episode per included row using the existing `Expert/Expert` worker. Substitute the exact `scene_root` from `native_input_binding_v1.json`; the path remains `exid_...` or `round_...` and its source JSON name is preserved. The output is isolated below the requested W4b directory:

```sh
GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
GEOTRANSFER_RUNS=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/matrix_runs_v1 \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
PYTHONHASHSEED=0 CUDA_VISIBLE_DEVICES= \
PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
-m geotransfer_gap.execution --scene /ABSOLUTE/PINNED/SCENE_ROOT \
--ego expert --traffic expert --steps 91 --diagnostic
```

Before each launch, compare scene, binary, and source hashes with the binding receipt. Keep the source task windows fixed; serialize runs one at a time. After a run, require its attempt and trace to validate and preserve the worker's runtime, environment, `verification.json`, and lifecycle. The final per-dataset decision must retain unsupported native map-route or traffic checks and any terminal censoring; it must not claim W5 readiness or research admission.

For a passed matrix attempt, the prepared source-keyed diagnostic readout is:

```sh
GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/scripts/read_matrix_source_parity_v1.py \
--binding /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/native_input_binding_v1.json \
--identity exid:28:39:416 --trace /ABSOLUTE/PASSED/ATTEMPT/trace.json \
--output /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/readouts/exid_28_39_416.json
```

Substitute the frozen identity and output name for each included row. This readout intentionally reports a diagnostic parity status only; it never labels the existing native validator as passed.

## Preparation result

W4b is ready for native review: the fixed sample is bound to 183 exact binary actor indices and masks, and an unchanged worker/runtime path is identified. The remaining limits are explicit: the exiD off-ramp is a structural route negative; the existing inD-specific replay/spawn validators do not accept LevelX JSON filenames; matrix traces alone do not contain observations/reward components; native lane-map routing and traffic compatibility are not yet assessed. No native execution has occurred. I am waiting for the parent launch signal.
