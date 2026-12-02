# W5a exiD v6 source census (milestone M4, v6 run)

## 1. Result

The frozen v6 protocol (status `frozen_before_scan`) ran on all 93 exiD v2.1 recordings (7 sites; 19, 20, 14, 8, 12, 5 and 15 recordings per site) in fixed order in one process. The receipt has status `complete`, `budget_stop` null, 93 recordings processed and none excluded. It read 26,413,873 track rows (5,424,799,427 CSV bytes), the same as v5.

This is a source-only census. Nothing was selected (no quotas, scoring, primaries, reserves or independence ledger; left to Session 2). No conversion, simulation, controller or model evaluation was run (receipt flag `no_conversion_native_or_model_execution` true). The counts show what the frozen definitions found in the source data, not technical feasibility or geographic performance.

As in v4 and v5, a phase option is counted before the one-phase-per-ego rule; "chosen" is the one phase kept per ego; "eligible"/"excluded" are the chosen phases that pass/fail the source gates.

| Family | Phase options | Chosen (one per ego) | Eligible | Excluded |
|---|---:|---:|---:|---:|
| Uncontested control | 0 | 0 | 0 | 0 |
| Longitudinal following | 16,754 | 15,540 | 13,667 | 1,873 |
| Leader braking | 74 | 0 | 0 | 0 |
| Leader stop | 0 | 0 | 0 | 0 |
| Entry merge | 3,229 | 2,922 | 2,512 | 410 |
| Exit | 3,173 | 2,944 | 2,929 | 15 |
| Lane-change interaction | 5,580 | 2,007 | 1,508 | 499 |
| **Total** | **28,810** | **23,413** | **20,616** | **2,797** |

Of the 69,430 tracks with source rows, 23,413 are chosen and 46,017 have no supported raw phase option (23,413 + 46,017 = 69,430). The receipt's `eligible_candidate_count` is 20,616, which equals the sum of the eligible column and the number of rows in `candidate_pool.json`.

## 2. Site by family

Each cell is phase options / eligible candidates.

| Site | Recs | Uncontested | Following | Braking | Stop | Entry merge | Exit | Lane change | Total |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 19 | 0 / 0 | 1,281 / 1,018 | 33 / 0 | 0 / 0 | 407 / 343 | 44 / 39 | 643 / 139 | 2,408 / 1,539 |
| 1 | 20 | 0 / 0 | 2,286 / 1,999 | 0 / 0 | 0 / 0 | 1,295 / 1,117 | 435 / 408 | 1,600 / 733 | 5,616 / 4,257 |
| 2 | 14 | 0 / 0 | 1,886 / 1,483 | 4 / 0 | 0 / 0 | 653 / 487 | 1,062 / 977 | 1,141 / 149 | 4,746 / 3,096 |
| 3 | 8 | 0 / 0 | 751 / 590 | 4 / 0 | 0 / 0 | 295 / 209 | 571 / 511 | 554 / 77 | 2,175 / 1,387 |
| 4 | 12 | 0 / 0 | 6,754 / 5,549 | 30 / 0 | 0 / 0 | 269 / 107 | 0 / 0 | 451 / 116 | 7,504 / 5,772 |
| 5 | 5 | 0 / 0 | 2,186 / 1,571 | 3 / 0 | 0 / 0 | 33 / 14 | 1,061 / 994 | 580 / 85 | 3,863 / 2,664 |
| 6 | 15 | 0 / 0 | 1,610 / 1,457 | 0 / 0 | 0 / 0 | 277 / 235 | 0 / 0 | 611 / 209 | 2,498 / 1,901 |
| **All** | **93** | **0 / 0** | **16,754 / 13,667** | **74 / 0** | **0 / 0** | **3,229 / 2,512** | **3,173 / 2,929** | **5,580 / 1,508** | **28,810 / 20,616** |

Check done in code from the saved files: for every family, the sum over the 93 per-recording records equals the sum over the 7 site records and equals the census `overall` block, for phase options, chosen, eligible and excluded; the per-site sums of per-recording records also equal each site record. The eligible counts by family equal the receipt's `eligible_candidate_count` (20,616; the receipt's per-recording `eligible_candidates` also sum to 20,616) and the family counts of `candidate_pool.json` (13,667, 2,929, 2,512, 1,508; 20,616 rows) and of the 93 `recordings/recNN_pool.json` files. The 93 `recNN_census.json` files are identical to the records embedded in `candidate_census.json`. The per-recording table is in `runs/session_1/exid_v6/candidate_census.json` (`recordings`); no other file was created.

