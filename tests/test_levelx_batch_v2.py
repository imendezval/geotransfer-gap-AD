"""LevelX (rounD/exiD) v2 batch runner: queue checks, namespace and ledger row shape."""

import pytest

from geotransfer_gap.corpus import run_levelx_v2_batch as lx


def row(cid="rounD:abc", first=100):
    return {"candidate_id": cid, "arm": None, "recording": 2, "ego_track_id": 70, "first_frame": first,
            "last_frame": first + 225, "site": 0, "family": "mapped_entry", "interaction_actor_ids": [71],
            "moving_track_ids": [70, 71], "identity_sha256": "abc"}


def test_queue_checks():
    lx.check_queue({"admission_protocol": "v2", "dataset": "round", "candidates": [row()]})
    with pytest.raises(ValueError, match="admission_protocol"):
        lx.check_queue({"dataset": "round", "candidates": [row()]})
    with pytest.raises(ValueError, match="dataset"):
        lx.check_queue({"admission_protocol": "v2", "dataset": "ind", "candidates": [row()]})
    with pytest.raises(ValueError, match="Duplicate"):
        lx.check_queue({"admission_protocol": "v2", "dataset": "round", "candidates": [row(), row()]})
    bad = row(); bad["last_frame"] += 1
    with pytest.raises(ValueError, match="226"):
        lx.check_queue({"admission_protocol": "v2", "dataset": "round", "candidates": [bad]})


def test_frozen_row_uses_ledger_keys():
    f = lx.frozen_row("exid", row("exiD:x"))
    assert f["dataset"] == "exiD" and f["actor"] == 71 and f["location"] == 0
    assert f["source_window_identity_sha256"] == "abc"


def test_output_namespace(tmp_path, monkeypatch):
    monkeypatch.setattr(lx, "PROJECT_ROOT", tmp_path)
    ok = tmp_path / "runs/levelx_v2_batches/b1"
    assert lx.output_namespace(ok) == ok.resolve()
    with pytest.raises(ValueError):
        lx.output_namespace(tmp_path / "artifacts/german_200_v1_runs/b1")
