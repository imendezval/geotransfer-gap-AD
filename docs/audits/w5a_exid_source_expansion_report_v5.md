# W5a exiD v5 source census (milestone M4)

## 1. Result

The frozen v5 protocol ran on all 93 exiD v2.1 recordings (7 sites; 19, 20, 14, 8, 12, 5 and 15 recordings per site) in fixed order in one process. The receipt has status `complete`, `budget_stop` null and no recording excluded. It read 26,413,873 track rows (5,424,799,427 CSV bytes).

This is a source-only census. Nothing was selected (no quotas, scoring, primaries, reserves or independence ledger; the protocol marks these "not applied", left to Session 2). No conversion, simulation, controller or model evaluation was run (receipt flag `no_conversion_native_or_model_execution` true). The counts show what the frozen definitions found in the source data, not technical feasibility or geographic performance.

As in v4, a phase option is counted before the one-phase-per-ego rule; "chosen" is the one phase kept per ego; "eligible"/"excluded" are the chosen phases that pass/fail the source gates.

| Family | Phase options | Chosen (one per ego) | Eligible | Excluded |
|---|---:|---:|---:|---:|
| Uncontested control | 0 | 0 | 0 | 0 |
| Longitudinal following | 16,754 | 15,465 | 13,615 | 1,850 |
| Leader braking | 74 | 0 | 0 | 0 |
| Leader stop | 0 | 0 | 0 | 0 |
| Entry merge | 937 | 857 | 143 | 714 |
| Exit | 5,697 | 3,132 | 895 | 2,237 |
| Lane-change interaction | 5,580 | 4,667 | 3,781 | 886 |
| **Total** | **29,042** | **24,121** | **18,434** | **5,687** |

Of the 69,430 tracks with source rows, 24,121 are chosen and 45,309 have no supported raw phase option. The 18,434 eligible rows are the rows of `candidate_pool.json`. Exclusion reason occurrences overlap: route transition not supported by map topology 3,774; designated-actor frame gap or duplicate 2,065; lane/heading support below 95% 46; ego length 32 and width 32; designated-actor length 17 and width 17. Entry merge and exit counts should not be used as they stand (section 5).

## 2. Site by family

Each cell is phase options / eligible candidates.

| Site | Recs | Uncontested | Following | Braking | Stop | Entry merge | Exit | Lane change | Total |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 19 | 0 / 0 | 1,281 / 983 | 33 / 0 | 0 / 0 | 0 / 0 | 2,329 / 596 | 643 / 481 | 4,286 / 2,060 |
| 1 | 20 | 0 / 0 | 2,286 / 1,994 | 0 / 0 | 0 / 0 | 937 / 143 | 1,320 / 295 | 1,600 / 960 | 6,143 / 3,392 |
| 2 | 14 | 0 / 0 | 1,886 / 1,483 | 4 / 0 | 0 / 0 | 0 / 0 | 910 / 2 | 1,141 / 839 | 3,941 / 2,324 |
| 3 | 8 | 0 / 0 | 751 / 588 | 4 / 0 | 0 / 0 | 0 / 0 | 176 / 1 | 554 / 379 | 1,485 / 968 |
| 4 | 12 | 0 / 0 | 6,754 / 5,549 | 30 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 451 / 223 | 7,235 / 5,772 |
| 5 | 5 | 0 / 0 | 2,186 / 1,561 | 3 / 0 | 0 / 0 | 0 / 0 | 962 / 1 | 580 / 455 | 3,731 / 2,017 |
| 6 | 15 | 0 / 0 | 1,610 / 1,457 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 611 / 444 | 2,221 / 1,901 |
| **All** | **93** | **0 / 0** | **16,754 / 13,615** | **74 / 0** | **0 / 0** | **937 / 143** | **5,697 / 895** | **5,580 / 3,781** | **29,042 / 18,434** |

Check done in code from the saved files: for every family, the sum over the 93 per-recording records equals the sum over the 7 site records and equals the census `overall` block, for phase options, chosen, eligible and excluded. The grand totals match the receipt (`eligible_candidate_count` 18,434) and the pool (18,434 rows; family counts 13,615, 3,781, 895, 143). The per-recording table is in `runs/session_1/exid_v5/candidate_census.json` (`recordings`) and `recordings/recNN_census.json`; no other file was created.

## 3. What changed from v4, and what did not

Changed (protocol `v5_changes`):

