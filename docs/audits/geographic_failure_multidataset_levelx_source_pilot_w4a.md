# Geographic failure multi-dataset: LevelX source pilot W4a

## Scope and result

This W4a milestone adds an explicit reader/map boundary for exiD v2.1 and rounD v1.1 and converts eight source-selected 9-second windows through the existing interpolation and BehaviorBench binary writer. The inD path remains the default. No simulator, native map loader, or runtime was run.

The adapter preserves source track IDs, source class, raw length/width, source validity masks, and source CSV/map fingerprints in JSON and validation receipts. It maps only known actor classes and known site map paths. Unknown classes and absent map pairs fail with an error. The map adapter accepts exiD's `highway` subtype and rounD's `road`/`bus_lane` subtypes. It derives successor links only from the existing shared-boundary and direction checks; it adds no guessed edges.

## Dataset and map coverage

The read-only source inventory found 93 exiD recordings at seven sites and 24 rounD recordings at three sites. All 117 recordings use 25 Hz. `recordingMeta` origin coordinates are UTM zone 32 and match the relevant OpenDRIVE header offset exactly in the scanned recordings. The full per-record schema, map path, hashes, source classes, track counts, and origin census is in the machine inventory.

| Release | Recordings / sites | `tracksMeta` actors and classes | Dimension coverage |
|---|---:|---|---|
| exiD v2.1 | 93 / 7 | 69,430: car 52,762; truck 12,651; van 3,940; motorcycle 77 | All 77 motorcycles have missing or nonpositive width and length; the other listed classes have positive dimensions |
| rounD v1.1 | 24 / 3 | 13,746: car 11,530; truck 1,061; van 608; trailer 257; bus 53; motorcycle 124; bicycle 88; pedestrian 25 | All reported dimensions are positive |

Every scanned site has both Lanelet2 and OpenDRIVE source files. exiD stores maps in `maps/lanelet2/<site>/locationN.osm`; rounD stores maps in `maps/lanelets/<site>/locationN.osm`. Both releases store the matching `.xodr` in a site subdirectory under `maps/opendrive/`. Exact paths and SHA-256 values for every site are pinned in `map_inventory.json`.

The map conversion results below use existing directed boundary identity checks. `Links` counts only links with shared left and right boundary endpoint IDs, endpoint gap at most 1 m, and aligned directed centerlines. `SCC` is the maximum strongly connected component size. No connection was filled by nearest geometry.

| Dataset / site | Recordings | Drivable lanelets | Directed links | Other represented map features |
|---|---:|---:|---:|---|
| exiD 0 | 19 | 105 | 96 | 28 on-ramp and 11 off-ramp tagged lanelets; 39 emergency-lane lanelets omitted |
| exiD 1 | 20 | 60 | 51 | 7 on-ramp and 12 off-ramp; 36 emergency-lane lanelets omitted; 2 isolated lanelets |
| exiD 2 | 14 | 37 | 31 | 5 on-ramp and 5 off-ramp; 13 emergency-lane lanelets omitted |
| exiD 3 | 8 | 46 | 40 | 7 on-ramp and 7 off-ramp; 19 emergency-lane lanelets omitted |
| exiD 4 | 12 | 60 | 51 | 11 on-ramp and 6 off-ramp; 19 emergency-lane lanelets omitted |
| exiD 5 | 5 | 37 | 30 | 8 on-ramp and 3 off-ramp; 7 emergency-lane lanelets omitted |
| exiD 6 | 15 | 34 | 26 | 5 on-ramp and 2 off-ramp; 9 emergency-lane lanelets omitted |
| rounD 0 | 22 | 102 | 98 | 9 walkway lanelets omitted; no crosswalk polygon in this map |
| rounD 1 | 1 | 62 | 67 | 4 crosswalk polygons emitted; 10 walkway and 9 emergency-lane lanelets omitted |
| rounD 2 | 1 | 93 | 94 | 12 crosswalk polygons emitted; 33 walkway and 24 bicycle-lane lanelets omitted |

