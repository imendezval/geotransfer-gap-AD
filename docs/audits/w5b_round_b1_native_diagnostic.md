# rounD W5 B1 native diagnostic

## Scope and disposition

This records the 11 route and physical eligible rows from the frozen 12-row rounD B1. The order was ranks 1–10, then 12. Rank 11 stayed a distinct sample-85 route reject and was not launched. No B2, model, or standard evaluation run was performed.

All 11 native reports have matching source input bindings, runtime provenance, effective settings, and contiguous 91-observation/90-transition clocks. Nine rows have `source_aligned_native_fidelity_supported_diagnostic_only`; ranks 6 and 8 are `native_diagnostic_not_technically_supported` after ego offroad and removal. These are diagnostic dispositions; they do not establish task completion or research admission.

| Rank | Recording / ego @ first frame | Source-valid observations compared | Max position / heading error | Lifecycle records | Result |
|---:|---|---:|---:|---:|---|
| 1 | 2 / 70 @ 2500 | 1177 / 1177 | 8.32 µm / 0.238 µrad | 21 / 21 | Supported diagnostic; [recovery receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_01/recovery_receipt.json) |
| 2 | 3 / 36 @ 1000 | 1186 / 1186 | 9.38 µm / 0.238 µrad | 22 / 22 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_02/native_stage.json) |
| 3 | 4 / 17 @ 500 | 395 / 395 | 8.59 µm / 0.118 µrad | 7 / 7 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_03/native_stage.json) |
| 4 | 5 / 20 @ 500 | 1359 / 1359 | 8.70 µm / 0.238 µrad | 23 / 23 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_04/native_stage.json) |
| 5 | 0 / 241 @ 17500 | 1759 / 1759 | 10.44 µm / 0.238 µrad | 25 / 25 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_05/native_stage.json) |
| 6 | 1 / 41 @ 3500 | 853 / 813 | 10.18 µm / 0.238 µrad | 11 / 11 | Ego offroad at step 51; removed with 40 source-valid poses unsupported; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_06/native_stage.json) |
| 7 | 0 / 30 @ 500 | 871 / 871 | 9.50 µm / 0.468 µrad | 11 / 11 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_07/native_stage.json) |
| 8 | 1 / 107 @ 10000 | 466 / 384 | 9.16 µm / 0.238 µrad | 6 / 6 | Ego offroad at step 9; removed with 82 source-valid poses unsupported; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_08/native_stage.json) |
| 9 | 0 / 71 @ 3000 | 1211 / 1211 | 9.44 µm / 0.237 µrad | 16 / 16 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_09/native_stage.json) |
| 10 | 1 / 167 @ 16500 | 191 / 191 | 10.31 µm / 0.234 µrad | 4 / 4 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_10/native_stage.json) |
| 11 | 0 / 267 @ 19500 | — | — | — | Not run: fixed sample-85 goal is unreachable; [physical receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_physical_v4/physical_stage.json) |
| 12 | 1 / 189 @ 19000 | 695 / 695 | 10.75 µm / 0.238 µrad | 11 / 11 | Supported diagnostic; [row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/row_12/native_stage.json) |

“Lifecycle records” gives runner `births` / `exits` entry counts; the birth list includes actors already present at step 0, so 157 entries per list are not 157 late births. Their complete actor IDs, masks, and event steps are in the [campaign index](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/campaign_index_v4.json). The 11 rows contain 10,163 expected source-valid actor observations and 10,041 position/heading comparisons. The 122 missing comparisons are rank 6 (40) and rank 8 (82) after ego removal. Maximum position and heading errors remain below the strict `1e-4 m` and `1e-4 rad` limits, including the two failed rows; their blockers are ego offroad/removal and the resulting missing poses.

Rank 11 retains its source incoming-to-core phase edge `1004→1104`, but the converted route from lane 1017 cannot reach its fixed sample-85 goal lane 1101. Its separate whole-window source route is also false. It was not replaced or launched.

## Inputs and runtime pins

