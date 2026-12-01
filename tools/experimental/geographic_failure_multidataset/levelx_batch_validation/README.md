# W5 shared LevelX batch preflight

## Integration v2 executor

This worktree's `batch_executor.py` implements `geotransfer-gap-levelx-batch-executor-v2` while keeping the v1 JSON structure consumed by the physical-stage reader. The executable and protocol document are pinned together. It invokes only `levelx_pipeline_v1.py` and fingerprints that module, `levelx_lanelet_v1.py`, the LevelX adapter, shared scene/geometry helpers, binary wrapper, source interpolator, BehaviorBench writer/reader, runtime projection tool, and shared selection helper. The exact v2 contract and pin values are in [batch_executor_v2_protocol.md](batch_executor_v2_protocol.md).

V2 gates bind the complete source preflight digest, full frozen candidate order, manifest/protocol/scan receipts, v2 executor and protocol hashes, producer-set hash, and an independent acceptance plus explicit launch. For bounded integration runs, both new receipts bind the same `scratch_scope`; `--scratch-limit 1` can select only the first catalog row while the executor still validates the complete 12-row batch and leaves the manifest unchanged. It refuses to overwrite an existing output, and it records failures or stops on integrity mismatches.

The W4 and representative W5 output comparison helper is `compare_levelx_outputs.py`. It checks scene JSON, binary, and `manifest.csv` byte equality, then compares all other validation fields after dropping only the documented entrypoint and producer-provenance fields. The new validation's seven producer fingerprints, source/map identities, actor order, and masks are recorded in the comparison receipt. New integration outputs are written under `runs/geographic_failure_multidataset/integration_v1/levelx/`; historical output directories remain untouched.

## Pinned replay revisions

**W5 batch replay is revision-bound.** Use a clean worktree at `197c286a7ccc711548172c7c1f28ae6a510b57a1` for the accepted exiD v4 executor and physical-stage v3/capture. The earlier exiD executor/preflight snapshot is `09a7680614bd6919ea5b0c4d33ce682b0537c1c3`; use it only when reproducing records pinned to that snapshot. For accepted rounD B1 source/native evidence, use `054eaa46b694ba2edb2a5ba4df2b7b61b5a7b952` or the exact revision named by its receipt. The accepted full-window source-row hashing correction is integrated at `b776c0e84d10c20e27202886f9914679e2f142b8` (source correction `7ff58c6068f5905970f6b463f98488791d33b829`). Preserve each frozen manifest, protocol, gate, and prior output during replay.

The current LevelX conversion entry point for new work is `python -m geotransfer_gap.conversion.levelx_pipeline_v1`. The executor commands below describe the archived W5 tools; run each from the corresponding clean worktree so the recorded producer and input fingerprints remain reproducible.

```sh
git worktree add --detach /FRESH/WORKTREE/exid-w5 197c286a7ccc711548172c7c1f28ae6a510b57a1
git worktree add --detach /FRESH/WORKTREE/exid-w5-initial 09a7680614bd6919ea5b0c4d33ce682b0537c1c3
git worktree add --detach /FRESH/WORKTREE/round-w5 054eaa46b694ba2edb2a5ba4df2b7b61b5a7b952
git worktree add --detach /FRESH/WORKTREE/round-w5-rowhash-fix b776c0e84d10c20e27202886f9914679e2f142b8
```

This tool is the narrow frozen-batch boundary for the exiD and rounD W5 catalogs. It reads only one explicitly named 12-primary batch. It refuses reserves, changed order, duplicate IDs, repeated recording/context actors, non-226-frame windows, unpinned source inputs, or changed conversion producers. It never treats preflight or process completion as a technical pass.

`preflight` writes a new output directory and a machine receipt with separate technical stage fields. It does not convert candidates. `convert-source` is the only execution subcommand: it requires both a reviewer acceptance receipt bound to the exact manifest/protocol/candidate order and a separate explicit launch receipt with `stage_scope: source_conversion_only`. It serially invokes the existing LevelX converter for the accepted 12 rows, preserves failed and partial attempts, and emits a source-bound native input binding. There is no native launch subcommand in this milestone; the later native lane must be separately granted.

## Stage semantics

The receipt keeps these stages separate: source identity; trajectory reconstruction; coordinate/map registration; source physical consistency; directed route/map validity; binary integrity; source-aligned Expert replay; native lifecycle/spawn; native collision/offroad; traffic compatibility; and task-evidence readiness. Conversion fills only the applicable source and binary stages. Unexecuted stages remain `not_run` or `not_assessed`. The source-aligned GOAL_CONTINUE Expert runner from W4 is diagnostic; its output does not establish standard evaluation safety, offroad, traffic compatibility, or research admission. Existing W4 reports describe those measurement boundaries. W4 pure geometry functions remain reusable for a later physical audit, but its stored audit scripts are fixed to the old W4 selection and must not be rerun as if they evaluated W5 rows.

