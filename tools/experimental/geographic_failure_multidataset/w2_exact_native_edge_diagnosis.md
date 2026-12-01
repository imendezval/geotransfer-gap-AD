# W2 rounD native road-edge diagnosis

## Result

At the pinned W5 runtime, `compute_agent_metrics()` checks the four sides of the ego oriented bounding box against each nearby serialized `ROAD_EDGE` segment. Any accepted segment intersection sets `OFFROAD`; `offroad_behavior=2` then removes the ego. The predicate uses exact `cross == 0` for parallel lines and inclusive `s,t ∈ [0,1]`, with no geometric epsilon. It does not distinguish an outer road boundary from a shared lanelet boundary or retain curb subtype.

The four requested removals reproduced at their original ticks. Two contacts are actual excursions across the pinned road/bus union boundary. Two contact an internal shared low-curbstone edge while the complete source and effective boxes remain inside the union. These latter events are road-edge representation limitations under native semantics; the exported map does not establish that the low curbs are physically traversable. No map emission or runtime behavior was changed.

## First native hit per case

Coordinates are scene/world metres (x, y). The road endpoints are the exact serialized float32 segment for `geometry_idx`; the box endpoints are the contacted OBB perimeter edge. `s` parameterizes the road segment and `t` the box edge. Both independently reconstructed contact points coincide at the displayed precision. Maximum logged contact-to-road or contact-to-box distance is 3.19 µm; the analysis accepts at most 20 µm for those float32 witnesses.

| Case / first removal | Native entity and segment | Road segment endpoints | Contact; s / t | Box perimeter edge endpoints | Source / effective box area outside union | Classification |
|---|---|---|---|---|---:|---|
| B1 rank 6, ego 41, tick 51 | `Entity 118`, `ROAD_EDGE` type 6, way 100042, road ordinal 107, geometry segment 0 | (122.4982833862, -71.0593948364) → (121.57454681396484, -72.3936691284) | (122.360550, -71.258339); 0.149104133 / 0.626340866 | (120.853020, -73.638565) → (123.259908, -69.838355) | 0.001845435 / 0.001844922 m² | Outer road-union boundary departure |
| B1 rank 8, ego 107, tick 9 | `Entity 164`, `ROAD_EDGE` type 6, way 100173, road ordinal 158, geometry segment 0 | (147.0659942627, -43.5431747437) → (146.0629425049, -44.6582031250) | (146.259048, -44.440201); 0.804487348 / 0.509999573 | (144.384590, -46.076344) → (148.060006, -42.868220) | 0 / 0 m² | Shared internal lanelet edge; box stays within union |
| B2 rank 2, ego 46, tick 65 | `Entity 132`, `ROAD_EDGE` type 6, way 3904, road ordinal 111, geometry segment 2 | (49.9561805725, -32.8549003601) → (52.1115722656, -33.0641174316) | (52.101456, -33.063133); 0.995306849 / 0.509526193 | (48.756641, -33.075025) → (55.321201, -33.051691) | 0.000050990 / 0.000050924 m² | Outer road-union boundary departure |
| B2 rank 8, ego 179, tick 38 | `Entity 164`, `ROAD_EDGE` type 6, way 100173, road ordinal 158, geometry segment 0 | (147.0659942627, -43.5431747437) → (146.0629425049, -44.6582031250) | (146.230576, -44.471859); 0.832879722 / 0.603435934 | (144.435626, -46.015568) → (147.410170, -43.457371) | 0 / 0 m² | Shared internal lanelet edge; box stays within union |

The effective box pose `(center; heading; length × width)` was respectively `(122.894051,-72.2689514; 4.14780283; 4.49830008×1.98290002)`, `(146.905502,-45.2550011; 3.85920930; 4.87860012×2.07789993)`, `(52.0429001,-34.1827507; 3.14514709; 6.56459999×2.23880005)`, and `(146.553497,-45.4696999; 3.85188055; 3.92330003×1.93420005)`. All four corners of all four boxes are covered with a 0.1 mm union buffer, including the two boxes with positive outside area; corner-only coverage therefore misses these small boundary excursions. Their outside areas are 0.0207% and 0.0003465% of box area. The shared-edge cases have boundary clearances of 0.7071 m and 0.9286 m.

Along the contacted road segments, B1 rank 6's hit is 0.241969 m from the first endpoint; the entire 1.622830 m segment is outside the union, with the hit point 1.95 µm from the nearest union-boundary point (a float32/projection-scale boundary coincidence). B2 rank 2's hit is 2.155358 m from the first endpoint; its union-boundary crossing is at 1.663853 m, so the hit is 0.491504 m beyond that crossing, and the 2.165522 m segment has 1.663853 m inside / 0.501669 m outside. For B1 rank 8 and B2 rank 8, the full 1.499800 m segment lies inside the union; their corrected contacts are 1.206573 m / 1.249151 m along the segment and 1.431146 m / 1.453176 m from the nearest union boundary.

## OSM identity and edge meaning