## 3. v5 against v6

What v6 changed (protocol `v6_changes`), and nothing else:

- A "highway lane" is a lanelet whose registered OpenDRIVE ramp kind is exactly `none`. In v5 any lanelet counted, because every exiD lanelet has subtype highway.
- Entry merge (entry to `none`) and exit (`none` to exit) are supported by a directed successor or by a lateral dashed same-direction laneChange boundary crossing (the unchanged lane-change test). Ramp-internal transitions are never events.
- Route support for entry merge and exit accepts a lateral edge anywhere in the 226-frame window (option A, approved by Iñigo 2026-12-02 16:24 UTC), as for lane-change interaction.

The ramp maps are unchanged: for all 7 sites `ramp_maps/site<k>.json` has the same counts and the same per-lanelet kinds as in v5. Every other definition (following, braking with N = 31 frames at 25 Hz, stop, uncontested, lane change, source gates, the 226-frame window and the one-phase rule with its precedence) is unchanged.

Comparison on the full run (phase options / chosen / eligible):

| Family | v5 | v6 | Change in options / chosen / eligible |
|---|---:|---:|---:|
| Uncontested control | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Longitudinal following | 16,754 / 15,465 / 13,615 | 16,754 / 15,540 / 13,667 | 0 / +75 / +52 |
| Leader braking | 74 / 0 / 0 | 74 / 0 / 0 | 0 / 0 / 0 |
| Leader stop | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Entry merge | 937 / 857 / 143 | 3,229 / 2,922 / 2,512 | +2,292 / +2,065 / +2,369 |
| Exit | 5,697 / 3,132 / 895 | 3,173 / 2,944 / 2,929 | -2,524 / -188 / +2,034 |
| Lane-change interaction | 5,580 / 4,667 / 3,781 | 5,580 / 2,007 / 1,508 | 0 / -2,660 / -2,273 |
| **Total** | **29,042 / 24,121 / 18,434** | **28,810 / 23,413 / 20,616** | **-232 / -708 / +2,182** |

Phase options for following, lane change, braking, stop and uncontested are identical to v5 in all 93 recordings (compared in code, recording by recording; 0 recordings differ in any of the five families). They should be, because v6 only touches entry merge and exit; they are. Entry merge options differ from v5 in 91 recordings and exit options in 63.

Why the numbers moved:

- **Entry merge and exit options.** Entry options rise because lateral entries (7,296 events, section 4) are now supported; v5 had 2,248 directed ones, all at sites 1 and 4. Exit options fall from 5,697 to 3,173 because v5's exit events were mostly ramp-internal (v5 report section 5: 29,025 of 31,035 directed exit events started in an exit-kind lanelet and 1,294 in an entry-kind lanelet), which v6 no longer counts. Exit eligible rises 895 to 2,929 and excluded falls 2,237 to 15 because the route gate now accepts the lateral edge (route-transition exclusions on exit: 2,236 in v5, 10 in v6).
- **Lane-change chosen and eligible fall (-2,660 and -2,273).** The one-phase rule keeps the earliest-starting option per ego, with ties going to entry merge and exit ahead of lane change. A lateral ramp move is a lane change by the same boundary test, so it is now also an entry or exit option, and it takes the ego from the lane-change family. The lane-change phase options themselves are unchanged (5,580). The census does not record which family each ego lost to, but the counts balance: chosen changes are following +75, entry merge +2,065, exit -188, lane change -2,660, sum -708.
- **Following chosen changes by +75 (eligible +52), up rather than down.** v5's ramp-internal exit options displaced some following phases; those events are gone, so some egos return to following. Following options are unchanged; this is the one-phase rule only.
- **Total chosen falls by 708** (egos with no supported phase rise from 45,309 to 46,017). v5's mostly ramp-internal exit events gave 3,132 egos an exit phase; v6 gives 2,944 egos an exit phase. The census does not show where the 708 egos went (they either have no remaining phase option or the saved files cannot say), so I do not attribute the fall further.

How many v5 egos moved to entry merge or exit. The census does not list the chosen egos, only counts, and the pool holds only eligible rows. What can be derived is the eligible-to-eligible movement, matching (recording, ego) between the v5 and v6 pools:

| v5 pool family (rows) | Same family in v6 | Now entry merge | Now exit | Now following | Now lane change | Not in v6 pool |
|---|---:|---:|---:|---:|---:|---:|
| Longitudinal following (13,615) | 13,614 | 0 | 1 | - | 0 | 0 |
| Lane-change interaction (3,781) | 1,245 | 1,713 | 823 | 0 | - | 0 |
| Exit (895) | 5 | 0 | - | 37 | 6 | 847 |
| Entry merge (143) | 143 | - | 0 | 0 | 0 | 0 |

