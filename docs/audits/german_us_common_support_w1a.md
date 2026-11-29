# German–US source common-support preflight (W1a)

## Decision

The widened source screen produced two German–US control-like pairs that pass the frozen feature, exact-geometry, and caliper checks under the provisional source-class screen. Both remain source-review candidates: German per-window legal-map and task review are pending, and the current external WOMD input route is unsupported by the matrix worker. No pair is executable yet. The exact two-pair review set and its measured features are frozen in the machine evidence below; no model, native run, or outcome was used.

The prior 16-scene German reference set remains separate from the expanded inD frame. The expanded frame uses the frozen 200-row v1 queue plus 383 additional source-map witness rows. Feature comparison covers only its 411 random/control-like and longitudinal-following rows; crossing rows remain visible in the source census and are excluded from this screen because no common WOMD crossing class was predeclared.

## Prior pilot audit

The prior pilot compared 17 pairs from 5 US source candidates and the historical 16-scene German pool (3 control-like rows and 4 following rows). Its saved results remain unchanged. Source-code inspection found three measurement issues that mechanically affected that pilot: the US and German traffic-composition dictionaries used different key names; the stored German goal was usually read at step 90 while the frozen rule uses step 85; and the saved pair evaluator did not enforce exact geometry-class equality. The historical following pool also had one `constrained_following` and three `stop_and_restart` rows, while the prior US following cases were braking-response cases.

The saved pilot records 17/17 composition mismatches, 9/17 geometry mismatches that its evaluator did not check, and 17/17 unsupported current matrix-worker source routes. Other overlapping rejection counts are retained in [`pairwise_support.json`](../../runs/geographic_failure_multidataset/us_common_support/pairwise_support.json). This screen corrects composition normalization, uses step 85 in both sources, enforces exact geometry, and keeps exact following subtype support. It does not revise prior pair results or loosen a threshold. The prior report and frozen protocol are [here](../../runs/german_200_overnight/us_pilot/matching_evidence.json) and [here](../../runs/german_200_overnight/us_pilot/predeclared_protocol.json).

## Frozen screen and WOMD sample

The protocol was written before the new raw-record sample and has SHA-256 `404a4028c84cde683e93a34d48bb98797c91e9f6035d8a7d46f984ab2468e601`. It preserves the pilot’s task definitions, source bins, all calipers, geometry rule, and maximum-pair selection. The common source horizon is 76 valid 10 Hz samples at steps 10–85; goals use the ego center at step 85, with first entry into a 2 m radius no earlier than step 75. Straight/curved geometry uses cumulative absolute heading change through this horizon with a 15° cutoff and must match exactly. Frozen numeric calipers are 2 m/s initial speed, 15 m goal distance, 25 m route length, 0.01/m curvature, and 5 actors/km traffic density; traffic-composition buckets must match exactly. Following pairs additionally use 5 m initial/minimum-gap, 2 m/s lead-speed and lead-speed-drop calipers, and at least 80% same-lane support. Traffic counts use the step-10 route corridor from −10 m to +50 m longitudinal and within 10 m laterally.

The source definitions follow the [step 2 matching plan](../plans/step_2/2_protocol_scope_and_matching.md) and [multidataset workstream plan](../../runs/geographic_failure_multidataset/master_plan.txt). The local validation inventory has 150 TFRecord shards and 41,828 CSV-linked JSON/binary pairs ([inventory report](../../runs/german_200_overnight/us_inventory/report.md)). The frozen sample used seed 20261129, whose predeclared offset was 1, and shard IDs `1, 10, 19, 29, 38, 47, 57, 66, 76, 85, 94, 104, 113, 122, 132, 141`. Stage 1 read indices 0–7 per shard (128 records). Its class counts were 3 following and 1 control candidate, so the predeclared fewer-than-two trigger required Stage 2. Stage 2 read indices 8–31 per same shard (384 more records), with no replacements. The combined cap was 512 records. The largest selected shard was 298,118,363 bytes; selected shard files total 4,350,639,752 bytes. The one-reader, one-thread scan had a predeclared 2 GiB RSS planning envelope and did not use cache, prefetch, downloads, a model, or native execution.