All generated maps had zero dangling successor IDs. The existing geometry yields maximum SCC sizes 1 for all exiD maps, and 1, 9, and 15 for rounD sites 0, 1, and 2. This is a property of the supported directed graph representation, not evidence that all traffic routes are represented. In particular, exiD emergency lanes, rounD walkways, and rounD bicycle lanes do not become actor routes. rounD site 0 has no mapped crosswalk polygon in the inspected map, so the pilot has no site 0 crosswalk example despite VRU actors appearing in site 0 recordings.

The replayed map inventory has zero field differences from the original ten-site map receipt.

## Adapter and binary checks

`LevelXSource` takes an explicit dataset key and source root. It binds the release directory, supported site map paths, road subtypes, actor class map, and UTM zone. It reads the standard `tracks.csv`, `tracksMeta.csv`, and `recordingMeta.csv` files and reuses the current interpolator. Positive source dimensions pass through; the existing vehicle fallback is used only when dimensions are absent, with raw dimensions and an explicit support flag retained. No frozen v2 window contains an imputed actor dimension.

The explicit class mapping is exiD `car → car`, `truck/van/motorcycle → truck_bus`; rounD `car → car`, `truck/van/bus/trailer/motorcycle → truck_bus`, `bicycle → bicycle`, and `pedestrian → pedestrian`. `truck_bus` uses the existing vehicle representation. exiD recordings retain source `laneletId`/lead fields in their raw CSVs; rounD does not expose a `laneletId` field in its track schema, so the pilot route check uses the nearest converted lane at the sampled source start and goal. That nearest-lane check is not a source route annotation.

The adapter sorts each LevelX actor's source rows and fails on duplicate frames or internal frame gaps instead of interpolating through missing observations. Every actor in the final selected contexts had contiguous source rows; all selected egos had 91/91 valid samples.

The existing interpolator omits actors with fewer than two valid 10 Hz samples. In the two rounD site 1 windows, truck 234 and car 253 each had three source rows but only one valid sampled instant, so they are listed as interpolation rejections with raw dimensions in the source-integrity receipt. This is an explicit sparse-actor omission, not a lost validity mask.

The converter checks source and binary actor IDs, positions, heading, velocity, validity masks, dimensions, map-origin registration, map geometry, and route reachability. The maximum errors in the final eight binary round trips were:

| Field | Maximum absolute difference |
|---|---:|
| Position | 4.24e-5 m |
| Heading | 2.39e-7 rad |
| Velocity | 2.09e-6 m/s |
| Length or width | 8.92e-7 m |
| Validity mask | 0 mismatched samples |

Each final map/OpenDRIVE registration delta is 0.0 m. Direct source geometry checks also rebuilt the supported Lanelet2 polygons and tested oriented vehicle-box corners at the 91 sampled 10 Hz instants. All four selected rounD ego boxes and three of the four exiD ego boxes remain inside a supported drivable lane polygon for every valid sample. The exiD exit diagnostic below has 14 samples outside that union. Among all included vehicle actors, source oriented-box intersections were observed at zero pair/sample instances in these eight converted windows. Other actors can be outside supported road polygons: the per-window receipt separates moving actors from parked expert actors and retains examples. Those are source/map measurements, not an automatic physical rejection.

## Source-only frozen windows and conversion evidence

The earlier exiD adapter smoke case, recording 18 / ego 32 / frame 242, was converted before the pilot freeze. It remains separate smoke evidence and did not enter the eight-window result set.

Selection v1 originally included rounD recording 0 / ego 342. A raw-source review found that actor stationary throughout the window, so it could not represent moving ego/VRU interaction. Its converted output and v1 receipt remain untouched as a diagnostic. Selection v2 replaces it with rounD recording 0 / ego 239 / bicycle target 8. The v2 source-only refinement requires at least 10 m of sampled source ego path and full ego oriented-box containment in supported drivable polygons; these checks use raw CSVs and pinned maps and read no conversion or simulator outputs.

