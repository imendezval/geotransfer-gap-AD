# W2b PPO goal-observation experiment capsule

This experimental capsule packages the W2b scratch runner and helper scripts. It contains no scene, map, checkpoint, native binary, trace, capture, or generated experiment output. The frozen design is in [`docs/audits/w2b_goal_observation_preregistration.md`](../../../../docs/audits/w2b_goal_observation_preregistration.md); the executed protocol and result remain under the ignored local output root `runs/geographic_failure_multidataset/w2b_goal_observation/`.

The native experiment used protocol SHA-256 `c1fb3290ab2c092e9412f7e387bbc51420816141b576ad21c291dd579c901b29`, prepared receipt SHA-256 `6adf27d4ac32bba1cf68f1bd7fb9ac3b6174d55cc51266109700b690b73f19d9`, and the ignored runner at that output path. The tracked Python helpers are byte-identical copies of the executed helpers. The portable shell runner only changes root discovery, output/helper paths, and the Matplotlib cache location. Its SHA-256 differs from the executed shell runner and is not represented as the runner used for the reported run.

## Reproduction

Use a fresh output path. The frozen input verifier requires code commit `70dd21520d47bd5514e545c7c1609b0b1253a79b`, the pinned BehaviorBench checkout, W2a inputs, scene files, and runtime binary. After this capsule commit, make a detached code worktree for the pinned commit; do not point `GEOTRANSFER_W2B_CODE_ROOT` at a worktree whose HEAD has advanced.

```bash
REPO_ROOT="$(git rev-parse --show-toplevel)"
CAPSULE="$REPO_ROOT/tools/experimental/geographic_failure_multidataset/w2b_goal_observation"
CODE_ROOT="$REPO_ROOT/runs/geographic_failure_multidataset/worktrees/w2b-goal-observation-70dd215"
BENCH_ROOT="$(cd "$REPO_ROOT/.." && pwd)/behavior-bench"
OUTPUT_ROOT="$REPO_ROOT/runs/geographic_failure_multidataset/w2b_goal_observation_replay"

git -C "$REPO_ROOT" worktree add --detach "$CODE_ROOT" 70dd21520d47bd5514e545c7c1609b0b1253a79b
mkdir -p "$OUTPUT_ROOT"
for helper in prepare_protocol.py verify_inputs.py run_goal_mask.py verify_baseline.py summarize_w2b.py run_w2b_pair.sh commands.txt; do
  cp "$CAPSULE/$helper" "$OUTPUT_ROOT/$helper"
done

"$REPO_ROOT/.venv/bin/python" "$CAPSULE/prepare_protocol.py" \
  --repo "$REPO_ROOT" --code-root "$CODE_ROOT" \
  --behavior-bench "$BENCH_ROOT" --out "$OUTPUT_ROOT"

"$REPO_ROOT/.venv/bin/python" "$CAPSULE/verify_inputs.py" \
  --protocol "$OUTPUT_ROOT/predeclared_protocol.json" --repo "$REPO_ROOT" \
  --code-root "$CODE_ROOT" --behavior-bench "$BENCH_ROOT"

GEOTRANSFER_W2B_NATIVE_LANE_RELEASE=granted \
GEOTRANSFER_PROJECT="$REPO_ROOT" \
GEOTRANSFER_W2B_CODE_ROOT="$CODE_ROOT" \
GEOTRANSFER_BENCH="$BENCH_ROOT" \
GEOTRANSFER_W2B_OUT="$OUTPUT_ROOT" \
bash "$CAPSULE/run_w2b_pair.sh"
```

The runner stops before masking unless the fresh baseline trace, schema-v2 evaluation capture, and PPO provenance match the frozen accepted hashes exactly. It refuses to overwrite cell outputs and retains any partial attempt. Set the native release variable only when the native slot is explicitly assigned. The portable shell copies helper receipts to the output root because the verifier rehashes those files from there.

The source pin includes the original goal and the native navigation goal at step 0; the scratch wrapper zeroes only copied observation columns 0–1. It asserts columns 2–1150 are bitwise unchanged and the simulator-owned observation row is not mutated. The intervention is applied to each PPO inference, including steps 0–9 while replay actions are used. Therefore recurrent state may incorporate masked warmup observations before the first PPO-controlled transition at step 10.
