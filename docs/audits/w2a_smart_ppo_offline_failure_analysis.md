# W2a offline SMART/PPO failure analysis

**Status:** Offline diagnostic analysis of the accepted 16 SMART/PPO pairs. No native or model execution was performed. This does not establish admission, safety, rule compliance, causal effects, or geographic transfer.

## Evidence and method

This report uses the accepted B2b traces and B3 evaluator outputs. The input receipt [input_manifest_w2a.json](../../runs/geographic_failure_multidataset/failure_analysis/input_manifest_w2a.json), SHA-256 `4467a79b1ecee8b3f5101b90ebf28909c57ebf99ab87be3530872479f659560a`, records rehash and binding checks for all 64 historical trace, capture, result, and event files. The paired extractor rechecked the trace and result bytes for all 32 PPO/SMART rows and verified each row against that receipt. The original B2b index remains unchanged.

Key accepted inputs:

- B2b campaign index: `3c58b5da2a83109d470ee6883505b1820c7c6b9d457665eda1e4238b1167a362`.
- Corrected B2b counter receipt: `71d03c1d23bf45affcf534be0da728fbefef8fa77995d6b92bcdf96896f6e96b`. It keeps the original index intact and documents zero counter-mapping failures, zero source-goal binding failures, and 53 terminal goal-position absences after ego removal.
- B3 evaluation receipt: `7abc7dbb110af0f89727fbf5ed5454900f1080088c25eaa6a463c7f21611817e`; B3 per-cell JSON: `9585b17fba2a6d1da2bbf10414e78508250f35e8e8ef074377a171cf6eedeef4`.
- B4 last-observed-pose to bound-goal receipt: `345d77befd3bbaa2723f913f474583575f0aba55b785a404410bd53756000b76`. Distances shown below are reused from this receipt; they are not FDE or evaluator completion decisions.
- Frozen W2a analysis protocol: `4414159eba18ccd8fc95ded5b4e991f2d3d864499c0f71639ed80b845d82e715`.

The analysis key is the exact intersection of B3 `reference_deviation.matched_samples` on scene, source lifetime generation, step, and stored `time_s`, restricted to source-task steps 10–85. Each sample was joined to the saved trace’s present ego state by the manifest-pinned source ID and binary slot, matching frame/time, ego assignment, and lifetime. No interpolation or endpoint guessing was used. Every pair starts at step 10; the first controller-owned transition is 10→11. Per-scene shared support ranges from 19 to 67 observations (1.8–6.6 seconds between first and last samples).

Paired ADE is the mean of the existing evaluator `error_m` observations on this exact common support. The original full primary ADE and its sample count remain separate. Position divergence is predeclared as at least 2.0 m centre separation for three consecutive exact 10 Hz observations; heading divergence is at least 15° wrapped absolute difference for three consecutive observations. Onsets are counted from step 11. These are descriptive screens, not validated safety thresholds or failure labels. The protocol was frozen before reviewing the full paired values, after a single-row schema inspection.

The B2b protocol requested 91 observation frames, immediate Expert replay traffic, ten replay warmup transitions, schema-v2 captures, CPU execution, and one numerical thread. Accepted B2a evidence assigns transitions 0→1 through 9→10 to replay warmup and the first policy-controlled action to 10→11. PPO checkpoint SHA-256 is `50a9a580cca905fc3dae47b5847b4edf408de3b7fe7517bd4f3a781fa140e3b3`; SMART bundle digest is `b2cdeb31b0336588df1fc872e2f64dc6b24ec88472936068ec7e9501e9252616`. Both were run on CPU with seed 0. The common BehaviorBench revision is `805fe04c6977b60c41c92c31f1a5211fbd704f44`; native runtime source digest is `beedf8f1b0e9c490`, binary SHA-256 `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`. B3 evaluator code hash is `5c51cb1f366a4bfbac6c83883e451a1ad00f4d11c29caf114661b70a8bd082c8`.

## Paired scene matrix

