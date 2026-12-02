import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from geotransfer_gap.validation import admission_tiers_v2 as v2

REPO = Path(__file__).resolve().parents[1]
PROTOCOL, PROTOCOL_SHA = v2.load_protocol()
LOG = PROTOCOL["tiers"]["log_replay"]
HASHES = ("b" * 64, "i" * 64, "r" * 64)
HYBRID_ONLY_REFRESH = [
    "trace_eval_lifecycle.py --traffic-mode hybrid_startup",
    "audit_interaction_fidelity.py --traffic-mode hybrid_startup",
    "probe_counterfactual.py --lateral-offset-m 1 --include-hybrid --require-hybrid "
    "--report-name counterfactual_hybrid_probe.json",
]


def good_checks(overlaps=False):
    """A fully passing v1 hybrid_startup gate, with realistic research-only extras."""
    names = list(LOG["v1_checks_always_present"]) + PROTOCOL["gate_background"]["hybrid_technical_checks"]
    checks = {n: True for n in names}
    checks["exists:counterfactual_probe.json"] = True  # diagnostic-only under hybrid_startup
    checks["counterfactual_lifecycle"] = True
    checks["semantic_screen"] = False  # research-only, never decides a tier
    checks["hybrid_us_mechanical_parity"] = False
    if overlaps:
        checks.update({n: True for n in LOG["v1_checks_conditional"]["when_source_box_overlaps_exist_and_review_file_present"][:1]})
    return checks


def good_probe(expert_ok=True):
    return {
        "schema_version": 2,
        "binary_sha256": HASHES[0],
        "evaluation_ini_sha256": HASHES[1],
        "runtime_source_sha256": HASHES[2],
        "lateral_offset_m": 1.0,
        "modes": {
            "expert": {"lifecycle_passed": expert_ok},
            "idm": {"lifecycle_passed": True},
            "zero_action_dynamics": {"lifecycle_passed": False},
        },
    }


def physical(*pairs):
    """pairs: (pair_id, reviewable)."""
    return {
        "source_box_actor_overlaps": {p: [1] for p, _ in pairs},
        "source_box_actor_overlap_details": {
            p: {"reviewable_annotation_overlap": r, "minimum_ego_box_gap_m": 4.0} for p, r in pairs
        },
    }


def v1_pass(checks):
    names = set(LOG["v1_checks_always_present"]) | set(PROTOCOL["gate_background"]["hybrid_technical_checks"])
    return all(v for n, v in checks.items() if n in names)


def run(checks, probe=None, physical_audit=None, details=None, refresh_errors=None, pair_classes=None):
    return v2.judge_tiers(
        PROTOCOL, checks, details or {}, good_probe() if probe is None else probe, HASHES,
        physical_audit, refresh_errors, pair_classes, technical_admitted=v1_pass(checks),
    )


def review_fixture(pairs=(("1-2", True), ("2-3", True))):
    checks = good_checks(overlaps=True)
    checks["exists:physical_overlap_review.json"] = False
    checks["source_box_overlaps_resolved"] = False
    return checks, physical(*pairs), {"exists:physical_overlap_review.json": "missing"}


def fixtures():
    out = {"all_pass": run(good_checks())}
    c = good_checks()
    c.update({"hybrid_lifecycle": False, "hybrid_trace_current": False})
    out["hybrid_only"] = run(c)
    c = good_checks()
    c["hybrid_counterfactual"] = False
    out["expert_cf_fail"] = run(c, probe=good_probe(expert_ok=False))
    checks, phys, det = review_fixture()
    out["review_only"] = run(checks, physical_audit=phys, details=det)
    return out


