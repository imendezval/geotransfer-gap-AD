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
| M3 v5 implementation and pilot | accepted | e055801 | New `tools/catalog_exid_source_tasks_v5.py` + `tools/exid_opendrive_ramps.py`; v4 tool got behaviour-neutral `brake_rows`/`hooks` params. v4 regression on recs 28,18,52,85 identical (all census checks). Pilot recs 18,28,52,60,72,77,85 (91 s, peak 451 MB): following/lane-change/uncontested/stop phase options identical to v4; leader_braking 1 option total; entry_merge 4 options/0 eligible; exit 102 options/10 eligible. All 7 ramp maps have ramps (offset delta 0.0 m); Lanelet2 tag agreement 92/105, 57/60, 36/37, 46/46, 45/60, 36/37, 34/34. Full suite 811 passed, 1 skipped. |
| M4 full v5 screen and report | accepted | 7fad35e | 93 recordings / 7 sites, receipt complete (3b0984e3…7043), 1h12m, RSS 4.3 GB (/usr/bin/time) / 4.9 GB (in-process). 29,042 options, 24,121 chosen, 18,434 eligible. Following 16,754/13,615, lane change 5,580/3,781, braking 74/0, entry 937/143, exit 5,697/895, uncontested 0, stop 0. v4's 21 recordings: following 4,326 and lane change 1,517 identical. Report: docs/audits/w5a_exid_source_expansion_report_v5.md. Entry/exit counts unusable (v6 pending). |
| M4b v6 draft + implementation (not run) | accepted | 05c274a |
| M4c v6 freeze + pilot | accepted | 375c2f8 | Iñigo approved option A 2026-12-02 16:24 UTC. v6 SHA de793ffe…444a59 (status, status_note, route_support_note changed; `version_provenance_outputs.reason` still says 'draft awaiting approval' — cosmetic, left to keep the hash). Pilot recs 18,28,52,60,72,77,85 (103 s): following/lane-change/uncontested/stop/braking phase options identical to v5. entry_merge 56 options/40 eligible (v5 4/0); exit 99/93 (v5 102/10, now all highway→exit lateral). Entry events 19 directed + 211 lateral, 20 unsupported; exit 137 lateral. Lane-change eligible 92 → 29, because lateral ramp moves are now labelled entry/exit (precedence as approved). Guard note: check_frozen.sh flags any uncommitted v*.json protocol, so it passes only after commit. | Draft protocol v6 SHA 0a439019…c5a472 (status draft_awaiting_approval). `tools/catalog_exid_source_tasks_v6.py` swaps 7 v4/v5 module globals inside a context manager (no v4/v5 edits; v6 draft pins v4 script SHA). Refuses non-frozen protocols (checked: real run on rec 28 refused, no output). Option A implemented; B = body of `route_lateral_edges`. v5 recs 18/28 census byte-identical. Full suite 845 passed, 1 skipped. Note: the agent re-ran `--v4-regression` into runs/session_1/exid_v4_regression/ (overwrote the M3 report; re-run with 28,18,52,85, all_identical true, timings differ). |
| M5 review queue | accepted | 037b18c | 79 rows (39 awaiting, 40 blocked), 79 unique identities, 81 flagged pairs all on blocked rows, 0 missing audits; audit has no imputed-dimension field, so `imputed_dimensions` is null (M6 derives it) |
| M6 review sheet | accepted | 24aa060 | 79 scene pages + index under runs/session_1/review_v1/pages (viewer per scene, ~1.6 MB each, jump-to-step chips). Server `tools/review_sheet/serve.py` on 127.0.0.1:8765 writes configs/reviews_human_v1/<id>.json atomically. 0 of 81 flagged pairs involve an imputed box (all 162 actors are cars with real dims). Subagent full suite: 761 passed, 1 skipped. |
| M7 pilot with Iñigo | done | (reviews committed at wrap-up) | Iñigo reviewed 2 scenes (Random100-1-5a28ea459305, Random100-2-c3394652267d, both accept) at ~30 s per scene; no blocking friction. He asked whether Random Q2 is always yes; clarified: yes only if ego's route and goal are sensible. Possible follow-up: show the Random Q2 criterion more explicitly on the page. |
| M4d v6 full scan + report | accepted | (this commit) | 93 recordings / 7 sites, receipt complete (87415cd5…523c), 1h21m, RSS 4.3 GB (/usr/bin/time) / 4.9 GB (in-process). 28,810 options, 23,413 chosen, 20,616 eligible. Following 16,754/13,667, lane change 5,580/1,508, braking 74/0, entry 3,229/2,512, exit 3,173/2,929, uncontested 0, stop 0. Non-ramp families' phase options identical to v5 in all 93 recordings; pilot figures reproduced. Entry events 2,248 directed + 7,296 lateral (1,332 unsupported); exit 716 directed (all site 0) + 5,005 lateral (119 unsupported). Exit 0 at sites 4 (no none→exit transition) and 6 (all 494 transitions lack a 226-frame window, ad-hoc check). Surprise: 940 unregistered ramp transitions (expected empty; likely emergency-lane lanelets, not verified). Report: docs/audits/w5a_exid_source_expansion_report_v6.md. |
| M8 wrap-up | done | (this commit) | 12 human reviews committed (12 accept). Full suite 845 passed, 1 skipped, 12 subtests. FROZEN OK. Branch pushed per Iñigo's 16:33 UTC instruction (no PR). |

