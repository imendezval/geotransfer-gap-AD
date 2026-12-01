# W3 exiD lane-change route diagnosis

## Finding

The four frozen W5 lane-change candidates share one route failure: the successor-only converter graph omits the candidate's legal lateral phase edge. Raw source lanelet transitions, the frozen W5 transition evidence, the source maps, the converter scene/binary, and the W5 physical receipts were checked independently. The detailed machine receipt and exact analysis script are archived under `runs/geographic_failure_multidataset/integration_v1/lanechange/` (ignored runtime evidence, no source/map bytes).

| Batch/rank | Candidate | Site/recording/ego | Frames; labeled event | Source lanelet sequence | Start → sample-85 goal | Missing edge / shared boundary | OpenDRIVE lane pair |
|---|---|---|---|---|---|---|---|
| B1/3 | `b0e9ec6f6f40…` | 2/39/4 | 87–312; 137 (t=2.00 s) | 1503→1502→1574→1509 | 1503→1509 | 1503→1502, way 1402 | road 3, +6→+5 |
| B1/4 | `8e1e03183141…` | 3/53/29 | 1033–1258; 1083 (t=2.00 s) | 1525→1524→1528→1422 | 1525→1422 | 1525→1524, way 1330 | road 28, −3→−2 |
| B2/3 | `f520850e2806…` | 0/18/58 | 690–915; 740 (t=2.00 s) | 1651→1747→1920→1756→1762→1767→1922→1659 | 1651→1922 | 1920→1756, way 1564 | road 9, −3→−2 |
| B2/4 | `eeb46f5e7803…` | 1/38/56 | 507–732; 557 (t=2.00 s) | 1989→1988 | 1989→1988 | 1989→1988, way 1439 | road 6, +5→+4 |

Each ego track has all 226 consecutive frames. The source `laneletId` changes at the listed event frame, `laneChange=1` is recorded on that frame, and the flag is zero on the next raw frame. This establishes the dataset's labeled lane transition and its recorded timing; it does not establish when physical lateral motion began or ended. The track continues after the labeled transition. The sample-85 goal (8.5 s into the 9 s window) is source-observed, and its lanelet ID matches the converter's fixed goal lane in all four cases.

In each case the source lanelets share a dashed `line_thin` Lanelet2 boundary, are one-way `highway` lanes without access restrictions, and the Germany/Vehicle routing graph reports the target as the source's left neighbor with `canChangeLane=true`. The corresponding OpenDRIVE lanes are adjacent, same-direction lanes on the same road; the shared boundary matches the target outer boundary within 0.5 m, and its road mark is `broken` with `laneChange=both`. Every non-lateral source transition to sample 85 is present as a directed successor in both the converted graph and Lanelet2 following relation. The single lateral edge is absent from `exit_lanes`; overlaying just that edge makes the exact source sequence to sample 85 reachable. The frozen start-to-goal successor query is false for all four.

Wrong lane association, wrong fixed goal, and a discontinuous source track are not supported. Unsupported semantics are partly implicated: the legacy inD lateral-edge helper filters `subtype=road`, while these exiD lanes use `subtype=highway`; W5 B1 physical receipts also lack a phase-edge binding. B2/3 remains independently blocked by six ego-footprint samples outside supported road coverage and unsupported/imputed dimensions for actor 68. B1/3, B1/4, and B2/4 have zero such ego samples, but no replay readiness is inferred here.

No native launch occurred for these four cases because the frozen route gate rejected them. Therefore native planner goal observability is unavailable; this is separate from the observed source sample-85 goal and from source lane-transition labels.

## Correction boundary

Use a separately versioned phase-aware reachability receipt or experimental wrapper that verifies the frozen candidate edge against Lanelet2 boundary, direction/access metadata and Germany/Vehicle permission, corroborates direction/marking in OpenDRIVE, and checks continuity of the exact source route to the fixed goal. Apply it only after existing physical readiness gates. Preserve historical `exit_lanes`, source trajectories, binaries, sample-85 goals, and native route/control semantics.

## Reproduction

Baseline: `421c154a8b6cb560a8a3e46c7005d58cc86c1fa0`. The archived script is `lanechange/lanechange_source_diagnostic.py`, SHA-256 `e29da3d84f10f7a45d8d4b5896d2cc42ab239db439779b4f7cf98f3cb4e80927`. Use the archived replay wrapper to materialize that exact script at its original relative path in the isolated worktree for the run, then remove it:

```bash
cd /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/worktrees/lanechange
env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/.venv/bin/python \
  /home/inigo/data/git/repo/student-project/geotransfer-gap-AD/runs/geographic_failure_multidataset/integration_v1/lanechange/replay_lanechange_diagnostic.py \
  --output-dir /tmp/w3-exid-lanechange-replay
```

The wrapper sets `PYTHONPATH=src` and the configured BehaviorBench path. The frozen manifest SHA-256 is `fb8430418aa60ef897bcef1bb5117ffbb99b829463658ff4c19718a572466759`; protocol SHA-256 is `bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07`. Archived `diagnostic.json` SHA-256: `50f337b36fc6988d53f42f722c1a374045939c63abaebb6b917e65c66952ee0f`. It records the per-case source, map, scene, binary, and physical-receipt hashes.

OpenDRIVE direction and road-mark interpretation follows the [ASAM lane groups](https://www.asam.net/fileadmin/Standards/OpenDRIVE/ASAM_OpenDRIVE_BS_V1-7-0.html) and [ASAM road-marking specification](https://simulation.pages.asam.net/opendrive-group/opendrive-antora-gen/ASAM_OpenDRIVE_Specification/1.8.0/specification/11_lanes/11_08_road_markings.html).
