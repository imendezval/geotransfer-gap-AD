# LevelX producer isolation v1

## Result

This correction restores the historical inD entry points from `fd6652c76432013d5255f5d3bf161b26b3329835` and moves the accepted LevelX conversion behavior behind explicit v1 modules. The restored files match the pinned bytes exactly:

| Historical inD producer | SHA-256 |
|---|---|
| `src/geotransfer_gap/conversion/pipeline.py` | `68d659335b16475d10997ee830138a44a95c12af8353a4d556986f2d3f264b87` |
| `src/geotransfer_gap/maps/lanelet.py` | `5e28d329d81a29e6355a194c204eca0e4f8d16f5f40de48c5b8c8b9da1729352` |

The inD default command and output contract were replayed on this branch. Scene JSON, map binary, manifest, and validation all match the detached `fd6652c` output byte-for-byte. The LevelX modules are separate: converter `levelx_pipeline_v1.py` SHA-256 `8369b3f6ce4df9e26aaa1b57d2954b9afe02e3a41a0656ec2235dc767c6a2e95`; map producer `levelx_lanelet_v1.py` SHA-256 `c903563ae8853562c8862685afc394fde22e59b0defe8f262f0b08489527427d`. The source adapter now imports the versioned map producer and has SHA-256 `b494ef69ead33db3e38668c6534b8b26cfc0b18948e9799cdcf5c98942f4b9c3`.

## Archived W4 replay comparison

Fresh exiD 2.1 recording 28 / ego 39 / frame 416 and rounD 1.1 recording 0 / ego 245 / frame 17605 conversions reproduced the accepted W4 outputs. For both scenes, JSON, `map_000000.bin`, and `manifest.csv` match the archived bytes exactly. The output SHA-256 values are in the ignored receipt `runs/geographic_failure_multidataset/ind_producer_isolation_v1/producer_equivalence_v1.json` (SHA-256 `2a258b247d31ce0601415d82ab714f50eee9020466831b7b3eb722e56b1fe204`).

The only validation differences are the new `levelx_entrypoint_version` and `levelx_entrypoint_module` fields and the truthful `producer_fingerprints` paths/hashes. All remaining validation fields match exactly. New producer fingerprints identify the converter, LevelX map producer, updated source adapter, unchanged source interpolator and binary wrapper, and unchanged BehaviorBench writer and reader. The archived W4 validation and source/map file pins remain untouched.

W4 evidence remains bound to its original producer commit `56a10e94ab4cb07085e0e567b6511490a36118af` and native feasibility commit `791dede75e1abf7da075cc45647be4f24f1d7ec5`. W5 catalog evidence remains bound to its source report commit `99f7d4216b7ae9ffabe33094272c60f07dca2ce6`; the reviewed batch executor is `4410d68d3028ef68a7ac1313b6db5e1ab4b7cadc`, integrated at base `b776c0e84d10c20e27202886f9914679e2f142b8`. This correction does not rewrite those experiment outputs, manifests, scanner, executor, or native capsule.

## Commands and checks

From the worktree root, the exact LevelX commands were:

```sh
export GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/ind-producer-isolation
export GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench
export PYTHONPATH=src
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python -m geotransfer_gap.conversion.levelx_pipeline_v1 --recording 28 --ego 39 --first-frame 416 --levelx-dataset exid --source-root /home/inigo/data/git/repo/student-project/data/levelxdata --output-root /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/ind_producer_isolation_v1/replay/exid_28_39_416
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python -m geotransfer_gap.conversion.levelx_pipeline_v1 --recording 0 --ego 245 --first-frame 17605 --levelx-dataset round --source-root /home/inigo/data/git/repo/student-project/data/levelxdata --output-root /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/ind_producer_isolation_v1/replay/round_0_245_17605
```

The inD replay used the original CLI and isolated write roots:

```sh
GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/ind-producer-isolation \
GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
GEOTRANSFER_ARTIFACTS=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/ind_producer_isolation_v1/ind_artifacts \
GEOTRANSFER_RUNS=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/ind_producer_isolation_v1/ind_runs \
MPLCONFIGDIR=/tmp/geotransfer_mpl_ind_producer PYTHONPATH=src \
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python -m geotransfer_gap.conversion.pipeline --recording 0 --ego 0 --first-frame 0 --output-root /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/ind_producer_isolation_v1/replay/ind_00_0_0
```

It matched the detached `fd6652c` scene JSON (`bc40d1e3b00a04b46480a5817f6f397a4b36a8b02db48aba10be714d0f683ea1`), binary (`05ed7d48fd689830f71c4bc13de6ca8f0f77a322f4eee4b413fac9e93da47ff9`), manifest (`ba686311158c0ac89aa320890e10162124c27fe56a35ad466a792e58f70d2a13`), and validation (`704c0379b2c30faff413ec6099de11683fb022626ab7685a13f329486900830d`).

Focused regression command:

```sh
GEOTRANSFER_PROJECT=/.../worktrees/ind-producer-isolation \
GEOTRANSFER_BENCH=/home/inigo/data/git/repo/student-project/behavior-bench \
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  -m pytest -q tests/test_levelx_source.py
```

Result: **10 passed**. `git diff --check` passed. No native simulation was run.

## Compatibility follow-up

The accepted rounD scan remains bound to its original catalog producer SHA-256 `1d135f30ae3e5237293fd2d0dd399ecd0fda1d4bcabcc4a931b105177c46adb4` and commit `99f7d4216b7ae9ffabe33094272c60f07dca2ce6`; its output and protocol were not rerun or changed. After that scan, this branch makes a compatibility-only edit to the current `tools/catalog_round_source_tasks.py` (SHA-256 `d459240ed9f3e6c4b8bf6ee6e62718809963e8e74a7518285c62174ee2f1add7`): it calls `map_geometry.project_nodes(osm, origin_x, origin_y)` without the optional zone argument. The restored inD helper fixes the projection at UTM zone 32, which is also the old optional argument's default. This retains the scanned projection semantics while allowing the current catalog code to use the restored helper. No selection logic changed, and no frozen scan was repeated.

The W5 `batch_executor.py` currently verifies the accepted W4 hashes for `conversion/pipeline.py`, `sources/levelx.py`, and `maps/lanelet.py`, then invokes `pipeline.py` with `--levelx-dataset` and `--source-root`. Those old hashes intentionally no longer match this corrected integration, and the restored inD CLI does not accept LevelX arguments. Its preflight should therefore fail here before conversion. A later, independently reviewed executor version can pin `levelx_pipeline_v1.py`, `levelx_lanelet_v1.py`, and the current adapter, and invoke the versioned converter. This branch does not edit or re-run the frozen W5 executor.