The source scan receipt is SHA-256 `91760905da06fa10cda52e1f83fc42a004bfc7bc0bac501f0441f9967f8c450f`, binding manifest SHA `9501d7c7628bc3e1fe214d0e84c3915800190c5cc58c9aab48a626d65ddc74ee`. The source protocol is `33de41d9f461b2055e0e710a8fe00dc32e2e8f45157d5978de2c27b24548dbed`; the later reserve explanation is pinned separately as report-only protocol SHA `553c5f463949039a651d23d646e015d99a2db9f33a0544adc9428022a23442f3`, with primary order unchanged.

The conversion report SHA is `8e98b374e08871485953221305c2adf9827416c3fb48d31927fdfd2945a18867`, native-input binding SHA `df26d9ca997631a75fda5266cc6ec71a12397b4eda231fb8dbe41804e8948985`, preflight SHA `8d1766b24a276469499fe23a54b27688ec1966f8b8aa9f685aa766922f9da6ec`, and physical-stage SHA `4879885ca8ec5ce5ecf28bd2e3ba853a5c42b4ffaa4fea52ae85b77edde92e37`. The [campaign index](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/campaign_index_v4.json) binds the exact source/map hashes, all eight preflight producer fingerprints, conversion scene/binary/validation hashes, and each native report hash.

The W4 runner is pinned at `f1dc541c83504839eeac5d85c59083387b14740c09bc9d42c10aa6d536669e1b`; BehaviorBench commit `805fe04c6977b60c41c92c31f1a5211fbd704f44`; runtime source digest `beedf8f1b0e9c490`; runtime binary SHA `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`; Python 3.11.18 and NumPy 1.26.4. The diagnostic used CPU-only and one numeric thread, `GOAL_CONTINUE` (`goal_behavior=4`), 91 observations and 90 transitions, and termination mode 0 in the pinned diagnostic INI. The original evaluation INI remains separately pinned with termination mode 1. Each report’s runner-wide nonzero terminal-flag count is recorded but is not used as an ego clock gate; ego identity, frame snapshots, source masks, pose alignment, removal, and collision/offroad state are evaluated directly.

Rank 1’s runner produced a complete saved report, but its wrapper crashed afterward while reading the bound scene path as a string. The wrapper had not persisted the runner subprocess return code. The report was assessed offline with the unchanged scientific assessor, without rerunning native; its recovery receipt and original logs are preserved. The narrow string-path normalization fix and regression test are commit `1ed7677685b6b9ab1f80e86a086d9de726c467c3`.

The initial rank-12 command used a one-character-wrong candidate digest and was rejected before output creation or native execution. The frozen digest was then copied from the physical receipt and rank 12 ran once. Rank 11 has no native output directory.

## Reproduction and limits

The exact execution sequence, persisted commands, and per-row report hashes are preserved in the [campaign index](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/campaign_index_v4.json). Rank 1 preserves its failed wrapper invocation and saved W4 report; the other rows preserve the exact W4 runner command. Each native launch used the committed one-candidate [stage wrapper](../../tools/experimental/geographic_failure_multidataset/levelx_batch_validation/physical_native_stage.py) and a fresh row directory. The index below is rebuilt offline; rerunning native is unnecessary.

The compact index can be rebuilt offline from the retained reports with the [campaign indexer](../../tools/experimental/geographic_failure_multidataset/levelx_batch_validation/combine_native_batch.py); it does not launch native work:

```sh
python tools/experimental/geographic_failure_multidataset/levelx_batch_validation/combine_native_batch.py \
  --manifest runs/geographic_failure_multidataset/round_batch/source_scan_001/primary_batches.json \
  --batch-report runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_conversion_v1/batch_report.json \
  --binding runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_conversion_v1/native_input_binding.json \
  --preflight runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_conversion_v1/preflight.json \
  --physical-receipt runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_physical_v4/physical_stage.json \
  --native-root runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1 \
  --output runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/campaign_index_rebuilt.json
```

The saved runner reports total about 196.6 MiB and remain in the ignored run directory. CPU caps are recorded; wall time and peak memory were not measured. The diagnostic does not establish source task completion, legal/right-of-way or yielding behavior, policy observation/reward parity, traffic compatibility, standard evaluation termination/offroad outcomes, or research admission. No behavioral conclusion should be drawn from the nine diagnostic-supported trajectories alone.

Offline checks passed: 19 W5 batch/physical-stage unit tests and `py_compile` for the physical/native and campaign-index tools. The accepted W4 fixture dry-run covered eight existing rows without native execution.
