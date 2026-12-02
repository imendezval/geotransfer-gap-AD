# Admission protocol v2 (`geotransfer_admission_v2`)

Effective 2026-12-02. Status: frozen. Machine-readable twin, the one code reads: [`docs/audits/admission_protocol_v2.json`](../../audits/admission_protocol_v2.json). If the two disagree, the JSON wins and this file is a bug.

**v1 is frozen.** v1 files (German-200 v1 selection, queues, gate outputs, receipts, evidence index, the v1 gate code path) are frozen and unchanged. v2 writes only new files, and every v2 row records `protocol_version` (value `"v2"`).

## Decisions (Iñigo, 2026-12-02, word for word)

| Id | Decision |
| --- | --- |
| 1A | Separate log-replay and reactive admission tiers. 100 + 100 counts the log-replay tier. Each scene is tagged with the tiers it passes. |
| 2B | Independence by unique ego, non-overlapping ego windows and a unique interaction actor, with recording-level (cluster) bootstrap statistics. Each scene logs its independence level simply, so stricter filtering stays possible later. |
| Ped A | Keep the 0.6 m pedestrian box in the simulator. The physical audit judges an imputed-box contact by the pedestrian's centre point: centre outside the car is logged only; centre inside the car and ≥ 3 m from ego goes to human review; within 3 m of ego is still rejected. |

Two readings confirmed by Iñigo (2026-12-02):

- "Non-overlapping ego windows" means: within one recording, a track is ego in at most one scene, and a scene's ego track is not the ego or the interaction actor of any other selected scene whose window overlaps in time. Time overlap between scenes with different, unrelated egos is allowed and logged.
- v1 evidence under v2: v1 rows may be re-judged under v2 from their saved evidence (read-only) into a separate v2 ledger, flagged `retrospective: true` and always reported separately from prospective rows.

## 1. Tiers (1A)

Background (verified on saved evidence, `src/geotransfer_gap/validation/admit_scene.py` lines about 990-1040). The v1 German-200 gate ran with `--traffic-protocol hybrid_startup`. Its technical set is every check it computes except `research_only_checks`. Under `hybrid_startup`:

- `counterfactual_lifecycle` and `exists:counterfactual_probe.json` are diagnostic-only.
- Technical hybrid checks (five): `exists:lifecycle_trace_hybrid_startup.json`, `exists:counterfactual_hybrid_probe.json`, `hybrid_trace_current`, `hybrid_lifecycle`, `hybrid_counterfactual`.
- `hybrid_us_mechanical_parity` stays research-only.

| Tier | Definition |
| --- | --- |
| `reactive_smart` | Exactly the v1 technical gate under `hybrid_startup` (`technical_admitted`). Rule: the `log_replay` v1-derived checks plus the five hybrid checks. The two v2 checks below are not part of it. |
| `log_replay` | Every v1 technical check except the five hybrid checks, plus two v2 checks: `exists:counterfactual_probe.json` and `expert_counterfactual_lifecycle`. |

`log_replay` is defined by exclusion, because some v1 checks are conditional.

**Always present** in the 115 saved v1 gates (35 names, plus the five hybrid ones for `reactive_smart`):
`exists:evaluation_contract_expert.json`, `contract_current`, `evaluator_settings`, `behavior_bench_clean`, `exists:validation.json`, `binary_round_trip`, `ego_route`, `no_actor_crop`, `continuation_goals`, `goal_placed_near_window_end`, `background_goals_clear_source`, `exists:map_audit.json`, `geometry_source_current`, `legal_lateral_route_permissions_current`, `geometry`, `exists:map_semantics_audit.json`, `semantics_current`, `exists:physical_source_audit.json`, `physical_source_current`, `ego_boundary_clear`, `source_box_overlaps_resolved`, `exists:replay_validation.json`, `round_trip_replay`, `exists:evaluation_replay_probe.json`, `evaluation_replay`, `exists:spawn_evaluation_validation.json`, `births_and_exits`, `exists:parked_evaluation_validation.json`, `parked`, `exists:lifecycle_trace_expert.json`, `expert_trace_current`, `expert_lifecycle`, `ego_goal_event`, `goal_terminal_consistent`, `refresh_commands`.

**Conditional** (part of the tier only when the gate computes them):

- `exists:reset_evaluation_probe.json`, `repeated_reset`: only with late-arriving tracks.
- `exists:physical_overlap_review.json`: only when `physical_source_audit.json` lists source-box overlaps.
- `physical_overlap_review_current`, `cross_record_aerial_evidence_current`, `physical_overlap_review_complete`: only when that review file loads.

### `expert_counterfactual_lifecycle`

True exactly when `counterfactual_probe.json` has all of: `schema_version == 2`; `binary_sha256`, `evaluation_ini_sha256` and `runtime_source_sha256` equal to the current scene's; `lateral_offset_m == 1.0`; `modes.expert.lifecycle_passed` true. The IDM mode is not log replay and stays diagnostic.

Rationale: v1's `counterfactual_lifecycle` also needs the IDM mode. On the 115 gated v1 rows the Expert mode of `counterfactual_probe.json` and of `counterfactual_hybrid_probe.json` agree in every row (5 fail, 110 pass), while using `counterfactual_lifecycle` would break the implication rule on 1 awaiting row whose IDM mode fails.

