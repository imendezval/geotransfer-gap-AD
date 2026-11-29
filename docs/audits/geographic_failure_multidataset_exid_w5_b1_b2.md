# ExiD W5 Batches B1 and B2: Source and Native Diagnostic Receipt

This report joins the accepted B1 ledger with the completed B2 conversion, physical audit, and nine authorized native diagnostics. All 24 source identities stayed in their frozen manifest order. The native result is a source-aligned GOAL_CONTINUE diagnostic; it is not an evaluation score, task-success label, safety certification, traffic-compatibility result, legal finding, geographic-transfer conclusion, or admission.

## Frozen inputs and execution provenance

| Item | Identity |
|---|---|
| Source manifest | SHA-256 fb8430418aa60ef897bcef1bb5117ffbb99b829463658ff4c19718a572466759 |
| W5a v4 protocol | SHA-256 bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07 |
| Source scan receipt | SHA-256 be8c8a5eeaf27428fa2ddf3746c545cbb7a958de456c897699d7a86972fc11ec |
| Whole-cohort independence receipt | SHA-256 9c9efeb48fcd681d0e36f4782d3a8e39745c23599eb5dc99e6161552b2e7b638; 24 primaries, 276 pair checks, zero conflicts |
| W5 executor checkout | Commit 197c286a7ccc711548172c7c1f28ae6a510b57a1 |
| Physical rules | W5 physical v3; shared audit source SHA-256 a66c70f4fe9fa66ba6e4f0bdd29132a04ffdbbeeb8358e0fa07f3fc90e993bd6 |
| B2 native report capture | exiD frame-once v2 runner SHA-256 c8e5dcd4161ff5dc157f959dd6db17b199d2f82a83ef1e9845a08717b4039ecc |
| Capture equivalence note | [W5 exiD capture v2 report](geographic_failure_multidataset_w5_exid_native_capture_v2.md), SHA-256 af56d985d188bfaaa5f864c8516db75972e91f5e035db9f92a3762297b3465c2 |
| Native runtime | BehaviorBench commit 805fe04c6977b60c41c92c31f1a5211fbd704f44; source digest beedf8f1b0e9c490; runtime binary SHA-256 bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58 |

## B2 source, conversion, and physical disposition

The B2 preflight validated all 12 frozen rows and the 276 cohort checks. All 12 converter attempts produced captured outputs and returned zero; conversion itself records zero technical passes. Physical v3 marked nine rows ready for a separately granted diagnostic and blocked ranks 3, 4, and 6. Converter goal sample 85 was reachable for 10 of 12 rows. The source family phase gate was supported for all 12; for the lane-change cases this does not imply that the fixed converter goal is reachable.

| B2 rank | Site / recording / ego / first frame | Source family | Converter goal 85 | Disposition |
|---:|---|---|---|---|
| 1 | 5 / 75 / 1 / 0 | Longitudinal following | Reachable | Native diagnostic supported |
| 2 | 6 / 85 / 23 / 235 | Longitudinal following | Reachable | Native diagnostic supported |
| 3 | 0 / 18 / 58 / 690 | Lane-change interaction | Unreachable | Blocked: fixed goal route, source dimension, and ego road coverage |
| 4 | 1 / 38 / 56 / 507 | Lane-change interaction | Unreachable | Blocked: fixed goal route |
| 5 | 2 / 52 / 10 / 114 | Longitudinal following | Reachable | Native diagnostic supported |
| 6 | 3 / 60 / 317 / 10361 | Longitudinal following | Reachable | Blocked: ego road coverage |
| 7 | 4 / 72 / 15 / 0 | Longitudinal following | Reachable | Native diagnostic supported |
| 8 | 5 / 77 / 0 / 0 | Longitudinal following | Reachable | Native diagnostic supported |
| 9 | 6 / 92 / 24 / 232 | Longitudinal following | Reachable | Native diagnostic supported |
| 10 | 0 / 0 / 647 / 11474 | Longitudinal following | Reachable | Native diagnostic supported |
| 11 | 1 / 19 / 71 / 825 | Longitudinal following | Reachable | Native diagnostic supported |
| 12 | 2 / 39 / 49 / 1444 | Longitudinal following | Reachable | Native diagnostic supported |

Rank 3 has a catalog-supported dashed lane-change phase edge, while its converted fixed goal from lane 1651 to 1922 is unreachable. The ego oriented box is outside the supported drivable polygon union on 6 of 91 samples; source actor 68 has unsupported or imputed dimensions. The audit measured no moving or ego overlap for this row. Rank 4 likewise has a supported lane-change phase edge, but the converter goal from lane 1989 to 1988 is unreachable through its directed successor graph. Rank 6 has a reachable fixed goal, but its ego box is outside the supported road union on 65 of 91 samples. It has no measured moving or ego overlap. These are frozen source/map gates and do not relabel source task outcomes.

Across the 343 B2 actor bindings, all 343 source masks match the converted binding. One actor has unsupported or imputed dimensions, actor 68 in recording 18, ego 58. The physical receipt reverified all 12 selected raw windows at 226 ego frames and rows each. Scene, binary, validation, producer, source, and map hashes are retained per row in the linked machine receipt.

## B2 native diagnostic evidence

The nine authorized rows ran serially in frozen order with the exiD frame-once v2 capture, CPU only, one numeric thread, and the fixed continue-goal profile: 91 observations, 90 transitions, classic dynamics, goal behavior 4, and diagnostic termination mode 0. No change was made to source rows, gates, thresholds, or converter. The capture v2 change retains one full actor snapshot per timestep; the offline equivalence note above compares it with accepted W4 reports.

