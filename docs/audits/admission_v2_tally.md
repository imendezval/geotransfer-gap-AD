# Admission v2 tally: progress toward 100 + 100

**Scope.** Protocol `geotransfer_admission_v2`: rules in [the protocol doc](../plans/step_2/2_admission_protocol_v2.md), machine-readable twin [`admission_protocol_v2.json`](admission_protocol_v2.json). Run time (`generated_utc`): 2026-12-02T18:19:32Z. Human review files used: 17 (16 `accept`, 1 `reject`; `reviews_used` in `runs/session_2/tally_v2.json`). The German-200 v1 files are frozen and unchanged. All 200 inD rows are retrospective re-judgements of saved v1 evidence. exiD (20616 rows) and rounD (72 rows) are supply only; nothing has been run on them. Prospective rows: 0. Source for every number is `runs/session_2/tally_v2.json` unless the text names another file; see the appendix.

## Headline

| Arm | Prospective counted (of 100) | Retrospective counted (of 100) | Gap to 100 |
| --- | --- | --- | --- |
| Interactive100 | 0 | 8 | 92 |
| Random100 | 0 | 8 | 92 |

A scene counts only with a human `accept` in `configs/reviews_human_v1/`. Rows awaiting human review are not admitted: 86 inD rows (43 per arm) are in that state and are not in the counts above.

## Status by dataset and arm

| Dataset | Arm | counted | awaiting_human_review | human_rejected | independence_excluded | gate_not_run | rejected_log_replay | rejected_physical | rejected_geometry | not_run | Total | reactive_smart pass |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| inD | Interactive100 | 8 | 43 | 1 | 0 | 14 | 2 | 29 | 3 | 0 | 100 | 13 |
| inD | Random100 | 8 | 43 | 0 | 0 | 5 | 10 | 29 | 5 | 0 | 100 | 26 |
| inD | total | 16 | 86 | 1 | 0 | 19 | 12 | 58 | 8 | 0 | 200 | 39 |
| exiD | none yet | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 20616 | 20616 | not run |
| rounD | none yet | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 72 | 72 | not run |

The inD total of 200 is 16 counted + 1 human_rejected + 86 awaiting + 19 gate_not_run + 12 rejected_log_replay + 58 rejected_physical + 8 rejected_geometry. Grand total 20888 equals the ledger row count.

**Rejection reasons** (`reasons.*`; a row can carry several physical reasons, so reason counts can exceed row counts):

| Reason family | Interactive100 | Random100 |
| --- | --- | --- |
| Physical (29 rows each) | rejected_near_ego 5; source_ego_box_boundary_contact 10; unreviewable_source_box_overlap 17 | rejected_near_ego 4; source_ego_box_boundary_contact 12; unreviewable_source_box_overlap 17 |
| Log-replay failing checks (2 / 10 rows) | births_and_exits 1; exists:physical_overlap_review.json 1; expert_counterfactual_lifecycle 1; refresh_commands 1; source_box_overlaps_resolved 1 | births_and_exits 6; exists:physical_overlap_review.json 3; expert_counterfactual_lifecycle 4; refresh_commands 6; source_box_overlaps_resolved 3 |
| Geometry (3 / 5 rows) | occupied_start_to_occupied_goal_unreachable 3 | occupied_start_to_occupied_goal_unreachable 5 |

`gate_not_run` means rows that Ped A moved out of physical rejection (19 in total in the Ped A dry run: 18 to review, 1 to clear) but which never had a gate run.

## What v2 changed versus v1

**Re-judge of the 200 v1 rows** (`runs/session_2/rejudge/summary.json`):

| Item | Count | Key |
| --- | --- | --- |
| reactive_smart pass (equals v1 technical admitted; same identities) | 39 | `reactive_smart_pass_count`, `reactive_smart_pass_equals_v1_technical_admitted` = true |
| reactive_smart review_pending (equals review_blocked) | 40 | `reactive_smart_review_pending_count` |
| reactive_smart fail | 36 | `tier_counts.reactive_smart.fail` |
| log_replay pass / review_pending / fail / not_run | 48 / 55 / 12 / 85 | `tier_counts.log_replay` |

