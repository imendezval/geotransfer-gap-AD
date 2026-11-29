# W5 rounD B2 source-aligned native diagnostic

This report covers only the frozen rounD W5 B2 primary batch. It preserves the accepted source order and source/physical dispositions, then records the ten separately authorized source-aligned GOAL_CONTINUE diagnostics. It does not treat simulator fidelity as task completion, controller performance, or research admission.

## Frozen inputs and receipts

The B1 and B2 cohorts remain the 24 primary rows in manifest SHA `9501d7c7628bc3e1fe214d0e84c3915800190c5cc58c9aab48a626d65ddc74ee`. The scan receipt is `91760905da06fa10cda52e1f83fc42a004bfc7bc0bac501f0441f9967f8c450f`; its source protocol pin is `33de41d9f461b2055e0e710a8fe00dc32e2e8f45157d5978de2c27b24548dbed`. The later reserve-order explanation is separately pinned at `553c5f463949039a651d23d646e015d99a2db9f33a0544adc9428022a23442f3`; it did not change the primary identities or order. The frozen independent audit rehashed 24 identities and 48 unique source files and checked all 276 cross-batch pairs with zero conflicts (`556d0326f236957c8b964d052a30779bbdf6fd70aa620e6b22da639d51ff3b5b`).

| Stage | Receipt | SHA-256 |
|---|---|---|
| B2 preflight | [preflight.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B2_preflight_v1/preflight.json) | `46c530d1b8682951b54a1a712b2171cdde54aba3fbf322b7093b8d7cc02a3163` |
| B2 source conversion | [batch_report.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B2_conversion_v1/batch_report.json) | `ef20910c476f88f853d81aa4c5a1c3c42db257f6bc9974349adb30287927c91b` |
| B2 native input binding | [native_input_binding.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B2_conversion_v1/native_input_binding.json) | `c871a7a444c68c01422da17c7c98c72a73898a41d13384bf452dc42ecb519e3a` |
| B2 physical stage | [physical_stage.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B2_physical_v1/physical_stage.json) | `059ba87eb990117c0ccab543332495d7a06fe4d5fd9537bbf5ad4015e7811435` |
| B2 source/physical index | [campaign_index.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B2_physical_v1/campaign_index.json) | `d56b548dafe7a63eea8001cdc530dc5b48ba19ee8ecb0afa6bdb0524c8abab52` |
| B2 native and B1/B2 rollup index | [campaign_index_v5.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B2_native_v1/campaign_index_v5.json) | `2148ff884eb65b9ac4c7b669ccd70fc956ee1ea7e39f2573c893134a41d02b15` |
| Accepted B1 index | [campaign_index_v4.json](../../runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_native_v1/campaign_index_v4.json) | `84490df6e3070983952b82b30a7ed62a28731dcd02f43a8b202f66dcdc3b9e92` |

B1 and B2 conversion ran in separate AD worktrees, `w5b-round-rowhash-fix` and `round-b2-execution`, with distinct output and producer paths. The shared BehaviorBench reader and writer were independently pinned in each preflight. The B2 conversion report and physical receipt bind each captured scene, binary, validation file, source window, map, and actor/context support.

## Stage counts

All 12 frozen B2 conversions completed and produced captured outputs. Eleven B2 sample-85 fixed-goal routes are reachable. B2 rank 5 remains a route reject: the converted route from lane 1013 to its fixed sample-85 goal lane 1135 is unreachable. Its source phase edge 1153→1147 is present and meets the mapped-entry phase rule, while source start-to-last-sample reachability to lane 1134 is false. These are separate route facts; the fixed-goal reject does not change the source cohort.

Ten B2 rows passed the frozen physical/route readiness gate for a separately authorized diagnostic. Rank 3 is blocked by an observed source moving-actor overlap between tracks 27 and 28 at sample 27, with maximum penetration 0.27801 m. Rank 5 is blocked by the converted fixed-goal route exclusion. Neither row was run natively. Across all B2 rows, ego footprints had zero samples with corners outside the supported road-polygon union; actor dimensions were supported and no actor dimensions were imputed.

| Frozen rank | Site / recording | Ego @ first frame | Source phase | B2 disposition |
|---:|---|---|---|---|
| 1 | 0 / 6 | 44 @ 1500 | site0 mapped control | source-aligned fidelity supported |
| 2 | 0 / 7 | 46 @ 1000 | site0 mapped control | unsupported after native offroad and removal at step 65 |
| 3 | 0 / 8 | 25 @ 500 | site0 mapped control | physical reject: moving overlap, tracks 27/28 at sample 27 |
| 4 | 0 / 9 | 34 @ 1000 | site0 mapped control | source-aligned fidelity supported |
| 5 | 2 / 1 | 203 @ 20000 | mapped entry | route reject: fixed sample-85 goal unreachable |
| 6 | 1 / 0 | 122 @ 7500 | mapped entry | source-aligned fidelity supported |
| 7 | 1 / 0 | 34 @ 1000 | mapped circulation | source-aligned fidelity supported |
| 8 | 2 / 1 | 179 @ 18000 | mapped exit | unsupported after native offroad and removal at step 38 |
| 9 | 0 / 10 | 5 @ 3000 | site0 mapped control | source-aligned fidelity supported |
| 10 | 0 / 11 | 35 @ 1500 | site0 mapped control | source-aligned fidelity supported |
| 11 | 0 / 12 | 36 @ 1000 | site0 mapped control | source-aligned fidelity supported |
| 12 | 0 / 13 | 3 @ 10000 | site0 mapped control | source-aligned fidelity supported |

