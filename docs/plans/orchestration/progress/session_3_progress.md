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

## Decisions made on Iñigo's behalf
- (none yet)

## In flight (paused ~21:50 UTC on the usage limit)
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
