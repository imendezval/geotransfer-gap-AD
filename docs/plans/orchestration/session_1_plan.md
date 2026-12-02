# Session 1 plan: highway goal profile, exiD v5 screen, and inD review sheet

Decision 4D, approved by Iñigo on 2026-12-02. Two independent workstreams run in parallel:

- **Workstream A (M1–M4):** remove the 20 m/s goal-speed cap for highway goals, then re-screen all 93 exiD recordings with two definition fixes (leader-braking timing, OpenDRIVE ramps).
- **Workstream B (M5–M7):** a review sheet so Iñigo can clear the 79 inD scenes that wait only on human semantic review.

Read `docs/plans/orchestration/orchestrator_rules.md` first. It covers delegation, review, commits, usage limits and the frozen guard.

## Session settings

| Item | Value |
| --- | --- |
| Base | `docs/orchestration-plans` (the integration branch plus these plans), or the integration branch once the plans are merged into it |
| Session branch | `session/s1-exid-v5-review-sheet` |
| Progress file | `docs/plans/orchestration/progress/session_1_progress.md` |
| Output folders | `runs/session_1/` (evidence, git-ignored), `configs/reviews_human_v1/` (review answers, tracked) |
| Parallelism | Workstream B runs in a worktree agent while workstream A runs in the main checkout |

**File ownership.** Workstream A may touch `src/geotransfer_gap/runtime/`, the `run` command wiring in `src/geotransfer_gap/cli.py` or `execution.py`, `tools/catalog_exid_source_tasks.py` (or a new `tools/catalog_exid_source_tasks_v5.py`), new tests, and new files `docs/audits/w5a_exid_source_expansion_protocol_v5.json` and `docs/audits/w5a_exid_source_expansion_report_v5.md`. Workstream B may touch only new files: `src/geotransfer_gap/visualization/review_sheet*.py` (or `tools/review_sheet/`), its tests, and `configs/reviews_human_v1/`. Nothing on the frozen list in the rules may change.

**Background to read (only these):**
- The assessment doc, sections "Bottleneck 1: proposals" (A, B, F) and "Bottleneck 2: proposed highway-following cohort" item 1.
- `docs/audits/w5a_exid_source_expansion_report.md` (v4 result, 2 pages).
- `docs/audits/w5a_exid_source_expansion_protocol_v4.json`, the `families` list.
- `docs/audits/german_200_retention_review_index.md`, the first two sections.

**Required inputs** (Step 1 checks they exist): `../data/levelxdata/exiD-dataset-v2.1/data/` (372 files), `../data/levelxdata/exiD-dataset-v2.1/maps/opendrive/` (7 site folders, one `.xodr` each), `runs/german_200_overnight/v1_final/primary_candidate_index.json`, `runs/german_200_overnight/planner_diagnostics/repeatability/`.

---

## Workstream A

### M1. Versioned goal profiles (Sonnet 5.5, high)

**Why.** Highway goals can never count as reached, because the native goal predicate needs distance < 2 m **and** speed ≤ 20 m/s (`drive.h` lines 4003–4006). W3 hit this: all three exiD lane-change replays reached the goal at 21.7–29.5 m/s and never registered it. The training config `../behavior-bench/pufferlib/config/ocean/drive.ini` uses `goal_speed = 100.0`.

**Where the cap really lives.** The effective 20 m/s comes from this repo, not from BehaviorBench: `src/geotransfer_gap/runtime/session.py:39` passes `goal_speed=20.0` (and `goal_radius=2.0`) into `Drive(...)`. The `creward.goal_speed` lines in BB `evaluation.ini` only affect the conditioned planners. **Do not edit BB `evaluation.ini`.** Its SHA (`afdf157a…`) is pinned in historical admissions and in the 64 planner episodes.

Substeps:
1. List every place that sets or reads `goal_speed` or `goal_radius` for evaluation (src, tools, offline evaluation in `src/geotransfer_gap/evaluation/`). Put the list in the report.
2. Add a small registry, for example `src/geotransfer_gap/runtime/goal_profiles.py`, with two named profiles:
   - `urban_v1`: `goal_radius=2.0`, `goal_speed=20.0`. This is today's behaviour and stays the default.
   - `highway_v1`: `goal_radius=2.0`, `goal_speed=100.0` (the training value, so in practice no speed cap).