`P/S` means PPO/SMART. `+@step` is an observed bound native goal-counter increment; `–` means no increment was observed. `removed` and `horizon` describe trace termination, separately from goal completion. ADE sample denominators are out of 76 expected source-task observations. Divergence columns show first sustained position/heading onset steps (`–` means the criterion was not reached within shared support). `C/O` counts native collision/off-road onsets. Last-pose distances use the independently saved B4 values at the reported observed step. Route codes: `V` valid, `A` unavailable because projection crosses missing or ambiguous support, `U` unavailable because no source route certificate exists.

| Scene, recording / location | Family | Pair support (n; step) | Full source ADE P/S (n/76) | Paired source ADE P/S (m) | Position / heading onset (step) | Goal counter / terminal P; S | Native C/O P/S | Last pose → bound goal P/S (m @ step) | Route P/S |
|---|---|---:|---:|---:|---:|---|---|---|---|
| `r00_e321_f21017` R0/L4 ego 321 | Following | 60; 10–69 | 5.12 (64) / 4.70 (60) | 4.55 / 4.70 | 39 / 32 | –→removed; –→removed | C 1/1; O 0/0 | 21.37@73 / 22.36@69 | U/U |
| `r00_e366_f23240` R0/L4 ego 366 | Pedestrian crossing | 31; 10–40 | 5.26 (76) / 1.28 (31) | 0.89 / 1.28 | 28 / 26 | –→horizon; –→removed | C 0/1; O 0/0 | 7.83@90 / 52.17@40 | U/U |
| `r00_e39_f3000` R0/L4 ego 39 | Control | 49; 10–58 | 8.95 (49) / 22.66 (76) | 8.95 / 9.84 | 24 / 46 | +@59→removed; –→horizon | C 0/0; O 0/0 | 2.37@58 / 74.92@90 | U/U |
| `r01_e252_f16915` R1/L4 ego 252 | Pedestrian crossing | 33; 10–42 | 5.45 (33) / 0.79 (76) | 5.45 / 0.40 | 20 / 39 | +@43→removed; +@86→removed | C 0/0; O 0/0 | 2.70@42 / 2.03@85 | U/U |
| `r01_e280_f18833` R1/L4 ego 280 | Cyclist crossing | 67; 10–76 | 14.26 (76) / 3.49 (67) | 15.34 / 3.49 | 24 / 24 | +@88→removed; +@77→removed | C 0/0; O 0/0 | 2.84@87 / 2.58@76 | A/V |
| `r01_e301_f20017` R1/L4 ego 301 | Following | 24; 10–33 | 1.23 (67) / 0.58 (24) | 0.67 / 0.58 | 30 / – | +@77→removed; –→removed | C 0/1; O 0/0 | 2.47@76 / 15.54@33 | U/U |
| `r02_e206_f11598` R2/L4 ego 206 | Pedestrian crossing | 39; 10–48 | 6.14 (39) / 4.05 (56) | 6.14 / 2.21 | 27 / 36 | +@49→removed; –→removed | C 0/0; O 0/1 | 2.19@48 / 5.30@65 | U/U |
| `r02_e347_f18595` R2/L4 ego 347 | Pedestrian crossing | 34; 10–43 | 5.71 (34) / 2.55 (76) | 5.71 / 0.41 | 21 / 22 | +@44→removed; –→horizon | C 0/0; O 0/0 | 3.11@43 / 9.60@90 | U/U |
| `r06_e281_f20211` R6/L4 ego 281 | Pedestrian crossing | 31; 10–40 | 6.43 (61) / 1.19 (31) | 2.23 / 1.19 | 23 / 25 | +@71→removed; –→removed | C 0/0; O 0/1 | 2.86@70 / 46.57@40 | U/U |
| `r07_e200_f25439` R7/L1 ego 200 | Cyclist crossing | 49; 10–58 | 2.24 (49) / 8.55 (76) | 2.24 / 4.78 | 30 / 26 | +@59→removed; –→horizon | C 0/0; O 0/0 | 2.24@58 / 13.59@90 | A/A |
| `r09_e136_f11030` R9/L1 ego 136 | Cyclist crossing | 19; 10–28 | 1.09 (73) / 2.06 (19) | 0.46 / 2.06 | 21 / 25 | +@83→removed; –→removed | C 0/1; O 0/0 | 2.86@82 / 12.43@28 | U/U |
| `r09_e196_f16232` R9/L1 ego 196 | Control | 36; 10–45 | 4.49 (36) / 2.55 (73) | 4.49 / 0.49 | 23 / 33 | +@46→removed; –→removed | C 0/0; O 0/1 | 2.15@45 / 9.80@82 | U/U |
| `r12_e151_f12041` R12/L1 ego 151 | Following | 64; 10–73 | 1.45 (64) / 1.03 (76) | 1.45 / 0.65 | 31 / – | +@74→removed; –→horizon | C 0/0; O 0/0 | 2.51@73 / 5.33@90 | U/U |
| `r15_e332_f25626` R15/L1 ego 332 | Control | 29; 10–38 | 0.51 (29) / 0.58 (68) | 0.51 / 0.30 | – / – | +@39→removed; +@78→removed | C 0/0; O 0/0 | 2.16@38 / 2.14@77 | U/U |
| `r16_e35_f1521` R16/L1 ego 35 | Following | 63; 10–72 | 1.05 (63) / 1.50 (63) | 1.05 / 1.50 | – / 50 | +@73→removed; +@73→removed | C 0/0; O 0/0 | 2.29@72 / 2.34@72 | U/U |
| `r32_e391_f21356` R32/L3 ego 391 | Pedestrian crossing | 28; 10–37 | 2.15 (28) / 1.02 (51) | 2.15 / 0.47 | 21 / – | –→removed; +@61→removed | C 1/0; O 0/0 | 8.96@37 / 2.04@60 | U/U |

