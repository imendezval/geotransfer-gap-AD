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

## Not run

- **exiD pilot (step 4)** and **rounD B1 (step 5)**: blocked. The v2 gate's validation tools are inD-specific (they look for `ind_*.json`, read the inD source folder and look up maps the inD way). rounD B1 scene 1 converts byte-identically with `levelx_pipeline_v1`, then the gate stops at the scene contract. The 24 exiD Interactive pilot rows are frozen (`runs/session_3/step4/pilot_interactive.json`, `tools/select_exid_pilot_v2.py`); the 8 Random rows (task-agnostic definition, option A) are not selected yet.