The ten native diagnostics ran serially in frozen rank order `1, 2, 4, 6, 7, 8, 9, 10, 11, 12`; ranks 3 and 5 were never launched. All ten reports have the full 91-observation/90-transition contiguous clock, and all runner processes returned 0. Eight rows have source-aligned native fidelity support. Ranks 2 and 8 are technically unsupported due to the observed ego offroad/removal and missing source-valid native pose after removal; they are not treated as simulator fidelity successes.

The per-row capture reports and native stage receipts are byte-pinned in the B2 index. Across all ten native runs, 9,839 source-valid position and heading comparisons were available, with maximum matched XY error `1.57996e-5 m` and maximum heading error `4.60079e-7 rad`. Seventy-nine additional source-valid ego samples were not present natively after removal: 26 in rank 2 and 53 in rank 8. The observed offroad event, not a position/heading tolerance failure, is the blocker in those two rows. The eight supported rows record native goal-counter facts under GOAL_CONTINUE; those facts do not establish human task completion.

## Native offroad and source-edge cross-check

The pinned BehaviorBench source is commit `805fe04c6977b60c41c92c31f1a5211fbd704f44`; `pufferlib/ocean/drive/drive.h` SHA-256 is `15c6c0892e26909e0ecb9dfef3cc53b1da768574dbca8f09a322c2d3bf5ab830`. Its offroad path checks nearby `ROAD_EDGE` geometry against each of the four oriented vehicle-box perimeter segments using a line-segment intersection test. Any intersection sets `OFFROAD` (state 2); with `REMOVE_AGENT`, the actor is marked removed. The native event does not retain a road-edge feature ID. The source physical audit instead counts footprint corners outside the supported road-polygon union; these checks measure different conditions.

The accepted B1 readout and new B2 receipts show same-step source edge contacts at all four first native offroad events:

| Batch / rank | Ego | Native offroad step | Source edge IDs contacted at that step | Ego corners outside road union |
|---|---:|---:|---|---:|
| B1 / 6 | 41 | 51 | 100042, 100160 | 0 |
| B1 / 8 | 107 | 9 | 100173, 100280 | 0 |
| B2 / 2 | 46 | 65 | 3904 | 0 |
| B2 / 8 | 179 | 38 | 100173, 100280 | 0 |

This supports a boundary-contact/coverage discrepancy explanation: the source vehicle footprint was covered by the road union while its perimeter contacted source road edges at the native event time. The same-step associations do not identify the exact native edge segment that triggered offroad because that ID is not present in the native capture. For B2 ranks 2 and 8, `collision_state=2` and removal occur at the listed step, then native ego poses are absent for the remaining source-valid samples. No vehicle collision was observed for either ego.

## B1/B2 rollup and limits

Across the fixed 24-row cohort, source conversion captured 24/24; 21 rows were physically ready for the source-aligned diagnostic and 3 remained route/physical rejects. The diagnostic emitted 21 native reports: 17 rows have source-aligned fidelity support and 4 are technically unsupported (B1 ranks 6 and 8; B2 ranks 2 and 8). B1 rank 11 remains its original route reject. Research admission is zero.

The B2 native runner is pinned at SHA `f1dc541c83504839eeac5d85c59083387b14740c09bc9d42c10aa6d536669e1b`, uses BehaviorBench commit `805fe04c6977b60c41c92c31f1a5211fbd704f44`, and reports runtime source digest `beedf8f1b0e9c490` with binary SHA `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58` (Python 3.11.18, NumPy 1.26.4). It used CPU-only single-thread caps, classic dynamics, 91 observations, GOAL_CONTINUE (`goal_behavior=4`), and diagnostic termination mode 0. This differs from the original evaluation INI, whose termination mode is 1. These are source-aligned replay diagnostics, not a controller comparison or the original evaluation protocol. Legal/right-of-way outcomes, human task completion, pre-entry information parity, traffic compatibility, and geographic performance remain unassessed.

Rank 1 first had a wrapper-only path error: the relative `--output` path was resolved from the W4 runner's project-root working directory outside the writable project, so no native report was emitted. The failed stage receipt and logs are retained under `row_01/`. The same frozen candidate was then run once with only an absolute output path under `row_01_pathfix/`; its runner returned 0 and produced the accepted report. The other nine diagnostics used absolute fresh output paths. No source, simulator, controller, or threshold was changed.

The machine index includes source/conversion/physical/native hashes, exact source identity and order, each frozen conversion command, each W4 runner command, B1/B2 edge-contact evidence, and the preserved rank-1 wrapper failure/recovery. To reproduce the B2 index from the execution worktree:

```bash
python tools/experimental/geographic_failure_multidataset/levelx_batch_validation/combine_native_batch.py \
  --batch B2 \
  --manifest ../../round_batch/source_scan_001/primary_batches.json \
  --batch-report ../../levelx_batch_validation/round_B2_conversion_v1/batch_report.json \
  --binding ../../levelx_batch_validation/round_B2_conversion_v1/native_input_binding.json \
  --preflight ../../levelx_batch_validation/round_B2_preflight_v1/preflight.json \
  --physical-receipt ../../levelx_batch_validation/round_B2_physical_v1/physical_stage.json \
  --native-root ../../levelx_batch_validation/round_B2_native_v1 \
  --b1-index ../../levelx_batch_validation/round_B1_native_v1/campaign_index_v4.json \
  --output ../../levelx_batch_validation/round_B2_native_v1/campaign_index_v5.json
```