The full B3 FDE is unavailable in all 32 paired cells: 27 because the requested horizon was not reached and 5 because fixed step 90 lies outside source task bounds. No FDE was imputed. The last-pose distance column is a separate supplement, not an endpoint estimate or completion threshold. Counters are source-goal-bound in the accepted schema-v2 captures; actor removal after a positive counter is shown independently from the counter event.

## Family and recording summaries

The 16 scenes comprise 3 controls, 6 pedestrian crossings, 3 cyclist crossings, and 4 following scenes. Counts below are per saved controller-scene cell. “Goal+” is a positive native goal-counter event; collision and off-road are observed native onsets. ADE is the unweighted mean of the 16-scene-level paired-support ADEs within that family; it is descriptive and not an independent-sample estimate.

| Family (scene pairs) | PPO goal+ / collision / off-road; mean paired ADE | SMART goal+ / collision / off-road; mean paired ADE |
|---|---|---|
| Control (3) | 3/3; 0; 0; 4.65 m | 1/3; 0; 1; 3.54 m |
| Pedestrian crossing (6) | 4/6; 1; 0; 3.76 m | 2/6; 1; 2; 0.99 m |
| Cyclist crossing (3) | 3/3; 0; 0; 6.02 m | 1/3; 1; 0; 3.44 m |
| Following (4) | 3/4; 1; 0; 1.93 m | 1/4; 2; 0; 1.86 m |

Across the 16 pairs, PPO recorded 13/16 positive counters and SMART 5/16. The 14 zero-counter cells split into 9 `ego_removed` cells with an observed native collision or off-road event and 5 horizon-censored cells without either such event. All 9 event rows had no positive goal counter. This is co-occurrence only: saved event records do not establish why the ego was removed, fault, or controller responsibility. Goal completion does not establish interaction success.

The cases belong to 10 recording clusters at 3 locations, so the 16 scene pairs are not 16 independent recording units. Recording counts by location are: L4—R0 (3 scenes), R1 (3), R2 (2), R6 (1); L1—R7 (1), R9 (2), R12 (1), R15 (1), R16 (1); L3—R32 (1). Per-recording scene membership and outcomes are in the machine evidence.