- **Rate-aware leader braking.** v4 used 13 frames, which is 1.2 s at 10 Hz but 0.48 s at exiD's 25 Hz; with the 1.5 m/s drop this needs about 3 m/s^2 sustained, and v4 found 0 events. v5 uses N = ceil(1.2 s x frameRate) + 1 frames. All 93 recordings are 25 Hz, so N = 31 everywhere (recorded in the census). The -1.0 m/s^2 and 1.5 m/s thresholds are unchanged.
- **Ramps from OpenDRIVE registration.** A lanelet's ramp kind comes from matching it to OpenDRIVE lanes of type `onRamp`/`entry` (entry) or `offRamp`/`exit` (exit): samples every 0.5 m, matched within 0.5 m, registered at >= 80% of samples; both or neither kind means not a ramp. The values are frozen. The Lanelet2 `onramp`/`offramp` tags are a non-gating cross-check only. The OpenDRIVE header offset equals the recordingMeta UTM origin at all 7 sites (delta 0.0 m).
- **Scope.** All 93 recordings, in fixed order, as a census with the eligible pool and no selection (v4 scanned 21 recordings and selected 24 primaries).

Not changed: the 226-frame window and 91-sample grid, the one-phase rule and precedence, every other family threshold, every source gate and exclusion rule, the full-moving-context rule, and the frame-count constants in section 6.

Ramp maps (`runs/session_1/exid_v5/ramp_maps/site<k>.json`). Tag agreement counts lanelets whose OpenDRIVE kind equals the kind implied by the Lanelet2 tags.

| Site | Lanelets | Entry | Exit | Both | None | Max matched distance (m) | Lanelet2 tag agreement |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 105 | 17 | 13 | 0 | 75 | 0.3629 | 92 / 105 |
| 1 | 60 | 9 | 13 | 0 | 38 | 0.4999 | 57 / 60 |
| 2 | 37 | 5 | 6 | 0 | 26 | 0.4997 | 36 / 37 |
| 3 | 46 | 7 | 7 | 0 | 32 | 0.4048 | 46 / 46 |
| 4 | 60 | 7 | 1 | 0 | 52 | 0.4321 | 45 / 60 |
| 5 | 37 | 7 | 3 | 0 | 27 | 0.4503 | 36 / 37 |
| 6 | 34 | 5 | 2 | 0 | 27 | 0.3643 | 34 / 34 |
| All | 379 | 57 | 45 | 0 | 277 | 0.4999 | 346 / 379 |

Of the 33 disagreements, 24 lanelets carry a Lanelet2 ramp tag but register as non-ramp in OpenDRIVE (site 0: 11; site 4: 12; site 5: 1) and 9 register as ramps but have no tag (site 0: 2; site 1: 3; site 2: 1; site 4: 3). None has opposite entry/exit kinds. v5 uses the OpenDRIVE kind throughout; the census was not re-run with the tags.

v4 reported zero ramp lanelets in all 21 map preflights, yet the Lanelet2 maps carry `onramp=yes`/`offramp=yes` tags at all 7 sites (entry-/exit-tagged lanelets by site: 28/11, 7/12, 5/5, 7/7, 11/6, 8/3, 5/2). v4's zero was therefore at least partly a parser defect: its token matcher (`token_set`, `explicit_ramp_kinds`) does not match single-token keys. I did not re-run the v4 parser to see how much of the zero this explains.

## 4. Consistency with v4

On the 21 recordings v4 scanned (v4 census `selected_recordings`), v5 reproduces v4's phase options for the unchanged families exactly, recording by recording.

| Family | v4 options | v5 options (same 21 recs) |
|---|---:|---:|
| Longitudinal following | 4,326 | 4,326 |
| Lane-change interaction | 1,517 | 1,517 |
| Uncontested control | 0 | 0 |
| Leader stop | 0 | 0 |
| Leader braking | 0 | 3 (recordings 53, 66, 77; sites 3, 4, 5) |

The only differences are the three braking options, which is the intended change. None of the three was chosen (the one-phase rule kept an earlier-starting phase on the same ego). The pilot regression of the v4 tool with the new hooks on recordings 18, 28, 52 and 85 was identical in all census checks (`runs/session_1/exid_v4_regression/regression_report.json`, `all_identical` true).

Chosen and eligible counts do change, because entry-merge and exit options now exist and the one-phase rule keeps the earliest-starting option:

| On the 21 recordings | v4 | v5 | Change |
|---|---:|---:|---:|
| Following chosen | 3,937 | 3,856 | -81 |
| Following eligible / excluded | 3,523 / 414 | 3,498 / 358 | -25 / -56 |
| Lane change chosen | 1,365 | 1,235 | -130 |
| Lane change eligible / excluded | 1,101 / 264 | 1,009 / 226 | -92 / -38 |
| Entry merge + exit chosen | 0 | 268 + 1,104 = 1,372 | +1,372 |

