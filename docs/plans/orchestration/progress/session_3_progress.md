# Session 3 progress: v2 next batch (steps 2–5 of the admission v2 proposal)

Scope: steps 2–5 of "Next batch proposal" in `docs/audits/admission_v2_tally.md`, plus the fixes asked first (v2 gate end to end, batch runner on the v2 pedestrian rule, 24 new v2 rows on the review sheet). Step 1 (the inD reviews) is Iñigo's, in parallel.
Rules: `docs/plans/orchestration/orchestrator_rules.md`. No separate plan file; this file carries the plan.
Branch: `session/s3-next-batch-v2`, created 2026-12-02 from `session/s2-admission-v2` at `6453d24`.
Output folder: `runs/session_3/` (git-ignored).
Session effort: high (checked with get_session).

## Plan (milestones)
| Id | Milestone | Notes |
| --- | --- | --- |
| M1 | v2 gate smoke test end to end | Fresh conversion + `geotransfer validate technical --protocol v2` with refresh. |
| M2 | Batch runner fully on v2 | Iñigo (21:31 UTC): "fix also the batch pedestrian rule of the old runner properly so that nothing is left behind or breaks because of old + past conventions". |
| M3 | Review sheet: the 24 new v2 rows | Appended after the existing 79 so scene numbers don't move. |
| M4 | Step 2: gate the 19 Ped A rows | v2 runner on a 19-row queue. |
| M5 | Ledger ingests prospective v2 batches | Needed to tally steps 2–5. |
| M6 | Step 3: new inD v2 batch from L1 reservoir | ~110 Interactive + ~100 Random, seeded order, sized from updated yields. |
| M7 | Step 4: exiD v2 pilot | Waits on Iñigo's exiD Random100 definition (asked 21:3x UTC, options A–D). |
| M8 | Step 5: rounD B1 under v2 | 12 frozen primaries. |
| M9 | Wrap-up | Tally refresh, tests, frozen guard, push (no PR). |

## Baseline (2026-12-02, ~21:35 UTC)
- `check_frozen.sh`: FROZEN OK.
- Tests at base: 930 passed, 1 skipped, 12 subtests (Session 2 end count; not re-run at start).

## Milestones
| Milestone | State | Commit | Notes |
| --- | --- | --- | --- |
| M1 smoke | accepted | (this commit) | 6 inD scenes freshly converted into `runs/session_3/smoke_v2/` (support files copied from `overnight_batch_009/audits`, `GEOTRANSFER_ARTIFACTS` pointed there) and gated with `geotransfer validate technical --protocol v2` with refresh: 15–20 s per scene, no refresh crashes except the expected `validate_spawn.py --eval-config` on r17_e290. Prospective tiers equal the Session 2 retrospective tiers on all 5 previously gated rows (pass/pass, fail/fail, review_pending/review_pending, review_pending/fail, pass/fail), and the Ped A row r31_e11_f244 (gate_not_run before) gives review_pending/review_pending with pair classes review_imputed_vru 1 + v1_reviewable 3. Summary: `runs/session_3/smoke_v2/summary.json` (`all_agree: true`). Conversion reproducibility: batch 9 row r24_e209 is byte-identical; workstream B row r31_e11 has an identical binary but last-bit float differences in the scene JSON (same converter fingerprint; likely the numeric environment of that older run). Simulation input (the binary) is identical. |

