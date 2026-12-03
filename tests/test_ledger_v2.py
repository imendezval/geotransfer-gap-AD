import pytest

from geotransfer_gap.corpus import ledger_v2 as L

SHA = "a" * 64


def make_row(sid, ego, first, last, actor=None, *, rec=1, geometry="pass", physical="clear", reasons=(),
             log="pass", reactive="pass", failing=(), review=None, ctx=None, order=0):
    return {
        "scene_id": sid, "dataset": "inD", "arm": "Interactive100", "recording": rec, "ego_track_id": ego,
        "first_frame": first, "last_frame": last, "interaction_actor_ids": [] if actor is None else [actor],
        "moving_track_ids": ctx if ctx is not None else [ego] + ([] if actor is None else [actor]),
        "tiers": {"log_replay": log, "reactive_smart": reactive}, "physical_v2_status": physical,
        "physical_blocking_reasons": list(reasons), "geometry_status": geometry, "geometry_reasons": ["g"] if geometry == "rejected" else [],
        "log_replay_failing_checks": list(failing), "human_review": review, "independence": None, "_order": order,
    }


def accept(decision="accept"):
    return {"decision": decision, "reviewer": "Test (human)", "reviewed_utc": "t", "q1_faithful": "yes",
            "q2_task": "yes", "q3_overlaps": "yes", "note": "", "file": "f.json", "sha256": SHA}


def settle(*rows):
    rows = list(rows)
    for r in rows:
        r["_tentative"], r["_tentative_reason"] = L.classify(r)
    L.apply_independence(rows)
    return {r["scene_id"]: r for r in rows}


def test_status_precedence_each_branch():
    out = settle(
        make_row("geo", 1, 0, 10, geometry="rejected", physical="rejected", log="fail"),
        make_row("phys", 2, 0, 10, physical="rejected", reasons=["rejected_near_ego"], log="not_run", reactive="not_run"),
        make_row("nogate", 3, 0, 10, physical="review", log="not_run", reactive="not_run"),
        make_row("lrfail", 4, 0, 10, log="fail", reactive="fail", failing=["births_and_exits"], review=accept()),
        make_row("hrej", 5, 0, 10, review=accept("reject")),
        make_row("await", 6, 0, 10),
        make_row("ok", 7, 0, 10, review=accept()),
    )
    assert {k: v["v2_status"] for k, v in out.items()} == {
        "geo": "rejected_geometry", "phys": "rejected_physical", "nogate": "gate_not_run", "lrfail": "rejected_log_replay",
        "hrej": "human_rejected", "await": "awaiting_human_review", "ok": "counted"}
    assert "rejected_near_ego" in out["phys"]["v2_status_reason"]
    assert "births_and_exits" in out["lrfail"]["v2_status_reason"]
    assert [k for k, v in out.items() if v["counted"]] == ["ok"]


def test_independence_excluded_and_conflict_reason():
    out = settle(
        make_row("first", 1, 0, 100, actor=9),
        make_row("dup_actor", 2, 50, 150, actor=9, review=accept()),
        make_row("dup_ego_gate", 1, 300, 400, log="not_run", reactive="not_run"),
        make_row("other_rec", 2, 50, 150, actor=9, rec=2, review=accept()),
    )
    assert out["first"]["v2_status"] == "awaiting_human_review" and out["first"]["independence"]["level"] == "L3"
    assert out["dup_actor"]["v2_status"] == "independence_excluded" and not out["dup_actor"]["counted"]
    assert "first" in out["dup_actor"]["v2_status_reason"] and "shared_actor" in out["dup_actor"]["v2_status_reason"]
    assert out["dup_ego_gate"]["v2_status"] == "gate_not_run" and "same_ego" in out["dup_ego_gate"]["v2_status_reason"]
    assert out["other_rec"]["v2_status"] == "counted" and out["other_rec"]["independence"]["level"] == "L3"


def test_review_pending_with_accept_counts_and_without_does_not():
    out = settle(make_row("rp_yes", 1, 0, 10, log="review_pending", reactive="review_pending", physical="review", review=accept()),
                 make_row("rp_no", 2, 0, 10, log="review_pending", reactive="fail", physical="review"))
    assert out["rp_yes"]["counted"] and out["rp_yes"]["independence"] is not None
    assert out["rp_no"]["v2_status"] == "awaiting_human_review" and not out["rp_no"]["counted"]


