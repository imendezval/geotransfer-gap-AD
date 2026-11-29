# German–US exact-pair source gate (W1b)

## Decision

Withhold both W1a provisional pairs from current `uncontested_control` eligibility. W1a's frozen feature calculations, calipers, pair ranking, and machine manifest remain unchanged. The source review exposed task and map context that the provisional screen did not exclude: a same-lane lead in the first pair, and an explicit yield association plus crosswalk exposure in the second. These are source eligibility findings, not claims about legal compliance or planner outcomes. No human policy review, model run, native run, or new matching was performed.

The original pair table and metric counts remain in [W1a](german_us_common_support_w1a.md). Its new cross-link below changes documentation only; the W1b receipt binds the W1a report bytes as they existed before that link-only edit (SHA-256 `8c3ac2a7168ea7afcfc6c87f1bcf54e4780c9bab77e389653dbf3207111b9480`). The frozen W1a protocol remains SHA-256 `404a4028c84cde683e93a34d48bb98797c91e9f6035d8a7d46f984ab2468e601`.

## Pair findings

| W1a pair | Source finding that blocks current eligibility | Status |
|---|---|---|
| WOMD `d62d57e3dbb6015d` ↔ inD Location 4 / rec6 / ego378 / frames 26465–26690 | InD vehicles 377 and 376 share the ego's direction and lane corridor over their valid portions. Vehicle 377 is ahead and within 3.5 m laterally for 64/64 valid 10 Hz samples (steps 10–73; 64/76 pair samples), initially 16.57 m ahead and 0.23 m lateral; minimum same-step oriented-box gap is 12.10 m at step 18. Vehicle 376 meets the same relation for 47/47 valid samples (steps 10–56), with minimum gap 27.15 m. Both become invalid before the 76-sample endpoint, so W1a's all-76-valid actor requirement misses them. This is observable lead-vehicle exposure; it does not establish braking-response or stop-and-restart, and no alternate family is assigned. | Withhold as an uncontested control. Do not reclassify as following under W1a's frozen subtype rules. |
| WOMD `6a2cefc24625c08b` ↔ inD Location 4 / rec5 / ego155 / frames 13011–13236 | The ego occupies lanelet 1024 at steps 34–45. Lanelet2 relation 1173 explicitly assigns this lane the `yield` role against right-of-way lanes 1086/1085; relation 1171 separately marks lanelet 1024 right-of-way, so applicability and the conflicting relation need human source adjudication. OSM yield sign `de205` way 100261 is 18.11 m from the ego path. The ego box intersects crosswalk 1140 at steps 47–51 (center step 49). This is not certified as an uncontested control. | Withhold; do not infer whether a legal duty was active or followed. |

For the second pair, track 149 is oncoming-heading at the initial sample and has an 8.14 m minimum same-step box gap at step 14. Track 156 enters at step 30, moves 6.997 m over its observed interval, and is at or below 0.5 m/s in 28/56 samples; queued versus parked status is unresolved. Those actors are context, not a newly asserted task class.

## Source and cohort checks

Both German ego paths remain geometrically supported by the Location 4 lane map throughout the sampled 76 steps. For rec6/ego378, the directed route is lanelets `1019→1022→1025→1029→1089→1092→1096→1099→1102`; for rec5/ego155 it is `1018→1021→1024→1028→1088→1149→1172→1130→1139`. Rec6 ego also intersects crosswalk 1140 at steps 50–54 and crosswalk 1158 at steps 84–85; its source goal first-entry is step 84. Rec5 source goal first-entry is step 83. These map and goal observations do not establish what a planner observed or what action was required.

The paired WOMD route evidence does not establish matched signalized or yield/crosswalk rule inputs. The `d62` route has no signal-state series and no non-lane/line/edge route feature within 20 m except speed bumps; the `6a` route has no signal-state series or non-lane/line/edge feature in that radius. No nearby VRU source tracks were found in these candidate corridors. This contrast supports withholding the “uncontested” label; it does not establish a legal difference for every source actor.

Both German windows are from held-out Location 4, not a new geographic site. The current manifest has 9 Location 4 rows; `d62` additionally shares rec6 with manifest scene `r06_e281_f20211` (different ego and disjoint frame window). `6a` rec5 is not itself in the current manifest. The WOMD scenario IDs are distinct and from different shards, but the raw Scenario proto has no recording/log ID, so cluster independence is unproven. Absence from local Interactive1k/Random1k CSVs is not checkpoint-exposure evidence.

The current worker still has no supported source route for either arbitrary validation WOMD JSON/binary pair. That gap is secondary: neither pair is source-cleared for its frozen task class, so no worker extension or execution is proposed. The W1a 2-pair support count and pairwise metric denominators are preserved as provisional screen results, not eligible comparisons.

## Evidence and reproduction

The machine source gate records both pair-level dispositions and all frozen W1a input hashes in [`gate_decision.json`](../../runs/geographic_failure_multidataset/us_source_gate/gate_decision.json) (SHA-256 `d23072ad68f3f21bf0911605fe3a7fdf705c1230566c246079c05f56e05fd2bd`). The detailed source extraction is [`w1b_source_gate.json`](../../runs/geographic_failure_multidataset/us_source_gate/w1b_source_gate.json) (SHA-256 `3b07da95c221c41694dbd92d9add16bd9afbc0defd63cee3572cf72bb2e130b6`); focused actor, relation, and crosswalk evidence is [`focus_source_context.json`](../../runs/geographic_failure_multidataset/us_source_gate/focus_source_context.json) (SHA-256 `ef7abcea48826205a82f3e4c85ddeeb9eefcb491b404fc0fc39dbc4678a9b2af`). The [receipt](../../runs/geographic_failure_multidataset/us_source_gate/receipt.json) (SHA-256 `73207a28bb505cfd757016d5b70be649533c3dad8e27ac809fa56f2c736402d3`) binds the two WOMD JSON, binary, raw record and shard hashes; both inD recording metadata/tracks/track-metadata files; the Location 4 OSM/OpenDRIVE map; W1a artifacts; manifest; and `matrix_inputs.py`. The receipt records Python 3.12.9 and isolated Shapely 2.1.1.

From the repository root, the two bounded, source-only commands were:

```sh
GEOTRANSFER_PROJECT="$PWD" \
PYTHONPATH="$PWD/runs/geographic_failure_multidataset/worktrees/us-source-gate/src:$PWD/runs/german_200_research_verification/evaluation_geometry" \
.venv/bin/python runs/geographic_failure_multidataset/us_source_gate/audit_w1b_pairs.py

GEOTRANSFER_PROJECT="$PWD" \
PYTHONPATH="$PWD/runs/geographic_failure_multidataset/worktrees/us-source-gate/src:$PWD/runs/german_200_research_verification/evaluation_geometry" \
.venv/bin/python runs/geographic_failure_multidataset/us_source_gate/focus_source_context.py
```

These read only the two frozen candidates, exact rec5/rec6 source windows, and Location 4 map sources. Hashes and full commands are also archived in the receipt and [`commands.txt`](../../runs/geographic_failure_multidataset/us_source_gate/commands.txt). No outcome artifacts were opened.

## Future hypotheses only

The earlier exiD source pilot includes mapped-highway following candidates; a separately frozen following-family study could test whether those support an appropriate US comparison. rounD source pilots include bicycle/pedestrian crosswalk interactions on roundabouts, a distinct crossing family. Neither observation changes W1a/W1b eligibility or establishes a match; no W5 catalog, native evidence, or outcome was used here.