The 36 v1 technical rejections split into log_replay pass 9, review_pending 15 and fail 12. Failing checks across the 36: `exists:physical_overlap_review.json` 19, `source_box_overlaps_resolved` 19, `births_and_exits` 7, `refresh_commands` 7, `expert_counterfactual_lifecycle` 5.

**Ped A dry run** (`runs/session_2/ped_a_dryrun/summary.json`):

| Item | Count | Key |
| --- | --- | --- |
| 77 v1 physical rejections: still rejected / review / clear | 58 / 18 / 1 | `source_physical_rejection_77.v2_status` |
| Still-rejected reasons (single or combined) | source_ego_box_boundary_contact 18; rejected_near_ego 6; unreviewable_source_box_overlap 28; combinations 2 + 3 + 1 | `source_physical_rejection_77.still_rejected_reasons` |
| 24 rows whose only blockers are imputed-pedestrian: rejected / review / clear | 5 / 18 / 1 | `only_blocker_imputed_pedestrian.v2_status` |
| Centre-inside cross-check, 77 rows: VRU-vehicle pairs / centre inside (all imputed) | 73 / 22 | `vru_vehicle_pairs_not_v1_reviewable.in_77_rows` |
| Same check, all 200 rows | 75 / 23 | `vru_vehicle_pairs_not_v1_reviewable.all_200_rows` |

One sentence each: Ped A moves 19 of the 77 physical rejections out of rejection (18 to review, 1 to clear), and the 58 others stay rejected. Of the 24 rows blocked only by imputed pedestrians, 19 leave physical rejection and 5 stay rejected. Of the 73 VRU-vehicle pairs in the 77 rows, 22 have the centre inside the vehicle box, which matches the imputed-centre count.

## Independence

Counted corpus and counted + awaiting, by independence level (`independence.*`):

| Set | L1 | L2 | L3 | Key |
| --- | --- | --- | --- | --- |
| counted (16) | 0 | 0 | 16 | `independence.counted_corpus_levels` |
| counted + awaiting (102) | 0 | 0 | 102 | `independence.counted_plus_awaiting_levels` |

The ledger holds 121 rows with an independence field (102 + 19 gate_not_run), all L3 (`independence.selected_pool_levels_in_ledger`). Nothing is `independence_excluded` now (0 per arm), because the v1 D3 rule already made the primaries independent. That status can still change as awaiting rows are rejected.

Supply on the frozen inD reservoir (`runs/session_2/independence_supply.json`, greedy witnesses at each rule, not maximum independent sets):

| Setting | Level | Interactive100 | Random100 |
| --- | --- | --- | --- |
| With 222 reservations (D3 setting) | L1 | 527 | 2187 |
| | L2 | 385 | 884 |
| | L3 | 111 | 272 |
| No reservations (reference) | L1 | 655 | 2265 |
| | L2 | 533 | 952 |
| | L3 | 285 | 310 |

L3 with reservations reproduces the v1 cap of 111 (Interactive100) and 272 (Random100) exactly (`l3_with_reservations_gap_vs_v1_cap` = 0 for both arms). The 33 recordings are the same in every setting.

## Rates

Recording-cluster bootstrap, 95% percentile intervals, B = 2000, seed 20261202. Each cell is estimate [95% CI], n (recording clusters).

