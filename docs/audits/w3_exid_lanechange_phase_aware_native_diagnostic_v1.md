# W3 exiD phase-aware route and native diagnostic

## Finding

The successor-only route failure has a case-specific explanation in the source traces: each of the three eligible lane-change examples contains one legal lateral Lanelet2 transition missing from the serialized successor graph. The source-observed lane sequence becomes reachable after adding that one edge to a private graph copy. All three native Expert replays completed 91 observations and 90 transitions with source-aligned poses, no collisions or offroad actor-steps, and no ego removal.

This establishes route reachability for the observed phase and source-aligned diagnostic behavior. It does not establish a successful fixed-goal event: in every replay the ego entered the 2 m goal radius only at step 85, while traveling faster than the pinned 20 m/s goal-speed limit. Native goal flags remained false. The cumulative goals-reached metric was not captured directly; source inspection and the observed distance/speed values imply no counter increment. Task result remains `not_assessed`, and research admission remains `not_established`.

## Case evidence

The Lanelet2 IDs below are relation IDs. Boundary IDs are OSM way IDs, kept in a separate namespace. The exact Lanelet2 permission, matching OpenDRIVE lane marking, source event, and source lane sequence are in the pinned phase receipt.

| Batch/rank and source identity | Source route and lateral phase | Exact map evidence | Equivalence and physical check |
|---|---|---|---|
| B1/3 `exid:39:4:87`, ego source 4 | `[1503,1502,1574,1509]`; lane-change event frame 137; phase `1503→1502` | Lanelet2 relation `1503→1502`, shared OSM way 1402, directly shared dashed `line_thin`, Germany/Vehicle lane change allowed, no restrictions or loader errors. OpenDRIVE road 3 lanes 6→5, same direction, outer mark `broken`/`both`; centerline/boundary match errors 0.4388/0.3410/0.2385 m (limit `<0.5 m`). | Equivalence receipt `59105d68…e45b3` passed: source scene and binary byte-equal, masks/order/goal unchanged. Physical audit: 18 actors, 0 ego footprint samples outside supported road union, no imputed dimensions or overlap rejects. |
| B1/4 `exid:53:29:1033`, ego source 29 | `[1525,1524,1528,1422]`; event frame 1083; phase `1525→1524` | Lanelet2 relation `1525→1524`, shared OSM way 1330, directly shared dashed `line_thin`, lane change allowed, no restrictions or loader errors. OpenDRIVE road 28 lanes -3→-2, same direction, outer mark `broken`/`both`; match errors 0.3871/0.3336/0.2913 m. | Equivalence receipt `6417ab39…e839368` passed. Physical audit: 17 actors, 0 ego footprint samples outside supported road union, no imputed dimensions or overlap rejects. |
| B2/4 `exid:38:56:507`, ego source 56 | `[1989,1988]`; event frame 557; phase `1989→1988` | Lanelet2 relation `1989→1988`, shared OSM way 1439, directly shared dashed `line_thin`, lane change allowed, no restrictions or loader errors. OpenDRIVE road 6 lanes 5→4, same direction, outer mark `broken`/`both`; match errors 0.4413/0.4887/0.4639 m. | Equivalence receipt `2a00e11c…d8d595` passed. Physical audit: 44 actors, 0 ego footprint samples outside supported road union, no imputed dimensions or overlap rejects. |

For all three cases, every non-lateral edge in the observed route is already present in the frozen successor graph. The historical successor-only result remains unreachable. The receipt adds exactly the observed phase edge on a copied graph and finds the source route; it leaves the serialized graph, `exit_lanes`, scenario bytes, actor order, source masks, and sample-85 fixed goal unchanged. Fresh equivalence receipts for all four candidates, including the excluded B2/3 case, passed.

