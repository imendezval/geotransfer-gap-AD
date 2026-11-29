# exiD v4 executor row-cap readiness

This is a source-preflight readiness correction on the pre-isolation archival producer base `4cdbfe492320fb1d37549e7660c6c79ba1fbafaf`. It enables the exact accepted exiD v2.1 v4 packet to pass the executor's existing raw-source checks. It does not authorize conversion or native replay.

## Narrow exception

The executor retains its existing 600,000 rows per recording and 6,000,000 total limits by default, including for rounD and earlier exiD manifests. The expanded 1,250,000 per-recording and 9,000,000 total limits apply only when the dataset is exiD and both the manifest and protocol match these exact pins:

| Input | Path | SHA-256 |
|---|---|---|
| v4 candidate manifest | `runs/geographic_failure_multidataset/exid_batch_v4/candidate_manifest.json` | `fb8430418aa60ef897bcef1bb5117ffbb99b829463658ff4c19718a572466759` |
| v4 source protocol | `docs/audits/w5a_exid_source_expansion_protocol_v4.json` | `bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07` |
| Structural row-count receipt | `runs/geographic_failure_multidataset/exid_batch_v2_preflight/selected_row_counts.json` | `f3a9d8c9558c883bee3e8352e0f494875348b0e78a93330c2d67242891926ec8` |

The row-count receipt covers 21 selected recordings, 6,760,945 logical rows, and a largest file of 924,938 rows; its logical CSV records matched physical data lines. The existing 256 MiB per-file and 2 GiB total byte caps are unchanged. The executor checks the exact packet paths, hashes, schema-specific protocol and manifest row-count fields, the row receipt's structural status and counts, and the declared source-only scope before using the expanded limits.

The accepted v4 manifest and protocol encode the same row-count summary with different field names: the protocol uses `track_csv_total_logical_rows` and `max_track_csv_logical_rows`; the manifest uses `total_logical_rows` and `max_rows_per_recording`. The pinned receipt itself has the reviewed schema and `structural_row_count_only_no_candidate_discovery` status, but no `rowcount_only_preflight` field. The binder follows those actual schemas. The B1 preflight also exposed an existing exiD dispatch typo (`validate_exid_receipts` versus the defined `verify_exid_receipts`); dispatch now calls the existing verifier.

## B1 preflight result

The actual preflight verified 12 frozen B1 identities from the accepted manifest. Its receipt binds all row identities and source file paths/hashes, including tracks, tracks metadata, recording metadata, both map types, per-recording map preflights, and candidate evidence. There were 78 unique source/evidence file checks; the whole-cohort independence receipt remained conflict-free at 24 primaries and 276 pairs.

| Rank | Site / recording | Task family | Ego / designated actor | Inclusive source frames | Candidate ID |
|---:|---|---|---|---:|---|
| 1 | 0 / 0 | longitudinal following | 346 / 345 | 5987–6212 | `a2d72c72c6a7451f549ab830887d309f1ca6c5eeca511fd9be1d7998e6bb1f0b` |
| 2 | 1 / 19 | longitudinal following | 5 / 17 | 0–225 | `3290cc3e3ca582956558769799953890baa775d278082fcb3cf2940035cc9086` |
| 3 | 2 / 39 | lane-change interaction | 4 / 7 | 87–312 (event 137) | `b0e9ec6f6f40efb098cc407708047736915bc1cf4fe7096ae1baacc9592258a1` |
| 4 | 3 / 53 | lane-change interaction | 29 / 30 | 1033–1258 (event 1083) | `8e1e03183141e10d5c75003748a80c1951471adfcdea1de30d564260ab33de9f` |
| 5 | 4 / 61 | longitudinal following | 52 / 50 | 246–471 | `20019f35a97a63f025beb20b798e08fbab4a8710c9f73e0fd8b3d92bf13ede3a` |
| 6 | 5 / 73 | longitudinal following | 0 / 5 | 0–225 | `15e2190731fb65efcf50fb0a0dd1b1eea05390913a08cba72c9c1e66ed727133` |
| 7 | 6 / 78 | longitudinal following | 16 / 15 | 212–437 | `2245f18bf2cefe868e71baa459ef08f69037a2d0115f2b13627d2e924fa2e2f7` |
| 8 | 0 / 9 | longitudinal following | 53 / 52 | 358–583 | `409dc763740ec6030c38591eefa212eaed237546832b60faab6bc57d6abbd17a` |
| 9 | 1 / 28 | longitudinal following | 9 / 11 | 0–225 | `14e6f7c02a6e6356908135cefe11fd1486fa5b33d8e6d3e5dc2eb0b08c21dcae` |
| 10 | 2 / 45 | longitudinal following | 64 / 63 | 2329–2554 | `72d51b4f76aad638b5869c355af4c5cc00703573f7ddad0c8b1687d02652ae28` |
| 11 | 3 / 56 | longitudinal following | 152 / 150 | 4269–4494 | `49238cb4faa98c4f68e328beead2f3c23074192a52b1a2f86a92d5c7d7ba0316` |
| 12 | 4 / 66 | longitudinal following | 7 / 8 | 0–225 | `414906c424daa4b6ca2eff7d3307d5847303143dafea41be6e1bec81d41c0d91` |

The output is `runs/geographic_failure_multidataset/exid_v4_b1_preflight_v1/preflight.json`, SHA-256 `720499a722c75c9cef34014b6a6d3e23047a069d11a2819cb3dbcd41a88bf57f`. It reports `mode=preflight_only`, 12 planned rows, zero technical passes, no started attempts, and `gates.may_execute=false`. Successful preflight is not a conversion or technical pass.

## Reproduction

Focused executor tests:

```bash
PYTHONPATH=src /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python -m pytest -q tools/experimental/geographic_failure_multidataset/levelx_batch_validation/test_batch_executor.py
```

Result: 19 passed. The tests cover exact-packet cap activation, default exiD and rounD caps, partial-pin rejection, distinct row-count pin schemas, cap enforcement with context rows, and exiD receipt validation/order.

The corrected executor SHA-256 is `f87926e055d88e79e4ee97bebb6df8cd59c9cd9fd4b82935dcccccfb4fa82d75`; its focused test file SHA-256 is `6928e0a5ab13e9caf2c9e5a5394e3744f4202c966aba995edc92f9eaebc758f4`.

Preflight command (the output path is now occupied by the receipt above):

```bash
PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/exid-v4-executor/src OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/worktrees/exid-v4-executor/tools/experimental/geographic_failure_multidataset/levelx_batch_validation/batch_executor.py \
preflight --manifest /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/exid_batch_v4/candidate_manifest.json \
--protocol /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/docs/audits/w5a_exid_source_expansion_protocol_v4.json \
--dataset exid --batch B1 \
--output /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/exid_v4_b1_preflight_v1
```

The output records unchanged pre-isolation producer fingerprints for the archived W4 experiment (`pipeline.py` SHA-256 `443c318e72d45a12da8da104a08a72ec8d7fd88244c725d9b63b4dfc4845afc6`; `lanelet.py` SHA-256 `240efe78b23d8994d92ba466c952e647f6262d0b9d443471d556752523583992`). No source data, candidate order, masks, conversion outputs, native artifacts, admission rules, or thresholds were changed.