def test_review_imputed_vru_without_review_is_awaiting():
    out = settle(make_row("vru", 1, 0, 10, physical="review", reasons=["review_imputed_vru"]))
    assert out["vru"]["v2_status"] == "awaiting_human_review" and not out["vru"]["counted"]


def test_assert_ledger_rejects_counted_without_accept():
    out = settle(make_row("ok", 1, 0, 10, review=accept()))
    L.assert_ledger(out.values())
    bad = dict(out["ok"], human_review=accept("reject"))
    with pytest.raises(AssertionError):
        L.assert_ledger([bad])
    with pytest.raises(AssertionError):
        L.assert_ledger([dict(out["ok"], human_review=None)])


def review_doc(cid="c1", **kw):
    doc = {"schema": "human_review_v1", "reviewer": "Iñigo (human)", "reviewed_utc": "2026-12-02T16:00:00Z",
           "candidate_id": cid, "q1_faithful": "yes", "q2_task": "yes", "q3_overlaps": "no", "note": "n",
           "source_window_identity_sha256": SHA, "decision": "accept"}
    doc.update(kw)
    return doc


def test_index_reviews_ignores_codex_and_wrong_schema():
    files = [
        ("a.json", "s1", review_doc("c1")),
        ("codex.json", "s2", {"candidate_id": "c2", "reviewer": "Codex", "decision": "accept", "source_window_identity_sha256": SHA}),
        ("codex_schema.json", "s3", review_doc("c2", reviewer="Codex reviewer")),
        ("other_schema.json", "s4", review_doc("c2", schema="review_v0")),
        ("bad_sha.json", "s5", review_doc("c2", source_window_identity_sha256="b" * 64)),
        ("incomplete.json", "s6", review_doc("c2", decision="incomplete")),
        ("unknown.json", "s7", review_doc("zzz")),
        ("notjson.json", "s8", None),
    ]
    reviews, ignored = L.index_reviews(files, {"c1": SHA, "c2": SHA})
    assert list(reviews) == ["c1"]
    assert reviews["c1"]["file"] == "a.json" and reviews["c1"]["sha256"] == "s1" and reviews["c1"]["decision"] == "accept"
    assert {i["file"]: i["reason"] for i in ignored} == {
        "codex.json": "schema_not_human_review_v1", "codex_schema.json": "reviewer_not_human",
        "other_schema.json": "schema_not_human_review_v1", "bad_sha.json": "identity_sha_mismatch",
        "incomplete.json": "decision_not_accept_or_reject", "unknown.json": "unknown_candidate",
        "notjson.json": "schema_not_human_review_v1"}


def test_duplicate_human_reviews_raise():
    with pytest.raises(ValueError):
        L.index_reviews([("a.json", "1", review_doc("c1")), ("b.json", "2", review_doc("c1"))], {"c1": SHA})


@pytest.mark.parametrize("name,ok", [("Iñigo (human)", True), ("human", True), ("Codex", False), ("Claude (not human)", False),
                                     ("", False), (None, False)])
def test_is_human_reviewer(name, ok):
    assert L.is_human_reviewer(name) is ok


def test_evaluate_queries_values_and_chaining():
    rows = [{"a": 1, "k": "x"}, {"a": 2, "k": "x"}, {"a": 3, "k": "y"}]
    ns = L.query_namespace(rows)
    out = L.evaluate_queries({
        "total": "sum(r['a'] for r in rows)",
        "by_k": "dict(Counter(r['k'] for r in rows))",
        "double": "N['total'] * 2",
        "boot": "boot([1, 0, 1, 1], [1, 1, 2, 2])",
    }, ns)
    assert out["total"] == {"query": "sum(r['a'] for r in rows)", "value": 6}
    assert out["by_k"]["value"] == {"x": 2, "y": 1}
    assert out["double"]["value"] == 12
    assert out["boot"]["value"]["estimate"] == 0.75 and out["boot"]["value"]["B"] == 2000 and out["boot"]["value"]["seed"] == 20261202