## Interaction, threat, and case taxonomy

PPO receives the simulator navigation goal in its observation in 16/16 scenes; SMART does not in 16/16. This direct information-access difference is a standing confound for trajectory and goal-counter contrasts. All non-ego traffic is fixed Expert replay after warmup and does not react to either ego trajectory. “Encountered,” “resolved,” and PET below are evaluator geometric summaries over each controller’s own supported episode exposure; they do not mean yielding, priority compliance, or matched-time behavior. PET can fall outside the shared ADE prefix.

The nine crossing cases have evaluator-valid PET in four cells per controller. Observed PET values were PPO: 0.7 s (`r00_e366`), 0.8 s (`r06_e281`), and 1.1 s (`r07_e200`, `r09_e136`); SMART: 2.7 s (`r01_e252`), 1.8 s (`r01_e280`), 0.6 s (`r02_e206`), and 0.8 s (`r02_e347`). The other five per controller were unavailable or undefined because occupancy was censored, not observed, or simultaneous. These are sampled clear-to-next-entry intervals, not yielding thresholds.

Following summaries use existing evaluator route-compatible leader samples. Physical gap and speed-normalized moving headway remain separate; headway can be undefined at low speed. Stop/restart is observed only in R12 and R16; the replay traffic does not react to ego behavior.

| Scene / source leader | PPO observed relation | SMART observed relation | Native event and limitation |
|---|---|---|---|
| `r00_e321_f21017` / 317 | 24 samples (2.4 s); physical gap min/mean 3.36/4.97 m; moving headway min/mean 2.41/8.50 s (19 valid) | 46 samples (4.6 s); gap 3.31/7.99 m; headway 2.06/16.94 s (36 valid) | Both evaluator outcomes unresolved. Both native contacts are with actor 328, not source leader 317: PPO step 74, SMART step 70. The exact trajectory-pair support ends at step 69. Full-primary minimum gaps/TTC were 0.031 m/0.013 s (PPO) and 0.16 m/0.028 s (SMART); these threats do not establish collision cause. |
| `r01_e301_f20017` / 300 | 32 samples (3.2 s); gap 2.48/3.60 m; headway 0.48/1.41 s (32 valid) | No route-compatible leader-ahead sample in the saved metric | SMART collision with source leader 300 at step 34, after common support ends at step 33; minimum full-primary gap/TTC 0.03 m/0.047 s. PPO goal counter was positive later at step 77. |
| `r12_e151_f12041` / 141 | 64 samples (6.3 s); gap 1.68/3.47 m; headway 0.51/3.62 s (60 valid) | 77 samples (7.6 s); gap 0.81/4.20 m; headway 0.84/5.28 s (67 valid) | Both sources show leader stopped at 1.0 s and resuming at 3.6 s. PPO counter positive at step 74; SMART reaches horizon without a counter. Following outcome remains unresolved in both. |
| `r16_e35_f1521` / 33 | 48 samples (4.7 s); gap 1.77/3.33 m; headway 0.81/2.73 s (47 valid) | 63 samples (6.2 s); gap 1.00/2.26 m; headway 0.76/1.66 s (54 valid) | Both show leader stopped at 1.0 s and resuming at 3.2 s; both goal counters increment at step 73. Following outcome remains unresolved. |

