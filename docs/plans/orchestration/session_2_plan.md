# Session 2 plan: v2 admission rules and the 100 + 100 re-tally

Implement Iñigo's decisions of 2026-12-02 as new, versioned **v2** rules, apply them prospectively, and re-tally progress toward 100 Interactive + 100 Random scenes across inD, exiD and rounD. German-200 v1 stays frozen: v2 never rewrites a v1 file, and every v2 row says which rule version judged it.

Read `docs/plans/orchestration/orchestrator_rules.md` first. It covers delegation, review, commits, usage limits and the frozen guard.

## Decisions this session implements (Iñigo, 2026-12-02)

| Id | Decision |
| --- | --- |
| 1A | Separate log-replay and reactive admission tiers. 100 + 100 counts the log-replay tier. Each scene is tagged with the tiers it passes. |
| 2B | Independence by unique ego, non-overlapping ego windows and a unique interaction actor, with recording-level (cluster) bootstrap statistics. Each scene logs its independence level simply, so stricter filtering stays possible later. |
| Ped A | Keep the 0.6 m pedestrian box in the simulator. The physical audit judges an imputed-box contact by the pedestrian's centre point: centre outside the car is logged only; centre inside the car and ≥ 3 m from ego goes to human review; within 3 m of ego is still rejected. |

**Two readings fixed for this session** (confirmed by Iñigo on 2026-12-02, answers 2a and 3a):
- **"Non-overlapping ego windows"** means: within one recording, a track is ego in at most one scene, and a scene's ego track is not the ego or the interaction actor of any other selected scene whose window overlaps in time. Time overlap between scenes with different, unrelated egos is allowed and logged.
- **v1 evidence under v2:** v1 rows may be re-judged under v2 from their saved evidence (read-only) into a separate v2 ledger, flagged `retrospective: true` and always reported separately from prospective rows.

## Session settings

| Item | Value |
| --- | --- |
| Base | `session/s1-exid-v5-review-sheet` tip (needs the exiD v5 pool and the review sheet), or the base branch if Session 1 was merged |
| Session branch | `session/s2-admission-v2` |
| Progress file | `docs/plans/orchestration/progress/session_2_progress.md` |
| Output folders | `runs/session_2/` (evidence, git-ignored) |

