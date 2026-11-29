# rounD W5 source-only batch v1

## Result

The source-only selector produced 24 ordered primaries, 12 in each batch, and a separately filtered order of 48 independent reserves from rounD v1.1. The independently recomputed audit passed. This is a frozen source-selection artifact for independent review; it is not a W5 source gate acceptance and authorizes no conversion, native replay, traffic check, semantic approval, or technical replacement.

The scan used the exact producer bytes with SHA-256 `1d135f30ae3e5237293fd2d0dd399ecd0fda1d4bcabcc4a931b105177c46adb4`. The run receipt records actual Git HEAD `76424e5c9a96608f23cc0348ae2bc8b5cb2cee6e` separately and reports that the worktree was dirty. The source selection file was untracked during the scan; its recorded SHA now binds the exact bytes committed with this report. The fixed window grid, definitions, ranking, quotas, and caps were in that producer before the scan. No W4 replay result, conversion output, or controller outcome was read.

## Source and map inventory

The scan examined all 24 rounD v1.1 recordings, 1,190 fixed source crops, all three recording sites, and their source/map files. Recording 0 is site 1, recording 1 is site 2, and recordings 2–23 are site 0. The crop is 226 inclusive 25 Hz frames (9 seconds); eligible sample points are 91 at 10 Hz. Input files are read-only and their paths and SHA-256 values are recorded per recording in `recording_inventory.json`.

| Site | Recordings | Supported road lanelets / directed links | Other tagged lanelets in source map | Supported SCC core | Emitted crosswalks |
|---|---:|---:|---|---:|---:|
| 0 | 22 | 102 / 98 | 9 walkway | none; maximum SCC size 1 | 0 |
| 1 | 1 | 62 / 67 | 10 walkway, 9 emergency lane | 9 lanes | 4 |
| 2 | 1 | 93 / 94 | 33 walkway, 24 bicycle lane | 15 lanes | 12 |

The source map pairs are pinned by these Lanelet2 / OpenDRIVE SHA-256 digests:

- Site 0: `7b9d9632b65b665723fede58ee44bf118c08762ffaca909aae642efe443d4fbc` / `d4171b57f84fa1a50efd63c83082e08b6671be1c507f25abcdeba0727965ce13`
- Site 1: `040a13eb9e623a6474391d72e84412838d5a04d4993369ec2c535ea4114130a0` / `79f45b7584ca33e62591b1115780266c0866f6d60fe177ce5ad8d4cf2c8f58fc`
- Site 2: `7950619590d1ab65cb178afdf82c58bbf9ff14f6571872d2da7787e0230ab965` / `07fa29b9c97dbba39485dede4fe43711cb2b61171de0ac19c4c867f3f6c7f0a5`

Site 0 therefore contributes generic mapped moving controls only. Site 1 and site 2 have a directed multi-lane core in the supported map representation. These graph/map facts do not establish that every source trajectory follows a supported route or that a mapped interaction has legal right-of-way.

## Source candidate supply and exclusions

Each crop contributes at most one earliest eligible phase under the protocol in [the source protocol](../protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md). Out of 1,190 crops, 860 met the source-only candidate gates; 330 had no eligible candidate in that fixed crop grid. The disjoint recorded exclusion reason sets were:

| Exclusion reason set | Crops |
|---|---:|
| no source-measured eligible phase | 123 |
| ego box outside supported road polygon | 78 |
| ego box outside supported road polygon and source start-to-goal route unreachable | 72 |
| source start-to-goal route unreachable | 57 |

Eligible one-phase candidate supply was 810 site-0 generic controls, 8 mapped entries, 34 mapped circulation phases, 7 mapped exits, 1 VRU crosswalk co-presence, and 0 approach controls. The approach definition requires at least 10 incoming-lane samples and at least 5 m approach-distance reduction in a crop with no other mapped entry, exit, or circulation phase. Zero candidates under this definition does not imply that the full recordings contain no approaches. One crosswalk candidate reflects the strict requirement for a contiguous raw VRU center path entering and exiting an emitted polygon in one crop, plus a supported moving vehicle within 25 m.

The selected VRU row is site 1 / recording 0, ego 71 (car), target 21 (bicycle), frames 3000–3225. The target center crosses emitted crosswalk lanelet 1073 during frames 3089–3107, with 4.10 m outside-to-outside center span. The closest selected vehicle center is 22.09 m away at the crossing event. This is recorded as source co-presence only; it is not evidence of a conflict, yielding, right-of-way, or safety.

