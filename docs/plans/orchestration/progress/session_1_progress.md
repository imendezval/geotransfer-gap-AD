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
| M1 goal profiles | accepted | 0236721 | `urban_v1` default (2.0 m, 20 m/s), `highway_v1` (2.0 m, 100 m/s); `--goal-profile` flag + manifest row field, conflicts fail; sidecar `goal_profile.json`. Repeat episode r00_e321_f21017 evaluation_capture.json byte-identical (9e6c50db…). Highway check on exiD B1/03 (`exid:39:4:87`): ego at goal at 21.65 m/s, goal counted with highway_v1, not with urban_v1. Side effect: `attempt.json` artifact list now names `goal_profile.json`. ~15 direct `Drive(...)` probes still use Drive's own 20 m/s default (follow-up). |
| M2 exiD v5 protocol | accepted | 514b032 | SHA-256 07eb6869…0f17a. Braking N = ceil(1.2 s × frameRate) + 1 = 31 at 25 Hz (13 at 10 Hz); all 93 recordingMeta are 25 Hz. Ramps from OpenDRIVE registration (0.5 m, 0.5 m step, ≥80%); Lanelet2 onramp/offramp tags logged as non-gating cross-check. Census of 93 recordings, no selection; one-phase-per-ego kept. Resource ceilings raised from inventory (5.4 GB CSV, 26.4M rows). |
| M3 v5 implementation and pilot | waiting on M2 | | |
| M4 full v5 screen and report | waiting on M3 | | |
| M5 review queue | accepted | 037b18c | 79 rows (39 awaiting, 40 blocked), 79 unique identities, 81 flagged pairs all on blocked rows, 0 missing audits; audit has no imputed-dimension field, so `imputed_dimensions` is null (M6 derives it) |
| M6 review sheet | accepted | (this commit) | 79 scene pages + index under runs/session_1/review_v1/pages (viewer per scene, ~1.6 MB each, jump-to-step chips). Server `tools/review_sheet/serve.py` on 127.0.0.1:8765 writes configs/reviews_human_v1/<id>.json atomically. 0 of 81 flagged pairs involve an imputed box (all 162 actors are cars with real dims). Subagent full suite: 761 passed, 1 skipped. |
| M7 pilot with Iñigo | waiting on M6 | | |
| M8 wrap-up | | | |

## In flight
- M3 (Sonnet, main checkout). M7: waiting on Iñigo to review 2 scenes.

## Decisions made on Iñigo's behalf
- M2 found exiD Lanelet2 maps DO carry `onramp=yes`/`offramp=yes` (v4 parser `token_set`/`explicit_ramp_kinds` misses single tokens). Asked Iñigo: A OpenDRIVE (plan, recommended) / B fixed Lanelet2 tags / C both agree. Proceeding on A; switching needs a v5 edit before the pilot.
- Push question asked after M5 (keep local vs draft PR); keeping local until he answers.
- M2 and M5 run in worktrees in parallel with M1, since they touch disjoint files.

## Next step
- Review M1, M2, M5 as they return.

## Test count
- 731 passed, 1 skipped (baseline). After M5: 737 passed, 1 skipped (subagent run). After M1+M5: 749 passed, 1 skipped (orchestrator run).

## M2 audit: other frame-count constants (follow-ups for Iñigo, none changed)
All in `tools/catalog_exid_source_tasks.py` (v4 line numbers).
- `MIN_BRAKE_ROWS = 13` (L74; used L636, L664, L671, L673): 0.48 s at 25 Hz. Fixed in v5 for the event interval; M3 must also use N at L671/L673.
- `MIN_STOP_ROWS = 25` (L75; L646-647, L664): stationary window and preceding window are 1.0 s at 25 Hz (2.5 s at 10 Hz). Likely same defect; v4 found 0 leader_stop. Needs an intent decision.
- Event interval ±12 frames (L779, L797, L801): ±0.48 s at 25 Hz vs ±1.2 s. Likely same defect (affects entry_merge, lane_change_interaction).
- Co-presence ≥5 frames in event interval (L815) and local interaction screen ≥5 frames (L722, L741): 0.16 s at 25 Hz vs 0.4 s. Same defect, lenient direction.
- Evidence-fraction denominators `/25` (L883, L906, L671): ranking score only; moot in a census.
- Not defects: EVENT_OFFSET 50 (2.0 s), WINDOW_FRAMES/PHASE_ROWS 225/226 (9 s), OUTPUT_SAMPLES/SAMPLE_SPACING 91/2.5, MIN_FOLLOW_ROWS/MIN_MAP_ROWS (fractions), minimum_gap_frames 250 (10 s), frameRate != 25 rejection.
- `leader_event_phase` (L630-653) breaks at the first qualifying leader event: at most one braking/stop option per ego. Kept in v5.
- Uncontested control also had 0 phase options in v4; not investigated in this session.