So of the 3,781 v5 eligible lane-change egos, 2,536 (1,713 entry merge, 823 exit) are now eligible entry or exit rows, and 1 of 13,615 following egos is. Of the 20,616 v6 pool rows, those not in the v5 pool are 656 entry merge, 2,100 exit, 257 lane change and 16 following; they were excluded or phase-less in v5 and the saved files do not say which. The number of v5-chosen egos (including excluded ones) now chosen as entry merge or exit cannot be derived from the saved files and is not estimated.

7-recording pilot check. On recordings 18, 28, 52, 60, 72, 77 and 85 the full run gives entry merge 56 options / 40 eligible, exit 99 / 93, and lane-change eligible 29, equal to the pilot figures.

## 4. Ramp transitions

From `overall.ramp_transitions` (census). The overall block equals the sum over recordings and the sum over sites. An entry event is an observed transition from an entry-kind lanelet to a `none` lanelet; an exit event is from `none` to an exit-kind lanelet. "Unsupported" means neither directed nor lateral.

| | Directed only | Lateral only | Both | Unsupported | Observed transitions | Events | Phase options | Events without an option |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Entry merge | 2,248 | 7,296 | 0 | 1,332 | 10,876 | 9,544 | 3,229 | 6,315 |
| Exit | 716 | 5,005 | 0 | 119 | 5,840 | 5,721 | 3,173 | 2,548 |

The entry total (10,876) equals the v5 count of observed entry transitions, and the directed count (2,248) equals v5's. "Events without an option" are events that have no full 226-frame window, no target-lane witness (entry merge), or lose to another phase under the one-phase rule, or are a further event on an ego that already has one; the census does not split them. A lateral crossing is 76.4% of entry events and 87.5% of exit events (7,296 of 9,544; 5,005 of 5,721).

By site (directed / lateral / both / unsupported; the events column of the census, options in section 2):

| Site | Entry directed | Entry lateral | Entry unsupported | Exit directed | Exit lateral | Exit unsupported |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 1,858 | 29 | 716 | 78 | 7 |
| 1 | 1,818 | 608 | 18 | 0 | 1,567 | 57 |
| 2 | 0 | 1,290 | 122 | 0 | 1,085 | 13 |
| 3 | 0 | 664 | 0 | 0 | 619 | 10 |
| 4 | 430 | 564 | 1,066 | 0 | 0 | 0 |
| 5 | 0 | 1,766 | 95 | 0 | 1,174 | 20 |
| 6 | 0 | 546 | 2 | 0 | 482 | 12 |
| All | 2,248 | 7,296 | 1,332 | 716 | 5,005 | 119 |

"Both" is 0 at every site. All 716 directed exit events are at site 0 (they equal the 716 non-ramp-lanelet exit events of v5).

Ramp-internal transitions (never events), by kind pair, overall: entry>entry 31,629; exit>exit 29,449; none>entry 3,739; exit>none 2,560; entry>exit 1,294; total 68,671. By site:

| Site | entry>entry | exit>exit | none>entry | exit>none | entry>exit |
|---:|---:|---:|---:|---:|---:|
| 0 | 4,285 | 5,661 | 821 | 1,576 | 0 |
| 1 | 10,446 | 12,962 | 552 | 435 | 1,294 |
| 2 | 4,170 | 5,256 | 0 | 1 | 0 |
| 3 | 3,485 | 3,028 | 0 | 0 | 0 |
| 4 | 4,704 | 0 | 648 | 547 | 0 |
| 5 | 3,425 | 2,141 | 1,718 | 1 | 0 |
| 6 | 1,114 | 401 | 0 | 0 | 0 |

The 1,294 entry>exit transitions (site 1) equal v5's 1,294 exit events that started in an entry-kind lanelet.

**Unregistered transitions are not empty.** The expectation recorded in the progress file was an empty `unregistered_ramp_transitions_by_kind_pair`. The census holds 940: entry>unregistered 323, exit>unregistered 128, unregistered>entry 322, unregistered>exit 167 (site 0: 84, site 1: 23, site 2: 385, site 3: 67, site 4: 300, site 5: 21, site 6: 60). Per the tool, "unregistered" means a ramp-kind lanelet next to a lanelet absent from the ramp map. The protocol notes that the Lanelet2 files contain emergency-lane lanelets that `make_roads` does not emit and that have no registered kind; I did not check that these 940 transitions involve those lanelets. They are not events and are not relabelled, as the protocol requires; they are reported here and not hidden.