Of the 1,372 new entry/exit rows, 211 displaced a following (81) or lane-change (130) phase on the same ego, in recordings 0, 9, 19, 28, 38, 56, 73, 75 and 77 (largest: recording 19, 87 lane change; recording 75, 37 following; recording 38, 28 lane change). The other 1,161 are egos with no phase in v4 (egos without a supported phase fell from 12,163 to 11,002). Phase-option counts are unaffected by the rule; only chosen, eligible and excluded move.

## 5. Known definition defects found in this run

These describe what the frozen protocol counted; nothing was changed or reinterpreted. A v6 draft (`w5a_exid_source_expansion_protocol_v6.json`, status `draft_awaiting_approval`) is the pending follow-up for entry/exit; it is not adopted and was not run.

- **Entry merge is mostly unsupported because ramp entries are lateral.** The census counts 2,248 directed entry transitions (entry-kind lanelet into a non-ramp lanelet along a directed successor) and 8,628 that are not directed successors, so 79.3% of 10,876 observed entry transitions are unsupported (the 7-recording pilot saw about 90%). Directed events exist only at site 1 (1,818) and site 4 (430). All 937 options are at site 1; of its 857 chosen candidates 143 are eligible, and the 714 excluded rows carry 707 route-transition and 55 designated-actor frame-gap reason occurrences.
- **Exit counts are not highway-to-exit transitions.** The exit event needs a transition from a "highway lane", but every exiD lanelet has subtype highway, so the source lanelet is unrestricted. Of 31,035 directed exit events, 29,025 start in an exit-kind lanelet, 1,294 in an entry-kind lanelet and 716 in a non-ramp lanelet (all at site 0); the pilot's "all ramp-internal" holds for 97.7% in the full run. Of the 895 eligible exit candidates, 600 start in an exit-kind lanelet, 294 in an entry-kind lanelet (site 1) and 1 in a non-ramp lanelet. The census does not record source kind per phase option, so the 5,697 options cannot be split. v5 `exit` counts should not be used as highway-to-exit examples. The route-transition gate removes most chosen exit rows (2,236 reason occurrences over 2,237 excluded rows).
- **Leader braking is far below the earlier ~21 per recording estimate.** The census has 74 options over 93 recordings (0.8 per recording) and 0 chosen. Funnel from the 7-recording pilot (`session_1_progress.md`, "M3 pilot findings"): 83 of 1,706 tracks have a 31-frame braking interval, but only 13 of 400 egos with an earliest following phase have that leader brake; 10 of those 13 fail the 226-frame window and 2 the relation check, leaving 1 option. `leader_event_phase` evaluates braking only for the leader of each ego's earliest following phase and only its first event, whereas the ~21 estimate counted braking leaders of any follower. The one-phase rule then drops all 74 options: a braking phase starts 50 frames before its event, so an earlier-starting phase exists on the same ego (a tie would have gone to braking, and none did).

Zero cells and why:

- **Uncontested control: 0 everywhere (also 0 in v4).** A 226-frame window needs one constant lanelet, no laneChange flag, no leadId and no other moving vehicle within 50 m for 5 frames. Ad-hoc check (raw CSV columns, not saved, not part of the census) on recordings 0-19 only; it hit its time limit and was not run on the other 73. Of 11,047 tracks, 10,481 have >= 226 contiguous frames, 1,394 have a constant-lanelet window (all 1,394 also without laneChange), 151 of those without leadId, and none of those also without a moving vehicle within 50 m. The zero comes from the combination of conditions.
- **Leader stop: 0 everywhere (also 0 in v4).** Ad-hoc check on all 93 raw track files (not saved): of 69,430 tracks, 128 ever reach |lonVelocity| <= 0.5 m/s, and none has 25 consecutive such frames preceded by a frame at >= 3.0 m/s in the previous 25. No such stop exists in the data under this rule (25 frames is 1.0 s at 25 Hz, section 6).
- **Leader braking: 0 chosen everywhere.** Options exist at sites 0, 2, 3, 4, 5 (33, 4, 4, 30, 3); sites 1 and 6 have none; no site-specific cause was measured.
- **Entry merge: zero at sites 0, 2, 3, 5, 6** because they have no directed entry transitions (above). **Site 4** has 430 directed events and no option because none has a full phase window: an event phase needs 50 frames before and 175 after the event (226 frames), and the ego track ends within 175 frames after every event (429 events; 1 also has under 50 frames before). The witness check was never reached. All 430 are entry-kind to non-ramp transitions. Measured by replaying the v5 event-to-option logic read-only on all 12 site-4 recordings (61-72); the replayed total of 430 events equals the census.
- **Exit: zero options at sites 4 and 6.** Site 4 has one exit-kind lanelet and no observed transition into it (0 events). **Site 6** has 401 directed events and no option for the same window reason: all 401 are exit-kind to exit-kind transitions (already inside the exit ramp), and the ego track ends within 175 frames after every one, so no 226-frame window exists. Replayed on all 15 site-6 recordings (78-92); the replayed total of 401 equals the census. Sites 2, 3 and 5 have options (910, 176, 962) but only 2, 1 and 1 eligible, because the route-transition gate removed 677, 130 and 568 of their chosen rows.