| Dataset / recording / site | Ego / first frame | Source-selected example | Source map route | Ego box in supported road map |
|---|---|---|---|---|
| exiD 28 / site 1 | 39 / 416 | Following; 28 metadata actors; source class car | Reachable, lane 1990 to 2157 | 91/91 samples contained |
| exiD 50 / site 2 | 48 / 946 | Tagged off-ramp source event; 19 metadata actors | **Unreachable**, lane 1471 to 1563 | **14/91 samples outside** supported `highway` lane polygons |
| exiD 70 / site 4 | 268 / 2272 | Following; 53 metadata actors; source class truck, length 17.1894 m | Reachable, lane 1455 to 1459 | 91/91 samples contained |
| exiD 83 / site 6 | 56 / 1311 | Following; 17 metadata actors | Reachable, lane 1436 to 1436 | 91/91 samples contained |
| rounD 0 / site 1 | 245 / 17605 | Pedestrian 10 at crosswalk; 4.86 m ego-to-target center distance at event | Reachable, lane 1033 to 1029 | 91/91 samples contained |
| rounD 0 / site 1 | 239 / 17828 | Bicycle 8 at crosswalk; 11.39 m ego-to-target center distance at event | Reachable, lane 1101 to 1040 | 91/91 samples contained |
| rounD 1 / site 2 | 53 / 4070 | Pedestrian 7 at crosswalk; 5.86 m ego-to-target center distance at event | Reachable, lane 1053 to 1072 | 91/91 samples contained |
| rounD 1 / site 2 | 197 / 19543 | Bicycle 1 at crosswalk; 14.64 m ego-to-target center distance at event | Reachable, lane 1054 to 1155 | 91/91 samples contained |

All four rounD target actors were source-valid at their event sample and their center lay inside an emitted crosswalk polygon. These measurements establish source/map geometry and conversion fidelity; they do not establish native map-loader parity, behavior, collision physics, or simulator lifecycle behavior. The exiD off-ramp example is retained as an explicit map-connectivity/coverage negative. Its raw source lanelet sequence uses the tagged exit, but the extracted directed graph has no path to the sampled goal lane and its vehicle box leaves the supported `highway` polygon union for frames 12–25. It is unsuitable for route-conditioned physical evaluation without a separate map/source investigation; no edge was added to make it pass.

## InD default baseline and tests

A separate inD default conversion used recording 0 / ego 0 / frame 0, with no LevelX adapter. It emitted `ind_00_track_0_frame_0.json`, 10 actors, 119 lanes, 113 directed connections, and a passing binary round trip with 7.63e-6 m maximum position error. The full input/map/output fingerprints are in `ind_default_baseline_v1.json`.

To verify default compatibility directly, the same conversion was staged in a detached worktree at unmodified `fd6652c` and in the corrected LevelX worktree, each with a fresh output root. Scene JSON, binary, validation JSON, and manifest CSV SHA-256 values matched exactly. The shared hashes are scene `bc40d1e3b00a04b46480a5817f6f397a4b36a8b02db48aba10be714d0f683ea1`, binary `05ed7d48fd689830f71c4bc13de6ca8f0f77a322f4eee4b413fac9e93da47ff9`, validation `704c0379b2c30faff413ec6099de11683fb022626ab7685a13f329486900830d`, and manifest `ba686311158c0ac89aa320890e10162124c27fe56a35ad466a792e58f70d2a13`. The full commands, source-data/map hashes, and producer hashes for both runs are in `default_baseline_compare/default_baseline_equivalence_v1.json`.