| Rate | Interactive100 | Random100 | All inD |
| --- | --- | --- | --- |
| (a) log_replay pass or review_pending, among gated rows (`rate_a`) | 0.963 [0.913, 1.000], n 54 (17) | 0.836 [0.727, 0.931], n 61 (30) | 0.896 [0.827, 0.947], n 115 (31) |
| (b) human accept, among reviewed rows (`rate_b`) | 0.889 [0.700, 1.000], n 9 (7) | 1.000 [1.000, 1.000], n 8 (8) | 0.941 [0.812, 1.000], n 17 (11) |
| (c1) countable if accepted, all rows: counted, awaiting, human_rejected, independence_excluded (`rate_c`) | 0.520 [0.424, 0.629], n 100 (21) | 0.510 [0.376, 0.643], n 100 (33) | 0.515 [0.413, 0.620], n 200 (33) |
| (c2) counted or awaiting only; drops human_rejected (`rate_c_literal`) | 0.510 [0.414, 0.612], n 100 (21) | 0.510 [0.376, 0.643], n 100 (33) | 0.510 [0.410, 0.614], n 200 (33) |
| (d) v1 comparison: v1 status awaiting_human_review or review_blocked (`rate_d`) | 0.410 [0.317, 0.514], n 100 (21) | 0.380 [0.250, 0.519], n 100 (33) | 0.395 [0.296, 0.503], n 200 (33) |

Notes: (b) rests on 17 reviews (16 accept, 1 reject), so its intervals are wide. (c1) is the variant used in the projection in the next section; (c2) is the literal reading. (d) is the v1 pass-or-review-blocked share; the v1 technical passes alone were 13 (Interactive100) and 26 (Random100).

## Gap and supply (projection)

> This section is a projection, not a plan. The interval product is crude: it multiplies the interval ends of the two rates and is not a joint interval. Applying inD yields to exiD and rounD is an assumption, because neither dataset has gate evidence yet.

Gap to 100 per arm: 92 (Interactive100) and 92 (Random100).

**Supply**

| Dataset | Supply | Count | Key |
| --- | --- | --- | --- |
| inD Interactive100 | L1 net of 222 reservations | 527 | `supply.inD.L1_net_of_reservations.Interactive100` |
| inD Random100 | L1 net of 222 reservations | 2187 | `supply.inD.L1_net_of_reservations.Random100` |
| exiD pool | all rows | 20616 | `supply.exiD.pool_total` |
| exiD pool by family | longitudinal_following 13667; exit 2929; entry_merge 2512; lane_change_interaction 1508 | 20616 | `supply.exiD.pool_by_family` |
| exiD L1-selectable by family | longitudinal_following 9317; exit 2863; entry_merge 1639; lane_change_interaction 1195 | 15014 | `supply.exiD.L1_selectable_by_family`, `supply.exiD.L1_selectable_in_pool_order` |
| rounD primaries by family | site0_mapped_control 12; mapped_entry 7; mapped_circulation 2; mapped_exit 2; vru_crosswalk_transit_copresence 1 | 24 | `supply.rounD.primaries_by_family` |
| rounD reserves by family | site0_mapped_control 28; mapped_circulation 15; mapped_exit 4; mapped_entry 1 | 48 | `supply.rounD.reserves_by_family` |
| rounD total (all L1-selectable) | primaries + reserves | 72 | `supply.rounD.total` |

**Projected counted scenes** (supply x rate_c x rate_b; projected scenes are on top of the counted rows):

| Scope | Supply | Point | Low | High | Key |
| --- | --- | --- | --- | --- | --- |
| inD Interactive100 | 527 | 243.6 | 156.2 | 331.3 | `projection.inD.Interactive100` |
| inD Random100 | 2187 | 1115.4 | 822.8 | 1406.0 | `projection.inD.Random100` |
| inD Interactive100, literal (100 subtracted again) | 427 | 197.4 | 126.6 | 268.4 | `projection.inD_literal.Interactive100` |
| inD Random100, literal (100 subtracted again) | 2087 | 1064.4 | 785.2 | 1341.7 | `projection.inD_literal.Random100` |
| exiD pool, assumed inD rates | 15014 | 7277.4 | 5039.6 | 9312.6 | `projection.exiD_assumed_pooled_inD_rates` |
| rounD, assumed inD rates | 72 | 34.9 | 24.2 | 44.7 | `projection.rounD_assumed_pooled_inD_rates` |

