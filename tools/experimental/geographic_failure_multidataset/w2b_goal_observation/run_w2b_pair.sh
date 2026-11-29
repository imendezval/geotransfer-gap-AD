#!/usr/bin/env bash
set -euo pipefail

if [[ "${GEOTRANSFER_W2B_NATIVE_LANE_RELEASE:-}" != "granted" ]]; then
  echo "native lane is not released; refusing both runs" >&2
  exit 2
fi

CAPSULE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${GEOTRANSFER_PROJECT:-$(git -C "$CAPSULE_DIR" rev-parse --show-toplevel)}"
CODE_ROOT="${GEOTRANSFER_W2B_CODE_ROOT:-$REPO/runs/geographic_failure_multidataset/worktrees/w2b-goal-observation}"
BENCH="${GEOTRANSFER_BENCH:-$(cd "$REPO/.." && pwd)/behavior-bench}"
OUT="${GEOTRANSFER_W2B_OUT:-$REPO/runs/geographic_failure_multidataset/w2b_goal_observation_replay}"
PROTOCOL="$OUT/predeclared_protocol.json"
PYTHON="$REPO/.venv/bin/python"

export GEOTRANSFER_PROJECT="$REPO"
export GEOTRANSFER_CONFIG="$REPO/configs/local.toml"
export GEOTRANSFER_BENCH="$BENCH"
export PYTHONPATH="$CODE_ROOT/src:$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MPLCONFIGDIR="$OUT/mpl_cache"

mkdir -p "$OUT"
for helper in prepare_protocol.py verify_inputs.py run_goal_mask.py verify_baseline.py summarize_w2b.py run_w2b_pair.sh commands.txt; do
  if [[ ! -e "$OUT/$helper" ]]; then
    cp "$CAPSULE_DIR/$helper" "$OUT/$helper"
  fi
done

for path in \
  "$OUT/baseline/trace.json" "$OUT/baseline/evaluation_capture.json" \
  "$OUT/baseline/ppo_provenance.json" "$OUT/baseline/verification.json" \
  "$OUT/baseline/observation_audit.json" "$OUT/diagnostics/baseline_gate.json" \
  "$OUT/counterfactual/trace.json" "$OUT/counterfactual/evaluation_capture.json" \
  "$OUT/counterfactual/ppo_provenance.json" "$OUT/counterfactual/verification.json" \
  "$OUT/counterfactual/observation_audit.json" "$OUT/diagnostics/counterfactual_comparison.json" \
  "$OUT/diagnostics/receipt.json"; do
  if [[ -e "$path" ]]; then
    echo "refusing to overwrite existing evidence: $path" >&2
    exit 3
  fi
done

mkdir -p "$OUT/baseline" "$OUT/counterfactual" "$OUT/diagnostics"
"$PYTHON" "$OUT/verify_inputs.py" --protocol "$PROTOCOL" --repo "$REPO" \
  --code-root "$CODE_ROOT" --behavior-bench "$BENCH"
"$PYTHON" "$OUT/run_goal_mask.py" --mode baseline --repo "$REPO" \
  --code-root "$CODE_ROOT" --behavior-bench "$BENCH" --protocol "$PROTOCOL" \
  --out "$OUT/baseline"
"$PYTHON" "$OUT/verify_baseline.py" --baseline "$OUT/baseline" \
  --protocol "$PROTOCOL" --out "$OUT/diagnostics/baseline_gate.json"
"$PYTHON" "$OUT/run_goal_mask.py" --mode counterfactual --repo "$REPO" \
  --code-root "$CODE_ROOT" --behavior-bench "$BENCH" --protocol "$PROTOCOL" \
  --out "$OUT/counterfactual"
"$PYTHON" "$OUT/summarize_w2b.py" --baseline "$OUT/baseline" \
  --counterfactual "$OUT/counterfactual" --protocol "$PROTOCOL" \
  --gate "$OUT/diagnostics/baseline_gate.json" \
  --out "$OUT/diagnostics/counterfactual_comparison.json"
