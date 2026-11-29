# W5a exiD v2.1 source-only candidate screen

## Result

The frozen source scan processed all 21 selected recordings across all seven exiD sites. It produced 5,843 raw task-phase options. Applying the preregistered one-phase-per-ego rule left 5,302 rows: 4,624 source-eligible candidates and 678 source-excluded candidates. The deterministic selector retained 24 independent primaries, split B1=12 and B2=12, and ordered 4,600 eligible reserves. No manual admissions were made.

This is a source-only screen. Every primary and reserve remains `not_run_source_only`; no conversion, native simulation, controller, or model evaluation was run. These results do not establish technical feasibility or geographic performance.

## Family accounting

The first count is all source-measured phase options before choosing one phase per ego. Candidate counts are after that rule and the registered source gates. Exclusion reasons can overlap.

| Family | Phase options | Eligible candidates | Excluded candidates | Primaries | Reserves |
|---|---:|---:|---:|---:|---:|
| Uncontested control | 0 | 0 | 0 | 0 | 0 |
| Longitudinal following | 4,326 | 3,523 | 414 | 20 | 3,503 |
| Leader braking | 0 | 0 | 0 | 0 | 0 |
| Leader stop | 0 | 0 | 0 | 0 | 0 |
| Entry merge | 0 | 0 | 0 | 0 | 0 |
| Exit | 0 | 0 | 0 | 0 | 0 |
| Lane-change interaction | 1,517 | 1,101 | 264 | 4 | 1,097 |
| **Total** | **5,843** | **4,624** | **678** | **24** | **4,600** |

Both batches contain 10 longitudinal-following and 2 lane-change-interaction primaries. In each batch, the registered family quotas for control, braking, stop, entry merge, and exit remained short by 2, 2, 1, 2, and 1 respectively; the fixed fallback pass filled the remaining eight slots with following cases. The five other families had no measured source-supported phase options under the preregistered definitions. All 21 selected map preflights found zero explicit entry-ramp, exit-ramp, or ambiguous-ramp lanelets, so entry and exit labels were not inferred from proximity.

## Coverage across sites

The scan used three recordings per site. Counts below are eligible selected-phase candidates; exclusions are the source-excluded selected-phase rows. The recording-level family counts, phase opportunities, and exclusions are in the machine census.

| Site | Following eligible | Lane-change eligible | Excluded | Primaries (following + lane change) |
|---:|---:|---:|---:|---:|
| 0 | 157 | 94 | 40 | 3 + 1 |
| 1 | 595 | 331 | 144 | 3 + 1 |
| 2 | 248 | 155 | 62 | 3 + 1 |
| 3 | 186 | 121 | 63 | 2 + 1 |
| 4 | 1,107 | 46 | 190 | 3 + 0 |
| 5 | 938 | 258 | 130 | 3 + 0 |
| 6 | 292 | 96 | 49 | 3 + 0 |

The main overlapping source-exclusion reason occurrences were designated-actor frame gaps or duplicates (451), unsupported route transitions (246), nonpositive or missing ego length (7) and width (7), nonpositive or missing designated-actor length (6) and width (6), and map lane/heading support below 95% (4). Counts overlap because one candidate can have more than one exclusion reason. The census retains the full reason strings and counts by recording and family.

## Reproducibility and evidence

The v4 protocol is [w5a_exid_source_expansion_protocol_v4.json](w5a_exid_source_expansion_protocol_v4.json), SHA-256 `bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07`. Its family definitions, one-phase rule, fixed 21-recording order, geometry/map gates, full moving-context rule, quotas, scoring, diversity, fallback, and independence criteria are unchanged from v1/v3. V4 retains the resource ceilings established in v2/v3 and uses an equivalent frame index with cached last-row-per-frame maps. Indexed and naive screens matched on focused synthetic tests and on the first and largest fixed source slots; the latter includes a positive target-lane witness on site 1 recording 19.

The optimized implementation and actual-data equivalence check are in commit `8d2b4ca37cd56b2a34e2814eb38bf648322951e3`. The catalog tests passed: 18 tests. The full scan ran from 2026-11-29 12:42:35Z to 13:00:55Z in 18:20.77 wall time, with 3,055,892 KiB peak RSS. It read 6,760,945 track rows / 1,388,407,556 track-CSV bytes, processed all 21 recordings, and stopped at no budget gate.

The following machine files are ignored local artifacts under `runs/geographic_failure_multidataset/`; the execution receipt contains a SHA-256 for every output file. The canonical output tree contains 5,327 individually hashed files plus `receipt.json` and its checksum file (447,115,093 bytes total).

| Artifact | SHA-256 |
|---|---|
| `exid_batch_v4/candidate_manifest.json` | `fb8430418aa60ef897bcef1bb5117ffbb99b829463658ff4c19718a572466759` |
| `exid_batch_v4/candidate_census.json` | `71e71af13b34dedc1ebf366319179812318f5dca35bcb99f8a71fdc9f9fa8084` |
| `exid_batch_v4/independence_receipt.json` | `9c9efeb48fcd681d0e36f4782d3a8e39745c23599eb5dc99e6161552b2e7b638` |
| `exid_batch_v4/receipt.json` | `be8c8a5eeaf27428fa2ddf3746c545cbb7a958de456c897699d7a86972fc11ec` |
| `exid_batch_v4_verification/verification.json` | `8279ca0e1aa06a8c38667d07d721d574fa95e13b8861c4371c3874303c841ab0` |
| `exid_batch_v4_preflight_equivalence/index_equivalence_v2.json` | `efe884e31bc2f5b038295cf3633489876ffee1d385094d7f1dfc52e0c7035e34` |
| `exid_batch_v4_command.log` | `c0273d12c6289f7a1b8a0ea5d6e4d6901fdc4798dcef0bad6cae1cbedf0f6877` |

The read-only verification rehashed all 5,327 receipt-bound outputs, the selected recording CSVs and map pairs (105 files), protocol/code/W4 pins, and the 24 primary identities. It replayed all 276 primary pairs through the existing `independence_conflicts` helper: zero conflicts. The full-context track lists, actor masks, raw-window hashes, and per-candidate evidence hashes are in the manifest and candidate-evidence directory.

The earlier v1 failure receipt (`d81468e309fbbeb1b4e37e061ef8189fe537546eb1ef18d6fe8ea65949bda62f`), v2 interrupted checkpoint (`a3d4d429d6dd70aa9e7be4ba0b12bc90796df3e18368a7d46127e56bc7458573`), and v3 interrupted checkpoint (`32f6950d3275f84588a97ef7b43fa72315d9f9b2c658a1fbef88cd66bce54e60`) remain preserved in their own output namespaces and are bound by the v4 protocol/receipt.

### Commands

Run from the exiD source-expansion worktree. The dataset root is the existing sibling `data/levelxdata`; there are no downloads or generated source edits.

```bash
cd /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/exid-source-expansion
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python tools/verify_exid_index_equivalence.py --slots 1,2 --out ../../exid_batch_v4_preflight_equivalence/index_equivalence_v2.json
env PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 /usr/bin/time -v /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python tools/catalog_exid_source_tasks.py --protocol docs/audits/w5a_exid_source_expansion_protocol_v4.json --out runs/geographic_failure_multidataset/exid_batch_v4 > /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/exid_batch_v4_command.log 2>&1
```

The scan uses one process and one numeric thread. Candidate ordering and reserve positions are frozen in the manifest; no replacement was triggered by technical outcomes.
