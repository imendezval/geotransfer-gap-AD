# W1c German–US source matching gate

**Result:** stop at the source-only screen. The exact frozen frame yields no
eligible German windows and no same-class feature-pair denominator. No planner,
worker, simulator, native replay, or population expansion was run.

The result is conditional on the old W1a phenotype prefilter. Its US gate flags
and German task/map restrictions may omit other source interactions, so this is
not a population-wide absence claim.

## Frozen frame and staged counts

The WOMD adapter reverified 512 raw identities: 128 stage 1 and 384 stage 2.
It found 32 records without CSV-linked JSON/binary triplets, 470 with no source
task candidate, and 10 rich candidates matching the frozen W1a order. The
adapter recomputed all 512 payload hashes; selected full-shard hashes remain
historical W1a pins and were not recomputed.

| WOMD stage | Raw identities | Missing triplet | No task candidate | Rich candidates | W1c eligible clear | W1c coverage unavailable |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 128 | 10 | 114 | 4 | 1 | 3 |
| 2 | 384 | 22 | 356 | 6 | 1 | 5 |

The ten candidates retain their source masks: 3 following-only, 6 control-only,
and 1 dual-flag. The dual-flag candidate is counted once in the following class,
so there are 4 following-class candidates. A generated v2 summary line said
“four following-only”; that was a wording error. The row masks and receipts are
unchanged.

The independent actor/map views show where the US controls were lost:

| Source family | Candidates | Actor-only eligible | Map-only eligible clear | Joint eligible |
|---|---:|---:|---:|---:|
| WOMD control | 6 | 5 | 2 | 2 |
| WOMD following | 4 | 0 | 0 | 0 |
| German control | 111 | 81 | 0 | 0 |
| German braking-response following | 33 | 0 | 2 | 0 |

Both eligible US controls are `fcff79597d67538f` in stage 1 and
`3ab226436973775d` in stage 2. The other eight US candidates have one or more
ego samples without a supported directed lane association (2–23 samples per
candidate); their map disposition is `coverage_unavailable`. The previous
v1 result held all ten because it counted vehicle actors with no valid samples
in steps 10–85 as empty-overlap coverage failures. The v2 screen excludes and
records these out-of-scored-interval vehicles, including IDs and valid-step
spans. For example, `fcff79597d67538f` actors 975 and 981 are valid only at
steps 0–4 and 0–8; `3ab226436973775d` actors 4154/4156 are valid only at
0–9/0–5, and 4192/4195 only at step 90. No extrapolation was used.

The German census remains exactly 411 rows: 100 frozen random, 20 frozen
following, 272 reserve random, and 19 reserve following. The deep source/map
gate covered 111 W1a control candidates and 33 `braking_response` following
rows; 267 other frozen rows remain `task_outside_frozen_scope`.

| German W1a cohort | Rows | Exposure | Unresolved | Task outside frozen scope |
|---|---:|---:|---:|---:|
| Frozen random | 100 | 18 | 0 | 82 |
| Frozen following | 20 | 16 | 1 | 3 |
| Reserve random | 272 | 93 | 0 | 179 |
| Reserve following | 19 | 15 | 1 | 3 |
| **Total** | **411** | **142** | **2** | **267** |

## Actor, map, and dropped-observation evidence

All 111 German control candidates have route-linked map exposure. The actor
screen alone leaves 81 clear, 10 exposed, and 20 unresolved. Same-step oriented
ego footprints overlap source crosswalk polygons in 87 control windows; 91
have route-linked regulatory relations, with 67 containing both. The 10
sustained lead exposures overlap map exposure. Regulatory applicability is
unresolved in 109 control rows; the
other two have route-linked evidence without legal adjudication.

All 33 German following rows fail the actor-only gate: 24 have directed
same-lane support below 0.80, 8 lack a fully observed scored interval, and 1
has no complete source-observed braking response. The W1a-selected lead or
route attribution is ambiguous in 17 rows. Map evidence independently exposes
31 rows and leaves 2 map-clear. Crosswalk evidence occurs in 18 following rows;
all 18 also have regulatory relations. Of 16 rows with another sustained lead
exposure, 14 overlap map exposure. The two map-clear rows remain unresolved at
18.4% and 57.9% directed same-lane support:

- Location 2, recording 22, ego 465: 18.4% support.
- Location 2, recording 25, ego 23: 57.9% support.

