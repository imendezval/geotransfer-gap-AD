# W1c regression audit: frozen W1b German windows

This source-only audit applied the frozen W1c shared gate to the two exact
German windows previously used in W1b. It did not inspect planner outcomes,
run a worker/native replay, or read the broader W1a source population.

The protocol is [W1c](../protocols/german_us_source_matching_w1c.md), canonical
JSON SHA-256 `5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c`.
The pinned W1b source audit helper SHA-256 is
`617fef3efe530e2d450e6c99ee20027ac9ab8fbfe21068203092768def8ac607`.

## Findings

| W1b scenario | Frozen German window | Control result | Source evidence |
| --- | --- | --- | --- |
| `d62d57e3dbb6015d` | Location4 recording 6, ego 378, frames 26465–26690 | `exposure` | 76/76 ego samples. Crosswalk 1140 overlaps the ego box on steps 50–54; crosswalk 1158 overlaps on steps 84–85. Occupied route lanelet 1025 is a `right_of_way` member of relation 1171. Rule applicability is unresolved. Lead 377 has 64 observed common steps (10–73), with a longest confirmed run of 26 and signed box gaps 12.13–17.04 m. Lead 376 has 47 observed common steps (10–56), with a longest confirmed run of five and gaps 27.16–36.96 m. Direct-successor lane observations are retained: 24 steps for lead 377 and eight for lead 376. |
| `6a2cefc24625c08b` | Location4 recording 5, ego 155, frames 13011–13236 | `exposure` | Crosswalk 1140 overlaps the ego box on steps 47–51. Occupied route lanelet 1024 is `right_of_way` in relation 1171 and `yield` in relation 1173. The inconsistent regulatory roles leave applicability unresolved. |

Both cases meet the W1b regression expectations. The gate withholds
`uncontested_control`; lead exposure does not assign a braking-response
following label. Map evidence records source geometry and regulatory roles,
not legal duty or rule applicability.

## Reproduction

Run from the matching worktree at the committed W1c protocol revision. The
runner calls the hash-pinned W1b helper read-only, writes new evidence only
under the ignored `integration_v1/matching/w1b_regressions` output directory,
and refuses to overwrite an existing receipt.

```sh
env PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/worktrees/matching/src:/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/german_200_research_verification/evaluation_geometry \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
  GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  tools/experimental/geographic_failure_multidataset/run_w1c_w1b_regressions.py \
  --output-dir /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/matching/w1b_regressions_reproduction
```

The diagnostic runner SHA-256 is
`811bfd8008daf5f124072b12cbc0c2c6356b98cde57655c0ddf76e09b70a4117`.
The compact W1c receipt SHA-256 is
`04d927a4efbcdccafc52edae4fb7498061b0a676f3bf50d8f8c436f6fe3241f9`; the
reproduced W1b helper receipt SHA-256 is
`3b07da95c221c41694dbd92d9add16bd9afbc0defd63cee3572cf72bb2e130b6`.
Both files are at
`runs/geographic_failure_multidataset/integration_v1/matching/w1b_regressions/`
and are ignored experiment evidence, not tracked source data. The runner's
`--output-dir` option was independently replayed to
`matching/w1b_regressions_replay_01/`; both compact receipts reproduced the
same SHA-256 values above.