- Way 100042 is tagged `type=curbstone, subtype=low` and is the right boundary of supported road lanelet relation 1017.
- Way 100173 is tagged `type=curbstone, subtype=low`; it is the right boundary of relation 1057 and left boundary of relation 1113. Both relations are supported road lanelets. This explains the two interior shared-edge removals.
- The B2 hit is OSM **way** 3904, tagged `type=road_border`, and is the right boundary of relation 3853. The OSM **relation** with numeric ID 3904 is a separate lanelet relation (`subtype=road`). The native feature is resolved by `(serialized road ordinal 111, type 6, way ID 3904)`, not by an ID-only lookup.
- Each reported native entity index equals `binary_object_count + serialized road ordinal`. Each selected segment matches its serialized binary endpoints within 0.54 µm; scene geometry matches the binary feature within 4.58 µm. No coincident duplicate ROAD_EDGE geometry was found within 0.1 mm. Nearby way 100280 is not treated as the hit or as a duplicate.

The pinned producer serializes both `road_border` and `curbstone` ways as the same `road_edge` feature type and omits the OSM subtype from the binary feature. Thus the two outer contacts are genuine excursions in the pinned source geometry, while curb physical traversability is not decided by this conversion or union analysis. No curb was suppressed.

## Reproduction and evidence

The isolated branch is `geographic/w2-native-diagnosis`, based on project commit `421c154a8b6cb560a8a3e46c7005d58cc86c1fa0`. Frozen receipt verification passed 49 checks before capture. The W5 campaign indexes were B1 `84490df6e3070983952b82b30a7ed62a28731dcd02f43a8b202f66dcdc3b9e92` and B2 `2148ff884eb65b9ac4c7b669ccd70fc956ee1ea7e39f2573c893134a41d02b15`. Pinned native inputs include `drive.h` SHA-256 `15c6c0892e26909e0ecb9dfef3cc53b1da768574dbca8f09a322c2d3bf5ab830` and `binding.c` SHA-256 `390660dd65f53be8c0d44667af9f5b2986aab58ec495a2beef4c32ab50d4244c`.

The uninstrumented late-spawn extension rebuilt at `/tmp/geotransfer_late_beedf8f1b0e9c490/binding.cpython-311-x86_64-linux-gnu.so`, source digest `beedf8f1b0e9c490`, SHA-256 `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`. The C instrumentation logs the first SDC ROAD_EDGE hit and the existing removal branch only. It does not change the predicate or removal. The instrumented source digest is `a95a1a0c5ac7b5e7`; instrumented extension SHA-256 is `c9d7f8887dadde41a1160c9ccebfbc9e7f67291e4b3c1f987d10249a12f9082f`.

Reproduce in a fresh output folder with the archived harness (Python 3.12 Shapely process isolated under `/tmp`; pinned build/export still uses the project `.venv`, Python 3.11.18, NumPy 1.26.4; build parallelism is capped at four):

```sh
python -m venv /tmp/w2geom
/tmp/w2geom/bin/python -m pip install 'shapely==2.1.1'
W2_NATIVE_WORKTREE="$PWD/runs/geographic_failure_multidataset/integration_v1/worktrees/native" \
  /tmp/w2geom/bin/python \
  runs/geographic_failure_multidataset/integration_v1/native/w2_exact_002/w2_exact_native_edge_diag.py \
  --output-dir runs/geographic_failure_multidataset/integration_v1/native/w2_exact_replay
```

The archived harness SHA-256 is `4c3ea3fdccd249cbc6ba71591a43a3d5aa525aa7b8b7160ec1aed0798fe7a511`. The emitted C diff is also committed beside this report; its evidence copy SHA-256 is `71a2e90785eccc9586ce34b72e8dbfbc7f6362e0fb8930fa650d91233e79b958`. It applies to the reconstructed W5 late-spawn header, not directly to the unpatched upstream header.

All four positive captures emitted exactly one first hit and one removal at the expected step, and all compared report fields (`frames`, `source_support`, clock/settings, and interpretation fields) are identical to the accepted baseline. Negative control B1 rank 12 / ego 189 produced no hit, no offroad removal, and an empty native stderr log. Evidence is preserved, ignored by Git, under `runs/geographic_failure_multidataset/integration_v1/native/w2_exact_002/`:

- `diagnosis.json` SHA-256 `e2e276aed9fac6d85477bd60901b07b22adf497e42cbd3fdaf5084d33cb68289`
- `baseline_receipt_verification.json` SHA-256 `4f4b62ca30ccb5728fd66aa7ac62dd43ed66dbc798bc9db96ec500f584b83ab6`
- `case_receipts.jsonl` SHA-256 `b3212a610a1580e3cd2e1a2fe494b9169bed65cd18c3f9fe235c128d3b7483e4`
- `instrumented_runtime/instrumentation_manifest.json` SHA-256 `4c3f8cfa4b89d8c8e983c8f5ff72002de01a4e82acbf189aaa095eca6bb0cc3d`

The JSON diagnosis records each raw edge hit and removal, full source/effective box polygon difference area, hit-to-road and hit-to-box residuals, serialized ID/type/ordinal/segment joins, OSM way/relation namespace checks, and per-case report hashes. Analysis thresholds are 1e-6 m² (1 mm²) for nonzero outside area, 0.1 mm for boundary/duplicate proximity, 2 µm for serialized segment endpoints, 20 µm for the independent `s`/`t` intersection witness, and 0.1 mm strict pose support. These are analysis thresholds; the native C predicate itself has no geometric epsilon.