The map counts record source-linked evidence, not legal rulings. Across the 144
deep-gate rows, there are 142 map exposures, 105 crosswalk overlaps, and 122
regulatory-relation rows; crosswalk and regulatory counts overlap. Map and actor
counts overlap as well: 24 rows have both map and lead exposure, 118 have map
exposure without a sustained lead exposure, and 2 have lead exposure without
map exposure. Rule applicability remains separate and unresolved where the
source map/schema does not adjudicate it.

The audit of the same 144 windows found 10 contiguous raw chunks containing one
scored target sample that the legacy interpolation helper would drop. None was
a singleton raw chunk aligned to a scored sample. The gate checked those samples
only inside their contiguous source chunks and did not bridge missing frames.
There were no missing/incomplete actor metadata rows, unsupported actor classes,
ego samples dropped by this condition, or relevant unscreened lead samples.
There were 189 per-window actor occurrences with unsupported source dimensions; their
dimension support remains explicit in the ordinary actor screen.

Both frozen W1b regression checks passed, while both source windows remain
withheld as controls. The recording 6 case has partial-lead exposure; the
recording 5 case has crosswalk and conflicting route-linked regulatory
evidence. Rule applicability remains unadjudicated. Their verified regression
receipt SHA-256 is
`d5186b5e6021164ba4fed9f57d2c2072cae1c40e2017b80d7b5b0e08beb369db`.

## Pair funnel

| Pair class | Eligible WOMD | Eligible Germany | Same-class denominator | Pinned source-overlap passes | Caliper/bin passes | Selected review pairs |
|---|---:|---:|---:|---:|---:|---:|
| Control | 2 | 0 | 0 | 0 | 0 | 0 |
| Braking-response following | 0 | 0 | 0 | 0 | 0 | 0 |

The zero denominator is caused by no source-eligible German rows, not by
feature-caliper rejection. The W1a helper, bins, calipers, geometry rule, and
unique-recording selector remain pinned and unchanged. Stop before any worker,
pilot, or native work.

## Provenance and reproduction

The compact source-only evidence is in the ignored output directory
`runs/geographic_failure_multidataset/integration_v1/matching/w1c_source_gate_v2/`.
The main receipt SHA-256 is
`6ec1ce9df4507f2c41297c5c588c321d2696a6656e78a8669f5eaaabc910c01d`.

| Artifact | SHA-256 |
|---|---|
| `womd_source_gate.json` | `30feff3c2a74aa715739cc84ad27cd2c592f1fc0ff55d55f794d31d6ee9a0e5f` |
| `german_source_gate.json` | `f4bad3bcac84a0bff5f53ee2e719598ce85c5afe6a58022d0b927b9d7c3df047` |
| `pairing_input.json` | `7b95d473fdc387db936bc3a37890a90766f9e0724f81a324736ceeaec6a98521` |
| `source_eligible_pair_rows.json` | `7569e618255a644bdeca330c4f23d52ec01dcdf1d57c53fb5235b3f06ee2f649` |
| `pair_funnel.json` | `521d6398304cefaacd12ce508f4f47693d2fe4d1c52c187ba3f38050a1b98876` |

Key input pins: W1c protocol `5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c`; screen methods `19c6c713e65544214b6a4a7a0d16bae330d3b15e06b13529fc58f4d0b3a3ed29`; W1a German census `1ea01bebbcfff4a3573685ffcbb8de3c38cd75f7335cb7bdc13f63f8975bd06d`; WOMD adapter receipt `d105e0975660db17b5e5bb09aab25b22c5a16c6a893a06c79edb5d6386db5e5b`; WOMD projection `b2ac98253b5570ef403f59d923bb292b1b6a994b1ae6f316805b99d474feff15`; and pair module `3c68e50295968160397011fda70a829521ee2de97a02cdc19576401ea7a10d35`. The receipt also records verified current hashes for 33 inD recording track/metadata inputs and 10 source maps. It contains no trajectory arrays; no licensed source data were committed.

Runner SHA-256 at execution: `67a977171ef438a0350961de8dbd15ec9762fbe9a078b59ad1088d292256fe68`.
The focused WOMD and W1c fixture probes passed; the W1c pair suite passed 6 tests. The W1c actor/map methods and the W1b regression receipt were frozen before the population screen.

Reproduce from the matching worktree with one CPU thread:

```bash
env \
  GEOTRANSFER_SOURCE=/home/inigo/data/git/repo/student-project/data/levelxdata/inD-dataset-v1.1 \
  PYTHONPATH=/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/worktrees/matching/src:/home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/german_200_research_verification/evaluation_geometry \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  tools/experimental/geographic_failure_multidataset/run_w1c_matching_screen.py \
  --output-dir /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/matching/w1c_source_gate_v2 \
  --progress-every 25
```
