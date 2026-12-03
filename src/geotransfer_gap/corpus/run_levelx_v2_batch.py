"""Run a frozen rounD or exiD candidate queue through LevelX conversion and admission protocol v2.

The LevelX twin of ``run_german_200_batch``: same v2 preflight (geometry, Ped A physical
audit), same gate (``admit_scene --protocol v2``), same status rules (``apply_v2_gate``),
same review assets, and the same ledger row schema, so ``tools/build_ledger_v2.py`` and the
review sheet read both. Conversion is ``conversion.levelx_pipeline_v1`` with the W5 batch
flags; a row may pin the binary SHA-256 of an earlier frozen conversion, and a mismatch
defers the row instead of gating a different scene.

Queue: ``{"admission_protocol": "v2", "dataset": "round" | "exid", "candidates": [...]}``,
each candidate with ``candidate_id`` (the v2 ledger scene id), ``arm`` (or null),
``recording``, ``ego_track_id``, ``first_frame``, ``last_frame``, ``site``, ``family``,
``interaction_actor_ids``, ``moving_track_ids``, ``identity_sha256``, ``identity_namespace``,
optional ``goal_profile`` and ``reference_binary_sha256``. Outputs go to a named child of
``runs/levelx_v2_batches/``.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from geotransfer_gap.artifacts import sha256 as sha
from geotransfer_gap.config import PROJECT_ROOT, settings
from geotransfer_gap.corpus import run_german_200_batch as ind_runner
from geotransfer_gap.validation import admission_tiers_v2

PROTOCOL = "levelx_batch_admission_v2"
RUNNER_VERSION = 1
DATASETS = {"round": "rounD", "exid": "exiD"}
OUTPUT_PARENT = Path("runs/levelx_v2_batches")
CONVERSION_FLAGS = (
    "--goal-sample", "85", "--edge-mode", "all", "--late-mode", "runtime_spawn",
    "--static-crop-radius", "1000000", "--parked-as-static-expert",
    "--background-goal-mode", "continue", "--background-goal-min-distance", "5", "--emit-crosswalks",
)
REQUIRED_FIELDS = ("candidate_id", "recording", "ego_track_id", "first_frame", "last_frame",
                   "moving_track_ids", "identity_sha256")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def output_namespace(requested: Path) -> Path:
    parent = (PROJECT_ROOT / OUTPUT_PARENT).resolve()
    root = requested.resolve()
    if not (root.is_relative_to(parent) and root != parent and len(root.relative_to(parent).parts) == 1):
        raise ValueError(f"Output root must be a named child of {parent}")
    return root


def check_queue(queue: dict[str, Any]) -> list[dict[str, Any]]:
    if queue.get("admission_protocol") != "v2":
        raise ValueError("Queue does not declare admission_protocol: v2")
    if queue.get("dataset") not in DATASETS:
        raise ValueError(f"Queue dataset must be one of {sorted(DATASETS)}")
    rows = queue.get("candidates")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Queue has no candidates")
    ids = [r.get("candidate_id") for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate_id in queue")
    for row in rows:
        missing = [f for f in REQUIRED_FIELDS if row.get(f) is None]
        if missing:
            raise ValueError(f"{row.get('candidate_id')}: missing {missing}")
        if int(row["last_frame"]) != int(row["first_frame"]) + 225:
            raise ValueError(f"{row['candidate_id']}: window is not 226 source frames")
    return rows


def oracle_covers_dataset(oracle_path: Path, dataset: str) -> None:
    oracle = json.loads(oracle_path.read_text())
    if not any(m.get("dataset") == dataset for m in oracle.get("maps", [])):
        raise ValueError(f"Lane-change oracle has no {dataset} maps; regenerate it with tests/integration/probe_source_lane_changes.py")


def frozen_row(dataset: str, row: dict[str, Any]) -> dict[str, Any]:
    """The row as the v2 ledger reads it (same keys as an inD queue row)."""
    actors = [int(a) for a in row.get("interaction_actor_ids") or []]
    return {
        **row,
        "dataset": DATASETS[dataset],
        "arm": row.get("arm"),
        "location": row.get("site"),
        "actor": actors[0] if actors else None,
        "source_window_identity_sha256": row["identity_sha256"],
    }


def process_row(index: int, dataset: str, row: dict[str, Any], root: Path, env: dict[str, str]) -> dict[str, Any]:
    result: dict[str, Any] = {"queue_index": index, "candidate_id": row["candidate_id"],
                              "frozen_row": frozen_row(dataset, row), "started_utc": now()}
    root.mkdir(parents=True, exist_ok=False)
    result["root"] = str(root.resolve())
    command = [sys.executable, "-m", "geotransfer_gap.conversion.levelx_pipeline_v1",
               "--recording", str(int(row["recording"])), "--ego", str(int(row["ego_track_id"])),
               "--first-frame", str(int(row["first_frame"])), "--levelx-dataset", dataset,
               "--source-root", str(Path(settings().source).parent), "--output-root", str(root), *CONVERSION_FLAGS]
    conversion = subprocess.run(command, cwd=PROJECT_ROOT, env=env, capture_output=True, text=True)
    (root / "conversion.log").write_text(conversion.stdout + conversion.stderr)
    binary = root / "testing/map_000000.bin"
    if conversion.returncode or not binary.is_file():
        result.update(status="transient_error", stage="conversion", returncode=conversion.returncode,
                      error=(conversion.stderr or conversion.stdout)[-1800:], completed_utc=now())
        return result
    result["binary_sha256"] = sha(binary)
    reference = row.get("reference_binary_sha256")
    if reference:
        result["reference_binary_match"] = result["binary_sha256"] == reference
        if not result["reference_binary_match"]:
            result.update(status="deferred_conversion_mismatch",
                          reasons=["binary differs from the frozen reference conversion"], completed_utc=now())
            return result

    preflight = ind_runner.current_source_preflight(root, env)
    result["source_preflight"] = preflight
    if preflight["status"] == "transient_error":
        result.update(status="transient_error", stage=preflight.get("failed_stage"), reasons=["current_source_audit_failed"],
                      completed_utc=now())
        return result
    result["semantic_applicability"] = preflight["semantic_applicability"]
    if preflight["structural_reasons"]:
        result.update(status="source_geometry_rejection", reasons=preflight["structural_reasons"], completed_utc=now())
        return result
    if preflight["physical_reasons"]:
        result.update(status="source_physical_rejection", reasons=preflight["physical_reasons"], completed_utc=now())
        return result

    admission = ind_runner.run_command("admit_scene.py", root, env, ("--protocol", "v2"))
    try:
        gate = json.loads((root / "testing/admission_hybrid_startup.json").read_text())
        admission_v2 = json.loads((root / "testing/admission_v2.json").read_text())
        admission_v2["tiers"], admission_v2["tier_checks"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        result.update(status="transient_error", stage="technical_gate", returncode=admission.returncode,
                      error=f"{type(error).__name__}: {error}; {(admission.stderr or admission.stdout)[-1500:]}",
                      completed_utc=now())
        return result
    result.update(ind_runner.apply_v2_gate(root, gate, admission_v2, admission.returncode))
    result["admission_v2"]["sha256"] = sha(root / "testing/admission_v2.json")
    if result["status"] == "awaiting_human_review":
        rendered = {}
        for script, extra in (("register_background.py", ()), ("render_rule_review.py", ("--steps", "10", "30", "50", "75"))):
            proc = ind_runner.run_command(script, root, env, extra)
            rendered[script] = {"returncode": proc.returncode,
                                "error": (proc.stderr or "")[-1000:] if proc.returncode else None}
        result["review_assets"] = rendered
        result["manual_review_status"] = "pending"
    result["completed_utc"] = now()
    return result


def summarize(dataset: str, results: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    tiers: dict[str, dict[str, int]] = {}
    by_family: dict[str, dict[str, int]] = {}
    for r in results:
        counts[r.get("status", "pending")] = counts.get(r.get("status", "pending"), 0) + 1
        fam = str(r["frozen_row"].get("family"))
        by_family.setdefault(fam, {})
        by_family[fam][r["status"]] = by_family[fam].get(r["status"], 0) + 1
        if r.get("log_replay_tier"):
            t = tiers.setdefault(str(r["frozen_row"].get("arm")), {})
            t[r["log_replay_tier"]] = t.get(r["log_replay_tier"], 0) + 1
    return {"schema_version": 1, "protocol": PROTOCOL, "dataset": DATASETS[dataset],
            "admission_protocol_sha256": admission_tiers_v2.load_protocol()[1],
            "queue_rows": len(rows), "recorded_results": len(results), "status_counts": counts,
            "log_replay_by_arm": tiers, "status_by_family": by_family}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--lane-oracle", type=Path, required=True)
    parser.add_argument("--us-parity", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    queue_path = args.queue.resolve()
    queue = json.loads(queue_path.read_text())
    rows = check_queue(queue)
    dataset = queue["dataset"]
    output_root = output_namespace(args.output_root)
    queue_sha = sha(queue_path)
    owner = {"schema_version": 1, "protocol": PROTOCOL, "queue_path": str(queue_path), "queue_sha256": queue_sha,
             "output_root": str(output_root)}
    owner_path = output_root / "batch_owner.json"
    if owner_path.is_file():
        if json.loads(owner_path.read_text()) != owner:
            raise ValueError("Output namespace is owned by another queue")
    elif output_root.exists() and any(output_root.iterdir()):
        raise ValueError("Output namespace is nonempty and has no ownership marker")
    output_root.mkdir(parents=True, exist_ok=True)
    ind_runner.atomic_json(owner_path, owner)

    from geotransfer_gap.runtime import late_spawn_runtime

    runtime_sha = late_spawn_runtime.load()["runtime_source_sha256"]
    oracle_covers_dataset(args.lane_oracle.resolve(), dataset)
    support = ind_runner.source_support(output_root, args.lane_oracle.resolve(), args.us_parity.resolve(), runtime_sha)
    ind_runner.atomic_json(output_root / "source_support_provenance.json", support)
    env = dict(os.environ, GEOTRANSFER_ARTIFACTS=str(output_root), OMP_NUM_THREADS="2",
               MPLCONFIGDIR=os.environ.get("MPLCONFIGDIR", "/tmp/geotransfer_mpl"))

    ledger_path = output_root / "batch_ledger.json"
    prior = json.loads(ledger_path.read_text()) if ledger_path.is_file() else {"results": []}
    if prior["results"] and prior.get("queue_sha256") != queue_sha:
        raise ValueError("Existing ledger belongs to another queue")
    conclusive = {"awaiting_human_review", "log_replay_rejection", "source_geometry_rejection",
                  "source_physical_rejection", "deferred_conversion_mismatch"}
    results = {int(r["queue_index"]): r for r in prior["results"]
               if r.get("status") in conclusive and Path(r.get("root", "/missing")).is_dir()}
    jobs = []
    for index, row in enumerate(rows):
        if index in results:
            continue
        safe = hashlib.sha256(row["candidate_id"].encode()).hexdigest()[:12]
        root = output_root / "candidate_runs" / f"{index:03d}_{safe}"
        suffix = 1
        while root.exists():
            root = root.with_name(f"{index:03d}_{safe}_attempt{suffix:02d}")
            suffix += 1
        jobs.append((index, row, root))
    print(f"{DATASETS[dataset]} queue rows: {len(rows)}; runnable: {len(jobs)}; reused: {len(rows) - len(jobs)}", flush=True)

    def persist() -> None:
        ordered = [results[i] for i in sorted(results)]
        ind_runner.atomic_json(ledger_path, {
            "schema_version": 1, "protocol": PROTOCOL, "runner_version": RUNNER_VERSION, "dataset": DATASETS[dataset],
            "admission_protocol_sha256": admission_tiers_v2.load_protocol()[1],
            "queue_path": str(queue_path), "queue_sha256": queue_sha, "queue_row_count": len(rows),
            "updated_utc": now(), "results": ordered})
        ind_runner.atomic_json(output_root / "batch_summary.json", summarize(dataset, ordered, rows))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(process_row, i, dataset, row, root, env): i for i, row, root in jobs}
        for future in as_completed(pending):
            index = pending[future]
            try:
                result = future.result()
            except Exception as error:  # retained as transient with its identity
                result = {"queue_index": index, "candidate_id": rows[index]["candidate_id"],
                          "frozen_row": frozen_row(dataset, rows[index]), "status": "transient_error",
                          "stage": "runner_exception", "error": f"{type(error).__name__}: {error}", "completed_utc": now()}
            results[index] = result
            persist()
            print(f"[{index + 1}/{len(rows)}] {result['candidate_id']}: {result['status']}", flush=True)
    persist()
    print(json.dumps(summarize(dataset, [results[i] for i in sorted(results)], rows), indent=1), flush=True)


if __name__ == "__main__":
    main()