## In flight
- v6 scan done (M4d). Iñigo continues reviews: configs/reviews_human_v1/ has 12 files at 18:55 local (12 accept); committed at wrap-up, later ones commit with his next session.

## Decisions made on Iñigo's behalf
- 2026-12-02 13:07 UTC Iñigo chose B for entry/exit: finish v5 as frozen, draft v6 (highway lane = non-ramp lanelet; dashed lateral laneChange transitions count), run v6 in this session after he approves the draft. v6 draft written (uncommitted, status draft_awaiting_approval): highway lane = ramp kind none; lateral dashed laneChange transitions count via lane_change_edges/lane_change_events; route_support extended to entry_merge/exit (sub-choice A anywhere in window, recommended / B only at event). Approval asked 2026-12-02.
- M2 found exiD Lanelet2 maps DO carry `onramp=yes`/`offramp=yes` (v4 parser `token_set`/`explicit_ramp_kinds` misses single tokens). Asked Iñigo: A OpenDRIVE (plan, recommended) / B fixed Lanelet2 tags / C both agree. Proceeding on A; switching needs a v5 edit before the pilot.
- Push: Iñigo (2026-12-02 16:33 UTC) said commit as we go, push at the end (no PR requested). Ramp-source question: no answer; plan default A (OpenDRIVE) kept, and he later approved v6, which keeps it.
- M2 and M5 run in worktrees in parallel with M1, since they touch disjoint files.

## Next step
- Session 2: selection over the v6 census. Iñigo: continue reviews (server command in M6 row); new review files need a commit.

## Test count
- 731 passed, 1 skipped (baseline). After M5: 737 passed, 1 skipped (subagent run). After M1+M5: 749 passed, 1 skipped (orchestrator run). After v6 scan: 845 passed, 1 skipped, 12 subtests (`pytest -q -p no:cacheprovider tests tools`, orchestrator run).