Sites with zero entry or exit eligible:

- **Entry merge:** every site has some. Site 4, which had zero in v5, now has 269 options and 107 eligible (430 directed and 564 lateral events, 1,066 unsupported). In v5 the 430 directed events all failed the window because the ego track ends within 175 frames of the event. An ad-hoc check outside the census (raw track CSVs and the saved ramp map, not saved to the repo; any support type, consecutive-frame transitions only) finds 2,060 entry>none transitions at site 4 (equal to events 994 plus unsupported 1,066), of which 1,019 have at least 50 frames before and 175 after, and 1,035 end within 175 frames after. This was not split by support type, so I cannot say how many of the 430 directed events still fail the window. Site 5 has only 33 options from 1,766 events; the census does not say why.
- **Exit:** sites 4 and 6 have no options.
  - Site 4 has no none>exit transition at all (0 events, 0 unsupported). Its one exit-kind lanelet is only left (exit>none 547), never entered from `none`.
  - Site 6 has 482 lateral events and 12 unsupported (494 transitions) but 0 options. In v5 the site 6 events were exit>exit and also had no window. The ad-hoc check above finds 494 none>exit transitions at site 6, and every one ends within 175 frames after the transition (none has fewer than 50 frames before), so no 226-frame window exists. That equals the census total (482 + 12), and it explains the zero as a window failure, but it is an ad-hoc check, not a census field.

## 5. Exclusions

Reason occurrences from the census `exclusion_reasons`, with `designated_actor_<id>_...` collapsed to one category. A row can carry several reasons (length and width together), so occurrences exceed excluded rows.

| Reason | Following | Entry merge | Exit | Lane change | All |
|---|---:|---:|---:|---:|---:|
| Route transition not supported by map topology | 740 | 86 | 10 | 29 | 865 |
| Designated actor: source frame gap or duplicate | 1,165 | 366 | 0 | 501 | 2,032 |
| Lane/heading support below 95% | 14 | 1 | 6 | 2 | 23 |
| Ego length nonpositive or missing | 24 | 2 | 5 | 1 | 32 |
| Ego width nonpositive or missing | 24 | 2 | 5 | 1 | 32 |
| Designated actor: length nonpositive or missing | 14 | 3 | 0 | 0 | 17 |
| Designated actor: width nonpositive or missing | 14 | 3 | 0 | 0 | 17 |
| **Excluded rows** | **1,873** | **410** | **15** | **499** | **2,797** |

Braking, stop and uncontested have no chosen rows and no exclusions. Compared with v5: entry-merge route-transition exclusions fall from 707 to 86 and exit from 2,236 to 10 (the lateral edge is now accepted); lane-change route exclusions fall from 110 to 29 and designated-actor frame gaps from 849 to 501 because fewer lane-change egos are chosen. Frame gaps are now the largest reason, concentrated in following (1,165) and lane change (501).

## 6. Open issues carried forward

- **Leader braking: 74 options, 0 chosen** (sites 0, 2, 3, 4, 5 with 33, 4, 4, 30, 3), identical to v5 per recording. The one-phase rule drops all of them because an earlier-starting phase exists on the same ego; v5 report section 5 gives the funnel. Not changed in v6.
- **Leader stop and uncontested control are 0** (also 0 in v4 and v5). The v5 ad-hoc checks (no 25-frame stop after a >= 3.0 m/s frame; no 226-frame window clear of other moving vehicles) were not repeated.
- **Suspected 10 Hz frame constants** (`session_1_progress.md`, "M2 audit"; v4 line numbers in `tools/catalog_exid_source_tasks.py`), unchanged in v6: `MIN_STOP_ROWS = 25` (L75; 1.0 s at 25 Hz, 2.5 s at 10 Hz); event interval +/-12 frames (L779, L797, L801; 0.48 s at 25 Hz versus 1.2 s) which affects entry merge and lane change; co-presence >= 5 frames (L815, L722, L741; 0.2 s at 25 Hz versus 0.5 s at 10 Hz, in the lenient direction). The `/25` evidence denominators only affect a ranking score. `MIN_BRAKE_ROWS` was fixed in v5. The protocol's `known_open_issues` lists the first three. The progress file gives the 5-frame span as 0.16 s versus 0.4 s; 5 frames are 0.2 s at 25 Hz and 0.5 s at 10 Hz by arithmetic, so that line of the progress file looks mistaken. I did not edit it.
- **Cosmetic protocol text.** `v6_changes[3].reason` (id `version_provenance_outputs`) still reads "v6 draft awaiting approval; outputs go to a new root so v5 outputs stay untouched." The protocol is approved and frozen; the text was left so the frozen SHA-256 holds.
- **Unregistered transitions** (940, section 4) were expected to be empty and are not.
- **Not derivable from the saved files.** The census does not record which family a displaced ego came from, why entry events at site 5 (1,766 events, 33 options) and site 4 yield few options, or the support type of events lost to the window (section 3 and 4).

