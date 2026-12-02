# Session 2 progress: v2 admission rules and the 100 + 100 re-tally

Plan: `docs/plans/orchestration/session_2_plan.md`. Rules: `docs/plans/orchestration/orchestrator_rules.md`.
Branch: `session/s2-admission-v2`, created 2026-12-02 from `session/s1-exid-v5-review-sheet` at `ac5125c` (already contains `docs/orchestration-plans` e2dfb66).
Session effort: high (checked with get_session).

## Baseline (2026-12-02, ~18:05 UTC)
- `check_frozen.sh`: FROZEN OK.
- Tests: 845 passed, 1 skipped, 12 subtests (Session 1 end count).
- `geotransfer doctor`: no missing paths.
- Required inputs present: `primary_candidate_index.json` (200 rows), `runs/session_1/exid_v5/` and `exid_v6/`, `configs/reviews_human_v1/` (16 files: 12 committed by Session 1, 4 new uncommitted).
- Baseline run by the orchestrator directly (four commands) instead of a Haiku subagent, to save a cold start.

## Milestones
| Milestone | State | Commit | Notes |
| --- | --- | --- | --- |
| M1 protocol | accepted | c057a95 | Protocol SHA 0fb5f577…db948. reactive_smart = v1 technical gate exactly (excludes the two v2 counterfactual checks; implication rule checked empirically). review_pending also needs the review file missing and every overlap pair reviewable (v1 flag or Ped A review_imputed_vru). Ped A precedence rejected_near_ego > review_imputed_vru > imputed_box_contact. |
| M2 tiers | accepted | c8cba16 | `admit_scene.py --protocol v2` (implies hybrid_startup; runs Ped A physical audit; writes `admission_v2.json`; exit 0 iff log_replay pass), pure logic `admission_tiers_v2.py` reading the protocol JSON, `tools/rejudge_admission_v2.py`. Re-judge of 200 (`runs/session_2/rejudge/summary.json`): reactive 39 pass (= v1 technical passes, asserted) / 40 review_pending (= 40 review_blocked) / 36 fail / 85 not_run; log_replay 48 pass / 55 review_pending / 12 fail / 85 not_run. 36 tech rejections → 9 pass, 15 review_pending, 12 fail (births_and_exits+refresh_commands 7, all validate_spawn.py; expert counterfactual 5). 0 implication violations. One correction round: wire Ped A into the prospective gate; all-imputed_box_contact pairs satisfy the review checks. Prospective gate with refresh not exercised end to end. 915 passed, 1 skipped (subagent). |
| M3 Ped A | accepted | 83704b5 | v2 path `--protocol v2` writes `physical_source_audit_v2.json`; v1 output byte-identical (test). Dry run (`runs/session_2/ped_a_dryrun/summary.json`): 0 v1-reason mismatches; 77 physical rejections → 58 rejected / 18 review / 1 clear (logged only). 24 rows had only imputed-pedestrian blockers: 18 review, 1 clear, 5 rejected_near_ego (the assessment's 19 = 18 + 1). Centre inside the car in 22/73 VRU–vehicle non-reviewable pairs (matches the assessment). Gap-None pairs: 0. 40 blocked and 39 awaiting rows unchanged. 3 geometry rejections also change physical class (geometry still rejects them). Side effect: `audit_physical_source.py` is hashed into scene contracts (`scene_contract.py`) and evaluation code identity (`evaluation/episode.py`), so its new SHA differs from v1 evidence; same for `admit_scene.py` after M2. Retrospective re-judge reads saved files, so unaffected. 860 passed, 1 skipped (subagent). |
| M4 independence | accepted | 7e53b7b | `select_independent(rows, min_level, reserved)`, `scene_log`, `cluster_bootstrap`. Input field for context is `moving_track_ids` (not `moving_context_track_ids` as briefed). Supply on frozen D3 inputs with the 222 v1 reservations pre-selected (`runs/session_2/independence_supply.json`): L3 111 Interactive / 272 Random, same identity set as the D3 witness; L2 385 / 884; L1 527 / 2,187 (greedy, order-dependent). Reservation rows extracted read-only by running replay_d3.py lines 1–87 (`runs/session_2/independence_supply_extract_baseline.py`). 877 passed, 1 skipped (subagent). |
| M5 ledger and tally | accepted | 8fe0524 (ledger), 97aa813 (doc `docs/audits/admission_v2_tally.md`, one correction round on appendix notes) | `tools/build_ledger_v2.py` (needs GEOTRANSFER_PROJECT) → `runs/session_2/ledger_v2.jsonl` (inD 200, exiD 20,616, rounD 72) and `tally_v2.json` (every number with its query). At 18:19 UTC, 17 human reviews (16 accept, 1 reject): counted 8 Interactive + 8 Random (all retrospective, all L3); awaiting 43 + 43 (62 on the sheet, 24 new under v2); gate_not_run 19 (Ped A movers); rejected log replay 12, physical 58, geometry 8. Rates per arm I/R: log_replay ok among gated 0.963/0.836; accept 0.889/1.0 (n 9/8); countable yield 0.52/0.51 vs v1 0.41/0.38. Supply/projections labelled crude. Anchors/fallbacks not reserved in the inD independence pass (follow-up). |
| M6 wrap-up | done | 578a0d7 + this commit | 17 human review files committed (hashes match the tally snapshot). Full suite 930 passed, 1 skipped, 12 subtests. FROZEN OK. Branch pushed (Iñigo via coordinator: push at the end, no PR). |

## Decisions made on Iñigo's behalf
- **Log-replay counterfactual = the Expert mode only.** v1's `counterfactual_lifecycle` needs both Expert and IDM modes and is diagnostic-only under `hybrid_startup`. IDM is not log replay, and on the 115 gated v1 rows the Expert mode of `counterfactual_probe.json` agrees with the Expert mode of `counterfactual_hybrid_probe.json` in every row (5 fail both, 110 pass both). Using `counterfactual_lifecycle` would break "reactive pass ⇒ log-replay pass" on 1 awaiting row whose IDM mode fails. So v2 adds `expert_counterfactual_lifecycle` (same currency fields, `modes.expert.lifecycle_passed`).
- **Tier value `review_pending`.** The 40 review-blocked rows fail v1's technical gate only on `exists:physical_overlap_review.json` and `source_box_overlaps_resolved` (checked on saved gates). v2 tier values are `pass | review_pending | fail | not_run`; `review_pending` means every other check of the tier passes and only those two review checks fail. A human `accept` resolves them in the ledger. This extends the plan's enum without changing any count of `pass`.
- **refresh_commands under log replay.** Prospective v2 runs record refresh errors per full command, and log replay ignores errors from hybrid-only commands. Retrospective re-judges cannot attribute v1 errors (keys are script names shared by Expert and hybrid runs), so the v1 value is kept (conservative).
- **exiD supply = v6 census** (`runs/session_1/exid_v6`), which supersedes v5 for entry/exit and is identical to v5 for the other families.

## In flight
- Nothing. Reviews keep arriving: re-run `GEOTRANSFER_PROJECT=$PWD .venv/bin/python tools/build_ledger_v2.py` to refresh the ledger and tally JSON (the doc is a snapshot at 18:19 UTC, 17 reviews).
- Push: coordinator relayed Iñigo's instruction "commit as you go; push only at the end", so the push/PR question is already answered (push at end, no PR).
- Session 1's thread committed two S1.M8 notes (c1df886, a94d14a, session_1_progress.md only) onto this branch at ~18:03 UTC because it shares the checkout. Harmless; follow-ups noted for the final report (window cut-off before ego passes; proximity-only interaction evidence, no conflict-ahead test).
- Iñigo is editing reviews live: `configs/reviews_human_v1/Interactive100-9-67546a09c0ca.json` changed at ~18:10 UTC (not by this session).

## Next step
- Iñigo: approve the next-batch proposal in `docs/audits/admission_v2_tally.md`; finish the 62 sheet reviews; the 24 new awaiting rows need adding to the review sheet.

## Follow-ups (not done)
- Add the 24 v2-only awaiting inD rows to the review sheet.
- Prospective `--protocol v2` gate not yet exercised end to end with refresh (unit and --no-refresh tests only).
- Batch runner source screen (`run_german_200_batch.py`) still uses v1 physical reasons; a v2 batch needs Ped A there too.
- Editing `audit_physical_source.py` and `admit_scene.py` changes the code hashes in scene contracts and evaluation code identity, so re-running the v1 gate on old folders without refresh reports stale contracts.
- inD independence pass does not reserve the 16 anchors or 6 retained fallbacks.
- From Iñigo's reviews (Session 1 notes): windows cut off before ego passes the conflict; interaction evidence is proximity-only (no conflict-ahead test). Candidates for a v3 rule.

## Test count
- 845 passed, 1 skipped, 12 subtests (baseline). End: 930 passed, 1 skipped, 12 subtests (orchestrator run).
