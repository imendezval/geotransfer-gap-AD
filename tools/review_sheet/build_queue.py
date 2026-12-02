"""Build the human-review queue from frozen German-200 candidate evidence.

Reads the primary candidate index (read only) and, for every candidate whose
primary_status is awaiting_human_review or review_blocked, writes one entry
with its index fields plus the flagged actor/box overlap pairs taken from the
saved physical source audit (read only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_PROJECT = "/home/inigo/data/git/repo/student-project/geotransfer-gap-AD"
REPO = Path(os.environ.get("GEOTRANSFER_PROJECT", DEFAULT_PROJECT))
DEFAULT_INDEX = REPO / "runs/german_200_overnight/v1_final/primary_candidate_index.json"
DEFAULT_OUT = REPO / "runs/session_1/review_v1/queue.json"

AUDIT_RELATIVE = Path("testing") / "physical_source_audit.json"

STATUS_ORDER = {"awaiting_human_review": 0, "review_blocked": 1}

INDEX_FIELDS = (
    "candidate_id",
    "primary_status",
    "source_window_identity_sha256",
    "arm",
    "location",
    "recording",
    "first_frame",
    "last_frame",
    "batch_label",
    "batch_number",
    "queue_index",
    "output_root",
    "source_task_families",
    "source_interaction_kinds",
    "review_blockers",
)


def _natural_key(text: str) -> tuple:
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", str(text)))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _flagged_pairs(audit: dict[str, Any]) -> list[dict[str, Any]]:
    overlaps = audit.get("source_box_actor_overlaps") or {}
    details = audit.get("source_box_actor_overlap_details") or {}
    pair_ids = sorted(set(overlaps) | set(details), key=_natural_key)
    pairs = []
    for pair_id in pair_ids:
        overlap = overlaps.get(pair_id) or {}
        detail = details.get(pair_id) or {}
        entry: dict[str, Any] = {
            "pair_id": pair_id,
            "track_ids": detail.get("track_ids"),
            "overlap_step_count": overlap.get("count"),
            "first_steps": overlap.get("first_steps"),
        }
        for key, value in detail.items():
            if key != "track_ids":
                entry[key] = value
        # The audit schema (schema_version 2) has no field describing imputed or
        # missing box dimensions for these tracks, so this is always unknown.
        entry["imputed_dimensions"] = None
        pairs.append(entry)
    return pairs


def _build_row(row: dict[str, Any]) -> dict[str, Any]:
    out = {field: row.get(field) for field in INDEX_FIELDS}
    audit_path = Path(row["output_root"]) / AUDIT_RELATIVE
    if audit_path.is_file():
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        out["flagged_pairs"] = _flagged_pairs(audit)
        out["physical_audit_missing"] = False
        out["physical_audit_sha256"] = _sha256_file(audit_path)
    else:
        out["flagged_pairs"] = None
        out["physical_audit_missing"] = True
        out["physical_audit_sha256"] = None
    return out


def build_queue(index_path: Path) -> list[dict[str, Any]]:
    index = json.loads(index_path.read_text(encoding="utf-8"))
    rows = [
        row for row in index["candidates"]
        if row.get("primary_status") in STATUS_ORDER
    ]
    rows.sort(
        key=lambda r: (
            STATUS_ORDER[r["primary_status"]],
            r["batch_number"],
            r["queue_index"],
            r["candidate_id"],
        )
    )
    return [_build_row(row) for row in rows]


def write_atomic(path: Path, data: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".queue-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    queue = build_queue(args.index)
    write_atomic(args.out, queue)
    print(f"wrote {len(queue)} entries to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