| Stage | Raw records | Missing CSV-linked JSON/binary | No source-task candidate | Source-task candidate |
|---|---:|---:|---:|---:|
| 1 | 128 | 10 | 114 | 4 |
| 2 | 384 | 22 | 356 | 6 |
| Total | 512 | 32 | 470 | 10 |

All 512 scenario IDs were unique across the stages, and none had appeared in the previous pilot sample. Of the 10 new source candidates, 4 are longitudinal-following braking-response candidates and 6 have control-only flags. One candidate, `2bbda45bffc6d3fa`, carries both source flags. The current pair generator assigns that row to following; the predeclared protocol does not specify this overlap rule, so it remains an explicit review item. No candidate was in the local `interactive1k` or `random1k` split CSVs; this does not establish checkpoint-level training exposure. The raw `Scenario` proto does not represent a recording/log ID, so recording clusters and log-level independence are unknown.

For all 10 candidates, source actor IDs match the CSV-linked JSON and binary, validity masks agree, and JSON/binary road-ID sets agree. All have 76 valid ego samples over steps 10–85 and pass common-goal support. The local raw-to-JSON map check found 337 feature IDs omitted across the full candidate maps, with zero omitted features in the measured 20 m route corridors; it found zero unsupported route feature types or route signal states in the screened corridors. These checks do not complete per-window German legal-map review or establish worker compatibility. None of the 10 candidates is recognized by the current external WOMD route in `matrix_inputs.py`.

## Expanded inD source frame

The frozen primary queue has 200 rows: 100 Interactive and 100 Random. The Interactive task counts are 33 cyclist crossings, 47 pedestrian crossings, and 20 longitudinal-following rows (17 braking-response, 3 stop-and-restart). The separate additional source-map witness has 383 rows: 111 Interactive rows (59 cyclist crossing, 33 pedestrian crossing, 19 following) and 272 unreviewed Random candidates. Its following rows comprise 16 braking-response and 3 stop-and-restart cases. The historical 16 scenes are not counted in either group.

The feature frame measures 411 rows: the 100 frozen Random rows, 20 frozen following rows, 272 reserve Random rows, and 19 reserve following rows. The 80 frozen and 92 reserve crossing rows (172 total) remain separate because WOMD crossing tasks were outside the predeclared task classes. Existing inD interpolation, selector catalogs, frozen queue identities, source recordings, and authoritative lanelet/OpenDRIVE map hashes were checked. The frame covers 33 recordings and 10 map files; all recorded source hashes match their frozen values.

| German source group | Rows | Straight | Curved/turning | Source class or disposition |
|---|---:|---:|---:|---|
| Following, frozen plus reserve | 39 | 24 | 15 | 33 braking-response; 6 stop-and-restart |
| Random, provisional control-like | 111 | 26 | 85 | Pending per-window legal-map and task review |
| Random, not control-like | 261 | 81 | 180 | Remains an unreviewed random source candidate |
| **Feature-measured total** | **411** | **131** | **280** | — |

All 411 rows pass the existing source route/map preflight; zero have a completed per-window legal-map review. Source physical dimensions are resolved for 120 rows and imputed or missing for 291. All 411 source-task reviews remain pending.

The 372 Random rows have overlapping source exclusions: 23 have a same-corridor vehicle within 30 m, 260 have a source VRU within 20 m of route, and 8 have an exact-window selector task. These counts overlap. The source screen marks 111 as provisional control-like rows because those three screen conditions are absent; it has not admitted them as controls. For the 39 following rows, 31 have imputed or missing causal dimensions, 26 fall below the 0.80 lane-relation fraction, and 8 have initial physical gap outside 3–50 m. Those conditions overlap; 2 rows pass the source lane/gap/subtype and dimension feature checks. All 39 still require source-task and legal-map review.

## Pair support and exclusions

The source-only denominators are 4 US following candidates × 39 German following rows = 156 comparisons, and 6 US control candidates × 111 provisional German controls = 666 comparisons. Exact shared subtype exists for braking-response: 4 US candidates against 33 German rows. The 6 German stop-and-restart rows have no US subtype match, yielding 24 subtype-mismatch comparisons. No following pair passes all frozen source feature requirements. Two control pairs pass the provisional source-class screen, exact geometry, common-bin, traffic, goal, and caliper rules. Reason counts below are overlapping pair occurrences, not disjoint observations.