Fresh LevelX conversion receipts under `conversions/native_ready_v1/` now include per-actor source validity-mask hashes and counts, an aggregate mask hash, per-actor raw and converted dimensions, source/map file paths and hashes, and converter/map/interpolation/BehaviorBench writer-reader pins. The producer pins are converter `443c318e72d45a12da8da104a08a72ec8d7fd88244c725d9b63b4dfc4845afc6`, map producer `240efe78b23d8994d92ba466c952e647f6262d0b9d443471d556752523583992`, source adapter `739c15673ee5d1a052aeda89392394185347f68f1278167e1de466744c154040`, source interpolator `07a0d7bce63bfab3f7a69f50446acc1a7c2f8334cdc043fb83005a92261c1cf1`, binary wrapper `48838bd3d71165113e6d9fb286f30826b635fba3622ad258556b598e7205b439`, BehaviorBench writer `501cb109cb63b18a17cbe3cebcdddf203a115983544e79111a545bbe13066c5f`, and reader `b45ca756d6534c0e5ac315831142eb2b0345a4f16546c5380784cfdc8c952f65`. All eight fresh output binary hashes match the earlier W4a conversion hashes. This metadata pins conversion inputs and producers; no native simulation was run.

Commands run from the dedicated worktree:

```sh
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/pytest -q \
  tests/test_levelx_source.py
# 8 passed

GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/pytest -q \
  tests/test_core.py -k 'not viewer_is_standalone_and_safe'
# 14 passed, 1 deselected
```

The full `tests/test_core.py` command was also tried once. Its standalone-viewer test fails because this dedicated worktree has no `artifacts/audits/step2_expanded_current_manifest.json`; the test-specific failure is unrelated to LevelX code. The default inD binary conversion above independently passed.

A selected LevelX conversion is rerunnable with the existing converter entry point; replace the recording, ego, frame, dataset, and output path with a row from `pilot_selection_v2.json`:

```sh
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  -m geotransfer_gap.conversion.pipeline \
  --recording 28 --ego 39 --first-frame 416 \
  --levelx-dataset exid \
  --source-root /home/inigo/data/git/repo/student-project/data/levelxdata \
  --output-root /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/levelx_pilot/conversions/exid_28_39_416
```

After adding the frame-gap guard, fresh exiD rec28/ego39/frame416 and rounD rec0/ego239/frame17828 conversions reproduced their earlier binary SHA-256 values exactly.

The inD baseline command uses the same entry point without LevelX flags and with `GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1`. No tracked source dataset, native binary, default inD output, threshold, or protocol was changed.

## Evidence fingerprints

All paths below are under ignored `runs/geographic_failure_multidataset/levelx_pilot/` in the main checkout. The source data remains read-only.

| Receipt | SHA-256 |
|---|---|
| `source_inventory.json` | `807d9761a43e76ffcb5ff9e51462dd2f95adef1b0112fe9347048dbfd1565fa0` |
| `map_inventory.json` | `ab44d10ee0058998c6caf5cb48972e45657ab81a91ff9f436f841b2786a86847` |
| `map_inventory_replay.json` | `38f522140a08944bd1048f4928edd5eac441066237c6b046016f75d16f6d5310` |
| `candidate_scan_exid.json` | `b4deedcd9039b51c26fd9a2b3c19d739f362ee834f6f1f9673fa779cb127c408` |
| `candidate_scan_round.json` | `99900ca361ee30be9f5afa361dd144c8910320bae2ca686eacdc444719b1d135` |
| `pilot_selection_v1.json` | `2b2f5c1660252556eba5164907949463f95ea69e381f1e4e74f675cd77955f07` |
| `conversion_evidence_v1.json` | `2bfa99a73d11652ae15caf9555a51d585a8fabe6d83f69ec7be553f9c7e5b938` |
| `pilot_selection_v2.json` | `5ef16ee16c14718eb49db656066e638926c5ab6606f623b3f7cae80506e6609f` |
| `source_selection_audit_v2.json` | `2311d0590df942d43eba3150a2288a8cf15b0249ee361bc583d03dc9ef53044b` |
| `source_frame_integrity_v2_replay.json` | `5970534fc4999761ea932d0e126e4db43348e33501b1f48eff3917306197e566` |
| `conversion_evidence_v2.json` | `7f16b040909457496dc989a4047380332d86d3c7b6279983eacbdfd2efe908f4` |
| `ind_default_baseline_v1.json` | `e920f5f26f4b6e70a3cc79f9896cfe135070db0537d5845f61a6a4dcf940efc1` |
| `native_ready_pilot_metadata_v1.json` | `1ccefea8be5b14eab955606c42e8be2a598f83302006c13799505cafec11e2eb` |
| `default_baseline_compare/default_baseline_equivalence_v1.json` | `036c1911f6a988fa37a508795f8e2b552fcc1f44f5252eb126c9f6f96173c1d4` |