def test_evaluate_queries_is_restricted():
    ns = L.query_namespace([])
    with pytest.raises(ValueError):
        L.evaluate_queries({"x": "().__class__"}, ns)
    with pytest.raises(NameError):
        L.evaluate_queries({"x": "open('/etc/passwd')"}, ns)
    assert L.boot([], []) is None
    assert L.project(100, None, {"estimate": 1, "ci_low": 1, "ci_high": 1}) is None
    got = L.project(100, {"estimate": 0.5, "ci_low": 0.4, "ci_high": 0.6}, {"estimate": 0.9, "ci_low": 0.8, "ci_high": 1.0})
    assert got == pytest.approx({"point": 45.0, "low": 32.0, "high": 60.0})


def batch_result(cid, idx, status, log=None, react=None, physical="review", reasons=(), sha=None):
    r = {"candidate_id": cid, "queue_index": idx, "status": status, "root": f"/x/{cid}",
         "frozen_row": {"arm": "Interactive100", "recording": 3, "location": 2, "ego_track_id": 10 + idx,
                        "first_frame": 100 * idx, "last_frame": 100 * idx + 225, "actor": None,
                        "moving_track_ids": [10 + idx], "source_window_identity_sha256": sha or f"sha-{cid}"},
         "source_preflight": {"physical": {"physical_v2_status": physical}}}
    if log:
        r.update(log_replay_tier=log, reactive_smart_tier=react,
                 admission_v2={"failing": {"log_replay": ["births_and_exits"] if log == "fail" else []}})
    if reasons:
        r["reasons"] = list(reasons)
    return r


def test_prospective_rows_from_v2_batch_statuses():
    rows = L.prospective_ind_rows([
        batch_result("a", 0, "awaiting_human_review", "review_pending", "fail"),
        batch_result("b", 1, "log_replay_rejection", "fail", "fail"),
        batch_result("c", 2, "source_physical_rejection", physical="rejected", reasons=["rejected_near_ego"]),
        batch_result("d", 3, "transient_error"),
    ], "s3", "ledger-sha")
    for r in rows:
        r["_tentative"], r["_tentative_reason"] = L.classify(r)
    assert [r["_tentative"] for r in rows] == ["awaiting_human_review", "rejected_log_replay", "rejected_physical", "gate_not_run"]
    assert rows[1]["log_replay_failing_checks"] == ["births_and_exits"]
    assert rows[2]["physical_blocking_reasons"] == ["rejected_near_ego"]
    assert "transient_error" in rows[3]["_tentative_reason"]
    assert all(r["retrospective"] is False and r["batch_label"] == "s3" for r in rows)


def test_levelx_prospective_rows_replace_supply_rows_in_place():
    supply = L.round_rows([{"identity_sha256": "s1", "family": "mapped_entry", "recording": 2, "site": 0, "ego_track_id": 70,
                            "first_frame": 0, "last_frame": 225, "target_track_id": None,
                            "full_source_context_track_ids": [70]}], [], "ns")
    result = batch_result("rounD:s1", 0, "awaiting_human_review", "pass", "fail", sha="s1")
    result["frozen_row"].update(dataset="rounD", arm=None, family="mapped_entry", identity_namespace="ns",
                                ego_track_id=70, first_frame=0, last_frame=225)
    pros = L.prospective_ind_rows([result], "s3_round", "sha")
    extra = batch_result("rounD:s2", 1, "log_replay_rejection", "fail", "fail", sha="s2")
    extra["frozen_row"].update(dataset="rounD", arm=None)
    pros += L.prospective_ind_rows([extra], "s3_round", "sha")
    rows = list(supply)
    L.apply_levelx_prospective(rows, pros, {})
    assert [r["scene_id"] for r in rows] == ["rounD:s1", "rounD:s2"]
    assert rows[0]["v2_status"] == "awaiting_human_review" and rows[0]["supply_role"] == "primary_batch"
    assert rows[1]["v2_status"] == "rejected_log_replay" and rows[1]["supply_role"] is None
    L.assert_ledger(rows)


def test_round_arm_rule():
    assert L.round_arm("mapped_entry") == "Interactive100"
    assert L.round_arm("vru_crosswalk_transit_copresence") == "Interactive100"
    assert L.round_arm("site0_mapped_control") is None
