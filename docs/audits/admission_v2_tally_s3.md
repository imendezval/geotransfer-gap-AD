# Admission v2 tally, Session 3 update: first prospective inD batches

**Scope.** Protocol `geotransfer_admission_v2` (unchanged, `docs/audits/admission_protocol_v2.json`). This updates [the Session 2 tally](admission_v2_tally.md) with the first prospective v2 runs: step 2 (the 19 Ped A rows) and step 3 (a new L1 inD batch). Source for every number: `runs/session_3/tally_v2.json` and `runs/session_3/ledger_v2.jsonl` (built 2026-12-03 with 17 human reviews: 16 accept, 1 reject), and the batch summaries named below. German-200 v1 files are frozen and unchanged (`check_frozen.sh`: FROZEN OK). exiD and rounD are still supply only (see "Not run").

## Headline

| Arm | Counted (of 100) | Awaiting human review | Gap to 100 |
| --- | --- | --- | --- |
| Interactive100 | 8 | 117 | 92 |
| Random100 | 8 | 111 | 92 |

Awaiting rows are not admitted. At the accept rate observed so far (0.941 [0.812, 1.000], n 17), the awaiting rows would close both gaps from inD alone; that is a projection, not a count.

## inD status by arm (all 410 inD rows)

| Arm | counted | awaiting_human_review | human_rejected | rejected_log_replay | rejected_physical | rejected_geometry | Total |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Interactive100 | 8 | 117 | 1 | 14 | 62 | 8 | 210 |
| Random100 | 8 | 111 | 0 | 18 | 58 | 5 | 200 |

`gate_not_run` and `independence_excluded` are 0 in both arms. Independence levels of the selected pool: L3 113, L2 106, L1 25.

## Step 2: the 19 Ped A rows (`runs/ind_v2_batches/s3_step2_ped_a`)

All 19 v1 primaries that pedestrian option A moved out of physical rejection were re-converted and gated with the v2 runner. All 19 reach human review: log_replay 1 pass and 18 review_pending; reactive_smart 1 pass, 14 review_pending and 4 fail. They replace their retrospective `gate_not_run` rows in the ledger (same candidate ids).

## Step 3: new inD batch at L1 (`runs/ind_v2_batches/s3_step3_l1`)

Queue `runs/session_3/step3/queue.json` (`tools/build_ind_v2_queue.py`): the first 110 Interactive and 100 Random rows of the frozen D3 reservoir order, selected greedily at independence L1 against the 222 German-200 v1 reservations (L1 selectable: 527 Interactive, 2,187 Random, the same as the Session 2 supply check). All 110 Interactive rows come from the off-stride task stage.

| Arm | Rows | Physical rejection | Geometry rejection | Gated | log_replay pass / review_pending / fail | reactive_smart pass | To human review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Interactive100 | 110 | 33 | 5 | 72 | 20 / 40 / 12 | 11 | 60 |
| Random100 | 100 | 29 | 0 | 71 | 28 / 35 / 8 | 21 | 63 |

Physical rejection reasons (a row can carry several): Interactive rejected_near_ego 6, source_ego_box_boundary_contact 9, unreviewable_source_box_overlap 21; Random 6, 7 and 24. No transient errors.

## Rates (recording-cluster bootstrap, B = 2000, seed 20261202)

| Rate | Estimate [95% CI], n |
| --- | --- |
| (a) log_replay pass or review_pending among gated, all inD | 0.884 [0.838, 0.923], n 277 |
| (b) human accept among reviewed | 0.941 [0.812, 1.000], n 17 |
| (c) countable if accepted, Interactive100 | 0.600 [0.523, 0.684], n 210 |
| (c) countable if accepted, Random100 | 0.595 [0.487, 0.700], n 200 |

Rate (b) still rests on 17 reviews, nearly all of clean (log_replay pass) scenes; review_pending scenes may be accepted less often.

## Step 5: rounD B1 under v2 (`runs/levelx_v2_batches/s3_step5_round_b1`)

The v2 admission check was made dataset-aware first (`src/geotransfer_gap/scene_source.py`; inD gate checks and tiers are identical before and after on 6 re-gated scenes). The 12 frozen B1 primaries were re-converted with `levelx_pipeline_v1`; all 12 binaries are byte-identical to the frozen B1 conversions.

| Family | Rows | To human review (log_replay pass) | log_replay fail | Physical rejection |
| --- | --- | --- | --- | --- |
| site0_mapped_control | 4 | 3 | 1 (births_and_exits) | 0 |
| mapped_entry | 5 | 3 | 1 (expert_counterfactual_lifecycle) | 1 |
| mapped_circulation | 1 | 1 | 0 | 0 |
| mapped_exit | 1 | 0 | 0 | 1 |
| vru_crosswalk_transit_copresence | 1 | 1 | 0 | 0 |

Both physical rejections are `source_ego_box_boundary_contact`. reactive_smart passes 1 of 12. Arm rule `round_arm_rule_v1` (Iñigo, 2026-12-03, option A): rows with a named interaction (entry, exit, circulation, crosswalk) are Interactive100; the site-0 control rows count toward neither arm; a future rounD Random100 uses a task-agnostic draw. Under it, 5 of the 8 rows awaiting review are Interactive100 and 3 control rows are uncounted.

## Step 4: exiD v2 pilot (`runs/levelx_v2_batches/s3_step4_exid_pilot`)

24 Interactive100 rows from the v6 census (`tools/select_exid_pilot_v2.py`: 12 following, 4 lane change, 4 entry, 4 exit; seeded, L1) and 8 task-agnostic Random100 rows (`tools/select_exid_random_v2.py`, Iñigo's option A: SHA-ranked vehicle units out of 66,940, census source gates without a task family, L1; the first 8 units examined gave 8 rows, from sites 1 and 4). Goal profile `highway_v1` is recorded on every row for planner runs; admission does not use it.

| Arm | Rows | To human review (log_replay pass) | log_replay fail | Physical / geometry rejection |
| --- | --- | --- | --- | --- |
| Interactive100 | 24 | 23 | 1 (lane change; expert_counterfactual_lifecycle) | 0 / 0 |
| Random100 | 8 | 7 | 1 (expert_counterfactual_lifecycle) | 0 / 0 |

reactive_smart passes 5 of 32. The exiD log-replay yield (30/32) is much higher than inD's; exiD has no pedestrians and few overlapping boxes, which removes the main inD rejection causes. It rests on 32 scenes from 7 sites.

## Totals with exiD and rounD (ledger `runs/session_3/ledger_v2.jsonl`)

| Arm | Counted | Awaiting human review (inD + exiD) | Gap to 100 |
| --- | --- | --- | --- |
| Interactive100 | 8 | 117 + 23 + 5 rounD = 145 | 92 |
| Random100 | 8 | 111 + 7 = 118 | 92 |

Plus 3 rounD control rows awaiting review with no arm (not counted).

## Not run (remaining)

- Planner runs with the `highway_v1` goal profile on exiD.
- A rounD Random100 batch (task-agnostic draw) has not been selected.