### `refresh_commands` under `log_replay`

- Prospective v2 run: refresh errors are recorded per full command line. `log_replay` ignores errors from the hybrid-only commands: `trace_eval_lifecycle.py --traffic-mode hybrid_startup`, `audit_interaction_fidelity.py --traffic-mode hybrid_startup`, and `probe_counterfactual.py ... --include-hybrid --require-hybrid --report-name counterfactual_hybrid_probe.json`. `reactive_smart` counts every error, as v1.
- Retrospective re-judge: the v1 value is kept as is. v1 keyed errors by script name only, so they cannot be attributed (conservative).

### Tier values and record shape

Values: `pass`, `review_pending`, `fail`, `not_run`. A scene record holds `tiers: {"log_replay": <value>, "reactive_smart": <value>}`.

| Value | Meaning |
| --- | --- |
| `pass` | Every check of the tier passes. |
| `review_pending` | Every check of the tier passes except some of `exists:physical_overlap_review.json`, `source_box_overlaps_resolved`, which fail only because a physical overlap review is required and absent. |
| `fail` | Any other outcome with a gate output. |
| `not_run` | No gate output exists (for example a source-screen rejection). |

"Required and absent" is read strictly: the review file is missing and every blocking overlap pair is reviewable (v1 `reviewable_annotation_overlap`, or Ped A class `review_imputed_vru`). A present but stale or incomplete review (`physical_overlap_review_current`/`_complete` failing), or a pair that is not reviewable, is `fail`.

### Implication rules

- `reactive_smart == pass` implies `log_replay == pass`.
- `reactive_smart == review_pending` implies `log_replay` is `pass` or `review_pending`.

A violation is a bug and must fail loudly.

### Prospective output

`admission_v2.json` in `testing/`, next to the v1 gate file. It holds the tiers, the per-check results that decided each tier, the protocol file SHA-256 and `protocol_version: "v2"`. The v1 gate file is still written exactly as v1 would write it.

## 2. Counting

A scene counts toward 100 + 100 when all hold:

1. `log_replay` is `pass`, or `review_pending` resolved by a human `accept`.
2. The physical and geometry source gates pass, with the Ped A rule; a `review_imputed_vru` pair needs the human `accept` too. (Their checks, `exists:map_audit.json`, `geometry_source_current`, `legal_lateral_route_permissions_current`, `geometry`, `exists:physical_source_audit.json`, `physical_source_current`, `ego_boundary_clear`, `source_box_overlaps_resolved`, are already inside `log_replay`; they are named here so a later change to the tier cannot drop them.)
3. A human review in `configs/reviews_human_v1/` says `decision: "accept"`. The reviewer must be a human; the 16 Codex reviews in `configs/reviews/` never count.
4. The independence level is at least `L1`.

Arms: `Interactive100` and `Random100`, as in v1. Prospective and retrospective rows are counted and reported separately.

## 3. Pedestrian option A (Ped A)

Definitions:

- **imputed**: the source actor's `dimension_imputed` flag (`src/geotransfer_gap/sources/ind.py:68`), true when the source length or width is ≤ 0. inD has no VRU dimensions, so pedestrians get 0.6 × 0.6 m and cyclists 1.8 × 0.6 m.
- **centre**: the VRU's source centre at each overlap step.
- **inside**: inside the vehicle's box polygon at that step.
- **ego distance**: the physical audit's existing `minimum_ego_box_gap_m`, with the existing 3.0 m threshold.

| Class | Condition | Effect |
| --- | --- | --- |
| `imputed_box_contact` | Centre outside the vehicle box at every overlap step. | Logged; does not block. |
| `review_imputed_vru` | Centre inside at some step and `minimum_ego_box_gap_m >= 3.0`. | Routed to human review. |
| `rejected_near_ego` | Pair within 3.0 m of ego. | Rejected as in v1. |

Precedence: `rejected_near_ego`, then `review_imputed_vru`, then `imputed_box_contact`. The rule applies to any pair where at least one actor has `dimension_imputed = true` (imputed cyclists too); all other pairs follow v1 unchanged. Ped A never turns a row into a pass on its own; at most it moves it to review.

## 4. Independence (2B)

| Level | Rule |
| --- | --- |
| `L1` (v2 minimum) | Unique ego track per recording; the ego is not the ego or interaction actor of a time-overlapping selected scene; the interaction actor is not the interaction actor of another selected scene in the same recording. |
| `L2` | `L1`, and no time overlap with any other selected scene in the same recording. |
| `L3` | `L2`, and moving context tracks are disjoint from every other selected scene (the v1 D3 rule). |

Selection is greedy in a fixed seeded order. Every selected scene meets `L1`; each scene's `level` is the strictest level it meets given the others.

Per-scene log fields, exactly: `level`, `recording`, `ego_track_id`, `interaction_actor_ids`, `overlapping_scene_ids`, `shared_context_scene_ids`, `shared_context_track_count`.

Bootstrap: `B = 2000`, `seed = 20261202`, resample recordings (clusters) with replacement, 95% percentile interval.

## 5. Unchanged by v2

Conversion, the 0.6 m simulation box, all other physical checks, all thresholds, the v1 gate code path and its outputs.