def test_all_pass_both_pass():
    tiers, records = fixtures()["all_pass"]
    assert tiers == {"log_replay": "pass", "reactive_smart": "pass"}
    # the two v2 checks belong to log_replay only; the five hybrid checks to reactive only
    assert "expert_counterfactual_lifecycle" in records["log_replay"]["checks"]
    assert "expert_counterfactual_lifecycle" not in records["reactive_smart"]["checks"]
    assert "exists:counterfactual_probe.json" not in records["reactive_smart"]["checks"]
    assert "hybrid_counterfactual" in records["reactive_smart"]["checks"]
    assert not set(LOG["excluded_v1_checks"]) & set(records["log_replay"]["checks"])
    assert "semantic_screen" not in records["reactive_smart"]["checks"]


def test_hybrid_failures_only_log_replay_pass_reactive_fail():
    tiers, records = fixtures()["hybrid_only"]
    assert tiers == {"log_replay": "pass", "reactive_smart": "fail"}
    assert records["reactive_smart"]["failing"] == ["hybrid_lifecycle", "hybrid_trace_current"]


def test_expert_counterfactual_failure_fails_both():
    tiers, records = fixtures()["expert_cf_fail"]
    assert tiers == {"log_replay": "fail", "reactive_smart": "fail"}
    assert records["log_replay"]["failing"] == ["expert_counterfactual_lifecycle"]
    assert records["reactive_smart"]["failing"] == ["hybrid_counterfactual"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(schema_version=1),
        lambda p: p.update(binary_sha256="x"),
        lambda p: p.update(evaluation_ini_sha256="x"),
        lambda p: p.update(runtime_source_sha256="x"),
        lambda p: p.update(lateral_offset_m=0.5),
        lambda p: p["modes"]["expert"].update(lifecycle_passed=False),
    ],
)
def test_expert_counterfactual_conditions_each_required(mutate):
    probe = good_probe()
    mutate(probe)
    assert not v2.expert_counterfactual_lifecycle(probe, *HASHES)[0]
    assert not v2.expert_counterfactual_lifecycle(None, *HASHES)[0]
    assert v2.expert_counterfactual_lifecycle(good_probe(), *HASHES)[0]


def test_idm_mode_failure_does_not_fail_log_replay():
    probe = good_probe()
    probe["modes"]["idm"]["lifecycle_passed"] = False
    assert run(good_checks(), probe=probe)[0]["log_replay"] == "pass"


def test_review_only_failures_with_reviewable_pairs_are_review_pending():
    tiers, records = fixtures()["review_only"]
    assert tiers == {"log_replay": "review_pending", "reactive_smart": "review_pending"}
    assert records["log_replay"]["review"]["blocking_pairs_reviewable"] == {"1-2": True, "2-3": True}


def test_review_pending_is_strict():
    base = review_fixture()
    # a non-reviewable pair
    checks, phys, det = review_fixture((("1-2", True), ("2-3", False)))
    assert run(checks, physical_audit=phys, details=det)[0] == {"log_replay": "fail", "reactive_smart": "fail"}
    # review file present (stale/incomplete): the exists check passes, a review check fails
    checks, phys, det = review_fixture()
    checks["exists:physical_overlap_review.json"] = True
    checks["physical_overlap_review_complete"] = False
    assert run(checks, physical_audit=phys, details={})[0]["log_replay"] == "fail"
    # review file unreadable, not missing
    assert run(base[0], physical_audit=base[1], details={"exists:physical_overlap_review.json": "bad json"})[0]["log_replay"] == "fail"
    # another check fails as well
    checks, phys, det = review_fixture()
    checks["births_and_exits"] = False
    assert run(checks, physical_audit=phys, details=det)[0]["log_replay"] == "fail"
    # no physical audit
    assert run(base[0], physical_audit=None, details=base[2])[0]["log_replay"] == "fail"


def test_ped_a_pair_class_hook():
    checks, phys, det = review_fixture((("1-2", True), ("2-3", False)))
    classes = {"2-3": "review_imputed_vru"}
    assert run(checks, physical_audit=phys, details=det, pair_classes=classes)[0]["log_replay"] == "review_pending"
    classes = {"2-3": "rejected_near_ego", "1-2": "review_imputed_vru"}
    assert run(checks, physical_audit=phys, details=det, pair_classes=classes)[0]["log_replay"] == "fail"
    assert v2.blocking_overlap_pairs(phys["source_box_actor_overlap_details"], {"2-3": "imputed_box_contact"}) == {"1-2": True}