The inD projection rests on rate (b) with n = 9 for Interactive100, so its interval is the least reliable part. Projected values are rounded to one decimal here; full values are in the appendix.

## Next batch proposal (not started)

Not started; for Iñigo to approve.
1. **Finish the inD reviews first (no compute).** 86 inD rows await only a human review. 62 are already on the review sheet; 24 are new under v2 (9 v1 technical rejections that pass log replay, 15 that are log-replay review-pending) and need adding to the sheet. At the observed accept rate this is the cheapest route to roughly half of each arm.
2. **Gate the 19 inD rows that Ped A moved out of physical rejection** with `geotransfer validate technical --protocol v2` (18 go to review, 1 is logged only). Small batch, about 19 gate runs.
3. **New inD v2 batch from the L1 reservoir** to close the remaining gap: about 110 Interactive and 100 Random primaries in seeded order, independence L1, sized from yield (c) and accept rate (b) after steps 1 and 2 update them.
4. **exiD v2 pilot, 24 scenes** (12 longitudinal_following, 4 lane_change_interaction, 4 entry_merge, 4 exit) with the `highway_v1` goal profile, to measure an exiD yield before sizing exiD batches. exiD rows have no arm yet; a Random100 definition for exiD is needed first.
5. **rounD B1 (12 frozen primaries)** under v2, to measure a rounD yield.

## Appendix: queries

Names with a `tally_v2.json` query are listed with that query. Numbers from the other three files give the file and JSON key path instead. Dict-valued entries give the whole dict as the value.

