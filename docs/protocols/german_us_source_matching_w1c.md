# German–US source matching W1c protocol

**Status:** prospective protocol pinned for review; no W1c population analysis has run. The canonical parameters and predecessor hashes are in [`german_us_source_matching_w1c.json`](german_us_source_matching_w1c.json).

## Scope and population boundary

W1c adds a source eligibility layer after the W1a phenotype screen. It does not change W1a's feature values, task bins, horizon, sample rate, step-85 goal, exact geometry class, calipers, or deterministic pair selector. The source gate will reverify identities for the same 512 raw WOMD records (the same 16 shards, 32 records per shard across two stages), then rich-recheck only the ten records W1a marked `candidate_eligible_for_new_count`. It will reevaluate the same 411 German feature windows. The historical 16-scene German anchors stay separate, and no new cohorts are added.

This boundary is deliberate: W1c is conditional on the old ten-record phenotype set. It cannot recover other records that W1a rejected because of its all-valid actor, dimensions, map-feature, linkage, or source-flag screens. A zero W1c match therefore means no eligible match within that frozen prefiltered population; it does not establish that the wider source release has none.

The new source dispositions are computed before pair matching. Pair-feature comparisons reuse the pinned W1a `pair_diagnostic` function read-only after verifying its source hash. The current matrix worker does not support these arbitrary WOMD validation routes; a source-eligible pair is still a review candidate and does not authorize worker or native execution.

## Actor evidence

All actor calculations use only source-valid states at the same recorded time. Invalid samples remain absent. A gap splits a run; no source trajectory is interpolated or extrapolated across it. Each observed pairwise sample records lane relation, direction, signed longitudinal box gap, relative speed along the ego heading, and dimension values/provenance.

For a control candidate, a confirmed lead exposure requires at least five consecutive 10 Hz samples with a measured same-lane or directly verified same-direction successor relation, actor center ahead of the ego, lateral separation no greater than 3.5 m, heading difference no greater than 15°, and a signed longitudinal box gap no greater than 30 m. Five timestamps span 0.4 s from the first to last observation. This is a reason to withhold `uncontested_control`; it does not establish a braking response, a following subtype, a maneuver onset, or a legal duty.

Relevant evidence shorter than five consecutive samples, validity gaps in an otherwise plausible near-lead episode, uncertain lane relations, or missing/imputed dimensions cannot establish a clear control. When dimensions are unknown, the conservative unresolved bound is the existing W1a forward traffic corridor: up to 50 m ahead and 10 m laterally, with compatible direction and a same or unknown directed lane relation. Known different lanes are retained as context, not silently counted as a same-lane leader.

Following remains a separate family. Only source-verified `braking_response` is in scope. It requires the complete scored actor and ego series at steps 10–85, measured dimensions, a complete source-observed response interval, the frozen W1a 3–50 m initial-gap support, and at least 80% map-directed same-lane support over the 76 samples. The response interval itself must stay on the same directed lane or a directly verified same-direction successor route. A partial control exposure never becomes following. Stop-and-restart, constrained following, crossing, separate turning tasks, and ambiguous tasks remain outside this shared pair scope. The frozen `curved_or_turning` path geometry bin remains eligible for either in-scope task family.

## Map and rule evidence

The German check uses the original Lanelet2 polygons and directed routing to map each observed ego/actor position, the ego box footprint, crosswalks, route lanes, and direct conflict/following relations. It records regulatory-element roles and referenced signs or stop lines attached to route/occupied lanelets.

The WOMD check uses source lane centerlines and directed `entry_lanes`/`exit_lanes`, stop-sign lane associations, crosswalk polygons, route-lane dynamic signal states, and possible conflicting lane movements. WOMD does not encode a general yield/right-of-way regulatory element. If a relevant conflict is present without a represented control, the source status is unresolved. The screen does not invent a yield rule.

Each map record reports `rule_exposure` separately from `applicability`. A route-linked regulatory element, stop sign, signal, or crosswalk is evidence of map context; it does not by itself prove a duty or violation. If rule roles conflict or applicability cannot be established from the source, retain that ambiguity. A clear control needs complete map coverage and no route-linked rule/crosswalk context or unresolved conflict.

Each source window receives one disjoint disposition: `exposure`, `coverage_unavailable`, `unresolved`, `eligible_clear`, `eligible_braking_response`, or `task_outside_frozen_scope`. Evidence reasons may overlap, but aggregate exclusion and unresolved counts will use these disjoint dispositions.

## Known regression cases and fixture plan

These are known W1b source findings used to define positive and negative checks. They are not new W1c outcomes.

| Case | Expected W1c gate behavior | Source basis |
|---|---|---|
| inD Location 4 / rec6 / ego378, W1a WOMD `d62d57e3dbb6015d` | Withhold from clear control on sustained compatible lead exposure; separately retain route-linked map context and unresolved rule applicability. Do not assign following. | Vehicle 377 is direction-compatible and within 3.5 m laterally for 64/64 valid steps 10–73; vehicle 376 for 47/47 steps 10–56. Their minimum same-step oriented-box clearances are 12.10 m (step 18) and 27.15 m (step 10). The ego box intersects crosswalk 1140 at steps 50–54 and crosswalk 1158 at steps 84–85; route lanelet 1025 is linked to priority-road relation 1171. Exact lane relations are rechecked in W1c. |
| inD Location 4 / rec5 / ego155, W1a WOMD `6a2cefc24625c08b` | Withhold as route-linked map/crosswalk exposure; keep applicability unresolved. Do not assert whether a yield duty was active. | Ego lanelet 1024 occurs at steps 34–45. Relation 1173 assigns it a `yield` role against lanes 1086/1085, while relation 1171 also lists lanelet 1024 as `right_of_way`. Yield sign way 100261 is 18.11 m from the ego path. Crosswalk 1140 intersects the ego box at steps 47–51 (center step 49). |
| Synthetic clean control fixture | `eligible_clear` only with complete actor/map coverage, no relevant actor exposure, no route-linked control/crosswalk, and no potential conflict. | Negative algorithm fixture; not a new source candidate. |
| Synthetic short/gapped lead fixture | `unresolved`, never clear and never following. | Four relevant samples or two episodes split by an invalid step; no gap filling. |
| Synthetic complete braking response | `eligible_braking_response` only with full steps 10–85, source-measured dimensions, ≥0.80 directed same-lane support, and the complete lead/ego speed response. | Positive algorithm fixture; a separate task class from control exposure. |
| Synthetic relevant vehicle with unknown dimensions/lane | `unresolved` inside the frozen 50 m forward / 10 m lateral context bound. | Negative algorithm fixture for incomplete evidence. |

The exact two W1b windows and the unchanged W1a population will be source-rechecked only after review of this protocol and its fixtures. Counts will show both layers: (1) raw WOMD identities and the W1a ten-candidate phenotype prefilter, and (2) W1c source eligibility, per-stage WOMD counts, all 411 German dispositions, class-specific pair denominators, W1a feature passes, and final source-eligible pairs. German site/recording identities will be retained. The WOMD Scenario proto has no recording/log ID, so US recording independence remains unknown.

The run, if approved, uses the pinned venv, a single sequential TFRecord reader, and one CPU thread for TensorFlow/OpenMP/BLAS. It reads no planner outcomes, loads no model, downloads nothing, and writes only under `runs/geographic_failure_multidataset/integration_v1/matching/`. If no source-eligible pair remains, the pilot stops and reports the bottlenecks. Any eligible pair is sent for exact evidence review before worker or native work.
