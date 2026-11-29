#!/usr/bin/env python3
"""Exact parity gate; a failure blocks the masked PPO condition."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


EXPECTED = {
    "trace.json": "7ae8a105cf8be26f5b0716eb6c4fa7419e628b032afed7a277712550facb1fa0",
    "evaluation_capture.json": "a3dcf421d90b7a5112b748f4d3ce6d967a320769b268453cb93de242282a54fe",
    "ppo_provenance.json": "7cda4fb776dab4ce67d1ac08671ac2e58a8ba9145af688c31421443e9f197fb6",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    baseline, protocol_path, output = (p.resolve() for p in (args.baseline, args.protocol, args.out))
    protocol = json.loads(protocol_path.read_text())
    hashes = {name: sha(baseline / name) if (baseline / name).is_file() else None for name in EXPECTED}
    failures = [f"{name} expected {expected}, got {hashes[name]}"
                for name, expected in EXPECTED.items() if hashes[name] != expected]
    audit_path = baseline / "observation_audit.json"
    audit = json.loads(audit_path.read_text()) if audit_path.is_file() else None
    if not audit or audit.get("mode") != "baseline" or audit.get("status") != "completed":
        failures.append("normal baseline observation audit missing or incomplete")
    elif not all(row.get("tail_bitwise_equal") and row.get("simulator_row_unchanged")
                 and row.get("original_row_sha256") == row.get("offered_row_sha256")
                 for row in audit["calls"]):
        failures.append("baseline audit does not prove bitwise input preservation")
    if hashes["trace.json"] is not None:
        trace = json.loads((baseline / "trace.json").read_text())
        if trace.get("observation_frames") != 60 or trace.get("transitions") != 59:
            failures.append("baseline trace frame/transition counts differ from archived run")
    result = {"schema_version": 1, "status": "failed" if failures else "passed",
              "counterfactual_authorized_by_gate": not failures,
              "expected_hashes": EXPECTED, "observed_hashes": hashes,
              "audit_sha256": sha(audit_path) if audit_path.is_file() else None,
              "protocol_sha256": hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
              "failures": failures,
              "action_on_failure": "Stop before counterfactual; retain baseline diagnostics and investigate parity. Do not relabel or bypass."}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    if failures:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