| Pair failure reason | Control pairs / 666 | Following pairs / 156 |
|---|---:|---:|
| Exact geometry class mismatch | 451 | 60 |
| Goal distance caliper | 637 | 148 |
| Initial-speed bin mismatch | 526 | 130 |
| Initial-speed caliper | 635 | 133 |
| Route-curvature bin mismatch | 545 | 108 |
| Route-curvature caliper | 471 | 60 |
| Route-length bin mismatch | 570 | 139 |
| Route-length caliper | 602 | 136 |
| Traffic-composition mismatch | 393 | 100 |
| Traffic-density bin mismatch | 555 | 110 |
| Traffic-density caliper | 585 | 154 |
| Following initial-gap caliper | — | 132 |
| Following lane relation unsupported | — | 88 |
| Following lead initial-speed caliper | — | 124 |
| Following lead speed-drop caliper | — | 93 |
| Following minimum-gap caliper | — | 118 |
| Following subtype mismatch | — | 24 |

The frozen maximum-cardinality source-review set contains two reserve Random control-like pairs. Both have exact feature support; neither is a task, map, or worker admission.

| WOMD source candidate | German source-window identity | Normalized feature distance | Remaining gates |
|---|---|---:|---|
| `d62d57e3dbb6015d`, shard 104/index 14 | Location 4, recording 6, ego 378, frames 26465–26690; identity SHA-256 `6dd8dba14c1132514f7fb6193b9ea3ccc73a0ddb72e503348e5682d4861f3f8d` | 1.092 | German legal-map review and task review; current US worker route |
| `6a2cefc24625c08b`, shard 66/index 28 | Location 4, recording 5, ego 155, frames 13011–13236; identity SHA-256 `d27bdd7f0da876db4b5d9e0e907470a5ed099647c9644e03806deac6f6c5388b` | 2.070 | German legal-map review and task review; current US worker route |

The per-task failure counts and complete pair features are in [`pairwise_support.json`](../../runs/geographic_failure_multidataset/us_common_support/pairwise_support.json). The pair index includes the full frozen German source identity and exact WOMD shard/local-record identity. [`matrix_inputs.py`](../../src/geotransfer_gap/runtime/matrix_inputs.py) has no current route for these otherwise linked WOMD JSON/binary sources. The worker gap is current external source linkage/layout; the candidate JSON/binary pairs are present and verified.

## Reproduction and evidence

All generated data remains in the ignored local output root [`runs/geographic_failure_multidataset/us_common_support`](../../runs/geographic_failure_multidataset/us_common_support/receipt.json). The output includes the [predeclared protocol](../../runs/geographic_failure_multidataset/us_common_support/predeclared_protocol.json), archived orchestration note, stage logs and scans, [triplet verification](../../runs/geographic_failure_multidataset/us_common_support/candidate_triplet_verification.json), [German census](../../runs/geographic_failure_multidataset/us_common_support/german_source_census.json), pairwise diagnostics, and [compact candidate index](../../runs/geographic_failure_multidataset/us_common_support/candidate_index.json). [`commands.txt`](../../runs/geographic_failure_multidataset/us_common_support/commands.txt) records the commands; [`replay.sh`](../../runs/geographic_failure_multidataset/us_common_support/replay.sh) replays the pipeline into a fresh sibling directory and refuses overwrite. Receipt SHA-256 is `5c02c088f6b18a068e593cf4ae67aae579f6fe7dd4ab8ebd341e47c4a7a0f0f4`; it verifies all 29 frozen protocol inputs and hashes each machine output/script/log. The German feature extraction took 16.39 seconds at 268,060 KiB peak RSS. No production source or worker code changed; the intended tracked deliverable is this report only.

## Exact-pair source review (W1b)

The two provisional rows above were subsequently reviewed against their exact source windows. Both are withheld from current `uncontested_control` eligibility: `d62d57e3dbb6015d` has same-lane lead-vehicle exposure that the all-76-valid W1a actor screen missed; `6a2cefc24625c08b` has an explicit yield relation and crosswalk exposure requiring task/rule adjudication. W1a feature values, calipers, pair metrics, and manifest are unchanged. See the [bounded W1b source-gate addendum](german_us_source_gate_w1b.md) and its hashed source receipts. No source eligibility, legal compliance, planner outcome, or worker route is inferred from the W1a feature pass.