The accepted geometric tolerance is strict: all Lanelet2/OpenDRIVE centerline and shared-boundary registration errors must be below 0.5 m. The three eligible case maxima are 0.4388 m, 0.3871 m, and 0.4887 m, respectively. Lanelet2 reported zero loader errors for each. The two following controls remain supported from their existing captures: B1 rank 1 candidate `a2d72c72…bb1f0b` and B2 rank 2 candidate `725212cf…cb97c7`; each has a prior native capture, zero vehicle collisions/offroad/mask mismatches, and a ready physical gate. They were not rerun in this W3 pass.

B2/3 remains excluded. Its ego footprint is outside the supported road union at six samples, and actor 68 has imputed/unsupported dimensions. Its physical blockers remain active, so its lateral route evidence does not authorize a replay.

## Native replay results

All three approved commands used the `continue_goal4` Expert replay profile, one CPU worker, the pinned late-spawn binary, and a 91-sample fixed clock. There were 91 observations over steps 0–90 and 90 transitions in every case. The wrapper advanced through all transitions even though native terminal flags were nonzero on each transition; those flags are preserved in the raw reports and were not interpreted as episode success.

| Case | Ego mask and source identity | Goal distance / speed at native step 85 | Goal flag | Collisions / offroad | Native removals / stops | Max source-pose error (position / heading / velocity) |
|---|---|---|---|---|---|---|
| B1/3 | source 4, binary index 0; mask SHA `614e8250…764ab3e0`; 91 valid samples | `6.3664e-6 m` / `21.6512 m/s` | False at all steps | 0 / 0 | 266 actor-steps removed, all after source invalidity; 0 source-valid removals; ego 0; 0 stopped | `4.4163e-5 m` / `2.3816e-7 rad` / `2.0690e-6 m/s` |
| B1/4 | source 29, binary index 0; same mask SHA; 91 valid samples | `3.0185e-5 m` / `28.6844 m/s` | False at all steps | 0 / 0 | 192 removed actor-steps, all after source invalidity; 0 source-valid removals; ego 0; 0 stopped | `4.3997e-5 m` / `2.3730e-7 rad` / `1.9268e-6 m/s` |
| B2/4 | source 56, binary index 0; same mask SHA; 91 valid samples | `8.0183e-6 m` / `29.5021 m/s` | False at all steps | 0 / 0 | 838 removed actor-steps, all after source invalidity; 0 source-valid removals; ego 0; 0 stopped | `3.6660e-5 m` / `2.3834e-7 rad` / `2.0359e-6 m/s` |

Each source sample-85 goal is exactly at 0 m from the fixed goal. Each native trace is within 2 m only at step 85. The pinned goal condition is distance `<2.0 m` **and** speed `<=20.0 m/s`; the three speeds exceed that limit by 1.6512, 8.6844, and 9.5021 m/s. Thus no observation satisfies both conditions, and `current_goal_reached` is false throughout. The cumulative `goals_reached_this_episode` value was not sampled by the runner, so zero increment is an inference from the pinned predicate and trace, not a directly reported counter. The effective evaluation settings pin `goal_behavior=4` (`GOAL_CONTINUE`), `goal_radius=2.0 m`, `goal_speed=20.0 m/s`, and `termination_mode=0`. The threshold and wrapper sources are pinned by these hashes: `drive.h` `15c6c0892e26909e0ecb9dfef3cc53b1da768574dbca8f09a322c2d3bf5ab830`, `binding.c` `390660dd65f53be8c0d44667af9f5b2986aab58ec495a2beef4c32ab50d4244c`, BehaviorBench `drive.py` `501cb109cb63b18a17cbe3cebcdddf203a115983544e79111a545bbe13066c5f`, evaluation INI `afdf157a7b809e31700a49f977c46a7a4913c7e73546a5803d8635a9ae1f5e4e`, and diagnostic termination-only INI `19193d42c7aed3f58a44c2201f1208c64d8db43be37d8c750f487332c07009c6`.