| Scene / source actor | Case evidence | Candidate reading and alternative explanation |
|---|---|---|
| `r00_e321_f21017` / 317 | Sustained heading onset 32, position onset 39. Both controllers have observed collision-onset events with actor 328 after the paired-prefix endpoint. | **Replay-traffic contact candidate.** The source following relation is with actor 317, while the collision partner is 328; the exposure differs by controller and the event follows divergence. Neither fault nor a causal response to the leader is established. |
| `r00_e366_f23240` / 357 | PPO crossing PET 0.7 s, then horizon-censored with no goal counter. SMART’s ego occupancy is censored at step 40 and a native collision with source actor 357 is recorded at step 41. | **Local crossing/contact candidate.** SMART’s close gap and TTC support a threat near contact; PPO’s realized ordered occupancy differs. The common prefix ends at step 40; input access and exposure length differ. |
| `r00_e39_f3000` / none | Control scene; position onset 24. PPO counter increments at 59 with last observed goal distance 2.37 m; SMART reaches horizon with 74.92 m remaining. No native collision/off-road event. | **Navigation/goal-access contrast candidate.** Route certificate is absent and PPO/SMART goal observations differ. The observed outcome cannot distinguish route choice, direct goal information, or other controller behavior. |
| `r01_e252_f16915` / 241 | Position onset 20. PPO has no supported ego crossing occupancy before removal/counter at 43 and no evaluator-valid PET; SMART has actor occupancy at steps 7–21, ego at 49–60, PET 2.7 s, counter at 86. | **Different crossing sequence candidate.** Both counters are positive, but only SMART has a valid PET here. The exposure windows differ; no paired PET contrast, route certificate, or explicit priority criterion supports a compliance interpretation. |
| `r01_e280_f18833` / 279 | Position and heading onsets 24. SMART ego occupancy 26–29 precedes cyclist occupancy 48–56 (PET 1.8 s); PPO has no supported ego occupancy. Both counters are positive. | **Trajectory / interaction-order contrast candidate.** SMART alone has valid route progress (85.5%); PPO projection is discontinuous. This is not a paired route comparison; PPO’s lower route support and larger ADE do not establish a wrong branch. |
| `r01_e301_f20017` / 300 | Position onset 30. SMART contacts source leader at step 34 with 0.03 m min gap and 0.047 s projected TTC; PPO records 32 route-compatible following samples and later counter + at 77. | **Following/contact candidate.** Contact is just after the common prefix; SMART has no route-compatible following samples. Different goal visibility and subsequent exposure prevent assigning mechanism or fault. |
| `r02_e206_f11598` / 209 | PPO and pedestrian occupancy overlap at steps 34–37 (PET undefined); PPO counter + at 49. SMART’s ordered actor-then-ego sequence supports PET 0.6 s; SMART off-road onset is step 66. | **Interaction ordering and separate off-road event.** The off-road onset follows the paired-prefix endpoint and is not evidence of a crossing violation. Route certificate and legal map context are absent. |
| `r02_e347_f18595` / 330 | PPO counter + at 44 but no supported ego conflict-region occupancy. SMART actor occupancy 11–32 and ego 41–76 supports PET 0.8 s; SMART reaches horizon without counter. Position/heading onsets are 21/22. | **Outcome/interaction dissociation.** A measured PET accompanies no native counter, while PPO completes without a PET record. Goal information, endpoint distance, and censoring differ; PET is not task success. |
| `r06_e281_f20211` / 272 | PPO occupancy after actor clearance supports PET 0.8 s and counter + at 71. SMART has no supported ego crossing occupancy and records off-road onset at 41. | **Navigation/off-road candidate.** SMART’s off-road event is a native classification; mapped-road legality and route progress are unavailable. The actor was not encountered by ego before that trace ended. |
| `r07_e200_f25439` / 190 | PPO ego occupancy at step 32 precedes cyclist entry at 44 (PET 1.1 s), counter + at 59. SMART’s later occupancy overlaps the cyclist interval; PET is undefined and horizon has no counter. | **Delayed/overlapping crossing candidate.** Route projection is discontinuous for both despite a source certificate. Different exposure and direct goal visibility remain alternatives; no collision or priority conclusion is supported. |
| `r09_e136_f11030` / 133 | SMART native collision with actor 133 at step 29; common support ends at step 28. PPO later has PET 1.1 s and counter + at 83. | **Replay collision candidate.** SMART’s 0.030 s projected TTC is a threat metric; PPO’s later occupancy is on a longer, non-common exposure. Contact does not establish responsibility. |
| `r09_e196_f16232` / none | Control scene; position/heading onsets 23/33. PPO counter + at 46; SMART off-road onset at 83 and no counter. | **Navigation / mapped-edge candidate.** No source interaction opportunity is designated; route progress is unavailable and map completeness/legal-access status is not assessed. The native edge event is not a route-correctness judgment. |
| `r12_e151_f12041` / 141 | Position onset 31; both measure the same source leader stop and restart. PPO counter + at 74; SMART reaches horizon without counter. | **Goal/navigation contrast while following remains unresolved.** Fixed replay does not test ego-caused leader response. No collision/off-road onset; route certificate absent. |
| `r15_e332_f25626` / none | Both counters are positive (steps 39 and 78); no sustained 2 m position or 15° heading divergence in shared support; no native collision/off-road onset. | **Counterexample to a universal divergence claim.** The pair remains close under the frozen thresholds, but direct goal access still differs and route support is absent. |
| `r16_e35_f1521` / 33 | Both counters increment at 73. Position criterion is not reached; heading criterion begins at 50. Both see the source leader restart, but following outcomes remain unresolved. | **Small heading divergence without a task-counter difference.** This does not show a behavioral failure or leader response; no route certificate supports a route explanation. |
| `r32_e391_f21356` / 379 | PPO collision at step 38 is with actor 396, distinct from the designated crossing actor 379; closest gap/TTC to actor 396 are 0.05 m/0.040 s. SMART has simultaneous source-actor/ego occupancy and counter + at 61. | **Multi-actor contact candidate.** PPO’s collision is not a collision with the designated crossing actor; the common prefix ends at step 37. SMART’s PET is undefined. Attribution and crossing compliance remain unsupported. |