## Offline checks

Run synthetic contract tests from this worktree:

```sh
python -m unittest tools/experimental/geographic_failure_multidataset/levelx_batch_validation/test_batch_executor.py -v
```

The accepted W4 fixtures can be checked without conversion or native execution. The output path must be fresh:

```sh
python tools/experimental/geographic_failure_multidataset/levelx_batch_validation/batch_executor.py \
  dry-run-w4 \
  --binding /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/native_input_binding_v1.json \
  --output /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_batch_validation/w4_fixture_dry_run
```

This checks the pinned W4 binding, the eight existing scene/binary/validation triplets, and the seven W4 conversion producer fingerprints. It does not rehash the W4 source recordings or invoke the converter or simulator.

The rounD source-only preflight form is:

```sh
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  tools/experimental/geographic_failure_multidataset/levelx_batch_validation/batch_executor.py \
  preflight \
  --manifest /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/round_batch/source_scan_001/primary_batches.json \
  --protocol /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md \
  --scan-receipt /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/round_batch/source_scan_001/run_receipt.json \
  --dataset round --batch B1 \
  --output /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_preflight
```

The exiD form uses `exid_batch/candidate_manifest.json` and `docs/audits/w5a_exid_source_expansion_protocol.json` as `--protocol`; its protocol, census, recording inventory, independence receipt and per-row evidence are verified through catalog pins. The rounD protocol is `docs/protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md`; its scan `run_receipt.json` binds the exact `primary_batches.json` and shared-helper hash. A shortfall or anything other than exactly 12 eligible primaries fails closed.

Only after independent acceptance and an explicit conversion launch should the same arguments be passed to `convert-source`, adding `--acceptance`, `--launch`, `--source-root /home/inigo/data/git/repo/student-project/data/levelxdata`, and a new `--output`. The output path must not exist. Acceptance binds `status=accepted`, `reviewer_id`, exact manifest and protocol hashes, dataset, batch, and ordered candidate IDs; for rounD it also binds `source_scan_receipt_sha256`. Launch binds `status=authorized`, the acceptance receipt hash, the same manifest/dataset/batch/candidate order, `worker_processes=1`, `numeric_threads=1`, and `stage_scope=source_conversion_only`. The conversion runner uses `/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python` (Python 3.11.18, NumPy 1.26.4), one worker, one numeric thread, and CPU-only settings. A nonzero converter exit is retained as a per-row failure and the batch continues; if a zero-exit conversion has missing, mismatched, or hash-inconsistent output, the executor writes the current attempt and partial batch report, then hard-stops before later candidates.

## Catalog preflight shape

The exiD adapter consumes `geotransfer-gap-w5a-exid-candidate-manifest-v1` and the ordered `selection.batches.B1` or `.B2` rows. It checks the protocol, census, inventory, whole-cohort independence, per-candidate evidence, site map preflight, track files, metadata, map files, 91-bit ego mask, and the 226 ego source rows. The rounD adapter consumes `geotransfer-gap-round-source-primary-batches-v1`, ordered `primaries`, `source_files`, row identity/window hashes, the shared helper pin, 276 cohort pair checks, the tracked W5r protocol and the source scan run receipt. Candidate windows and source data stay read-only.

The converter launch uses pinned flags: sample 85 as an 8.5-second continuation endpoint, all supported map edges, runtime source spawning, 1,000,000 m static crop, parked vehicles as static Expert actors, continued background goals, and emitted crosswalks. The sample-85 ego point is a horizon endpoint, not a source task completion label. Its converted directed start-to-end lane reachability is reported separately from source task evidence.

The generated `native_input_binding.json` can later be used with the already accepted W4 diagnostic command shape, after an independent review and a separately granted native lane:

```sh
GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
PYTHONHASHSEED=0 CUDA_VISIBLE_DEVICES= \
PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_native_pilot/scripts/run_source_aligned_continue_v1.py \
  --binding /FRESH/ACCEPTED/BATCH/native_input_binding.json \
  --identity <dataset>:<recording>:<ego_track_id>:<first_frame> --profile continue_goal4 \
  --output /FRESH/NATIVE/OUTPUT/candidate_01
```

The W4 runner enforces the pinned BehaviorBench/runtime and INI fingerprints, uses CPU-only, records 91 observations and 90 transitions, and reports source actor births/exits, invalid presence, missing valid actors, goal counter facts, and source-aligned pose support. The runner does not emit the standard LevelX offroad validator or establish task/research admission.

## Physical and one-row native diagnostic stages

