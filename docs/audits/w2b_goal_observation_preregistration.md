# W2b: single-scene PPO goal-observation probe

**Status:** preregistered and prepared; native lane not released and no native run performed. This is a one-scene, within-PPO input counterfactual for `r00_e39_f3000`, not a SMART comparison or geographic inference.

## W2a correction

The W2a row for `r01_e252_f16915` is corrected in [the W2a report](w2a_smart_ppo_offline_failure_analysis.md): PPO has no evaluator-valid PET in that scene; SMART alone has a valid 2.7 s PET. Their exposure windows differ, so there is no paired PET contrast.

## Frozen input and intervention

The W2a follow-up proposal requires the same scene, replay, and seed, with an isolated PPO input change. The pinned BehaviorBench `drive.h` computes `obs[0]` and `obs[1]` from the ego-local relative-goal coordinates (each scaled by 0.005); signed speed begins at `obs[2]`. The file is pinned by SHA-256 `15c6c0892e26909e0ecb9dfef3cc53b1da768574dbca8f09a322c2d3bf5ab830` at BehaviorBench commit `805fe04c6977b60c41c92c31f1a5211fbd704f44`.

For each PPO ego inference, the scratch wrapper will copy the float32[1151] observation and set only columns `[0:2]` to exactly zero. It will assert that columns `[2:1151]` stay bitwise identical and the simulator-owned row remains unchanged. The baseline passes the original row unchanged. Both conditions use the pinned PPO checkpoint, seed 0, CPU deterministic argmax, Expert replay traffic with immediate startup, the source scene and map, default evaluation inputs, and 91 requested observation frames. The native simulator goal remains the source goal.

The frozen source goal is `[144.10134, -43.61995]` world coordinates; the accepted native step-0 capture reports `[144.10133361816406, -43.61994934082031]`, within the preregistered 0.0001 m binding tolerance. W2a has no source route certificate for this scene. Zeroing the policy inputs supplies a synthetic “goal at ego” signal; it cannot establish route choice, route correctness, SMART behavior, or a geographic effect.

## Baseline gate and evidence

The normal baseline must reproduce the accepted archive exactly before the masked condition can start:

- Trace SHA-256: `7ae8a105cf8be26f5b0716eb6c4fa7419e628b032afed7a277712550facb1fa0`
- Evaluation capture SHA-256: `a3dcf421d90b7a5112b748f4d3ce6d967a320769b268453cb93de242282a54fe`
- PPO provenance SHA-256: `7cda4fb776dab4ce67d1ac08671ac2e58a8ba9145af688c31421443e9f197fb6`

Any mismatch writes a baseline gate diagnostic and stops the pair before masking. The gate is not bypassed by relabeling. The preregistered comparison also requires exact equality of simulator state frames 0–10 and of the original PPO observation at the first controlled frame (step 10). The output records the first differing controlled action and first differing ego position with their paired frames/actions, and checks that the captured native navigation goal is identical in both conditions.

The full frozen protocol and hash-bound scratch runner are in the ignored local output directory [`runs/geographic_failure_multidataset/w2b_goal_observation`](../../runs/geographic_failure_multidataset/w2b_goal_observation). Recreate and verify the protocol from the repository root with:

```sh
.venv/bin/python runs/geographic_failure_multidataset/w2b_goal_observation/prepare_protocol.py \
  --repo "$PWD" \
  --code-root "$PWD/runs/geographic_failure_multidataset/worktrees/w2b-goal-observation" \
  --behavior-bench /home/inigo/data/git/repo/student-project/behavior-bench

.venv/bin/python runs/geographic_failure_multidataset/w2b_goal_observation/verify_inputs.py \
  --protocol runs/geographic_failure_multidataset/w2b_goal_observation/predeclared_protocol.json \
  --repo "$PWD" \
  --code-root runs/geographic_failure_multidataset/worktrees/w2b-goal-observation \
  --behavior-bench /home/inigo/data/git/repo/student-project/behavior-bench
```

After explicit native-lane release, the only pair command is:

```sh
GEOTRANSFER_W2B_NATIVE_LANE_RELEASE=granted \
  bash runs/geographic_failure_multidataset/w2b_goal_observation/run_w2b_pair.sh
```

That script refuses pre-existing outputs, verifies pinned source and scratch hashes, runs the baseline gate, and only then starts the counterfactual. It preserves separate baseline/counterfactual folders and emits per-inference input audits, a comparison JSON, and a hash receipt. No run outputs or checkpoint binaries are tracked in Git.
