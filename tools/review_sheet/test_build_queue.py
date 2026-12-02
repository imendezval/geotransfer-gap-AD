from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_queue  # noqa: E402


def _audit(overlaps: dict, details: dict) -> dict:
    return {
        "schema_version": 2,
        "source_box_actor_overlaps": overlaps,
        "source_box_actor_overlap_details": details,
    }


def _row(root: Path, cid: str, status: str, batch: int, qidx: int, write_audit: bool = True, audit=None) -> dict:
    out_root = root / cid
    if write_audit:
        (out_root / "testing").mkdir(parents=True, exist_ok=True)
        (out_root / "testing" / "physical_source_audit.json").write_text(
            json.dumps(audit if audit is not None else _audit({}, {})), encoding="utf-8"
        )
    return {
        "candidate_id": cid,
        "primary_status": status,
        "source_window_identity_sha256": f"sha-{cid}",
        "arm": "Random100",
        "location": 1,
        "recording": 2,
        "first_frame": 10,
        "last_frame": 20,
        "batch_label": f"B{batch}",
        "batch_number": batch,
        "queue_index": qidx,
        "output_root": str(out_root),
        "source_task_families": [],
        "source_interaction_kinds": [],
        "review_blockers": [],
        "gate_sha256": "not-a-queue-field",
        "technical_pass": True,
    }


def _write_index(path: Path, rows: list[dict]) -> Path:
    path.write_text(json.dumps({"candidates": rows, "primary_count": len(rows)}), encoding="utf-8")
    return path


def _synthetic(tmp_path: Path) -> tuple[Path, list[dict]]:
    root = tmp_path / "artifacts"
    audit_blocked = _audit(
        {
            "15-16": {"count": 3, "first_steps": [0, 1, 2]},
            "4-9": {"count": 1, "first_steps": [7]},
        },
        {
            "15-16": {
                "track_ids": [15, 16],
                "maximum_penetration_m": 0.5,
                "minimum_ego_box_gap_m": 1.25,
                "both_stationary_expert": True,
                "reviewable_annotation_overlap": False,
                "source_max_speeds_mps": [0.0, 0.0],
                "source_paths_m": [0.0, 0.0],
            },
            "4-9": {
                "track_ids": [4, 9],
                "maximum_penetration_m": 0.1,
                "minimum_ego_box_gap_m": 0.0,
                "both_stationary_expert": False,
                "reviewable_annotation_overlap": True,
                "source_max_speeds_mps": [3.0, 0.0],
                "source_paths_m": [1.0, 0.0],
            },
        },
    )
    rows = [
        _row(root, "blocked-b2-q0", "review_blocked", 2, 0, audit=audit_blocked),
        _row(root, "blocked-b1-q5", "review_blocked", 1, 5, write_audit=False),
        _row(root, "awaiting-b2-q1", "awaiting_human_review", 2, 1),
        _row(root, "awaiting-b1-q3", "awaiting_human_review", 1, 3),
        _row(root, "awaiting-b1-q1", "awaiting_human_review", 1, 1),
        _row(root, "rejected-b1-q0", "source_physical_rejection", 1, 0),
        _row(root, "technical-b1-q0", "technical_rejection", 1, 0),
    ]
    index = _write_index(tmp_path / "index.json", rows)
    return index, rows


def test_filters_statuses_and_orders_rows(tmp_path: Path) -> None:
    index, _ = _synthetic(tmp_path)
    queue = build_queue.build_queue(index)
    assert [r["candidate_id"] for r in queue] == [
        "awaiting-b1-q1",
        "awaiting-b1-q3",
        "awaiting-b2-q1",
        "blocked-b1-q5",
        "blocked-b2-q0",
    ]
    assert [r["primary_status"] for r in queue] == [
        "awaiting_human_review",
        "awaiting_human_review",
        "awaiting_human_review",
        "review_blocked",
        "review_blocked",
    ]


def test_keeps_only_declared_index_fields(tmp_path: Path) -> None:
    index, _ = _synthetic(tmp_path)
    row = build_queue.build_queue(index)[0]
    expected = set(build_queue.INDEX_FIELDS) | {
        "flagged_pairs",
        "physical_audit_missing",
        "physical_audit_sha256",
    }
    assert set(row) == expected
    assert "gate_sha256" not in row


def test_flagged_pairs_from_audit(tmp_path: Path) -> None:
    index, _ = _synthetic(tmp_path)
    queue = {r["candidate_id"]: r for r in build_queue.build_queue(index)}
    row = queue["blocked-b2-q0"]
    assert row["physical_audit_missing"] is False
    assert row["physical_audit_sha256"]
    pairs = row["flagged_pairs"]
    assert [p["pair_id"] for p in pairs] == ["4-9", "15-16"]
    pair = pairs[1]
    assert pair == {
        "pair_id": "15-16",
        "track_ids": [15, 16],
        "overlap_step_count": 3,
        "first_steps": [0, 1, 2],
        "maximum_penetration_m": 0.5,
        "minimum_ego_box_gap_m": 1.25,
        "both_stationary_expert": True,
        "reviewable_annotation_overlap": False,
        "source_max_speeds_mps": [0.0, 0.0],
        "source_paths_m": [0.0, 0.0],
        "imputed_dimensions": None,
    }
    assert queue["awaiting-b1-q1"]["flagged_pairs"] == []


def test_missing_audit_sets_null(tmp_path: Path) -> None:
    index, _ = _synthetic(tmp_path)
    row = build_queue.build_queue(index)[3]
    assert row["candidate_id"] == "blocked-b1-q5"
    assert row["flagged_pairs"] is None
    assert row["physical_audit_missing"] is True
    assert row["physical_audit_sha256"] is None


def test_output_is_deterministic_and_written_atomically(tmp_path: Path) -> None:
    index, _ = _synthetic(tmp_path)
    out = tmp_path / "review" / "queue.json"
    build_queue.main(["--index", str(index), "--out", str(out)])
    first = out.read_bytes()
    build_queue.main(["--index", str(index), "--out", str(out)])
    assert out.read_bytes() == first
    assert first.endswith(b"\n")
    assert not [p for p in out.parent.iterdir() if p.suffix == ".tmp"]
    assert len(json.loads(first)) == 5


def test_index_is_not_modified(tmp_path: Path) -> None:
    index, _ = _synthetic(tmp_path)
    before = index.read_bytes()
    build_queue.main(["--index", str(index), "--out", str(tmp_path / "q.json")])
    assert index.read_bytes() == before
