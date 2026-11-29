# W2b PPO goal-observation probe

**Status:** one preregistered native pair completed; independent acceptance requested. Native lane is free. This is a within-PPO input intervention on `r00_e39_f3000`, not a SMART comparison, task-admission result, or geographic claim.

## Result

The frozen baseline reproduced the accepted PPO/Expert/immediate run byte-for-byte. The gated counterfactual then zeroed only the copied PPO observation's relative-goal values (columns 0–1); all other columns stayed bitwise unchanged and the simulator-owned observation row was never modified. At the first policy-controlled decision, step 10 (`t=1.0 s` relative to this source-aligned episode), the actions differed. The first ego-position difference was at step 11 (`t=1.1 s`):

| Evidence | Baseline | Relative-goal columns zeroed |
|---|---|---|
| PPO action at step 10 | `[0.66750002, -0.33333334]` | `[-1.0, 0.0]` |
| Ego world position at step 11 | `[79.91458130, -94.94450951]` m | `[79.73081970, -94.70913315]` m |
| Difference at step 11 (masked − baseline) | — | `[-0.18376160, +0.23537636]` m; Euclidean separation `0.29861406` m |

At step 10 both runs had the same original PPO observation (SHA-256 `8270f945623c9fbe553085c168078b19424584e9080cd266a5f2f77fca5f947c`) and identical non-goal columns (SHA-256 `6369fee3f6c28a15f9648b02ac81660c2a68155d1464639583c65b7a8da48152`). The original relative-goal values were `[0.41482428, 0.06007027]`; the intervention offered `[0.0, 0.0]` in their place. Simulator states at frames 0–10 were exactly equal. The sample is at 10 Hz; these are elapsed episode times, not an absolute dataset clock.

The intervention ran on every PPO inference, including steps 0–9 while Expert replay supplied the applied warmup actions. Thus recurrent state can incorporate masked warmup observations before step 10. The measured action difference is an episode-history input effect; it is not a stateless ablation of only the step-10 values. The frozen design required simulator state and the original step-10 PPO observation parity, both of which passed, but did not require equality of the PPO recurrent state after warmup.

## Goal, terminal, and safety coverage

Both conditions used the same scene and retained the simulator's original world navigation goal `[144.10133362, -43.61994934]` m, bound within `6.5×10⁻⁶` m to the source goal `[144.10134, -43.61995]`. The captured native goal was exactly equal on all jointly observed active steps 0–58. Non-ego simulator actor states were also exactly equal across the paired recorded frames 0–59, consistent with the frozen fixed-trajectory Expert replay.

Exposure ends differently after the immediate divergence. Baseline recorded 60 observation frames and 59 transitions, then terminated `ego_removed` at step 59 (`5.9 s`); its ego was last present at step 58 (`5.8 s`), 2.3653 m from the bound goal. At the terminal capture, the ego pose and navigation goal were absent, while the source-ID/binary-index/slot-mapped native cumulative goal counter was observed to increase from 0 to 1. The generic trace terminal reason is `ego_removed`; the trace's `reached_goal` state flag is false, and the terminal capture has no pose. Preserve the counter event separately from terminal status and pose.

The masked run remained present through all 91 observation frames / 90 transitions and reached `horizon` at step 90 (`9.0 s`). Its verified goal counter stayed at 0 and its last observed ego pose was 35.3399 m from the same world goal. Both saved traces/captures contain no native collision or off-road event; this is event coverage for these observed paths, not a general safety result. The unmatched post-removal exposure (masked steps 59–90) prevents treating later states as paired outcomes. W2a reports no route certificate for this scene, so these positions do not support a route-choice or route-correctness conclusion.

The effective direct input change is narrow: pinned BehaviorBench `drive.h` maps observation columns 0 and 1 to ego-local relative-goal coordinates multiplied by `0.005`; signed speed begins at column 2. The model still received actor, road, and all remaining observation values. The source goal, native goal, scene, map, environment settings, replay traffic, seed, checkpoint, CPU execution, and inference/action mapping stayed pinned. Zeroing those values supplies a synthetic goal-at-ego signal. One pair cannot establish admission, safety, rule compliance, a SMART contrast, or how the result generalizes.