## 7. Provenance

Protocol: `docs/audits/w5a_exid_source_expansion_protocol_v6.json`, SHA-256 `de793ffebda9e32ad2a391004799171f2ebc887e08d581f66a6fabc63d444a59`, status `frozen_before_scan` (matches the receipt). Tool: `tools/catalog_exid_source_tasks_v6.py`, SHA-256 `bf30170a83d2426b5ab6d8a076ada6d18a8a6c7719dcece8d4ebc41e34618da0` (matches the hash bound in the receipt); it also binds `tools/exid_opendrive_ramps.py` (`ff6e76c60bcf96fed0ef19f5e037dd152d5d962d7778c6730095ba8f2d439ead`) and the v4 module `tools/catalog_exid_source_tasks.py` (`02eeabaed8cf4eeda6d27a76e0d7adcb6d1d3cf16ed4d90b1822b587b61e7b3a`).

Code commit: the run started after commit `375c2f8` ("freeze exiD v6 protocol"), committed 2026-12-02 17:29:58 +0100; the run started at 16:30:10Z, and `git log -1` of the branch is also `375c2f8` (full hash `375c2f830f7c202b4df7caf702fe0b46b0ced48b`). `git status` shows no uncommitted change under `tools/` or `docs/audits/` (only the progress file is modified, plus untracked files outside them).

```bash
MPLCONFIGDIR=/tmp/geotransfer_mpl OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 /usr/bin/time -v .venv/bin/python tools/catalog_exid_source_tasks_v6.py --protocol docs/audits/w5a_exid_source_expansion_protocol_v6.json --out runs/session_1/exid_v6
```

The command above is the one the receipt records with the `/usr/bin/time -v` and thread-limiting wrapper taken from the v5 report; the receipt itself records only the tool arguments. The log is `runs/session_1/exid_v6_scan.log`. The scan ran 2026-12-02 16:30:10Z to 17:51:38Z: wall time 1:21:28 (receipt 4,888.29 s), one process and numeric thread, exit status 0. Peak RSS was 4,276,032 KiB by `/usr/bin/time -v`; the receipt's maximum per-recording in-process high-water mark is 4,945,080 KiB (not reconciled). All 93 recordings were processed in this one invocation (none skipped as complete). The output root holds 20,814 files, 776,459,513 bytes (20,616 evidence files, 186 per-recording files, 7 ramp maps, inventory, census, pool, receipt, `receipt.sha256`).

| Artifact | SHA-256 |
|---|---|
| `docs/audits/w5a_exid_source_expansion_protocol_v6.json` | `de793ffebda9e32ad2a391004799171f2ebc887e08d581f66a6fabc63d444a59` |
| `tools/catalog_exid_source_tasks_v6.py` | `bf30170a83d2426b5ab6d8a076ada6d18a8a6c7719dcece8d4ebc41e34618da0` |
| `runs/session_1/exid_v6/receipt.json` | `87415cd5509cdc6650c1de1c70bd8351f7101b70f3aa7b989523fecd4a92523c` |
| `runs/session_1/exid_v6/recording_inventory.json` | `a84bceced5b26b1f26534d49da2c3e44d0c1c04edf61ff10f765d36971215819` |
| `runs/session_1/exid_v6/candidate_census.json` | `f2b5e0ef40c897f43a45dc47afc895d9b1419066d29af838142efade6b39772c` |
| `runs/session_1/exid_v6/candidate_pool.json` | `86f75c01e70e7245c3ad7bd08605928ea2bb8fb28294e867dac013cb3ce1a3d2` |

The receipt hash equals the content of `receipt.sha256`, and the receipt's `inventory_sha256` equals the inventory hash above. The receipt binds a SHA-256 for 20,812 output files; `receipt.json` and `receipt.sha256` are the two not listed. `runs/` is git-ignored, so these hashes are the only integrity guard.