def test_implication_rules_hold_on_fixtures_and_violation_is_detected():
    for name, (tiers, _) in fixtures().items():
        v2.check_implications(tiers, PROTOCOL)
        if tiers["reactive_smart"] == "pass":
            assert tiers["log_replay"] == "pass", name
    # reactive pass but Expert probe fails: v1 never looked at counterfactual_probe.json
    with pytest.raises(v2.ImplicationViolation):
        run(good_checks(), probe=good_probe(expert_ok=False))
    with pytest.raises(v2.ImplicationViolation):
        v2.check_implications({"log_replay": "fail", "reactive_smart": "review_pending"}, PROTOCOL)
    v2.check_implications({"log_replay": "review_pending", "reactive_smart": "review_pending"}, PROTOCOL)
    v2.check_implications({"log_replay": "pass", "reactive_smart": "fail"}, PROTOCOL)


def test_reactive_must_equal_v1_technical_admitted():
    with pytest.raises(ValueError):
        v2.judge_tiers(PROTOCOL, good_checks(), {}, good_probe(), HASHES, None, technical_admitted=False)


def test_hybrid_only_refresh_error_ignored_by_log_replay_prospectively():
    checks = good_checks()
    checks["refresh_commands"] = False  # v1 value: any error
    tiers, records = run(checks, refresh_errors={HYBRID_ONLY_REFRESH[0]: "boom", HYBRID_ONLY_REFRESH[2]: "boom"})
    assert tiers == {"log_replay": "pass", "reactive_smart": "fail"}
    assert records["reactive_smart"]["failing"] == ["refresh_commands"]
    assert len(records["log_replay"]["refresh_commands"]["ignored_hybrid_only"]) == 2
    # an error from a command shared with log replay still counts
    tiers, _ = run(checks, refresh_errors={HYBRID_ONLY_REFRESH[0]: "x", "probe_counterfactual.py --lateral-offset-m 1": "x"})
    assert tiers["log_replay"] == "fail"
    tiers, _ = run(checks, refresh_errors={"validate_spawn.py --eval-config": "x"})
    assert tiers["log_replay"] == "fail"
    # retrospective / --no-refresh (refresh_errors=None): the v1 value is kept
    assert run(checks, refresh_errors=None)[0]["log_replay"] == "fail"