**File ownership.** `src/geotransfer_gap/validation/admit_scene.py`, `shared_admission.py`, `audit_physical_source.py` (v2 code paths only), new modules under `src/geotransfer_gap/corpus/` (`independence_v2.py`, `ledger_v2.py`, `stats_v2.py` or similar), new tests, and new docs: `docs/plans/step_2/2_admission_protocol_v2.md`, `docs/audits/admission_protocol_v2.json`, `docs/audits/admission_v2_tally.md`. Read-only: everything on the frozen list, `configs/reviews_human_v1/` (Iñigo's answers), and the Session 1 outputs in `runs/session_1/`.

**Background to read (only these):**
- The assessment doc, sections "Bottleneck 1: why German yield is low" and "Bottleneck 1: proposals" (C, D, E).
- `docs/audits/german_200_v1_final_yield_report.md`, sections "Primary funnel" and "Arm".
- `docs/audits/w5a_exid_source_expansion_report_v5.md` (from Session 1).
- `docs/audits/geographic_failure_multidataset_round_w5_source_batch_v1.md`, section "Result".

**Required inputs:** `runs/german_200_overnight/v1_final/primary_candidate_index.json` (200 rows), the v1 candidate run folders it points to, `runs/session_1/exid_v5/` candidate pool and receipt, `configs/reviews_human_v1/` (may be partly filled).

**Guiding invariant.** v2 adds tiers and reroutes some cases to review. It never turns a v1 rejection into a pass without saying which v2 rule did it and why. The reactive tier is exactly the v1 technical gate, so on v1 evidence it must reproduce v1's 39 technical passes.

---

## M1. Write the v2 protocol before any code (Sonnet 5.5, high)

Write `docs/plans/step_2/2_admission_protocol_v2.md` (readable) and `docs/audits/admission_protocol_v2.json` (machine-readable, the one code reads). Contents:

1. Version id `geotransfer_admission_v2`, effective date, and the statement that v1 files are frozen and unchanged.
2. **Tiers.** `log_replay`: every v1 technical check run with Expert (log-replay) traffic, including the Expert-traffic counterfactual, but not `hybrid_lifecycle` or `hybrid_counterfactual`. `reactive_smart`: `log_replay` plus the hybrid-startup checks, which is exactly the v1 gate. A scene records `tiers: {"log_replay": pass|fail|not_run, "reactive_smart": pass|fail|not_run}`. Rule: a `reactive_smart` pass implies a `log_replay` pass.
3. **Counting.** A scene counts toward 100 + 100 when `log_replay` passes, physical and geometry gates pass (with Ped A), human review says `accept`, and independence level is at least `L1` (M4). Arms: Interactive100 and Random100, as in v1.
4. **Ped A rule**, in the exact words of the decision table, plus the definitions: imputed = the source actor's `dimension_imputed` flag (`src/geotransfer_gap/sources/ind.py:68`); centre = the pedestrian's source centre at each overlap step; inside = inside the vehicle's box polygon at that step; ego distance = the audit's existing `minimum_ego_box_gap_m` with the existing 3.0 m threshold.
5. **Independence levels** (M4) and the bootstrap (B = 2000, seed 20261202, resample recordings with replacement, 95% percentile interval).
6. What v2 does not change: conversion, the 0.6 m simulation box, all other physical checks, all thresholds.

Acceptance:
```bash
.venv/bin/python -c "import json; d=json.load(open('docs/audits/admission_protocol_v2.json')); print(d['version'], sorted(d['tiers']), sorted(d['independence_levels']))"
# → geotransfer_admission_v2 ['log_replay', 'reactive_smart'] ['L1', 'L2', 'L3']
```
Your review checks each section against the decision table above, word for word where it quotes Iñigo.

## M2. Admission tiers, 1A (Sonnet 5.5, high)

Substeps:
1. Add `--protocol {v1,v2}` to the admission gate (`geotransfer validate technical`, `admit_scene.py`). v1 stays the default and its code path and outputs don't change.
2. Under v2, one gate run evaluates both tiers from the same evidence and writes `admission_v2.json` next to the v1 files, with the tiers, the per-check results that decided each tier, the protocol SHA and `protocol_version: "v2"`.
3. A read-only re-judge command takes a v1 candidate folder, reads its saved reports (`testing/admission_hybrid_startup.json`, `counterfactual_probe.json`, `counterfactual_hybrid_probe.json`, ...) and writes the v2 tier result to `runs/session_2/rejudge/<candidate_id>/admission_v2.json`. It never writes into the v1 folder.
4. Tests: v1 output for a fixture is byte-identical before and after; a fixture failing only the hybrid checks gives `log_replay: pass, reactive_smart: fail`; a fixture failing the Expert counterfactual fails both tiers; the implication rule holds on all fixtures.

Acceptance:
```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools        # all pass
docs/plans/orchestration/check_frozen.sh                            # → FROZEN OK
```
Dry run on the 200 v1 primaries (read-only), summarised in `runs/session_2/rejudge/summary.json`:
- `reactive_smart` passes = **39**, the same identities as v1's technical passes. Any difference is a bug.
- Among v1's 36 technical rejections, the number that pass `log_replay` is reported per failing check. The assessment measured 31 that pass the Expert counterfactual; that is a sanity reference, not a target.

## M3. Pedestrian option A in the physical audit (Sonnet 5.5, high)

Substeps:
1. In `audit_physical_source.py`, under v2 only, classify each overlap pair that involves an actor with `dimension_imputed = true`:
   - `imputed_box_contact`: the pedestrian centre is outside the vehicle box at every overlap step. Logged, does not block.
   - `review_imputed_vru`: the centre is inside the vehicle box at some step, and `minimum_ego_box_gap_m ≥ 3.0`. Routed to human review.
   - Rejected as in v1: the pair is within 3.0 m of ego.
   All other pairs follow the v1 rules unchanged.
2. Each pair records its class, the step and distance where the centre came closest to or inside the car, and `dimension_imputed` for both actors.
3. Tests with synthetic geometry for all three branches, a cyclist with imputed dims (same rule), a vehicle–vehicle pair (unchanged from v1) and a pair with real pedestrian dims (unchanged from v1).
4. Read-only dry run over the v1 rows that saved a physical audit, written to `runs/session_2/ped_a_dryrun/summary.json`.

Acceptance:
```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools        # all pass
```
- The dry run reports how the 77 v1 physical rejections redistribute (still rejected / review / logged only), and separately the 19 rows whose only blocker was an imputed pedestrian box.
- As a cross-check, the assessment found the pedestrian centre inside the car in 22 of 73 VRU–vehicle non-reviewable overlaps. A big difference needs an explanation in the report.
- No row moves to "pass" through Ped A alone. At most it moves to review.

## M4. Independence 2B, the per-scene log, and cluster bootstrap (Sonnet 5.5, high)

Substeps:
1. `src/geotransfer_gap/corpus/independence_v2.py`: given candidate rows (dataset, recording, ego track, first and last frame, interaction actor ids, moving context track ids) in a fixed seeded order, select greedily so every selected scene meets **L1**:
   - `L1` (v2 minimum): unique ego track per recording; the ego is not the ego or interaction actor of a time-overlapping selected scene; the interaction actor is not the interaction actor of another selected scene in the same recording.
   - `L2`: L1, and no time overlap with any other selected scene in the same recording.
   - `L3`: L2, and moving context tracks are disjoint from every other selected scene (the v1 rule).
2. **Per-scene log** (one JSONL line per selected scene, also copied into the ledger row): `level` (the strictest level the scene meets given the others), `recording`, `ego_track_id`, `interaction_actor_ids`, `overlapping_scene_ids`, `shared_context_scene_ids`, `shared_context_track_count`. Nothing more. It must let anyone filter to L2 or L3 later without re-running.
3. `stats_v2.py`: `cluster_bootstrap(values, clusters, B=2000, seed=20261202)` returning the estimate and the 95% percentile interval, resampling recordings with replacement.
4. Tests: a hand-built recording where each level gives a known selection; two runs with the same seed select the same rows; a level never reports stricter than its checks support; the bootstrap is deterministic for a seed, gives a zero-width interval with one cluster, and matches a known small example.

Acceptance:
```bash
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools        # all pass
```
- Supply check on inD with the frozen D3 reservoir inputs (read-only), in `runs/session_2/independence_supply.json`: L3 gives the v1 cap (111 Interactive, 272 Random) within ±2, explaining any gap. L1 and L2 counts are reported next to it.

## M5. v2 ledger and re-tally (Sonnet 5.5, high, for the ledger; Haiku 5.5, medium, for the tables)

Substeps:
1. Build `runs/session_2/ledger_v2.jsonl`, one row per scene, joined by `source_window_identity_sha256` (or the exiD and rounD equivalent):
   - inD v1 rows re-judged under v2 (M2 tiers, M3 physical classes), flagged `retrospective: true`.
   - Iñigo's answers from `configs/reviews_human_v1/` (decision, reviewer, time). Rows without an answer are `awaiting_human_review`.
   - exiD v5 candidates (Session 1 pool) and the frozen rounD W5 batch as supply, status `not_run`. They count toward nothing yet.
   - Each row's independence log from M4, and `protocol_version`.
2. Write `docs/audits/admission_v2_tally.md`:
   - The headline: counted scenes per arm, out of 100 + 100, prospective and retrospective shown separately.
   - A table of dataset × arm × status (counted, log-replay pass awaiting review, reactive pass, rejected by reason, not run).
   - Counts at L1, L2 and L3, so a stricter filter is visible at a glance.
   - Pass rates with recording-cluster bootstrap intervals.
   - The gap: how many more counted scenes each arm needs, and the candidate supply per dataset at the observed yields (labelled as a projection).
3. Next-batch proposal for Iñigo (a short section): which datasets and families to run next under v2, with batch sizes. Don't start it.

Acceptance:
```bash
.venv/bin/python -c "
import json,collections as c
rows=[json.loads(l) for l in open('runs/session_2/ledger_v2.jsonl')]
ind=[r for r in rows if r['dataset']=='inD' and r['retrospective']]
print(len(ind), sum(r['tiers']['reactive_smart']=='pass' for r in ind))
print(c.Counter(r['dataset'] for r in rows))"
# → 200 39   (all v1 primaries present; reactive tier reproduces v1)
docs/plans/orchestration/check_frozen.sh                            # → FROZEN OK
```
- Every count in the tally doc traces to a ledger query, and the doc lists those queries in an appendix.
- No row is counted without an `accept` from a human review.

## M6. Wrap-up (orchestrator)

```bash
docs/plans/orchestration/check_frozen.sh                                  # → FROZEN OK
.venv/bin/python -m pytest -q -p no:cacheprovider tests tools             # → all pass
git log --oneline <session base>..HEAD                                    # → one commit per accepted milestone
```
Final report as in the rules, plus the headline tally (counted Interactive / Random, prospective and retrospective), the L1/L2/L3 counts, and the next-batch proposal.

**Out of scope** (follow-ups for the report): running new admission batches on exiD or rounD, the US–German matching cohort (W1d), and the WOMD non-SDC ego change (decision 3A).