## Protocol and provenance

The preregistered [W2b protocol](w2b_goal_observation_preregistration.md) has SHA-256 `c1fb3290ab2c092e9412f7e387bbc51420816141b576ad21c291dd579c901b29`; its pre-execution receipt is `6adf27d4ac32bba1cf68f1bd7fb9ac3b6174d55cc51266109700b690b73f19d9`. The input verifier rechecked 41 pins before execution, including the 70dd215 code worktree, BehaviorBench commit `805fe04c6977b60c41c92c31f1a5211fbd704f44`, source JSON SHA-256 `0fdfa9d24bed6a8a385ce8c3c383f83a5c3cc89358ee600fd98ff07cfc669f5e`, map binary SHA-256 `55e0e8d2cbbeb9684cb435c7dd7da116e1886737d0c4e437f03d1b7ed8521edf`, prior accepted trace/capture/provenance, PPO checkpoint, and loaded native binary. PPO provenance is identical across conditions: checkpoint SHA-256 `50a9a580cca905fc3dae47b5847b4edf408de3b7fe7517bd4f3a781fa140e3b3`, CPU, seed 0, one Torch thread, Torch `2.5.1+cu121`; runtime source digest `beedf8f1b0e9c490`, native binary SHA-256 `bdf1a2cb70f4153a0283a45fe18920b09a545ecba15fdb335a87a31762b94d58`.

The run command, issued from the repository root after explicit lane release, was:

```sh
GEOTRANSFER_W2B_NATIVE_LANE_RELEASE=granted \
  bash runs/geographic_failure_multidataset/w2b_goal_observation/run_w2b_pair.sh
```

The baseline gate passed with no failures. Its observed trace, evaluation-capture, and PPO-provenance SHA-256 values exactly matched the preregistered accepted values. The counterfactual comparison and receipt bind the paired outputs as follows:

| Artifact | SHA-256 |
|---|---|
| Baseline trace | `7ae8a105cf8be26f5b0716eb6c4fa7419e628b032afed7a277712550facb1fa0` |
| Baseline schema-v2 evaluation capture | `a3dcf421d90b7a5112b748f4d3ce6d967a320769b268453cb93de242282a54fe` |
| Baseline PPO provenance | `7cda4fb776dab4ce67d1ac08671ac2e58a8ba9145af688c31421443e9f197fb6` |
| Baseline parity gate | `09dd2ade6bd9e9d01d8f95ceb1e973627d8ae252c638784e4cef05391dfaa33b` |
| Masked trace | `892244c4317645018871ebe1d91197c44f9e0e780ff712e613e216f9bcbd1ce2` |
| Masked schema-v2 evaluation capture | `55c475388a2d8dd664982405a356b325c89c3523eb8ac9be752eab2e5eb675cb` |
| Masked PPO provenance | `7cda4fb776dab4ce67d1ac08671ac2e58a8ba9145af688c31421443e9f197fb6` |
| Observation audit, baseline / masked | `ebb273e4a8daee8161874cce09cbd36538d9bcf93b26ab78513a7f348812e8cc` / `43c51500a93c13187a8eab4d7f62153fe4afc308ebba330569af65994db2281c` |
| Counterfactual comparison JSON | `7436dd47cac3647322670330c84184b4d85d169c3ff6c0029f6d8de862e91d12` |
| Output receipt | `b35c62529eeb900e4bfa4fc58c0a8377afe73227de2179cc6d321b3e9dcf3177` |

All generated run files remain ignored under [`runs/geographic_failure_multidataset/w2b_goal_observation`](../../runs/geographic_failure_multidataset/w2b_goal_observation/diagnostics/receipt.json). The existing [portable experimental capsule](../../tools/experimental/geographic_failure_multidataset/w2b_goal_observation/README.md) contains the scratch runner and helper copies, with no data or model artifacts. It records that its portable shell copy has path-resolution differences from the exact executed script. No production runtime/controller or preregistration was changed. No additional scene or treatment was run.