The per-scene safety join uses existing B3 records only. Exact common-time per-frame minimum-clearance records with the same closest actor/lifetime are available for 13–64 rows per scene; exact common-time five-second TTC records for the same actor ID/lifetime pair number 164–1,066 actor-pair observations per scene. These counts are support records, not independent events. For per-cell threat summaries, minimum clearance and projected TTC remain separate; a small TTC is not a collision. The minimum common-time paired values and evaluator support are retained in the machine file. Near-miss duration is an episode aggregate without actor/time rows, so it remains a separate original evaluator value rather than a reconstructed pair statistic. Primary distance travelled and stationarity are also retained per controller-scene in that file.

## Interpretation and bounded follow-ups

The strongest recurrent pattern is a difference in native goal-counter outcomes under non-identical goal information: 13/16 PPO versus 5/16 SMART. It is not evidence that direct goal visibility caused the difference. The common-source ADE means and sustained separations vary by scene; 14 pairs meet the position screen and 12 meet the heading screen. The earliest position onset is step 20. Several large source ADE values occur alongside a positive native counter, so ADE alone is not a failure outcome.

Route support is especially limited: there are 28 paired cells with no source route certificate, 3 with missing/ambiguous projection support, and only one valid cell (SMART on `r01_e280_f18833`). No scene has valid PPO and SMART route-progress values together. Map context records mapped source surfaces but does not attest map completeness, legal access, or signal/priority state. The Expert replay is non-reactive. No yielding or rule-compliance claim is made.

At most two targeted follow-ups are suggested for later authorization:

1. **`r00_e321_f21017`, actor 328 contact:** with the same ego checkpoint, initial state, remaining Expert replay actors, horizon, and capture protocol, compare the accepted replay against a separately versioned diagnostic with only actor 328 suppressed. First verify that the traffic ledger can hold all other replay positions/owners fixed. This would test whether the observed contact depends on actor 328 being present; it would not establish fault, legal priority, or general safety.
2. **`r00_e39_f3000`, goal-information contrast:** only after a hash-bound source route/goal contract is available, compare PPO’s normal observation to a controlled PPO direct-goal masking ablation on the same scene/replay and seed. This tests the within-PPO effect of that input field; it does not identify a PPO-versus-SMART causal effect or resolve route semantics by itself. Skip it if goal masking cannot be evidenced without changing other inputs.