Read-only inventory and analysis helpers are in ignored `scripts/` beside those receipts. Inventory and audit helpers write new `*_replay.json` receipts if rerun; the two round candidate-measurement helpers print source-only checks. The stored helper SHA-256 values are:

| Helper | SHA-256 |
|---|---|
| `scripts/inventory_levelx_sources.py` | `8378ffc1f19753521096006cee1a94c0c0051b674b8cc2378a216749c61c15d6` |
| `scripts/audit_levelx_maps.py` | `655e379c41b32c21d6174bba84b255cff356f548bf05d6e1687cd6f8e220577f` |
| `scripts/check_levelx_frame_integrity.py` | `b3cdd6b34997d06686892e5496937f2622ea5920355236708ac7c9805557d6bb` |
| `scripts/index_native_ready_metadata.py` | `83ba9dcd9c12af56fc8f83765bb89afc7ca73e7d420734616bbdc08c95a2b7fc` |
| `scripts/scan_exid_candidates.py` | `338ca85c8c6ffb1f020faa7291090206924315e30b3215c0b60059c9e44358bf` |
| `scripts/scan_exid50_all_candidates.py` | `ea175dc0724a404479e3c105b149dd02a464c0b4f1dc979c3a1727394f2f6b54` |
| `scripts/scan_round_candidates.py` | `795b5b555e9cc429522a5080c9053619957a1b52f7910c94aae243e31de770b3` |
| `scripts/audit_frozen_source_selection.py` | `a94b12bdba85b63a3817b7bd968308725dd5eb4c1ad2d5a39b9547987365fbaf` |
| `scripts/audit_conversion_evidence.py` | `d2b5cbd9b39f40709d6c9a53790de9e9a5aef2d77c5238eae878fa80eb31fcf3` |
| `scripts/measure_round_source_motion.py` | `6cb0ab840665722cca7b65f7bba19f67ac1cd2ccbf29bb32ba659402bf0c1b6c` |
| `scripts/measure_round_source_box_gates.py` | `dfa0028d06e82ce39030810f80c776105e6782743a84f455080c4d96f7ffaa1d` |

The basic rerun sequence from this worktree is `python scripts/inventory_levelx_sources.py`, `PYTHONPATH=src python scripts/audit_levelx_maps.py`, `PYTHONPATH=src python scripts/scan_exid_candidates.py`, `PYTHONPATH=src python scripts/scan_exid50_all_candidates.py`, `PYTHONPATH=src GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench python scripts/scan_round_candidates.py`, `PYTHONPATH=src GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench python scripts/check_levelx_frame_integrity.py`, then the conversion commands above, followed by `PYTHONPATH=src GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench python scripts/audit_conversion_evidence.py` and `PYTHONPATH=src GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench python scripts/index_native_ready_metadata.py`. The source-only audit can be run independently with `PYTHONPATH=src python scripts/audit_frozen_source_selection.py`.

Raw source-only selection and geometry receipts are kept separate from converted binary evidence. Earlier v1 selection/conversion receipts and the exiD smoke conversion remain present and unchanged for audit history.
