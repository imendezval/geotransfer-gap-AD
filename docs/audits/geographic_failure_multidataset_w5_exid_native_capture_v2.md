# W5 exiD native report capture v2

## Change

The accepted W4 runner appended a complete actor frame once for every actor at each step. Since each appended item already held every actor, this repeated identical snapshots and made report size scale with actor count. The tracked v2 runner moves only the append one indentation level outward, keeping one complete snapshot per source step. It also resolves the project root from `GEOTRANSFER_PROJECT` or the containing Git worktree so the pinned runner is portable.

`physical_native_stage.py` keeps `accepted-w4-v1` as its default. The explicit `--runner-capture exid-frame-once-v2` selection is restricted to exiD and pins the new runner SHA-256. Runner invocation arguments and environment, native inputs, state and event capture, clock, profiles, and assessor tolerances remain the same. The accepted W4 runner and its artifacts were not changed. No native run was performed for this milestone.

## Offline equivalence against accepted W4 reports

The offline projection retains the first of the byte-identical full snapshots at each step and serializes the rest of each report unchanged. The existing assessor returns identical fields and statuses except `native_frame_snapshot_structure.raw_frame_rows`, which records the intended row reduction.

| W4 diagnostic | Actors | Old frame rows | Projected frames | Old report | Projected report | Reduction | Assessor status |
|---|---:|---:|---:|---:|---:|---:|---|
| Clean `round:0:239:17828` | 21 | 1,911 (21 per step) | 91 | 33,354,947 B | 1,679,527 B | 31,675,420 B (94.96%, 19.86× smaller) | unchanged: `source_aligned_native_fidelity_supported_diagnostic_only` |
| Offroad `round:1:197:19543` | 8 | 728 (8 per step) | 91 | 4,572,663 B | 630,284 B | 3,942,379 B (86.22%, 7.25× smaller) | unchanged: `native_diagnostic_not_technically_supported` |

Combined, the two reports shrink from 37.93 MB to 2.31 MB, saving 35.62 MB (93.91%).

The accepted inputs are completion receipt `round_native_completion_v1.json` SHA-256 `6edefeaa8f794e9144e93e892061e001456a6d16478672034439193a9cac757e` and binding `native_input_binding_v1.json` SHA-256 `c0563437dd024ba56f6f51c7d5d86f0133fa133f18b8bc283c64cbf2e148d090`. The full original-report and projected-output hashes, per-step duplicate checks, assessor comparisons, and exact source paths are in the local ignored receipt `runs/geographic_failure_multidataset/levelx_native_capture_v2/verification.json` (SHA-256 `ab44d8b7b2d0a2596583ad150ce849519f2a1f1e4757acc3181c7e523be5c97f`). The replay script is local and ignored at `runs/geographic_failure_multidataset/levelx_native_capture_v2/project_saved_w4_reports.py` (SHA-256 `ebc422b99f7b3269d1b1feceed166b48f03a5e3dc3dc5d0490a11ce62e3e32da`). The tracked runner SHA-256 is `c8e5dcd4161ff5dc157f959dd6db17b199d2f82a83ef1e9845a08717b4039ecc`.

Replay from the main checkout while the dedicated worktree remains at its recorded path:

```sh
GEOTRANSFER_PROJECT="$PWD" .venv/bin/python \
  runs/geographic_failure_multidataset/levelx_native_capture_v2/project_saved_w4_reports.py
```

## Checks

```sh
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/pytest -q \
  tools/experimental/geographic_failure_multidataset/levelx_batch_validation/test_physical_native_stage.py
# 10 passed

python -m py_compile \
  tools/experimental/geographic_failure_multidataset/levelx_batch_validation/physical_native_stage.py \
  tools/experimental/geographic_failure_multidataset/levelx_batch_validation/run_source_aligned_continue_v2.py
```

The saved-report projection is an offline transformation and assessor replay; it is not evidence of a new native execution.
