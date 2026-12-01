# W1c regression audit: frozen W1b German windows

This source-only audit applied the frozen W1c shared gate to the two exact
German windows previously used in W1b. It did not inspect planner outcomes,
run a worker/native replay, or read the broader W1a source population.

The protocol is [W1c](../protocols/german_us_source_matching_w1c.md), canonical
JSON SHA-256 `5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c`.
The map/task implementation details are frozen in [W1c screen methods](../protocols/german_us_source_matching_w1c_screen_methods.md), canonical JSON SHA-256 `19c6c713e65544214b6a4a7a0d16bae330d3b15e06b13529fc58f4d0b3a3ed29`.
The pinned W1b source audit helper SHA-256 is
`617fef3efe530e2d450e6c99ee20027ac9ab8fbfe21068203092768def8ac607`.

## Findings

| W1b scenario | Frozen German window | Control result | Source evidence |
| --- | --- | --- | --- |
| `d62d57e3dbb6015d` | Location4 recording 6, ego 378, frames 26465–26690 | `exposure` | 76/76 ego samples and complete mapped route coverage. Crosswalk 1140 overlaps the ego box on steps 50–54; crosswalk 1158 overlaps on steps 84–85. Occupied route lanelet 1025 is a `right_of_way` member of relation 1171. The route relation references line way 100118 and traffic-sign way 100261 (`de205`). Rule applicability is unresolved. Lead 377 has 64 observed common steps (10–73), with a longest confirmed run of 26 and signed box gaps 12.13–17.04 m. Lead 376 has 47 observed common steps (10–56), with a longest confirmed run of five and gaps 27.16–36.96 m. Direct-successor lane observations are retained: 24 steps for lead 377 and eight for lead 376. |
| `6a2cefc24625c08b` | Location4 recording 5, ego 155, frames 13011–13236 | `exposure` | Complete mapped route coverage. Crosswalk 1140 overlaps the ego box on steps 47–51. Occupied route lanelet 1024 is `right_of_way` in relation 1171 and `yield` in relation 1173. Relation 1171 references line way 100118 and traffic-sign way 100261 (`de205`); relation 1173 references line way 100272. The inconsistent regulatory roles leave applicability unresolved. |

Both cases meet the W1b regression expectations. The gate withholds
`uncontested_control`; lead exposure does not assign a braking-response
following label. Map evidence records source geometry and regulatory roles,
not legal duty or rule applicability.

## Reproduction

Run from the matching worktree at the committed W1c protocol revision. The
runner calls the hash-pinned W1b helper read-only, writes evidence only under
the ignored W1c matching output namespace, and refuses to overwrite an
existing receipt.

```sh
env PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/worktrees/matching/src:/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/german_200_research_verification/evaluation_geometry \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  GEOTRANSFER_PROJECT=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD \
  GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  tools/experimental/geographic_failure_multidataset/run_w1c_w1b_regressions.py \
  --output-dir /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/matching/w1b_regressions_frozen_methods_v2
```

The diagnostic runner SHA-256 is
`43ae2f1853ddfa38f432ed62c578f82fc7986580aa400cb38e4cf54364cf2942`.
The compact W1c receipt SHA-256 is
`d5186b5e6021164ba4fed9f57d2c2072cae1c40e2017b80d7b5b0e08beb369db`; the
reproduced W1b helper receipt SHA-256 is
`3b07da95c221c41694dbd92d9add16bd9afbc0defd63cee3572cf72bb2e130b6`.
both at `matching/w1b_regressions_frozen_methods_v2/`. They are ignored
experiment evidence, not tracked source data.
