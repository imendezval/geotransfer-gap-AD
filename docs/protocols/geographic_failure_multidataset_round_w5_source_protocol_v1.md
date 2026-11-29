# rounD W5 source batch protocol v1

## Scope and status

This protocol defines a source-only candidate catalog and two ordered primary batches for rounD v1.1. The 24-row cohort is a frozen source-selection artifact pending independent W5 review. It is not an approval for conversion, native replay, traffic validation, behavioral analysis, or replacement of rejected rows. Source data and maps are read-only.

The experiment namespace is `round_w5_source_batch_v1`; dataset identity is `round` / `1.1`. The protocol is separate from inD and does not change the inD queue or defaults. Source discovery does not read conversion files, W4 replay results, planner outcomes, or controller performance.

## Source unit and evidence

Each recording is scanned on a fixed grid of 9-second inclusive crops: source frames `[start, start + 225]`, with `start` at multiples of 500 source frames (20 seconds) from frame zero. The converter's 91-sample grid is retained at 2.5 source-frame spacing, equivalent to 10 Hz from a 25 Hz source. A crop has at least 275 source frames (11 seconds) between its inclusive end and the next crop start.

Each crop yields at most one eligible source phase. The selected phase is the earliest source-measured eligible event; exact-time ties use family order `vru_crosswalk_transit_copresence`, `mapped_entry`, `mapped_exit`, `mapped_circulation`, `mapped_approach_control`, `site0_mapped_control`, then ego and target IDs. Candidate ego rows must have 91/91 source samples, at least 10 m source path, positive source dimensions, all oriented-box corners inside the supported road or bus-lane polygon union for all 91 samples, and a directed start-to-goal route where the family requires one. The exact per-window measurements and exclusions are preserved in the catalog.

All source-context actors are reconstructed with `geotransfer_gap.corpus.source_only_protocol.source_context_actors` after applying the rounD class map from `LevelXSource`:

| rounD source class | source-context class |
|---|---|
| car | car |
| truck, van, bus, trailer, motorcycle | truck_bus |
| pedestrian | pedestrian |
| bicycle | bicycle |

The shared source-context rule keeps supported actors with at least two raw rows, at least two valid sampled frames, and at least 1 m raw path. Every moving context actor is retained without a radius cut. The named ego and designated VRU target are unioned into the row identity set. Source gaps are retained as explicit technical blockers; they do not cause outcome-dependent replacement.

Positions, path length, dimensions and distances are in metres; source velocity is metres per second; source heading is degrees and is unwrapped in radians for angular measurements. Source time is `frame / 25`. Recording origins and source/map files are pinned per recording.

## Map and phase rules

The source map is selected only by rounD recording location and the pinned LevelX source boundary. Road routes use supported `road` and `bus_lane` lanelets and the exact directed successor graph emitted by `LevelXSource.make_roads`. The cycle core is the largest directed strongly connected component with at least six lanes, with ties broken by minimum lane ID; its lane-center angles must cover at least 240 degrees around their measured mean center. Source centers are matched to the nearest supported lane centerline within 3 m; direct phase edges must exist in the directed graph. No route edge is inferred or added. Every oriented ego box is checked against the union of supported road polygons.

- `site0_mapped_control`: generic moving-vehicle control at the crop's middle sample. Site 0 has no supported multi-lane cycle component or emitted crosswalk polygon, so this phase carries no roundabout claim.
- `mapped_approach_control`: at least 10 samples on a directed incoming lane and at least 5 m reduction in source-center distance to the cycle core, in a crop without another mapped entry, exit, or circulation phase.
- `mapped_entry`: a source lane transition along a direct directed edge from an incoming lane into the mapped cycle core.
- `mapped_exit`: a source lane transition along a direct directed edge from the cycle core to an outgoing lane.
- `mapped_circulation`: at least 30 sampled centers matched to cycle-core lanes and at least 90 degrees of unwrapped source angular travel around the measured map-core center, in a crop with no entry or exit phase.
- `vru_crosswalk_transit_copresence`: a contiguous raw VRU center path enters and exits an emitted crosswalk polygon, spans at least 1 m outside-to-outside, and has a supported moving vehicle center within 25 m at the crossing event. The row records co-presence only. Right-of-way, perception, yielding intent, compliance and safe behavior remain unknown.

These are source geometry phases. None establishes a legal right-of-way, a meaningful interaction, an intended maneuver, or simulator route parity.

## Identity, hashes and row schema