## M2 audit: other frame-count constants (follow-ups for Iñigo, none changed)
All in `tools/catalog_exid_source_tasks.py` (v4 line numbers).
- `MIN_BRAKE_ROWS = 13` (L74; used L636, L664, L671, L673): 0.48 s at 25 Hz. Fixed in v5 for the event interval; M3 must also use N at L671/L673.
- `MIN_STOP_ROWS = 25` (L75; L646-647, L664): stationary window and preceding window are 1.0 s at 25 Hz (2.5 s at 10 Hz). Likely same defect; v4 found 0 leader_stop. Needs an intent decision.
- Event interval ±12 frames (L779, L797, L801): ±0.48 s at 25 Hz vs ±1.2 s. Likely same defect (affects entry_merge, lane_change_interaction).
- Co-presence ≥5 frames in event interval (L815) and local interaction screen ≥5 frames (L722, L741): 0.16 s span (4 intervals) at 25 Hz vs 0.4 s at 10 Hz; counted as 5 frames, 0.2 s vs 0.5 s (v6 report uses the latter). Same defect, lenient direction.
- Evidence-fraction denominators `/25` (L883, L906, L671): ranking score only; moot in a census.
- Not defects: EVENT_OFFSET 50 (2.0 s), WINDOW_FRAMES/PHASE_ROWS 225/226 (9 s), OUTPUT_SAMPLES/SAMPLE_SPACING 91/2.5, MIN_FOLLOW_ROWS/MIN_MAP_ROWS (fractions), minimum_gap_frames 250 (10 s), frameRate != 25 rejection.
- `leader_event_phase` (L630-653) breaks at the first qualifying leader event: at most one braking/stop option per ego. Kept in v5.
- Uncontested control also had 0 phase options in v4; not investigated in this session.

## M3 pilot findings (for the M4 report and Iñigo)
- entry_merge/exit as frozen (v4 wording, directed successor required): ~90% of real ramp entries/exits are lateral dashed-boundary lane changes, so they count as unsupported (entry: 19 directed vs 231 undirected in the pilot). All 526 directed `exit` events are ramp-internal (source lanelet already exit/entry kind), because every exiD lanelet has subtype highway and v4 code treats any highway-subtype lanelet as a "highway lane". So v5 `exit` counts are not highway→exit transitions. Census carries `unsupported_ramp_opportunities` by source kind. Needs a v6 definition decision.
- leader_braking: 83/1,706 tracks have a 31-frame braking interval, but only 13/400 egos with an earliest following phase have that leader brake; 10 of those fail the 226-frame window, 2 the relation check. The ~21/recording assessment estimate counted braking leaders of any follower.
- Because the one-phase rule prefers earlier event options, ramp-internal `exit` options displace some following/lane-change candidates (rec 28 lane change chosen 12 vs 15, rec 77 following 96 vs 102). Phase-option counts are unaffected.

## v6 open points to confirm at freeze
- Census key `ramp_internal_by_kind_pair` also holds none→entry and exit→none (kinds shown in key); `unregistered_ramp_transitions_by_kind_pair` expected empty.
- Census schema string `...census-v6` (protocol pins only the pool schema, kept v5).
- After freezing: set `PROTOCOL_V6_SHA256` in tools/catalog_exid_source_tasks_v6.py to the frozen hash and change status to `frozen_before_scan`.

## Review follow-up (2026-12-02 18:00 UTC, from Iñigo's review of scene 15, Interactive100-5-49309744d633)
- inD windows are fixed 9 s around the source event and are not checked for interaction completion: in scene 15 ego slows for crossing pedestrians but the window ends before ego passes them. Guidance given: Q2 = yes when ego's response is inside the window; no only if the interaction never reaches ego within the window. Iñigo asked to note "cut off before ego passes" on such scenes. If common, Session 2 could add a "conflict point passed within window" check as a new protocol version (frozen admissions unchanged).
- Scene 8 (Interactive100-9-67546a09c0ca, pedestrian_crossing): in ego's frame, the closest pedestrian (track 23, box gap 0.23 m) starts beside ego's right side and crosses behind ego as ego pulls away; tracks 26/27 are beside/behind and walk away. Nothing crosses ahead. The v1 interaction evidence (interaction_fidelity_audit: box gap < 5 m for ≥ 5 steps) is proximity-only, with no "actor ahead / on ego's future path" test. Advised Q2 = No unless ego is visibly held by the pedestrian. Session 2 follow-up: add a direction/conflict-ahead check in a new protocol version.