3. `evaluation_env` takes the profile instead of hard-coded numbers. The profile is chosen explicitly: a `--goal-profile` option on `geotransfer run` and an optional `goal_profile` field per manifest row. It is never inferred from speed. Missing means `urban_v1`.
4. Every run directory records the profile in a sidecar file `goal_profile.json` (name and values). Do **not** add fields to `evaluation_capture.json`, so urban runs stay byte-identical to history.
5. Tests: default is `urban_v1`; an unknown profile name fails loudly; the manifest field and the CLI flag both reach `Drive`; the sidecar is written.

Acceptance:
```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools          # all pass; count = 731 + new tests, 1 skipped
grep -n "goal_speed=20.0" src/geotransfer_gap/runtime/session.py      # no output
.venv/bin/python -c "from geotransfer_gap.runtime.goal_profiles import PROFILES as P; print(P['urban_v1'], P['highway_v1'])"
# → urban_v1 shows radius 2.0, speed 20.0; highway_v1 shows radius 2.0, speed 100.0
```
History is unchanged (urban default reproduces a saved episode byte for byte):
```bash
GEOTRANSFER_RUNS=runs/session_1/m1_repeat .venv/bin/geotransfer run \
  --manifest runs/german_200_overnight/planner_diagnostics/repeatability_manifest.json \
  --ego ppo --traffic expert --traffic-startup immediate --steps 91 --diagnostic --capture-evaluation
sha256sum $(find runs/session_1/m1_repeat -path '*r00_e321_f21017/evaluation_capture.json') \
  runs/german_200_overnight/planner_diagnostics/repeatability/runs/20261128T031537_ppo_expert_6f21f8/r00_e321_f21017/evaluation_capture.json
# → the two hashes are identical
```
Highway check (should; record "not run" with the reason if no converted exiD scene can be run through `geotransfer run`): run Expert ego on one converted exiD scene from the W5 B1/B2 native diagnostics (under `runs/geographic_failure_multidataset/levelx_batch_validation/`) with `--goal-profile highway_v1` and with `urban_v1`. Expected: the goal event is observed with `highway_v1`; with `urban_v1` it is not, whenever ego speed at the goal is above 20 m/s.

### M2. exiD v5 protocol, frozen before any scan (Sonnet 5.5, high)

Write `docs/audits/w5a_exid_source_expansion_protocol_v5.json` as a copy of v4 with only these changes, each with a one-line reason and a pointer to its evidence:

1. **Leader braking, rate-aware.** v4 says "≤ −1.0 m/s² on at least 13 consecutive frames and lonVelocity falls ≥ 1.5 m/s over the same interval". 13 frames is 1.2 s at 10 Hz but 0.52 s at exiD's 25 Hz, which needs about 3 m/s² sustained, so v4 found 0 events. v5 defines the interval in seconds: at least 1.2 s, converted with the recording's `frameRate` from `recordingMeta` (31 consecutive frames at 25 Hz). The thresholds −1.0 m/s² and 1.5 m/s are unchanged. This matches the W1c US braking-response class.
2. **Ramps from OpenDRIVE.** v4 requires Lanelet2 ramp tags, which exiD maps don't have, so `entry_merge` and `exit` found 0. Every exiD `.xodr` labels lanes `onRamp`, `offRamp`, `entry` and `exit`. v5 marks a Lanelet2 lanelet as an entry ramp (`onRamp` or `entry`) or exit ramp (`offRamp` or `exit`) when its centreline registers to an OpenDRIVE lane of that type within 0.5 m (the tolerance W3 validated) along at least 80% of its length. A lanelet matching both kinds, or neither, is not a ramp. Every other word of the `entry_merge` and `exit` definitions stays as in v4.
3. **Scope.** All 93 recordings, all 7 sites. v5 is a census: it reports eligible phase options per recording, site and family, and writes the eligible candidate pool with the fields Session 2 needs for independence (recording, ego track, first and last frame, interaction actor ids, moving context track ids). It does **not** select primaries; Session 2 does that under the v2 rules.
4. **Audit, don't change.** Check the other frame-count constants in the tool (`MIN_STOP_ROWS = 25`, the ±12-frame event interval, the 5-frame co-presence) for the same 10 Hz vs 25 Hz problem. List each with what it means in seconds at 25 Hz. Change none of them in v5. Report suspected defects as follow-ups for Iñigo.