`physical_native_stage.py` consumes the frozen source manifest, `batch_report.json`, and the exact `native_input_binding.json`. It checks manifest/report/binding identity and order, recomputes each selected raw source-window digest and ego-frame sequence from the pinned tracks CSV (rounD all crop actors; exiD the ego crop), rechecks pinned inputs once per unique path, and writes a new `physical_stage.json`; it does not convert candidates or execute native code. The selected tracks CSVs retain the existing 256 MiB per-recording / 2 GiB total and row-count caps. Rows remain in source manifest order, including conversion failures and candidates not started after a batch hard stop.

The versioned physical rules reuse the W4 `audit_physical_source.py` oriented boxes, overlap penetration, polygon gap, and edge intersection functions. For vehicles, all valid 10 Hz oriented-box corners are tested against supported source road/bus-lane polygons; boundary contacts, ego/moving/parked coverage, actor classes, masks, dimensions, and imputation are reported separately. Any moving or ego overlap rejects physical eligibility. A small overlap between two stationary Expert actors remains blocked for external annotation review: penetration must be no more than three source-background pixels (`orthoPxToMeter * 12 * 3`) and the minimum ego box gap must be at least 3 m to qualify as reviewable. The tool never auto-accepts these overlaps. Without a source pixel scale, the review threshold is unavailable and the overlap remains blocked.

The source task route rule and converter route to sample 85 are separate receipt fields. In particular, W5 mapped-entry rows are classified by the frozen incoming-to-core phase edge; a false whole-window start-to-last-sample route is retained as a route-scope limitation when that phase edge is present. The converter's goal lane is sample 85 and remains a separate native-scope gate. A row with an unreachable sample-85 goal is not eligible for this runner. Crosswalk co-presence checks only the designated target identity/class and emitted map feature; they do not certify right-of-way, yielding, or pedestrian/cyclist route dynamics.

All converted actors, source masks, dimensions, and measured path/speed summaries are retained. Frozen named actors and actors in the selected full-moving-context set must be present. An additional active actor with measured source-window path below 1 m is retained as subthreshold context and does not by itself block the row; an unmeasured or >=1 m extra active actor blocks pending cohort/context review. This follows the frozen moving-track selection threshold and does not bypass source trajectory, mask, dimensions, physical, map, route, or native-fidelity gates. Parked Expert extras are reported separately.

After the physical receipt is independently reviewed and the native lane is granted, `native` runs exactly one named candidate through the existing pinned W4 `continue_goal4` runner. It will not launch all 12 rows. The result reports active Expert replay slots, fixed 91-observation/90-transition clocks, birth/exit and source/native mask correspondence, per-frame source alignment, public settings, collision/offroad state, and provenance. The strict diagnostic fidelity limits are position error below `1e-4 m` and heading error below `1e-4 rad`; source-valid/native-absent and source-invalid/native-present counts must both be zero. Ego collision, offroad, removal, or stop state blocks the diagnostic status when resolved by source actor identity. A runner-wide nonzero terminal-flag transition aggregate is recorded but is not used as an ego clock gate, since it can reflect invalid/background actor lifecycles; the actual wrapper tick sequence and ego identity/lifecycle are checked directly. This full-horizon GOAL_CONTINUE runner uses the accepted termination-only diagnostic INI and is not the original evaluation matrix. The output remains diagnostic-only, with source task outcomes, policy observations/rewards, traffic compatibility, standard native offroad validation, and research admission unassessed.

The offline stage tests are:

```sh
python -m unittest \
  tools/experimental/geographic_failure_multidataset/levelx_batch_validation/test_batch_executor.py \
  tools/experimental/geographic_failure_multidataset/levelx_batch_validation/test_physical_native_stage.py -v
```

For a reviewed future batch, run the physical stage with new output directory:

```sh
python tools/experimental/geographic_failure_multidataset/levelx_batch_validation/physical_native_stage.py physical \
  --manifest /ACCEPTED/SOURCE/primary_batches.json \
  --batch-report /ACCEPTED/BATCH/batch_report.json \
  --binding /ACCEPTED/BATCH/native_input_binding.json \
  --output /FRESH/PHYSICAL/STAGE
```

Only after physical review and external lane release, one diagnostic can be launched by exact source-window identity digest:

```sh
python tools/experimental/geographic_failure_multidataset/levelx_batch_validation/physical_native_stage.py native \
  --manifest /ACCEPTED/SOURCE/primary_batches.json \
  --batch-report /ACCEPTED/BATCH/batch_report.json \
  --binding /ACCEPTED/BATCH/native_input_binding.json \
  --physical-receipt /ACCEPTED/PHYSICAL/physical_stage.json \
  --candidate-id <source_window_identity_sha256> \
  --output /FRESH/NATIVE/DIAGNOSTIC
```

Once acceptance and launch have been granted, run records must be isolated by dataset and batch. Any conversion or native process failure is retained under its frozen candidate ID; it cannot trigger reserve substitution or reranking. A later technical executor stage must consume the existing LevelX converter and source-aligned native runner and report their output hashes, while leaving unsupported native offroad, pre-entry, or traffic claims explicit.