## 6. Other frame-count constants (audit only, unchanged)

From the M2 audit of `tools/catalog_exid_source_tasks.py` (v4 line numbers). None was changed in v5; they are follow-ups for Iñigo.

- `MIN_BRAKE_ROWS = 13` (L74): fixed in v5 for the braking interval (N = 31).
- `MIN_STOP_ROWS = 25` (L75): the stationary and preceding windows are 1.0 s at 25 Hz (2.5 s at 10 Hz). Likely the same defect; needs an intent decision.
- Event interval of +/-12 frames (L779, L797, L801): +/-0.48 s at 25 Hz versus +/-1.2 s at 10 Hz. Likely the same defect; affects entry merge and lane-change interaction.
- Co-presence of >= 5 frames in the event interval (L815) and in the local interaction screen (L722, L741): a 0.16 s span at 25 Hz versus 0.4 s at 10 Hz. Likely the same defect, in the lenient direction.
- Evidence-fraction denominators `/25` (L883, L906, L671): ranking score only; moot in a census.
- Not defects: EVENT_OFFSET 50 (2.0 s), WINDOW_FRAMES/PHASE_ROWS 225/226 (9 s), OUTPUT_SAMPLES/SAMPLE_SPACING 91/2.5, MIN_FOLLOW_ROWS and MIN_MAP_ROWS (fractions), minimum gap 250 frames (10 s), the frameRate-25 requirement.

## 7. Reproducibility

Protocol: `docs/audits/w5a_exid_source_expansion_protocol_v5.json`. Code commit `e055801` (`e0558015ab41ea7bf29ad86f06609bc073fe8baa`); `tools/catalog_exid_source_tasks_v5.py` and `tools/exid_opendrive_ramps.py` in the working tree match the hashes bound in the receipt.

```bash
MPLCONFIGDIR=/tmp/geotransfer_mpl OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 /usr/bin/time -v .venv/bin/python tools/catalog_exid_source_tasks_v5.py --protocol docs/audits/w5a_exid_source_expansion_protocol_v5.json --out runs/session_1/exid_v5
```

The log `runs/session_1/exid_v5_scan.log` sits outside the output root because the tool refuses a nonempty root without a receipt. The scan ran 2026-12-02 12:30:34Z to 13:42:26Z: wall time 1:11:52 (receipt 4,312.351 s), one process and numeric thread, exit status 0. Peak RSS was 4,275,176 KiB by `/usr/bin/time -v`; the receipt's maximum per-recording in-process high-water mark is 4,945,956 KiB (not reconciled). The output root holds 18,632 files, 720,243,279 bytes (18,434 evidence files, 186 per-recording files, 7 ramp maps, inventory, census, pool, receipt, `receipt.sha256`).

| Artifact | SHA-256 |
|---|---|
| `docs/audits/w5a_exid_source_expansion_protocol_v5.json` | `07eb68693f258f616903b5dbd5a51005099e9e7d22dff9331441927e2cc0f17a` |
| `runs/session_1/exid_v5/receipt.json` | `3b0984e3de9a245fdc1ddf910daa4fc9a2438340b0ef532946249da69a337043` |
| `runs/session_1/exid_v5/candidate_census.json` | `b746dd041d4a7cbe37f33e325531701669f089978c1489266a6e9dd859581ace` |
| `runs/session_1/exid_v5/candidate_pool.json` | `4799ab780ae9097ba17772aa50a9c7ea9ca323012af5d74cab64cdda73045134` |

The receipt hash equals the content of `receipt.sha256`. The receipt binds a SHA-256 for 18,630 output files; `receipt.json` and `receipt.sha256` are the two not listed. `runs/` is git-ignored, so these hashes are the only integrity guard.