Thresholds are frozen in this file before the M3 pilot. Pilot or full-run counts are never used to tune them.

Acceptance:
```bash
.venv/bin/python -c "import json; d=json.load(open('docs/audits/w5a_exid_source_expansion_protocol_v5.json')); print(len(d['families']))"   # → 7
git diff --stat HEAD -- docs/audits/w5a_exid_source_expansion_protocol_v4.json                                                        # → no output
```
And a reviewer diff of v4 against v5 (`diff <(python -m json.tool v4) <(python -m json.tool v5)`) shows changes only in the leader-braking definition, the ramp source, the recording scope and outputs, and the version and status fields.

### M3. Implement v5 and pilot on one recording per site (Sonnet 5.5, high)

Substeps:
1. Implement the v5 rules behind `--protocol docs/audits/w5a_exid_source_expansion_protocol_v5.json`. v4 behaviour stays the default and must not change.
2. OpenDRIVE ramp registration: parse lane types from each site's `.xodr`, sample lane centrelines, register them to Lanelet2 lanelets, and write a per-site ramp map receipt (lanelet id, kind, matched fraction, max distance).
3. Unit tests with synthetic 25 Hz traces: braking at −1.2 m/s² for 1.0 s is not an event; for 1.3 s with a ≥ 1.5 m/s drop it is; a 13-frame burst is not. A 10 Hz trace converts its interval to 12–13 frames. Ramp registration: a lanelet 0.3 m from an `onRamp` lane is an entry ramp, one 0.7 m away is not, one matching both kinds is not a ramp.
4. v4 regression: running with the v4 protocol on one v4 recording reproduces that recording's saved v4 per-recording counts exactly.
5. Pilot: run v5 on one recording per site (7 recordings), writing to `runs/session_1/exid_v5_pilot/`.

Acceptance:
```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools        # all pass
ls runs/session_1/exid_v5_pilot/ramp_maps/ | wc -l                  # → 7 (one per site)
```
- Every site's ramp map has at least one entry or exit ramp lanelet. A site with none is investigated before M4, not hidden.
- The pilot census has nonzero `leader_braking` counts. As a sanity range only, the assessment found about 21 followed braking events per recording with a 31-frame window.
- The v4 regression count matches exactly.

### M4. Full v5 screen over 93 recordings and report (Haiku 5.5, medium, to run; Sonnet 5.5, high, for the report)

Substeps:
1. Run v5 on all 93 recordings in the background, with the log at `runs/session_1/exid_v5/scan.log` and outputs in `runs/session_1/exid_v5/`. Recordings run in a fixed order, so the scan resumes after an interruption.
2. Write `docs/audits/w5a_exid_source_expansion_report_v5.md`:
   - A site × family table of eligible phase options and candidates (7 sites × 7 families plus totals), and a per-recording table in an appendix or a linked JSON.
   - What changed from v4 and why (two definition fixes, scope), and what did not change.
   - The M2 audit list of other frame-count constants.
   - Hashes of the protocol, the receipt and the candidate pool file.

Acceptance:
```bash
.venv/bin/python -c "import json; r=json.load(open('runs/session_1/exid_v5/receipt.json')); print(len(r['recordings']), len({x['site'] for x in r['recordings']}))"   # → 93 7
```
- Per-site totals add up to the overall totals in the report.
- **Consistency with v4:** on the 21 recordings v4 scanned, families whose definitions did not change (`longitudinal_following`, `lane_change_interaction`) give the same phase-option counts as v4 (4,326 and 1,517).
- `entry_merge`, `exit` and `leader_braking` are nonzero overall. Any site with zero for a family has a one-line explanation in the report.
- `docs/plans/orchestration/check_frozen.sh` prints `FROZEN OK`.

---