All 24 selected ego boxes pass the source oriented-box/map polygon gate for all 91 samples and all selected rows have positive source dimensions. Selected context has 4–22 moving actors per crop (312 actor masks across the cohort; mean 13). No selected row reports a raw-frame gap blocker. Twenty-two rows have a reachable nearest-start-to-goal route flag. Two `mapped_entry` rows have a false full start-to-goal flag but preserve the measured direct incoming-to-core directed edge; they remain explicit route-coverage limits for later technical review.

## Frozen primary order

The cohort uses the source-only family quotas and fallback order in the protocol, a global site cap of 14, recording cap of 6, and the shared helper's diversity ordering. The unequal number of site recordings is handled through explicit caps rather than copying an inD site/recording cap. The observed distribution is:

| Batch | Site 0 | Site 1 | Site 2 | Family counts |
|---|---:|---:|---:|---|
| B1 | 4 | 4 | 4 | 4 site-0 controls, 5 entries, 1 circulation, 1 exit, 1 VRU co-presence |
| B2 | 8 | 2 | 2 | 8 site-0 controls, 2 entries, 1 circulation, 1 exit |
| Total | 12 | 6 | 6 | 12 controls, 7 entries, 2 circulation, 2 exits, 1 VRU co-presence |

The B2 site mix reflects the fixed family quota plus declared fallback order; it was not changed after observing the output. The primary target was reached in both batches. Family quotas were short by two approach rows and one VRU row in B1, and by two approach rows and two VRU rows in B2. The frozen fallback filled those slots without exceeding caps. Site-0 controls are spread across recordings 2–13, one row each; site 1 and site 2 each contribute six rows from their sole recording.

The selector retains all 836 non-primary candidate rows in the complete immutable `.reserves` order. That list is not an independent-reserve list: 12 of its first 48 rows conflict with primaries. A separate `independent_reserve_order` filters the complete list against all primaries and each previously retained reserve; all 48 rows in this filtered order have zero conflicts with primaries and with one another. Both orders remain preserved, and neither authorizes a replacement. Temporal/shared-track independence is checked within recording: every pair has at least 250 source frames between inclusive endpoints and no shared moving context IDs. The actual minimum same-recording gap is 275 frames (11 seconds). The cohort-wide cap check is site ≤14 and recording ≤6.

## Independent audit

`audit_round_w5_source_batch.py` independently reread the selected source windows and passed:

- 24/24 canonical identity and exact raw-row digests recomputed.
- 24/24 converter-context actor sets and full moving-context ID sets matched.
- 312/312 stored actor masks recomputed.
- 48 unique tracks, metadata, recording-metadata, and map input files rehashed.
- All 276 primary pairs checked; zero temporal or shared-moving-track conflicts.
- Site and recording caps matched; conversion and native statuses remain `not_run`.

The audit is additive at `runs/geographic_failure_multidataset/round_batch/source_scan_001/independent_audit_v1.json`; it does not modify the original scan outputs or rerank the cohort. There was one post-scan, unsaved two-recording source-only smoke of an alternate approach predicate after noticing zero approach supply. It was not used in the selection. That diagnostic found four approach candidates in recording 0 and none in recording 1; the experimental predicate was discarded, and the tracked producer SHA was restored to the exact scan SHA. The frozen primary/reserve files and protocol rules were not changed. Any future revised approach definition requires a separately reviewed, versioned source selection.

## Evidence files and rerun commands

The original ignored scan is under `runs/geographic_failure_multidataset/round_batch/source_scan_001/`:

| File | SHA-256 |
|---|---|
| `candidate_catalog.json` | `63fdf9e9299a019222c116ab26d1fc44ee6f8e7d0f066c16a335df1b36328745` |
| `primary_batches.json` | `9501d7c7628bc3e1fe214d0e84c3915800190c5cc58c9aab48a626d65ddc74ee` |
| `recording_inventory.json` | `7b11741a66178fc79a3fbc834bf0ce305cd2e9d5f58328539a4c5908e40702c1` |
| `selection_summary.json` | `d33688b426f967123e0a29ba7f6d4321d3ded0d0c11d4e96aab34a9f528defa8` |
| `run_receipt.json` | `91760905da06fa10cda52e1f83fc42a004bfc7bc0bac501f0441f9967f8c450f` |
| `independent_audit_v1.json` | `556d0326f236957c8b964d052a30779bbdf6fd70aa620e6b22da639d51ff3b5b` |

The run receipt binds the producer SHA, helper SHA, all source inputs, and all original scan output hashes. From the `geographic/round-batch` worktree, use the commands in the [protocol](../protocols/geographic_failure_multidataset_round_w5_source_protocol_v1.md) with a new output directory. The independent audit command targets an existing output and a new audit receipt path; it does not alter the cohort.

No conversion, native, traffic, or behavioral validation has been run for this cohort. Independent W5 source review remains required before any later batch execution.
