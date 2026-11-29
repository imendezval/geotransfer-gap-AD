#!/usr/bin/env python3
"""Verify the frozen W2b source and scratch-runner inputs without execution."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(protocol_path: Path, repo: Path, code: Path, bench: Path) -> dict:
    protocol_path, repo, code, bench = (p.resolve() for p in (protocol_path, repo, code, bench))
    protocol = json.loads(protocol_path.read_text())
    sidecar = protocol_path.with_suffix(".sha256")
    expected_protocol_sha = sidecar.read_text().split()[0]
    actual_protocol_sha = sha(protocol_path)
    if actual_protocol_sha != expected_protocol_sha:
        raise SystemExit("predeclared protocol SHA-256 differs from its receipt")
    expected_commit = protocol["code_commit"]
    actual_commit = subprocess.check_output(["git", "-C", str(code), "rev-parse", "HEAD"], text=True).strip()
    if actual_commit != expected_commit:
        raise SystemExit(f"W2b code commit changed: {actual_commit}")
    if protocol.get("native_lane_released") is not False:
        raise SystemExit("static preregistration must not claim native-lane release")
    for key, expected in protocol["source_sha256"].items():
        namespace, relative = key.split(":", 1)
        roots = {"repo": repo, "code": code, "behavior-bench": bench,
                 "w2b": protocol_path.parent}
        if namespace == "runtime_binary":
            path = Path(relative)
        else:
            path = roots[namespace] / relative
        actual = sha(path)
        if actual != expected:
            raise SystemExit(f"frozen input changed: {key} {actual}")
    return {"protocol_sha256": actual_protocol_sha,
            "code_commit": actual_commit,
            "source_files_verified": len(protocol["source_sha256"])}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--code-root", type=Path, required=True)
    parser.add_argument("--behavior-bench", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.protocol, args.repo, args.code_root, args.behavior_bench), sort_keys=True))


if __name__ == "__main__":
    main()