def load_rejudge():
    spec = importlib.util.spec_from_file_location("rejudge_admission_v2", REPO / "tools/rejudge_admission_v2.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rejudge_row_not_run_and_retrospective_refresh(tmp_path):
    rejudge = load_rejudge()
    body, tiers = rejudge.judge_row({"output_root": None}, PROTOCOL)
    assert tiers == {"log_replay": "not_run", "reactive_smart": "not_run"}
    missing = tmp_path / "scene"
    (missing / "testing").mkdir(parents=True)
    assert rejudge.judge_row({"output_root": str(missing)}, PROTOCOL)[1] == v2.not_run_tiers()

    checks = good_checks()
    checks["refresh_commands"] = False
    testing = tmp_path / "scene2" / "testing"
    testing.mkdir(parents=True)
    contract = {"files": {"scene_binary": {"sha256": HASHES[0]}, "evaluation_ini": {"sha256": HASHES[1]}},
                "runtime_source_sha256": HASHES[2]}
    gate = {"contract": contract, "checks": checks, "details": {}, "technical_admitted": False}
    (testing / "admission_hybrid_startup.json").write_text(json.dumps(gate))
    (testing / "counterfactual_probe.json").write_text(json.dumps(good_probe()))
    body, tiers = rejudge.judge_row({"output_root": str(testing.parent)}, PROTOCOL)
    assert tiers == {"log_replay": "fail", "reactive_smart": "fail"}  # v1 refresh value kept
    assert set(body["v1_files_read"]) == {"admission_hybrid_startup.json", "counterfactual_probe.json"}


# --- gate integration on a real saved v1 candidate folder (skipped when unavailable) ---

CANDIDATE = "artifacts/german_200_v1_workstream_b/candidate_runs/004_16b2c959102ef3a4/testing"
BASELINE_COMMIT = "c057a95"  # last commit before the v2 path in admit_scene.py


def gate_env(artifacts):
    env = dict(os.environ, GEOTRANSFER_ARTIFACTS=str(artifacts))
    env["PYTHONPATH"] = os.pathsep.join([str(REPO / "src"), env.get("PYTHONPATH", "")])
    return env


@pytest.fixture
def saved_scene(tmp_path):
    from geotransfer_gap.config import PROJECT_ROOT, settings

    source = PROJECT_ROOT / CANDIDATE
    if not source.is_dir() or not settings().source.is_dir() or not (settings().bench / "pufferlib").is_dir():
        pytest.skip("saved v1 candidate or data not available")
    original = subprocess.run(
        ["git", "show", f"{BASELINE_COMMIT}:src/geotransfer_gap/validation/admit_scene.py"],
        cwd=REPO, capture_output=True, text=True,
    )
    if original.returncode:
        pytest.skip("baseline admit_scene.py not in git history")
    (tmp_path / "admit_scene_v1_baseline.py").write_text(original.stdout)
    root = tmp_path / "artifacts" / "scene"
    shutil.copytree(source, root / "testing")
    for stale in (root / "testing").glob("admission*.json"):
        stale.unlink()
    return tmp_path, root


def gate(script, root, artifacts, *flags):
    cmd = [sys.executable, *script, "--root", str(root), "--no-refresh", *flags]
    return subprocess.run(cmd, env=gate_env(artifacts), capture_output=True, text=True)


NEW_GATE = ["-m", "geotransfer_gap.validation.admit_scene"]


def test_v1_output_byte_identical_to_baseline_code(saved_scene):
    tmp, root = saved_scene
    artifacts = tmp / "artifacts"
    testing = root / "testing"
    for flags, name in (((), "admission.json"), (("--traffic-protocol", "hybrid_startup"), "admission_hybrid_startup.json")):
        base = gate([str(tmp / "admit_scene_v1_baseline.py")], root, artifacts, *flags)
        want = (testing / name).read_bytes()
        (testing / name).unlink()
        new = gate(NEW_GATE, root, artifacts, *flags)
        assert (testing / name).read_bytes() == want
        assert (new.returncode, new.stdout) == (base.returncode, base.stdout)
        (testing / name).unlink()
    assert not (testing / "admission_v2.json").exists()


def test_v2_gate_writes_v1_file_unchanged_plus_admission_v2(saved_scene):
    tmp, root = saved_scene
    artifacts = tmp / "artifacts"
    testing = root / "testing"
    gate(NEW_GATE, root, artifacts, "--traffic-protocol", "hybrid_startup")
    v1_bytes = (testing / "admission_hybrid_startup.json").read_bytes()
    (testing / "admission_hybrid_startup.json").unlink()
    result = gate(NEW_GATE, root, artifacts, "--protocol", "v2")
    assert (testing / "admission_hybrid_startup.json").read_bytes() == v1_bytes
    record = json.loads((testing / "admission_v2.json").read_text())
    assert record["protocol_version"] == "v2" and record["retrospective"] is False
    assert record["protocol_sha256"] == PROTOCOL_SHA
    assert set(record["tiers"]) == {"log_replay", "reactive_smart"}
    assert set(record["tier_checks"]) == {"log_replay", "reactive_smart"}
    # --no-refresh makes refresh_commands fail, so log_replay cannot pass: exit code 1
    assert record["tiers"]["log_replay"] != "pass" and result.returncode == 1
    rejected = gate(NEW_GATE, root, artifacts, "--protocol", "v2", "--traffic-protocol", "idm")
    assert rejected.returncode == 2 and "idm" in rejected.stderr


# --- Ped A pair classes ---


def test_ped_a_all_pairs_imputed_box_contact_pass():
    checks, phys, det = review_fixture()
    classes = {"1-2": "imputed_box_contact", "2-3": "imputed_box_contact"}
    # v1 cannot know Ped A: the technical_admitted guard is off when pair_classes is given
    tiers, records = v2.judge_tiers(
        PROTOCOL, checks, det, good_probe(), HASHES, phys, None, classes, technical_admitted=False
    )
    assert tiers == {"log_replay": "pass", "reactive_smart": "pass"}
    for record in records.values():
        assert record["ped_a_logged_only_pairs"] == ["1-2", "2-3"]
        assert record["failing"] == []
        assert record["review_checks_satisfied_by_ped_a"] == [
            "exists:physical_overlap_review.json", "source_box_overlaps_resolved"]
    # without classes (retrospective) the same evidence stays review_pending
    assert run(checks, physical_audit=phys, details=det)[0]["log_replay"] == "review_pending"
    # another failing check still fails the tier, and the review checks stay visible
    checks["births_and_exits"] = False
    tiers, records = run(checks, physical_audit=phys, details=det, pair_classes=classes)
    assert tiers["log_replay"] == "fail"
    assert "source_box_overlaps_resolved" in records["log_replay"]["failing"]
    # review file present: not covered by the logged-only rule
    checks, phys, det = review_fixture()
    checks["exists:physical_overlap_review.json"] = True
    assert run(checks, physical_audit=phys, details={}, pair_classes=classes)[0]["log_replay"] == "fail"


def test_ped_a_logged_plus_review_pair_is_review_pending():
    checks, phys, det = review_fixture((("1-2", False), ("2-3", False)))
    classes = {"1-2": "imputed_box_contact", "2-3": "review_imputed_vru"}
    tiers, records = run(checks, physical_audit=phys, details=det, pair_classes=classes)
    assert tiers == {"log_replay": "review_pending", "reactive_smart": "review_pending"}
    assert records["log_replay"]["review"]["blocking_pairs_reviewable"] == {"2-3": True}
    assert records["log_replay"]["ped_a_logged_only_pairs"] == ["1-2"]


def test_ped_a_rejected_near_ego_fails():
    checks, phys, det = review_fixture((("1-2", False), ("2-3", False)))
    classes = {"1-2": "imputed_box_contact", "2-3": "rejected_near_ego"}
    assert run(checks, physical_audit=phys, details=det, pair_classes=classes)[0] == {
        "log_replay": "fail", "reactive_smart": "fail"}


def test_gate_reads_physical_source_audit_v2(saved_scene):
    tmp, root = saved_scene
    artifacts = tmp / "artifacts"
    testing = root / "testing"
    pairs = list(json.loads((testing / "physical_source_audit.json").read_text())["source_box_actor_overlaps"])
    assert pairs
    gate(NEW_GATE, root, artifacts, "--protocol", "v2")
    record = json.loads((testing / "admission_v2.json").read_text())
    assert "missing" in record["ped_a_source"]
    assert not any("ped_a_logged_only_pairs" in r for r in record["tier_checks"].values())
    (testing / "physical_source_audit_v2.json").write_text(
        json.dumps({"pairs": {p: {"class": "imputed_box_contact"} for p in pairs}}))
    gate(NEW_GATE, root, artifacts, "--protocol", "v2")
    record = json.loads((testing / "admission_v2.json").read_text())
    assert record["ped_a_source"] == "physical_source_audit_v2.json"
    for tier_record in record["tier_checks"].values():
        assert tier_record["ped_a_logged_only_pairs"] == sorted(pairs)
        # other checks fail in this fixture (tmp artifacts root), so nothing is treated as satisfied
        assert "review_checks_satisfied_by_ped_a" not in tier_record
    # --no-refresh still fails refresh_commands, so log_replay cannot pass
    assert record["tiers"]["log_replay"] == "fail"
