#!/usr/bin/env python3
"""Re-judge saved v1 gate outputs under admission protocol v2 (read-only on v1).

Reads ``<output_root>/testing/`` of every candidate in a v1 primary candidate
index and writes ``<out>/<candidate_id>/admission_v2.json`` (``retrospective:
true``) plus ``<out>/summary.json``.  Nothing under the v1 folders is written.
Hashes come from the ``contract`` the v1 gate saved, never from fresh files.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from geotransfer_gap.validation import admission_tiers_v2 as tiers_v2

V1_FILES = (
    "admission_hybrid_startup.json",
    "counterfactual_probe.json",
    "counterfactual_hybrid_probe.json",
    "physical_source_audit.json",
)
FROZEN_PARTS = (("artifacts",), ("runs", "german_200_overnight"))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(testing, name, files_read):
    path = testing / name
    if not path.is_file():
        return None
    files_read[name] = sha256(path)
    return json.loads(path.read_text())


def judge_row(row, protocol):
    """Return ``(record_body, tiers)`` for one index row; may raise."""
    root = Path(row["output_root"]) if row.get("output_root") else None
    testing = root / "testing" if root else None
    files_read = {}
    gate = load(testing, V1_FILES[0], files_read) if testing else None
    if gate is None:
        return {"v1_files_read": {}, "note": "no saved v1 gate output"}, tiers_v2.not_run_tiers()
    probe = load(testing, V1_FILES[1], files_read)
    hybrid_probe = load(testing, V1_FILES[2], files_read)
    physical = load(testing, V1_FILES[3], files_read)
    contract = gate["contract"]
    hashes = (
        contract["files"]["scene_binary"]["sha256"],
        contract["files"]["evaluation_ini"]["sha256"],
        contract["runtime_source_sha256"],
    )
    tiers, records = tiers_v2.judge_tiers(
        protocol, gate["checks"], gate.get("details", {}), probe, hashes, physical,
        refresh_errors=None, technical_admitted=gate["technical_admitted"],
    )
    expert_agree = None
    if probe and hybrid_probe:
        expert_agree = (
            bool(probe["modes"]["expert"]["lifecycle_passed"])
            == bool(hybrid_probe["modes"]["expert"]["lifecycle_passed"])
        )
    return {
        "v1_files_read": files_read,
        "tier_checks": records,
        "expert_mode_agrees_with_hybrid_probe": expert_agree,
    }, tiers


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--index", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--protocol", type=Path, default=tiers_v2.PROTOCOL_PATH)
    args = ap.parse_args(argv)
    out = args.out.resolve()
    for parts in FROZEN_PARTS:
        if all(p in out.parts for p in parts):
            ap.error(f"--out must not be inside frozen v1 tree {'/'.join(parts)}")
    protocol, protocol_sha = tiers_v2.load_protocol(args.protocol)
    rows = json.loads(args.index.read_text())["candidates"]
    index_sha = sha256(args.index)

    summary_rows, errors = [], []
    for row in rows:
        error = None
        try:
            body, tiers = judge_row(row, protocol)
        except (tiers_v2.ImplicationViolation, ValueError, KeyError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            body, tiers = {"v1_files_read": {}}, None
        record = {
            "protocol_version": protocol["protocol_version_value"],
            "protocol_sha256": protocol_sha,
            "retrospective": True,
            "candidate_id": row["candidate_id"],
            "arm": row["arm"],
            "primary_status": row["primary_status"],
            "source_window_identity_sha256": row["source_window_identity_sha256"],
            "tiers": tiers,
            **body,
        }
        if error:
            record["error"] = error
            errors.append({"candidate_id": row["candidate_id"], "error": error})
        folder = out / row["candidate_id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "admission_v2.json").write_text(json.dumps(record, indent=2) + "\n")
        summary_rows.append((row, record))

    (out / "summary.json").write_text(json.dumps(summarize(summary_rows, errors, protocol_sha, index_sha, args), indent=2) + "\n")
    print(f"wrote {len(summary_rows)} rows, {len(errors)} errors -> {out}")
    return 1 if errors else 0


def summarize(pairs, errors, protocol_sha, index_sha, args):
    valid = [(r, rec) for r, rec in pairs if rec["tiers"]]
    by_arm = {}
    for tier in ("log_replay", "reactive_smart"):
        for (row, rec) in valid:
            by_arm.setdefault(row["arm"], {}).setdefault(tier, Counter())[rec["tiers"][tier]] += 1
    ids = lambda pred: sorted(r["candidate_id"] for r, rec in valid if pred(r, rec))
    reactive_pass = ids(lambda r, rec: rec["tiers"]["reactive_smart"] == "pass")
    v1_admitted = ids(lambda r, rec: r.get("technical_admitted") is True)
    reactive_review = ids(lambda r, rec: rec["tiers"]["reactive_smart"] == "review_pending")
    review_blocked = ids(lambda r, rec: r["primary_status"] == "review_blocked")
    tech_rej = [(r, rec) for r, rec in valid if r["primary_status"] == "technical_rejection"]
    failing_sets = Counter()
    failing_checks = Counter()
    for r, rec in tech_rej:
        failing = rec["tier_checks"]["log_replay"]["failing"]
        failing_sets[(rec["tiers"]["log_replay"], tuple(failing))] += 1
        failing_checks.update(failing)
    return {
        "protocol_version": "v2",
        "protocol_sha256": protocol_sha,
        "retrospective": True,
        "index": str(args.index),
        "index_sha256": index_sha,
        "rows": len(pairs),
        "errors": errors,
        "tier_counts": {
            tier: dict(Counter(rec["tiers"][tier] for _, rec in valid))
            for tier in ("log_replay", "reactive_smart")
        },
        "tier_counts_by_arm": {
            arm: {t: dict(c) for t, c in tiers.items()} for arm, tiers in sorted(by_arm.items())
        },
        "primary_status_by_tier": {
            tier: {
                status: dict(Counter(rec["tiers"][tier] for r, rec in valid if r["primary_status"] == status))
                for status in sorted({r["primary_status"] for r, _ in valid})
            }
            for tier in ("log_replay", "reactive_smart")
        },
        "reactive_smart_pass_count": len(reactive_pass),
        "reactive_smart_pass_equals_v1_technical_admitted": reactive_pass == v1_admitted,
        "reactive_smart_review_pending_count": len(reactive_review),
        "reactive_smart_review_pending_equals_review_blocked": reactive_review == review_blocked,
        "technical_rejection": {
            "rows": len(tech_rej),
            "log_replay": dict(Counter(rec["tiers"]["log_replay"] for _, rec in tech_rej)),
            "failing_check_counts": dict(failing_checks.most_common()),
            "by_failing_set": [
                {"log_replay": tier, "failing": list(failing), "rows": n}
                for (tier, failing), n in sorted(failing_sets.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
        },
        "implication_violations": [e for e in errors if e["error"].startswith("ImplicationViolation")],
    }


if __name__ == "__main__":
    raise SystemExit(main())