## Reproducible outputs

The joined machine evidence is [paired_analysis_w2a.json](../../runs/geographic_failure_multidataset/failure_analysis/paired_analysis_w2a.json), SHA-256 `5cc6a15f805d7ad432e81ba326eaed255a9d65d8bf8500b0b220949f93c7552c`. It contains all 16 pairs, full source/capture/result/event/attempt paths and hashes, exact paired samples and ADE support, all sustained divergence intervals, last-pose supplemental fields, evaluator events, native goal/safety records, interaction metrics, route reasons, and family/recording summaries. The extractor is [analyze_w2a_pairs.py](../../tools/analyze_w2a_pairs.py), SHA-256 `1421981558f514b86c1e86eca3ce8f68aeba15fccc1dac53653a33a1bf50aa98`.

The effective extraction command was:

```sh
python tools/analyze_w2a_pairs.py \
  --repo /home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
  --protocol /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/failure_analysis/analysis_protocol_w2a.json \
  --input-manifest /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/failure_analysis/input_manifest_w2a.json \
  --output /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/failure_analysis/paired_analysis_w2a.json
```

The command above is the original recorded extraction and its output path remains unchanged. To reproduce into a fresh local file without replacing that evidence, use this separate copy-safe invocation from the repository root. It exits before running if the target already exists:

```bash
set -euo pipefail
W2A_REPLAY_OUT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/w2b_goal_observation/w2a_replay/paired_analysis_w2a.json
test ! -e "$W2A_REPLAY_OUT"
python tools/analyze_w2a_pairs.py \
  --repo /home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
  --protocol /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/failure_analysis/analysis_protocol_w2a.json \
  --input-manifest /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/failure_analysis/input_manifest_w2a.json \
  --output "$W2A_REPLAY_OUT"
```

This separate ignored `runs/` path is not populated as part of W2b preparation; the original W2a output and its provenance remain intact.

Two fresh offline viewer outputs use accepted traces, B3 evaluations, and their source scenes:

- Control / goal-counter contrast `r00_e39_f3000`: [HTML output](../../runs/geographic_failure_multidataset/failure_analysis/views/r00_e39_f3000_ppo_smart.html), SHA-256 `e94193d34130a4a7429460be22b2f5ed40b47ccbee6990eab1a44d505f995926`.
- Following contact `r00_e321_f21017`: [HTML output](../../runs/geographic_failure_multidataset/failure_analysis/views/r00_e321_f21017_ppo_smart.html), SHA-256 `b63d93827b974bdbab7dc290448c9e77da41f32b9bd3ddac0f2c243092409392`.

The exact viewer commands were:

```sh
.venv/bin/geotransfer view \
  --scene artifacts/oriented_v3/r00_e39_f3000 \
  --trace runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e39_f3000/trace.json \
  --trace runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033641_smart_expert_1b5bfb/r00_e39_f3000/trace.json \
  --evaluation runs/german_200_overnight/planner_diagnostics/evaluations_b3/results/ppo \
  --evaluation runs/german_200_overnight/planner_diagnostics/evaluations_b3/results/smart \
  --output runs/geographic_failure_multidataset/failure_analysis/views/r00_e39_f3000_ppo_smart.html

.venv/bin/geotransfer view \
  --scene artifacts/oriented_v3/r00_e321_f21017 \
  --trace runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033539_ppo_expert_bc1eec/r00_e321_f21017/trace.json \
  --trace runs/german_200_overnight/planner_diagnostics/campaign_b2b/runs/20261128T033641_smart_expert_1b5bfb/r00_e321_f21017/trace.json \
  --evaluation runs/german_200_overnight/planner_diagnostics/evaluations_b3/results/ppo \
  --evaluation runs/german_200_overnight/planner_diagnostics/evaluations_b3/results/smart \
  --output runs/geographic_failure_multidataset/failure_analysis/views/r00_e321_f21017_ppo_smart.html
```

No evaluator, simulator, checkpoint, controller, source dataset, or historical trace was modified.