`identity_sha256` is `source_window_identity_sha256` from `src/geotransfer_gap/sources/levelx_task_selection.py`. It hashes canonical JSON containing string `dataset`, string `version`, integer `site`, `recording`, `ego_track_id`, string `family`, and integer inclusive `first_frame` and `last_frame`.

`source_window_rows_sha256` uses the same canonical identity plus every original CSV source row in the inclusive crop, in file order, with row keys sorted and original CSV field values represented as strings. It does not include derived columns. Per-recording `source_files` independently pins `tracks_csv`, `tracks_meta_csv`, `recording_meta_csv`, `lanelet2_map`, and `opendrive_map`, each as `{path, sha256}`.

The shared helper file is pinned at SHA-256 `a8f06ffca664537429f12cfe43cb780fe3e199062daf093c8dd64dae27ae9efd`. It provides identity and raw-window hashing, source-mask hashing, full moving-context identity, pairwise temporal/shared-track conflict checks, deterministic score ordering and batched selection.

`primary_batches.json` uses schema `geotransfer-gap-round-source-primary-batches-v1` and has top-level keys `schema`, `selection`, `primaries`, `reserves`, `independent_reserve_order`, and `independence_pairs`. Primary rows preserve ordered fields for dataset/version/site/recording, ego/family/inclusive source window, identity and row digests, batch and within-batch rank, source/map files and evidence, route and geometry measurements, full moving-context IDs/masks, source blockers, and independent `source`, `conversion`, and `native` statuses. The `source_phase_evidence` object is embedded in the row; it has no separate evidence path. The raw row digest and whole-file hashes bind that evidence to the source release.

Primary statuses are `source_eligibility_status=eligible_source_only`, `source_status=preregistered_source_candidate_only`, `conversion_status=not_run`, and `native_status=not_run`. No row is labeled behaviorally successful or approved.

## Deterministic rank, caps and reserves

Per-batch family quotas, in selection order, are 4 site-0 controls, 2 approach controls, 2 entries, 1 circulation, 1 exit, and 2 mapped VRU co-presence candidates (12 total). Fallback order is entry, exit, circulation, VRU co-presence, approach, then site-0 control. Family shortfalls are reported and may be filled only by this source-only order; technical results cannot change the queue.

The helper orders candidates by descending source-only score `(phase_valid_fraction, map_support_fraction, evidence_fraction, event_strength)`, then stable site, recording, ego, frame, identity digest and raw-window digest. The four score values are `1.0`, the 91-sample center-in-road fraction, `1.0`, and `min(1, source_path_m / 50)` respectively. Selection uses least-used site then recording counts before this stable rank. The cohort-wide caps are at most 14 primaries per site and 6 per recording. The source release has 22 site-0 recordings and one recording at each of sites 1 and 2, so these caps allow a 12/6/6 or 14/5/5 site distribution when all 24 slots are supported; actual site and batch distributions are reported without enforcing replacements.

Every selected pair from the same recording must have nonoverlapping inclusive crops, at least 250 frames (10 seconds) between crop endpoints, and no shared moving source-context track ID. The grid itself leaves 275 frames (11 seconds) between adjacent inclusive crops. Primaries and reserves are frozen in source order; no automatic technical replacement is authorized. `reserves` is the complete ordered list of all non-primary candidates and can contain primary conflicts (12 of its first 48 rows do in the v1 output). `independent_reserve_order` is a separate filtered order built by checking each reserve against all primaries and every previously retained reserve. Its first 48 rows are conflict-free. Both orders and their conflict evidence are preserved; do not treat the first 48 entries of `reserves` as the independent reserve set.

## Rerun and audit commands

From the `geographic/round-batch` worktree:

```bash
PYTHONPATH=src MPLCONFIGDIR=/tmp/geotransfer-round-mpl OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  tools/catalog_round_source_tasks.py \
  --source-root /home/inigo/data/git/repo/student-project/data/levelxdata \
  --output-dir /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/round_batch/<fresh-output> \
  --fresh

PYTHONPATH=src MPLCONFIGDIR=/tmp/geotransfer-round-mpl OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  tools/audit_round_w5_source_batch.py \
  --primary-batches /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/round_batch/<output>/primary_batches.json \
  --run-receipt /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/round_batch/<output>/run_receipt.json \
  --output /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/round_batch/<output>/independent_audit_replay.json
```

The audit reads only the already selected rows. It does not discover, rank, or replace candidates. It recomputes source identities, raw-row hashes, source-context actor sets and masks, file hashes, site/recording caps, and all primary-pair temporal/shared-track conflicts.