Across the three replays there were zero source-mask/actor-order mismatches, zero missing native presence for source-valid actors, and zero native presence for source-invalid actors. Pose comparison counts were 1,220, 985, and 2,371 source-valid actor samples. No ego was removed or stopped. The captured source-task result is `not_assessed` in each report.

## Runtime and reproducibility

The plan was SHA-pinned before the launches. The three commands and output paths are preserved in that plan. The first B1/3 launch attempt exited at preflight because an inherited `GEOTRANSFER_PROJECT` pointed `binary_reader` at a nonexistent `.../integration_v1/worktrees/behavior-bench`; no simulation step ran. Its log is preserved. The same approved argv was then run with `GEOTRANSFER_PROJECT` set to the main checkout root. The completed reports all identify BehaviorBench commit `805fe04c6977b60c41c92c31f1a5211fbd704f44`, runtime source digest `beedf8f1b0e9c490`, and binary SHA `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`. Thread counts were pinned to one for OMP, OpenBLAS, MKL, and NumExpr.

Evidence root (ignored runtime evidence, preserved locally):

`runs/geographic_failure_multidataset/integration_v1/lanechange/correction_v1`

Key evidence SHA-256 values:

- Approved runner plan: `1eebe98299dff4fff2228ff0e73399fdec741d182d4d6829da472359ceca72b6`
- Phase-aware receipt: `2379bceae6542490e80ee066d4accc511246bc2770d8ae5b580606dd68512bb8`
- Native capture summary: `c890c7aa2f7833417ea33e67fb0ed5b3d3d861df0fda583c701604f4641f268e`
- B1/3 native report: `63c0cf6222d9793fe1865075b9bb7e845dfe84a83300eb4f2ee03b52437c77bc`
- B1/4 native report: `020c1c04357de401671c15afc0150b2c5e09eb5bc0fec6fb09ef30f2c8e598cb`
- B2/4 native report: `c94111017ecf5aa860bdf5fe5e9dea85596eea4a9d3749dd35a0cd246595c8f0`
- Runtime binary: `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`
- Archived full receipt builder: `db5b453cc94ab2c5c3e8d9f29168705dc00aad7346fd1925f8a29b783d23f26d`
- Failed preflight log: `2a2e908337956e1079e9746fcbc044205b31b42e01247e3020f7c13a44c201cb`
- Compact gate test log: `eb96ab6007328e530522386128994fac504a09ed5714117e794a0d87854e20e3`

The full case-specific receipt builder is archived under `evidence/w3_lanechange_phase_receipt_v1.py` and is intentionally not tracked as a general interface. Its original location/depth determines its worktree path, so reproduce it by temporarily copying it to `tools/experimental/geographic_failure_multidataset/` in the correction worktree, running it from that worktree with the previously accepted source-evidence inputs, then removing the temporary copy. Its source SHA matches the builder SHA embedded in the frozen runner plan. The post-run summarizer is `evidence/summarize_native_captures.py`.

Run the compact phase-gate regression from the correction worktree:

```sh
env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  ../../../../../.venv/bin/python -m unittest \
  tools/experimental/geographic_failure_multidataset/test_phase_aware_route_gate.py -v
```

The tests cover the valid one-edge overlay and reject forbidden or incorrect Lanelet2 permission, wrong target, incorrect OpenDRIVE marking/direction, negative/nonfinite/0.5 m registration errors, missing fixed-goal or phase vertices, an unrelated physical blocker, and a missing non-lateral successor. Current result: 6 tests passed (14 negative subcases).

## Remaining limits

The diagnostic resolves the converter's successor-only reachability blocker for the three exact source routes while retaining that historical false result. The route overlay is scoped to the observed phase and does not change map emission. The fixed-goal speed gate remains unsatisfied in all three captured traces. No task completion verdict, goal counter sample, alternate task scope, or research admission is established. Source-aligned Expert replay is evidence about the pinned trace and does not establish policy compatibility or a behavioral model result.
