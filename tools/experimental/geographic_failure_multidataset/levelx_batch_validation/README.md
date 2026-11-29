# W5 shared LevelX batch preflight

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

Once acceptance and launch have been granted, run records must be isolated by dataset and batch. Any conversion or native process failure is retained under its frozen candidate ID; it cannot trigger reserve substitution or reranking. A later technical executor stage must consume the existing LevelX converter and source-aligned native runner and report their output hashes, while leaving unsupported native offroad, pre-entry, or traffic claims explicit.