## Workstream B

### M5. Review queue from frozen evidence (Haiku 5.5, medium)

Build `runs/session_1/review_v1/queue.json` from `runs/german_200_overnight/v1_final/primary_candidate_index.json` (read only): every candidate whose `primary_status` is `awaiting_human_review` or `review_blocked`. For each row keep `candidate_id`, `source_window_identity_sha256`, arm, location, recording, first and last frame, `output_root`, `source_task_families`, `source_interaction_kinds` and `review_blockers`, plus the flagged physical pairs from the row's saved physical audit (pair ids, steps, penetration, distance to ego). Order: blocked rows after awaiting rows, then by batch and queue index.

Acceptance:
```bash
.venv/bin/python -c "import json,collections as c; q=json.load(open('runs/session_1/review_v1/queue.json')); print(len(q), c.Counter(r['primary_status'] for r in q), len({r['source_window_identity_sha256'] for r in q}))"
# → 79 Counter({'review_blocked': 40, 'awaiting_human_review': 39}) 79
```

### M6. Review sheet with saved answers (Sonnet 5.5, high)

One page per scene plus an index, served locally, that writes each answer to disk at once.

1. **Playback.** For each scene, source and converted playback side by side with a shared time slider. Reuse the existing `geotransfer view` HTML pages (they already show source, converted tracks and aerial background); don't build a new player. Generate the pages into `runs/session_1/review_v1/pages/`.
2. **Flags.** Above the player, list the scene's flagged overlaps: actor pair, frames, penetration in m, distance to ego in m, and whether a box size was imputed. Each flag has a "jump to frame" link.
3. **Three yes/no questions.**
   - Q1 Faithful: "Does the converted scene match the source (same actors, paths and timing; nothing appears, vanishes or jumps that isn't in the source)?"
   - Q2 Task: "Is the task what the label says? Interactive: the named interaction with the named actor really happens and could affect ego. Random: ego's route and goal are sensible."
   - Q3 Overlaps: "Is every flagged overlap a dataset artefact (parked cars touching, a pedestrian box bigger than the person, a curb clip) rather than a real collision a planner should be judged on?" Shown only when the scene has flags; otherwise saved as `not_applicable`.
   - An optional free-text note.
4. **Saving.** A small stdlib local server (no new dependency), started with one command, serves the pages and writes `configs/reviews_human_v1/<candidate_id>.json` atomically on every click. Each file records schema `human_review_v1`, the reviewer `Iñigo (human)`, the time, the three answers, the note, `source_window_identity_sha256`, the converted binary SHA and the sheet version. The derived decision is `accept` if Q1 and Q2 are yes and Q3 is yes or not applicable; otherwise `reject`. Reopening a scene shows saved answers. The index shows done/total.
5. Tests use a temporary directory, never `configs/reviews_human_v1/`.

Acceptance:
```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools                                   # all pass
ls runs/session_1/review_v1/pages/scene_*.html | wc -l                                         # → 79, plus pages/index.html
```
- A scripted request to the running server (in a test, with a temp output dir) writes a valid JSON with all required fields, and a second request updates it in place.
- Every page's referenced media files exist on disk (a test walks the HTML).
- `git status --short configs/reviews` prints nothing (the 16 historical reviews are untouched).

### M7. Pilot with Iñigo (orchestrator)

Post the start command and the index path to Iñigo, and ask him to review 2 scenes. Record his minutes per scene and any friction in the progress file. Fix only blocking friction (one correction round with the M6 subagent). Don't wait for the other 77 reviews: they are his work, not the session's.

Acceptance: two files exist in `configs/reviews_human_v1/`, written by the server from Iñigo's clicks. If he can't do the pilot during the session, mark M7 "handed over" and move on.

---

## M8. Wrap-up (orchestrator)

```bash
docs/plans/orchestration/check_frozen.sh                                  # → FROZEN OK
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools             # → all pass; record the count for Session 2
git log --oneline docs/orchestration-plans..HEAD   # → one commit per accepted milestone
```
Final report as in the rules, plus: the v5 site × family totals, the M2 audit follow-ups, the review sheet start command, and the number of reviews done so far.
