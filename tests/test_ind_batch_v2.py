"""inD batch runner on admission protocol v2 (Ped A physical rule, log_replay tiers)."""

import json
import subprocess
from pathlib import Path

import pytest

from geotransfer_gap.corpus import finalize_german_200_batch as finalize
from geotransfer_gap.corpus import run_german_200_batch as batch


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def _fake_preflight(monkeypatch, root: Path, v2_status: str, reasons: list[str], v1_unreviewable: bool):
    calls = []

    def run_command(script, scene_root, env, extra=()):
        calls.append((script, tuple(extra)))
        testing = scene_root / "testing"
        if script == "audit_scene.py":
            _write(testing / "map_audit.json", {"occupied_start_to_occupied_goal_reachable": True})
        elif script == "audit_map_semantics.py":
            _write(testing / "map_semantics_audit.json", {})
        elif script == "audit_rule_applicability.py":
            _write(testing / "rule_applicability_audit.json", {})
        elif script == "audit_physical_source.py":
            _write(testing / "physical_source_audit.json", {
                "source_box_actor_overlap_details": {"3-4": {"reviewable_annotation_overlap": not v1_unreviewable}},
            })
            if extra == ("--protocol", "v2"):
                _write(testing / "physical_source_audit_v2.json", {
                    "protocol_version": "v2", "physical_v2_status": v2_status,
                    "blocking_reasons": reasons, "pair_classes": {"review_imputed_vru": 1},
                })
        return subprocess.CompletedProcess([script], 0, "", "")

    monkeypatch.setattr(batch, "run_command", run_command)
    monkeypatch.setattr(batch, "semantic_annotation", lambda _root: None)
    _write(root / "testing/validation.json", {"ego_track": 1})
    return calls


def test_ped_a_review_row_is_not_physically_rejected(monkeypatch, tmp_path):
    root = tmp_path / "scene"
    # v1 would reject this row (unreviewable imputed-pedestrian overlap); v2 sends it to review.
    calls = _fake_preflight(monkeypatch, root, "review", [], v1_unreviewable=True)
    pre = batch.current_source_preflight(root, {})
    assert ("audit_physical_source.py", ("--protocol", "v2")) in calls
    assert pre["status"] == "source_screened"
    assert pre["physical_reasons"] == []
    assert pre["physical"]["physical_v2_status"] == "review"


def test_rejected_near_ego_row_is_physically_rejected(monkeypatch, tmp_path):
    root = tmp_path / "scene"
    _fake_preflight(monkeypatch, root, "rejected", ["rejected_near_ego"], v1_unreviewable=True)
    pre = batch.current_source_preflight(root, {})
    assert pre["physical_reasons"] == ["rejected_near_ego"]


def test_missing_v2_physical_audit_is_transient(monkeypatch, tmp_path):
    root = tmp_path / "scene"
    _fake_preflight(monkeypatch, root, "clear", [], v1_unreviewable=False)
    original = batch.run_command

    def no_v2(script, scene_root, env, extra=()):
        return original(script, scene_root, env, () if script == "audit_physical_source.py" else extra)

    monkeypatch.setattr(batch, "run_command", no_v2)
    pre = batch.current_source_preflight(root, {})
    assert pre["status"] == "transient_error"


def _v2(log, react, failing=None, refresh=None, errors=None):
    return {
        "protocol_version": "v2",
        "protocol_sha256": "x",
        "tiers": {"log_replay": log, "reactive_smart": react},
        "tier_checks": {
            "log_replay": {"failing": failing or [], "refresh_commands": refresh or {"counted_errors": [], "ignored_hybrid_only": []}},
            "reactive_smart": {"failing": failing or []},
        },
        "refresh_errors_by_command": errors or {},
    }


@pytest.mark.parametrize("log,react,status", [
    ("pass", "pass", "awaiting_human_review"),
    ("pass", "fail", "awaiting_human_review"),
    ("review_pending", "review_pending", "awaiting_human_review"),
    ("review_pending", "fail", "awaiting_human_review"),
    ("fail", "fail", "log_replay_rejection"),
])
def test_tier_to_status(tmp_path, log, react, status):
    failing = ["expert_counterfactual_lifecycle"] if log == "fail" else []
    out = batch.apply_v2_gate(tmp_path, {"technical_admitted": react == "pass"}, _v2(log, react, failing), 0)
    assert out["status"] == status
    assert out["log_replay_tier"] == log and out["reactive_smart_tier"] == react


def test_deterministic_refresh_failure_is_a_rejection_and_crash_is_transient(tmp_path):
    cmd = "validate_spawn.py --eval-config"
    v2 = _v2("fail", "fail", ["births_and_exits", "refresh_commands"],
             {"counted_errors": [cmd], "ignored_hybrid_only": []}, {cmd: "Traceback ..."})
    crash = batch.apply_v2_gate(tmp_path, {}, v2, 1)
    assert crash["status"] == "transient_error" and crash["reasons"] == [cmd]
    _write(tmp_path / "testing/spawn_evaluation_validation.json", {"passed": False, "modes": {}})
    judged = batch.apply_v2_gate(tmp_path, {}, v2, 1)
    assert judged["status"] == "log_replay_rejection"
    assert judged["structured_failure_reports"][0]["stage"] == "validate_spawn.py"


def test_v1_queue_and_owner_are_refused():
    with pytest.raises(ValueError, match="ae314c4"):
        batch.require_v2_queue({"batch_number": 9, "candidates": []})
    batch.require_v2_queue({"admission_protocol": "v2", "candidates": []})
    with pytest.raises(ValueError, match="ae314c4"):
        batch.require_v2_owner({"protocol": batch.V1_PROTOCOL})
    batch.require_v2_owner({"protocol": batch.PROTOCOL})


def test_v1_finalizer_refuses_in_v2_checkout(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["finalize", "--queue", str(tmp_path / "q.json")])
    with pytest.raises(SystemExit, match="ae314c4"):
        finalize.main()


def test_duplicate_windows_defer_but_d3_conflicts_are_only_logged(monkeypatch):
    rows = [{"id": 0}, {"id": 1}, {"id": 0}]
    monkeypatch.setattr(batch, "canonical_source_identity", lambda r: {"recording": 1, "id": r["id"]})
    monkeypatch.setattr(batch, "identity_digest", lambda ident: f"h{ident['id']}")
    monkeypatch.setattr(batch, "source_window_identity_sha256", lambda r: f"h{r['id']}")
    monkeypatch.setattr(batch, "independence_conflicts", lambda row, prior: [
        {"source_window_identity_sha256": f"h{p['id']}", "inclusive_window_overlap": True, "shared_moving_track_ids": [5]}
        for p in prior if p["id"] != row["id"]
    ])
    audit = batch.independence_audit(rows)
    assert set(audit["row_problems"]) == {"0", "2"}
    assert all(p[0].startswith("duplicate_source_window") for p in audit["row_problems"].values())
    assert audit["independence_conflicts"]