| M2 runner v2 | accepted | 5bc6d81 | Done by the orchestrator directly (both Sonnet helpers stopped on the usage limit with no changes; resuming them was blocked). Preflight runs `audit_physical_source.py --protocol v2`, physical reasons = v2 `blocking_reasons`; gate = `admit_scene.py --protocol v2`; status from log_replay (pass/review_pending → awaiting_human_review with review assets; fail → log_replay_rejection; crashed command without structured fail report → transient). `structured_command_failures` moved into the runner and shared with the v1 finalizer. Independence: only duplicate windows defer, D3 conflicts logged (v2 ledger judges L1–L3). Output namespace `runs/ind_v2_batches/<name>` (the old default wrote into the frozen `artifacts/german_200_v1_runs` tree). v1 queues/owners, the v1 finalizer `main` and the v1 retention prepare script refuse and point to commit ae314c4. 945 passed, 1 skipped. |
| M3 review sheet v2 | accepted | 52fe660 | `build_queue.py --sheet v2` (default): rows 1–79 = v1 queue in exact order (asserted), + 24 v2 rows from the S2 ledger, + `--batch-ledger` rows. Pages show the v2 reason and Ped A class; v1 viewers copied. serve.py defaults → `runs/session_3/review_v2/`, new answers stamped `review_sheet_v2`. Served queue: 122 rows (79 + 24 + 19 step-2 rows). Iñigo must restart serve.py once. |
| M4 step 2 | accepted | 37b061e | Queue `runs/session_3/step2/queue.json` (19 v1 rows from `artifacts/german_200_v1/queues.json`, unchanged except candidate_id = v1 id). Batch `runs/ind_v2_batches/s3_step2_ped_a`: 19/19 awaiting_human_review; log_replay 1 pass + 18 review_pending; reactive_smart 1 pass, 14 review_pending, 4 fail. Re-invocation reused 19/19. |
| M5 ledger | accepted | 37b061e | `build_ledger_v2.py` reads `runs/ind_v2_batches/*/batch_ledger.json` as prospective rows (re-gated v1 primary replaces its row in place); default out `runs/session_3`. With step 2: inD awaiting 57 I + 48 R, counted 8 + 8, gate_not_run 0; rate_a 0.910 [0.850, 0.955] n 134. 949 passed, 1 skipped. |
| M6 step 3 | running | – | `tools/build_ind_v2_queue.py` froze `runs/session_3/step3/queue.json`: 110 Interactive (all off-stride stage) + 100 Random, L1 greedy against the 222 v1 reservations in frozen D3 order (L1 selectable 527/2187, same as S2). Sized 110/100 as proposed (my estimate from current rates: ~79 I / ~98 R needed; margin kept for review-pending accept rates). Batch `runs/ind_v2_batches/s3_step3_l1`, 4 workers, log `runs/session_3/step3/run.log`, ~25 s per row. |
| M7 step 4 exiD | blocked on Iñigo | – | Iñigo chose exiD Random option A (then left A vs D to me: A). Interactive pilot frozen: `tools/select_exid_pilot_v2.py` → `runs/session_3/step4/pilot_interactive.json` (12/4/4/4, seed 20261203, L1, highway_v1). Blocker: the v2 gate is inD-only (~20 tools glob `ind_*.json`, read `settings().source` inD paths and inD map lookup). Asked Iñigo: A port the gate to LevelX (recommended), B W5 native stages only, C defer exiD/rounD. Random 8 rows not selected yet (needs an exiD random-window catalog). |
| M8 step 5 rounD | blocked on Iñigo | – | rounD B1 scene 1 re-converted with `levelx_pipeline_v1` into `runs/session_3/round_probe/` (binary byte-identical to the frozen B1 conversion); the v2 gate fails at `scene_contract.build` (no `ind_*.json`). Same decision as M7. |

## Decisions made on Iñigo's behalf
- exiD Random100 definition: A (task-agnostic, like inD). Iñigo said A, then let me choose A or D.
- Step 3 size 110 Interactive + 100 Random, as in the approved proposal.
- Step 2 queue rows carry the v1 candidate_id so existing and future reviews key to the same scene.

## In flight (history: paused 21:50 UTC on the usage limit, resumed 00:13 UTC)
- Asked Iñigo for the exiD Random100 definition (A task-agnostic like inD, recommended; B census draw; C no exiD Random; D site-balanced).
- M2 runner v2 migration: Sonnet subagent in a worktree under `.claude/worktrees/` (files: run_german_200_batch.py, finalize_german_200_batch.py, scripts/prepare_german_200_retention_batch.py, tests). Smoke output goes to `runs/session_3/runner_smoke/`. Not reviewed or merged yet.
- M3 review sheet v2: Sonnet subagent in a worktree (tools/review_sheet/*.py only). Outputs to `runs/session_3/review_v2/`. Not reviewed or merged yet.
- If either subagent was cut off, its uncommitted changes stay in its worktree (`git worktree list`); review the diff there and finish or redo.

## Next step (on resume)
- Review M2 and M3 diffs against their acceptance commands, merge each worktree into `session/s3-next-batch-v2`, commit as S3.M2 / S3.M3, run the frozen guard.
- Then M4 (19 Ped A rows through the v2 runner; queue from the v1 plan rows; support files from `artifacts/german_200_v1_runs/overnight_batch_009/audits`), M5 ledger ingestion of v2 batch ledgers, M6 inD batch.
- Open question found while planning M7/M8: no exiD or rounD scene has ever been through `admit_scene.py`; their conversion path is `levelx_pipeline_v1` with the W5 batch executor (`tools/experimental/.../levelx_batch_validation/`). Check gate compatibility on one rounD B1 converted scene (`runs/geographic_failure_multidataset/levelx_batch_validation/round_B1_conversion_v1`) before sizing steps 4–5.

## Follow-ups (not done)
- From Iñigo's reviews: interactions cut off by the window end; pedestrians passing behind ego flagged by closeness (candidates for a v3 rule).
