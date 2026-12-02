# Session 1 progress

Plan: `docs/plans/orchestration/session_1_plan.md`. Rules: `docs/plans/orchestration/orchestrator_rules.md`.
Branch: `session/s1-exid-v5-review-sheet`, created 2026-12-02 from `docs/orchestration-plans` at `e2dfb66`.
Session effort: high (checked with get_session).

## Baseline (2026-12-02, ~12:00 UTC)
- `check_frozen.sh`: FROZEN OK.
- Tests: 731 passed, 1 skipped, 12 subtests.
- `geotransfer doctor`: no missing paths.
- Required inputs present: exiD data (372 files), 7 OpenDRIVE site folders with one `.xodr` each, `primary_candidate_index.json`, planner repeatability folder and manifest.

## Milestones
| Milestone | State | Commit | Notes |
| --- | --- | --- | --- |
| M1 goal profiles | accepted | (this commit) | `urban_v1` default (2.0 m, 20 m/s), `highway_v1` (2.0 m, 100 m/s); `--goal-profile` flag + manifest row field, conflicts fail; sidecar `goal_profile.json`. Repeat episode r00_e321_f21017 evaluation_capture.json byte-identical (9e6c50db…). Highway check on exiD B1/03 (`exid:39:4:87`): ego at goal at 21.65 m/s, goal counted with highway_v1, not with urban_v1. Side effect: `attempt.json` artifact list now names `goal_profile.json`. ~15 direct `Drive(...)` probes still use Drive's own 20 m/s default (follow-up). |
| M2 exiD v5 protocol | in flight (worktree) | | |
| M3 v5 implementation and pilot | waiting on M2 | | |
| M4 full v5 screen and report | waiting on M3 | | |
| M5 review queue | accepted | 037b18c | 79 rows (39 awaiting, 40 blocked), 79 unique identities, 81 flagged pairs all on blocked rows, 0 missing audits; audit has no imputed-dimension field, so `imputed_dimensions` is null (M6 derives it) |
| M6 review sheet | waiting on M5 | | |
| M7 pilot with Iñigo | waiting on M6 | | |
| M8 wrap-up | | | |

## In flight
- M2 (Sonnet, worktree), M6 (Sonnet, worktree).

## Decisions made on Iñigo's behalf
- Push question asked after M5 (keep local vs draft PR); keeping local until he answers.
- M2 and M5 run in worktrees in parallel with M1, since they touch disjoint files.

## Next step
- Review M1, M2, M5 as they return.

## Test count
- 731 passed, 1 skipped (baseline). After M5: 737 passed, 1 skipped (subagent run). After M1+M5: 749 passed, 1 skipped (orchestrator run).
