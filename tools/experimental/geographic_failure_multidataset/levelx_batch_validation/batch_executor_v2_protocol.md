# LevelX batch executor v2 protocol

## Purpose and version

`batch_executor.py` implements `geotransfer-gap-levelx-batch-executor-v2`. It reads the frozen exiD/rounD W5 catalogs, verifies their source and provenance gates, and runs source conversion through `geotransfer_gap.conversion.levelx_pipeline_v1`. The historical v1 executor remains available from its original Git revisions, and its receipts and output directories are preserved.

The output JSON keeps the v1 structural schema so existing physical-stage readers can consume ordinary complete batch reports. Each v2 preflight, attempt, abort, binding, and report adds the explicit `executor_protocol` identifier and hashes for this executor, this protocol document, and the producer pin set.

## Pinned conversion chain

The command invokes `src/geotransfer_gap/conversion/levelx_pipeline_v1.py` with the frozen row identity and the accepted fixed conversion flags. Preflight pins these code dependencies:

| Preflight role | SHA-256 |
|---|---|
| `levelx_converter` | `8369b3f6ce4df9e26aaa1b57d2954b9afe02e3a41a0656ec2235dc767c6a2e95` |
| `levelx_source_adapter` | `b494ef69ead33db3e38668c6534b8b26cfc0b18948e9799cdcf5c98942f4b9c3` |
| `source_interpolator` | `07a0d7bce63bfab3f7a69f50446acc1a7c2f8334cdc043fb83005a92261c1cf1` |
| `levelx_lanelet_map_producer` | `c903563ae8853562c8862685afc394fde22e59b0defe8f262f0b08489527427d` |
| `shared_scene_helpers` | `68d659335b16475d10997ee830138a44a95c12af8353a4d556986f2d3f264b87` |
| `shared_lanelet_geometry_helpers` | `5e28d329d81a29e6355a194c204eca0e4f8d16f5f40de48c5b8c8b9da1729352` |
| `configuration` | `374a435783cb1739fc4ca6ac93594222be36c93e38efa252d3e3f7f3eef7f9ef` |
| `binary_wrapper` | `48838bd3d71165113e6d9fb286f30826b635fba3622ad258556b598e7205b439` |
| `behaviorbench_writer` | `501cb109cb63b18a17cbe3cebcdddf203a115983544e79111a545bbe13066c5f` |
| `behaviorbench_reader` | `b45ca756d6534c0e5ac315831142eb2b0345a4f16546c5380784cfdc8c952f65` |
| `source_identity_independence_helper` | `a8f06ffca664537429f12cfe43cb780fe3e199062daf093c8dd64dae27ae9efd` |

The converter's seven-key `producer_fingerprints` contract is retained. The executor checks its entrypoint version/module and all seven reported path/hash pairs against the preflight producer receipt before accepting an output. It additionally pins the shared inD scene helpers and Lanelet geometry helpers used by the isolated LevelX modules, the `cs2cs` executable and version line, the original `.venv` Python/NumPy pair, and the accepted CPU diagnostic runtime contract.

## Source and execution gates

Preflight verifies the complete frozen 12-row batch in original order, all catalog receipts and source/map identities, independence, source-window hashes and row counts, source file pins, producer pins, the native diagnostic provenance, and the exact protocol/manifest inputs. It does not write to source data.

Execution requires two distinct JSON receipts. Both bind the full ordered `candidate_ids`, manifest and protocol hashes, dataset and batch, v2 executor hash, protocol-document hash, LevelX producer-set hash, and the canonical hash of the source preflight evidence before gate receipts are attached. The acceptance identifies an independent reviewer. The launch binds the exact acceptance-file hash, uses one worker and one numeric thread, and sets `stage_scope` to `source_conversion_only`. Both receipts deny native and model execution.

`--scratch-limit N` is accepted only when both receipts contain the same `scratch_scope`: an explicitly reviewed, nonempty proper prefix of the full frozen order. The full catalog and source gates are still checked. The selected rows must exactly equal the prefix; a changed or reordered ID fails closed. This bounds conversion work without editing the frozen manifest or changing the cohort. An ordinary batch launch omits `--scratch-limit` and binds `scratch_scope: null`.

The executor refuses an existing output path. It runs serially with CPU-only settings. A nonzero converter exit is preserved as a failed per-row attempt and the ordered batch can continue. Missing outputs, mismatched source/map identity, changed validation producer provenance, JSON/BIN actor-order or mask mismatches, and other integrity errors preserve the failed attempt and partial report and stop before the next row. No technical pass is inferred from successful conversion; native execution remains `not_run`.

## Bounded replay evidence

The W4 replay and W5 one-row-per-dataset compatibility checks are stored under `runs/geographic_failure_multidataset/integration_v1/levelx/`. Comparison receipts record byte equality for scene JSON, binary, and `manifest.csv`; semantic equality for all validation fields except the documented entrypoint and producer-provenance fields; actor order; masks; map and source identities; and the active v1 validation producer fingerprints. Licensed source data is not included in the repository.