| Name | Value | Query (tally_v2.json) or source |
| --- | --- | --- |
| counted.prospective.Interactive100 | 0 | `sum(r['counted'] and r['arm']=='Interactive100' and not r['retrospective'] for r in rows)` |
| counted.prospective.Random100 | 0 | `sum(r['counted'] and r['arm']=='Random100' and not r['retrospective'] for r in rows)` |
| counted.retrospective.Interactive100 | 8 | `sum(r['counted'] and r['arm']=='Interactive100' and r['retrospective'] for r in rows)` |
| counted.retrospective.Random100 | 8 | `sum(r['counted'] and r['arm']=='Random100' and r['retrospective'] for r in rows)` |
| gap.Interactive100 | 92 | `100 - sum(r['counted'] and r['arm']=='Interactive100' for r in rows)` |
| gap.Random100 | 92 | `100 - sum(r['counted'] and r['arm']=='Random100' for r in rows)` |
| status.inD.Interactive100 | awaiting 43, counted 8, gate_not_run 14, human_rejected 1, rejected_geometry 3, rejected_log_replay 2, rejected_physical 29 | `dict(Counter(r['v2_status'] for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'))` |
| status.inD.Random100 | awaiting 43, counted 8, gate_not_run 5, rejected_geometry 5, rejected_log_replay 10, rejected_physical 29 | `dict(Counter(r['v2_status'] for r in rows if r['dataset']=='inD' and r['arm']=='Random100'))` |
| status.exiD | not_run 20616 | `dict(Counter(r['v2_status'] for r in rows if r['dataset']=='exiD'))` |
| status.rounD | not_run 72 | `dict(Counter(r['v2_status'] for r in rows if r['dataset']=='rounD'))` |
| rows.by_dataset | exiD 20616, inD 200, rounD 72 | `dict(Counter(r['dataset'] for r in rows))` |
| reactive_smart_pass.inD.Interactive100 | 13 | `sum(r['tiers']['reactive_smart']=='pass' for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100')` |
| reactive_smart_pass.inD.Random100 | 26 | `sum(r['tiers']['reactive_smart']=='pass' for r in rows if r['dataset']=='inD' and r['arm']=='Random100')` |
| reasons.physical.inD.Interactive100 | rejected_near_ego 5, source_ego_box_boundary_contact 10, unreviewable_source_box_overlap 17 | `dict(Counter(x for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['v2_status']=='rejected_physical' for x in r['physical_blocking_reasons']))` |
| reasons.physical.inD.Random100 | rejected_near_ego 4, source_ego_box_boundary_contact 12, unreviewable_source_box_overlap 17 | `dict(Counter(x for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['v2_status']=='rejected_physical' for x in r['physical_blocking_reasons']))` |
| reasons.log_replay_failing_checks.inD.Interactive100 | births_and_exits 1, exists:physical_overlap_review.json 1, expert_counterfactual_lifecycle 1, refresh_commands 1, source_box_overlaps_resolved 1 | `dict(Counter(x for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['v2_status']=='rejected_log_replay' for x in r['log_replay_failing_checks']))` |
| reasons.log_replay_failing_checks.inD.Random100 | births_and_exits 6, exists:physical_overlap_review.json 3, expert_counterfactual_lifecycle 4, refresh_commands 6, source_box_overlaps_resolved 3 | `dict(Counter(x for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['v2_status']=='rejected_log_replay' for x in r['log_replay_failing_checks']))` |
| reasons.geometry.inD.Interactive100 | occupied_start_to_occupied_goal_unreachable 3 | `dict(Counter(x for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['v2_status']=='rejected_geometry' for x in r['geometry_reasons']))` |
| reasons.geometry.inD.Random100 | occupied_start_to_occupied_goal_unreachable 5 | `dict(Counter(x for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['v2_status']=='rejected_geometry' for x in r['geometry_reasons']))` |
| independence.counted_corpus_levels | L3 16 | `dict(Counter(e['level'] for e in scene_log([r for r in rows if r['counted']])))` |
| independence.counted_plus_awaiting_levels | L3 102 | `dict(Counter(e['level'] for e in scene_log([r for r in rows if r['v2_status'] in ('counted','awaiting_human_review')])))` |
| independence.selected_pool_levels_in_ledger | L3 121 | `dict(Counter(r['independence']['level'] for r in rows if r['independence'] is not None))` |
| tier_counts / reactive_smart pass, review, fail (200 v1 rows) | 39 / 40 / 36 | `runs/session_2/rejudge/summary.json`: `reactive_smart_pass_count`, `reactive_smart_review_pending_count`, `tier_counts.reactive_smart.fail` |
| tier_counts.log_replay (200 v1 rows) | pass 48, review_pending 55, fail 12, not_run 85 | `runs/session_2/rejudge/summary.json`: `tier_counts.log_replay` |
| technical_rejection (36 rows) | rows 36; log_replay pass 9, review_pending 15, fail 12 | `runs/session_2/rejudge/summary.json`: `technical_rejection.rows`, `technical_rejection.log_replay` |
| technical_rejection.failing_check_counts | overlap-review file 19, source_box_overlaps_resolved 19, births_and_exits 7, refresh_commands 7, expert_counterfactual_lifecycle 5 | `runs/session_2/rejudge/summary.json`: `technical_rejection.failing_check_counts` |
| source_physical_rejection_77.v2_status | rejected 58, review 18, clear 1 | `runs/session_2/ped_a_dryrun/summary.json`: `source_physical_rejection_77.v2_status` |
| source_physical_rejection_77.still_rejected_reasons | source_ego_box_boundary_contact 18; rejected_near_ego 6; unreviewable_source_box_overlap 28; combinations 2 + 3 + 1 | `runs/session_2/ped_a_dryrun/summary.json`: `source_physical_rejection_77.still_rejected_reasons` |
| only_blocker_imputed_pedestrian.v2_status | rejected 5, review 18, clear 1 | `runs/session_2/ped_a_dryrun/summary.json`: `only_blocker_imputed_pedestrian.v2_status` |
| vru_vehicle_pairs_not_v1_reviewable.in_77_rows | pairs 73, centre_inside 22 | `runs/session_2/ped_a_dryrun/summary.json`: `vru_vehicle_pairs_not_v1_reviewable.in_77_rows` |
| vru_vehicle_pairs_not_v1_reviewable.all_200_rows | pairs 75, centre_inside 23 | `runs/session_2/ped_a_dryrun/summary.json`: `vru_vehicle_pairs_not_v1_reviewable.all_200_rows` |
| v1_to_v2_by_primary_status (all groups) | see Ped A file | `runs/session_2/ped_a_dryrun/summary.json`: `v1_to_v2_by_primary_status` |
| with_222_reservations L1 / L2 / L3 by_arm | L1 527 / 2187; L2 385 / 884; L3 111 / 272 (Interactive100 / Random100) | `runs/session_2/independence_supply.json`: `counts.with_222_reservations.{L1,L2,L3}.by_arm` |
| no_reservations L1 / L2 / L3 by_arm | L1 655 / 2265; L2 533 / 952; L3 285 / 310 | `runs/session_2/independence_supply.json`: `counts.no_reservations.{L1,L2,L3}.by_arm` |
| l3_with_reservations_gap_vs_v1_cap | Interactive100 0, Random100 0 | `runs/session_2/independence_supply.json`: `l3_with_reservations_gap_vs_v1_cap` |
| v1_cap | Interactive100 111, Random100 272 | `runs/session_2/independence_supply.json`: `v1_cap` |
| rate_a.log_replay_ok_among_gated.Interactive100 | est 0.963, CI [0.913, 1.000], n 54, clusters 17 | `boot([int(r['tiers']['log_replay'] in ('pass','review_pending')) for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['tiers']['log_replay']!='not_run'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['tiers']['log_replay']!='not_run'])` |
| rate_a.log_replay_ok_among_gated.Random100 | est 0.836, CI [0.727, 0.931], n 61, clusters 30 | `boot([int(r['tiers']['log_replay'] in ('pass','review_pending')) for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['tiers']['log_replay']!='not_run'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['tiers']['log_replay']!='not_run'])` |
| rate_a.log_replay_ok_among_gated.all | est 0.896, CI [0.827, 0.947], n 115, clusters 31 | `boot([int(r['tiers']['log_replay'] in ('pass','review_pending')) for r in rows if r['dataset']=='inD' and r['tiers']['log_replay']!='not_run'], [r['recording'] for r in rows if r['dataset']=='inD' and r['tiers']['log_replay']!='not_run'])` |
| rate_b.human_accept_among_reviewed.Interactive100 | est 0.889, CI [0.700, 1.000], n 9, clusters 7 | `boot([int(r['human_review']['decision']=='accept') for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['human_review'] is not None], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100' and r['human_review'] is not None])` |
| rate_b.human_accept_among_reviewed.Random100 | est 1.000, CI [1.000, 1.000], n 8, clusters 8 | `boot([int(r['human_review']['decision']=='accept') for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['human_review'] is not None], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Random100' and r['human_review'] is not None])` |
| rate_b.human_accept_among_reviewed.all | est 0.941, CI [0.812, 1.000], n 17, clusters 11 | `boot([int(r['human_review']['decision']=='accept') for r in rows if r['dataset']=='inD' and r['human_review'] is not None], [r['recording'] for r in rows if r['dataset']=='inD' and r['human_review'] is not None])` |
| rate_c.countable_if_accepted.Interactive100 | est 0.520, CI [0.424, 0.629], n 100, clusters 21 | `boot([int(r['v2_status'] in ('counted', 'awaiting_human_review', 'human_rejected', 'independence_excluded')) for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'])` |
| rate_c.countable_if_accepted.Random100 | est 0.510, CI [0.376, 0.643], n 100, clusters 33 | `boot([int(r['v2_status'] in ('counted', 'awaiting_human_review', 'human_rejected', 'independence_excluded')) for r in rows if r['dataset']=='inD' and r['arm']=='Random100'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Random100'])` |
| rate_c.countable_if_accepted.all | est 0.515, CI [0.413, 0.620], n 200, clusters 33 | `boot([int(r['v2_status'] in ('counted', 'awaiting_human_review', 'human_rejected', 'independence_excluded')) for r in rows if r['dataset']=='inD'], [r['recording'] for r in rows if r['dataset']=='inD'])` |
| rate_c_literal.counted_or_awaiting.Interactive100 | est 0.510, CI [0.414, 0.612], n 100, clusters 21 | `boot([int(r['v2_status'] in ('counted', 'awaiting_human_review')) for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'])` |
| rate_c_literal.counted_or_awaiting.Random100 | est 0.510, CI [0.376, 0.643], n 100, clusters 33 | `boot([int(r['v2_status'] in ('counted', 'awaiting_human_review')) for r in rows if r['dataset']=='inD' and r['arm']=='Random100'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Random100'])` |
| rate_c_literal.counted_or_awaiting.all | est 0.510, CI [0.410, 0.614], n 200, clusters 33 | `boot([int(r['v2_status'] in ('counted', 'awaiting_human_review')) for r in rows if r['dataset']=='inD'], [r['recording'] for r in rows if r['dataset']=='inD'])` |
| rate_d.v1_technical_pass_or_review_blocked.Interactive100 | est 0.410, CI [0.317, 0.514], n 100, clusters 21 | `boot([int(r['v1_primary_status'] in ('awaiting_human_review','review_blocked')) for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Interactive100'])` |
| rate_d.v1_technical_pass_or_review_blocked.Random100 | est 0.380, CI [0.250, 0.519], n 100, clusters 33 | `boot([int(r['v1_primary_status'] in ('awaiting_human_review','review_blocked')) for r in rows if r['dataset']=='inD' and r['arm']=='Random100'], [r['recording'] for r in rows if r['dataset']=='inD' and r['arm']=='Random100'])` |
| rate_d.v1_technical_pass_or_review_blocked.all | est 0.395, CI [0.296, 0.503], n 200, clusters 33 | `boot([int(r['v1_primary_status'] in ('awaiting_human_review','review_blocked')) for r in rows if r['dataset']=='inD'], [r['recording'] for r in rows if r['dataset']=='inD'])` |
| supply.inD.L1_net_of_reservations.Interactive100 | 527 | `SUPPLY['L1_with_222_reservations']['Interactive100']` |
| supply.inD.L1_net_of_reservations.Random100 | 2187 | `SUPPLY['L1_with_222_reservations']['Random100']` |
| supply.inD.L1_literal_minus_100_used.Interactive100 | 427 | `SUPPLY['L1_with_222_reservations']['Interactive100'] - 100` |
| supply.inD.L1_literal_minus_100_used.Random100 | 2087 | `SUPPLY['L1_with_222_reservations']['Random100'] - 100` |
| supply.exiD.pool_total | 20616 | `sum(r['dataset']=='exiD' for r in rows)` |
| supply.exiD.pool_by_family | longitudinal_following 13667, exit 2929, entry_merge 2512, lane_change_interaction 1508 | `dict(Counter(r['family'] for r in rows if r['dataset']=='exiD'))` |
| supply.exiD.L1_selectable_by_family | longitudinal_following 9317, exit 2863, entry_merge 1639, lane_change_interaction 1195 | `dict(Counter(r['family'] for r in select_l1([r for r in rows if r['dataset']=='exiD'])))` |
| supply.exiD.L1_selectable_in_pool_order | 15014 | `len(select_l1([r for r in rows if r['dataset']=='exiD']))` |
| supply.rounD.primaries_by_family | site0_mapped_control 12, mapped_entry 7, mapped_circulation 2, mapped_exit 2, vru_crosswalk_transit_copresence 1 | `dict(Counter(r['family'] for r in rows if r['dataset']=='rounD' and r['supply_role']=='primary_batch'))` |
| supply.rounD.reserves_by_family | site0_mapped_control 28, mapped_circulation 15, mapped_exit 4, mapped_entry 1 | `dict(Counter(r['family'] for r in rows if r['dataset']=='rounD' and r['supply_role']=='independent_reserve'))` |
| supply.rounD.total | 72 | `sum(r['dataset']=='rounD' for r in rows)` |
| supply.rounD.L1_selectable_in_ledger_order | 72 | `len(select_l1([r for r in rows if r['dataset']=='rounD']))` |
| projection.inD.Interactive100 | point 243.591, low 156.239, high 331.266 | `project(N['supply.inD.L1_net_of_reservations.Interactive100'], N['rate_c.countable_if_accepted.Interactive100'], N['rate_b.human_accept_among_reviewed.Interactive100'])` |
| projection.inD.Random100 | point 1115.370, low 822.827, high 1405.967 | `project(N['supply.inD.L1_net_of_reservations.Random100'], N['rate_c.countable_if_accepted.Random100'], N['rate_b.human_accept_among_reviewed.Random100'])` |
| projection.inD_literal.Interactive100 | point 197.369, low 126.592, high 268.407 | `project(N['supply.inD.L1_literal_minus_100_used.Interactive100'], N['rate_c.countable_if_accepted.Interactive100'], N['rate_b.human_accept_among_reviewed.Interactive100'])` |
| projection.inD_literal.Random100 | point 1064.370, low 785.203, high 1341.680 | `project(N['supply.inD.L1_literal_minus_100_used.Random100'], N['rate_c.countable_if_accepted.Random100'], N['rate_b.human_accept_among_reviewed.Random100'])` |
| projection.exiD_assumed_pooled_inD_rates | point 7277.374, low 5039.557, high 9312.567 | `project(N['supply.exiD.L1_selectable_in_pool_order'], N['rate_c.countable_if_accepted.all'], N['rate_b.human_accept_among_reviewed.all'])` |
| projection.rounD_assumed_pooled_inD_rates | point 34.899, low 24.167, high 44.659 | `project(N['supply.rounD.total'], N['rate_c.countable_if_accepted.all'], N['rate_b.human_accept_among_reviewed.all'])` |
| awaiting inD rows by v1 status (ledger, not in tally_v2.json numbers) | review_blocked 38, awaiting_human_review 24, technical_rejection 24 | `collections.Counter(r['v1_primary_status'] for r in rows if r['dataset']=='inD' and r['v2_status']=='awaiting_human_review')` |

**Notes on the source numbers.**

- The Ped A file's `v1_to_v2_by_primary_status.source_geometry_rejection` shows 2 rows still rejected, 4 + 1 review and 1 clear across the 8 geometry rows. This is not a conflict: the ledger applies geometry before physical (status precedence puts `rejected_geometry` first), and the Ped A dry run judges only the physical layer. So 6 of the 8 geometry-rejected rows change physical class but stay `rejected_geometry`. The tally is the status of record.
- The 86 awaiting inD rows split by v1 status as review_blocked 38, awaiting_human_review 24 and technical_rejection 24 (appendix query). The first two (62) are on the Session 1 review sheet; the 24 v1 technical rejections are new under v2 and need adding to the sheet.
- The frozen rounD W5 batch has 24 primaries in two batches of 12 (B1 and B2; `primary_batches.json` field `batch`, and "Result" in `docs/audits/geographic_failure_multidataset_round_w5_source_batch_v1.md`). So "rounD B1 (12 frozen primaries)" is correct.
- The exiD pilot composition (12 / 4 / 4 / 4) and the 110 / 100 inD primary counts are plans, not saved counts.