All nine runners returned zero and all nine assessor outcomes were source-aligned native fidelity supported, diagnostic only. They provide 14,420 position and 14,420 heading comparisons. Maximum position error was 0.0000624073 m and maximum heading error was 2.38336e-7 rad, below the existing strict 1e-4 m and 1e-4 rad limits. Every run had 91 observations, 90 contiguous transitions, zero source-valid missing native presence, zero invalid-source native presence, zero ego collision/offroad/removal events, and zero ego terminal/removal events.

The aggregate all-actor counters include 3,175 removed-or-stopped observations, with zero reported vehicle-collision and offroad observations. The per-ego lifecycle and collision/offroad evidence remains separate; background removal counters and the recorded per-transition terminal flags do not indicate an ego event. The native runner is a continued Expert/source replay diagnostic and does not measure task success, policy decisions, standard evaluation removals, or traffic compatibility.

## Combined B1 and B2 coverage

Across both frozen batches, 24 of 24 source rows converted with zero process return code; conversion and native diagnostic technical-pass counts remain zero by contract. Source family phase support is present for 24 rows. The source observed whole-window directed route and the converted sample-85 goal are each reachable for 20 rows. Seventeen rows passed the physical readiness gate and were run; all 17 returned zero and received the same diagnostic-only supported status. Seven rows were not run because the frozen physical or route gate blocked them.

| Family | Frozen rows | Physically ready and diagnostically supported | Frozen gate blocks |
|---|---:|---:|---:|
| Longitudinal following | 20 | 17 | 3 |
| Lane-change interaction | 4 | 0 | 4 |
| Total | 24 | 17 | 7 |

Counts by site and family:

| Site | Longitudinal following: frozen / supported / blocked | Lane-change interaction: frozen / supported / blocked |
|---:|---:|---:|
| 0 | 3 / 3 / 0 | 1 / 0 / 1 |
| 1 | 3 / 3 / 0 | 1 / 0 / 1 |
| 2 | 3 / 3 / 0 | 1 / 0 / 1 |
| 3 | 2 / 1 / 1 | 1 / 0 / 1 |
| 4 | 3 / 1 / 2 | 0 / 0 / 0 |
| 5 | 3 / 3 / 0 | 0 / 0 / 0 |
| 6 | 3 / 3 / 0 | 0 / 0 / 0 |

The seven rows that did not reach native execution were B1 ranks 3, 4, 5, and 12, and B2 ranks 3, 4, and 6. Blocker codes overlap across rows: fixed converter goal sample 85 unreachable, 4; converter native scope excluded, 4; ego box outside supported drivable union, 3; source dimensions missing or imputed, 2. The first two codes identify the four lane-change rows. The three ego road-coverage failures and two dimension failures overlap on B2 rank 3.

## Receipts and reproduction

The machine receipts bind every source row, conversion artifact, physical disposition, native report, and capture hash. The two derived summary receipts are also available as compact review indexes.

| Receipt | SHA-256 |
|---|---|
| [B2 preflight](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/preflight.json) | c773ad3ee62723cd8b53d2c20b3e7fda34369f4a6201ddc538359b7ca39804e0 |
| [B2 source acceptance](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/source_acceptance.json) | ba43f07a14f19ba8528d6bb5e5986c0f4e4bfb14cb37dff9a74563fe6ec204a0 |
| [B2 conversion launch authorization](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/launch_authorization.json) | 0fc4f6879d1ade38ccd192bba9cbca78800a93c5843badc558900de8ad69586e |
| [B2 converter report](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_conversion_v1/batch_report.json) | 82bc5cb61eeb2f1361445fe8e6bacace6e70decd231c776421e21a5e52870613 |
| [B2 native input binding](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_conversion_v1/native_input_binding.json) | 0098015c1cc3df750783708b9508a61590fe6649c55902a826072aca5e8d51b8 |
| [B2 physical receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_physical_v1/physical_stage.json) | bf83525f3bf3ba394859f3ecbe9c932c9490748d963fd4e7a1886ad6b460b86c |
| [B2 native launch plan and exact row commands](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/native_lane_launch_plan.json) | 3a08d0c9b0b7ea82eb364b07e1973c7db10d6a0a4d17ed0e1ada324ce5d66902 |
| [B2 12-row receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_native_v1/batch_summary_v2.json) | a352c443569e24a214b24fb86503f400a6338330457373775913d983ff00e988 |
| [Combined B1+B2 site/family and blocker matrix](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_native_v1/exid_B1_B2_combined_summary_v2.json) | 630eecb203eb29fbbfe15596c077ebb251f32ca7ee9cec4f9df37a8adfa1bd7b |

The [conversion command](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/conversion_command.txt), [offline physical command](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/physical_command.txt), [physical-stage authorization](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/physical_stage_authorization.json), and per-row native commands are retained alongside the receipts. The B2 native root contains each native stage receipt and its report/log hashes. The accepted B1 summary is [here](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B1_native_v1/batch_summary.json), SHA-256 b3311f91a6e66ebe7a80f28320bee92a7780fcbc47a0f9153a65a31cd55b2d51.

Two wrapper errors are preserved and excluded from all candidate denominators: B2's first conversion invocation misspelled the absolute source root and stopped before conversion ([receipt](../../runs/geographic_failure_multidataset/levelx_batch_validation/exid_B2_preflight_v1/gate_receipts/conversion_wrapper_attempt_001.json), SHA-256 fbf09e11637112dd629093acf6370090658ad4870ac9229649b1124eba113e5f), and B1's recorded rank-11 prelaunch CLI parse error stopped before stage execution before its separately preserved corrected run. Neither changed a candidate identity or any native result.

All generated run artifacts are ignored outputs; this tracked report records their paths and hashes. Human task outcomes, right-of-way, source-vs-native policy behavior, pre-entry observation parity, traffic compatibility, standard LevelX offroad evaluation, and research admission remain unassessed.
