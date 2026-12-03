"""Build the human-review queue from frozen German-200 candidate evidence.

v1 (``--sheet v1``): reads the primary candidate index (read only) and, for every
candidate whose primary_status is awaiting_human_review or review_blocked, writes one
entry with its index fields plus the flagged actor/box overlap pairs taken from the
saved physical source audit (read only).

v2 (default): rows 1-79 are the v1 queue in its exact order (scene numbers never
move), then the v1 primaries that admission protocol v2 sends to human review
(``runs/session_2/ledger_v2.jsonl``, v2_status awaiting_human_review), then the
awaiting rows of each v2 batch-runner ledger given with ``--batch-ledger``.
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
DEFAULT_V1_OUT = REPO / "runs/session_1/review_v1/queue.json"
DEFAULT_OUT = REPO / "runs/session_3/review_v2/queue.json"
DEFAULT_LEDGER = REPO / "runs/session_2/ledger_v2.jsonl"
AUDIT_V2_RELATIVE = Path("testing") / "physical_source_audit_v2.json"
ADMISSION_V2_RELATIVE = Path("testing") / "admission_v2.json"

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


def _build_row(row: dict[str, Any], ped_a: bool = False) -> dict[str, Any]:
    out = {field: row.get(field) for field in INDEX_FIELDS}
    audit_path = Path(row["output_root"]) / AUDIT_RELATIVE
    if audit_path.is_file():
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        out["flagged_pairs"] = _flagged_pairs(audit)
        audit_v2 = Path(row["output_root"]) / AUDIT_V2_RELATIVE
        if ped_a and audit_v2.is_file():
            classes = json.loads(audit_v2.read_text(encoding="utf-8")).get("pairs", {})
            for pair in out["flagged_pairs"]:
                if pair["pair_id"] in classes:
                    pair["ped_a_class"] = classes[pair["pair_id"]].get("class")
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


def _reason(v1_status: str | None, tiers: dict[str, str], failing: list[str]) -> str:
    log = tiers.get("log_replay")
    prefix = f"v1 {v1_status.replace('_', ' ')}" if v1_status else "new v2 batch row"
    if log == "review_pending":
        return f"{prefix}; v2 log_replay review_pending (overlap pairs need your review)"
    react = tiers.get("reactive_smart")
    extra = f" (reactive SMART checks failed: {', '.join(failing)})" if react != "pass" and failing else ""
    return f"{prefix}; v2 log_replay {log}, reactive_smart {react}{extra}"


def _v2_fields(entry: dict[str, Any], protocol: str, tiers: dict | None, reason: str) -> dict[str, Any]:
    entry["sheet_version"] = "v2"
    entry["admission_protocol"] = protocol
    entry["tiers"] = tiers
    entry["v2_sheet_reason"] = reason
    return entry


def _read_ledger(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _batch_rows(ledger_path: Path) -> list[dict[str, Any]]:
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    label = ledger_path.parent.name
    out = []
    results = sorted(ledger.get("results", []), key=lambda r: int(r.get("queue_index", 0)))
    for result in results:
        if result.get("status") != "awaiting_human_review":
            continue
        frozen = result.get("frozen_row") or {}
        root = Path(result["root"])
        admission = json.loads((root / ADMISSION_V2_RELATIVE).read_text(encoding="utf-8"))
        tiers = admission["tiers"]
        failing = admission["tier_checks"]["reactive_smart"].get("failing", [])
        row = {
            "candidate_id": result["candidate_id"],
            "dataset": frozen.get("dataset", "inD"),
            "primary_status": "awaiting_human_review",
            "source_window_identity_sha256": frozen.get("source_window_identity_sha256"),
            "arm": frozen.get("arm"),
            "location": frozen.get("location", frozen.get("site")),
            "recording": frozen.get("recording"),
            "first_frame": frozen.get("first_frame"),
            "last_frame": frozen.get("last_frame"),
            "batch_label": label,
            "batch_number": None,
            "queue_index": result.get("queue_index"),
            "output_root": str(root),
            "source_task_families": frozen.get("source_task_families") or [],
            "source_interaction_kinds": frozen.get("source_interaction_kinds") or [],
            "review_blockers": admission["tier_checks"]["log_replay"].get("failing", []),
        }
        entry = _build_row(row, ped_a=True)
        entry["dataset"] = row["dataset"]
        out.append(_v2_fields(entry, "v2", tiers, _reason(None, tiers, failing) + f" ({label})"))
    return out


def build_queue_v2(index_path: Path, v1_queue_path: Path, ledger_path: Path,
                   batch_ledgers: list[Path] = ()) -> tuple[list[dict[str, Any]], list[str]]:
    """v1 queue order kept for rows 1-79, then v2-only rows appended. Returns (queue, skipped)."""
    v1_rows = build_queue(index_path)
    saved = json.loads(v1_queue_path.read_text(encoding="utf-8"))
    if v1_rows != saved:
        raise ValueError(f"rebuilt v1 rows differ from {v1_queue_path}; scene numbers would move")
    queue = [_v2_fields(dict(row), "v1", None, f"v1 {row['primary_status'].replace('_', ' ')}") for row in v1_rows]
    seen = {row["candidate_id"] for row in queue}
    ledger = {row["scene_id"]: row for row in _read_ledger(ledger_path) if row.get("dataset") == "inD"}
    index = {row["candidate_id"]: row for row in json.loads(index_path.read_text(encoding="utf-8"))["candidates"]}
    new = [
        index[cid] for cid, row in ledger.items()
        if row.get("v2_status") == "awaiting_human_review" and cid not in seen
    ]
    new.sort(key=lambda r: (r["batch_number"], r["queue_index"], r["candidate_id"]))
    for row in new:
        led = ledger[row["candidate_id"]]
        tiers = led["tiers"]
        rejudge = json.loads(Path(REPO / led["rejudge_file"]).read_text(encoding="utf-8"))
        failing = rejudge["tier_checks"]["reactive_smart"].get("failing", [])
        entry = _build_row(row, ped_a=True)
        queue.append(_v2_fields(entry, "v2", tiers, _reason(row["primary_status"], tiers, failing)))
        seen.add(row["candidate_id"])
    skipped = []
    for path in batch_ledgers:
        for entry in _batch_rows(path):
            if entry["candidate_id"] in seen:
                skipped.append(f"{path}: {entry['candidate_id']} already on the sheet")
                continue
            queue.append(entry)
            seen.add(entry["candidate_id"])
    if len(seen) != len(queue):
        raise ValueError("duplicate candidate_id in v2 queue")
    return queue, skipped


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
    parser.add_argument("--sheet", choices=("v1", "v2"), default="v2")
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--v1-queue", type=Path, default=DEFAULT_V1_OUT, help="v2: frozen order of rows 1-79")
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER, help="v2: admission v2 ledger (jsonl)")
    parser.add_argument("--batch-ledger", type=Path, action="append", default=[], help="v2: batch_ledger.json of a v2 runner batch (repeatable)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.sheet == "v1":
        queue, skipped = build_queue(args.index), []
        out = args.out or DEFAULT_V1_OUT
    else:
        queue, skipped = build_queue_v2(args.index, args.v1_queue, args.ledger, args.batch_ledger)
        out = args.out or DEFAULT_OUT
    write_atomic(out, queue)
    for line in skipped:
        print("SKIPPED", line)
    print(f"wrote {len(queue)} entries to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
