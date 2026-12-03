"""v2 scene ledger: row building, status precedence, independence pass and query evaluation.

Pure functions only (no file or network access); ``tools/build_ledger_v2.py`` does the I/O.

inD status precedence (first match wins; admission protocol v2, sections 1-4)::

    rejected_geometry, rejected_physical, gate_not_run, rejected_log_replay,
    human_rejected, awaiting_human_review, independence_excluded, counted

``classify`` decides everything except independence (it returns ``counted`` for a row that
would count if it is independent); ``apply_independence`` then settles the last two rules.
"""

from __future__ import annotations

import builtins
import re
from collections import Counter
from typing import Callable, Iterable, Mapping, Sequence

from geotransfer_gap.corpus.independence_v2 import admissible, scene_log, select_independent
from geotransfer_gap.corpus.stats_v2 import cluster_bootstrap

PROTOCOL_VERSION = "v2"
HUMAN_REVIEW_SCHEMA = "human_review_v1"
REVIEW_FIELDS = ("decision", "reviewer", "reviewed_utc", "q1_faithful", "q2_task", "q3_overlaps", "note")
CANDIDATE_STATUSES = ("counted", "awaiting_human_review", "gate_not_run")  # enter the independence pass
GATE_OK_TIERS = ("pass", "review_pending")
_NOT_HUMAN = re.compile(r"codex|claude|gpt|llm|\bai\b|model|bot\b|non-human|not human")
_IS_HUMAN = re.compile(r"\(human\)|^human\b")


# --------------------------------------------------------------------------- reviews

def is_human_reviewer(reviewer) -> bool:
    if not isinstance(reviewer, str):
        return False
    text = reviewer.strip().lower()
    return bool(_IS_HUMAN.search(text)) and not _NOT_HUMAN.search(text)


def index_reviews(files: Iterable[tuple[str, str, object]], identities: Mapping[str, str]):
    """Keep only valid human reviews. ``files`` is (path, sha256, parsed document);
    ``identities`` maps candidate_id to its source_window_identity_sha256.

    Returns ``(reviews, ignored)``: ``reviews`` maps candidate_id to the ledger
    ``human_review`` dict, ``ignored`` lists ``{file, sha256, reason}``. Two valid reviews of one
    candidate raise ValueError (ambiguous).
    """
    reviews: dict[str, dict] = {}
    ignored: list[dict] = []
    for path, sha, doc in files:
        reason = None
        if not isinstance(doc, dict) or doc.get("schema") != HUMAN_REVIEW_SCHEMA:
            reason = "schema_not_human_review_v1"
        elif not is_human_reviewer(doc.get("reviewer")):
            reason = "reviewer_not_human"
        elif doc.get("candidate_id") not in identities:
            reason = "unknown_candidate"
        elif doc.get("source_window_identity_sha256") != identities[doc["candidate_id"]]:
            reason = "identity_sha_mismatch"
        elif doc.get("decision") not in ("accept", "reject"):
            reason = "decision_not_accept_or_reject"
        if reason:
            ignored.append({"file": path, "sha256": sha, "reason": reason})
            continue
        cid = doc["candidate_id"]
        if cid in reviews:
            raise ValueError(f"two human reviews for {cid}: {reviews[cid]['file']} and {path}")
        reviews[cid] = {**{k: doc.get(k) for k in REVIEW_FIELDS}, "file": path, "sha256": sha}
    return reviews, ignored


# --------------------------------------------------------------------------- status

def classify(row: Mapping) -> tuple[str, str]:
    """Status and reason for an inD row by rules 1-6 and 8 (independence not applied yet)."""
    tiers = row["tiers"]
    review = row.get("human_review")
    if row["geometry_status"] == "rejected":
        return "rejected_geometry", "source structural reasons: " + ", ".join(row.get("geometry_reasons") or ["unspecified"])
    if row["physical_v2_status"] == "rejected":
        return "rejected_physical", "physical v2 blocking reasons: " + ", ".join(row["physical_blocking_reasons"])
    if tiers["log_replay"] == "not_run" and tiers["reactive_smart"] == "not_run":
        if row.get("batch_status"):
            return "gate_not_run", f"v2 batch row not gated (batch status {row['batch_status']}); re-run the batch"
        return "gate_not_run", "no v1 gate output; source screen is now clear or review under v2, needs a gate run"
    if tiers["log_replay"] == "not_run":
        raise ValueError(f"{row['scene_id']}: log_replay not_run but reactive_smart {tiers['reactive_smart']}")
    if tiers["log_replay"] == "fail":
        return "rejected_log_replay", "log_replay failing checks: " + ", ".join(row.get("log_replay_failing_checks") or ["unspecified"])
    if review is not None and review["decision"] != "accept":
        return "human_rejected", f"human review decision {review['decision']!r}"
    if review is None:
        return "awaiting_human_review", "no human review yet"
    return "counted", (f"log_replay {tiers['log_replay']}; physical {row['physical_v2_status']}; geometry pass; "
                       "human accept")


def conflict_kinds(row: Mapping, other: Mapping) -> list[str]:
    """Why two same-recording scenes fail L1 (empty when they do not conflict)."""
    if (row["dataset"], row["recording"]) != (other["dataset"], other["recording"]):
        return []
    kinds = []
    if row["ego_track_id"] == other["ego_track_id"]:
        kinds.append("same_ego")
    if set(row["interaction_actor_ids"]) & set(other["interaction_actor_ids"]):
        kinds.append("shared_actor")
    if row["first_frame"] <= other["last_frame"] and other["first_frame"] <= row["last_frame"]:
        if row["ego_track_id"] in other["interaction_actor_ids"] or other["ego_track_id"] in row["interaction_actor_ids"]:
            kinds.append("ego_is_actor_of_overlapping_scene")
    return kinds


def apply_independence(rows: Sequence[dict], min_level: str = "L1") -> None:
    """Settle rules 7 and 8 in place for the retrospective inD rows (``rows`` in v1 order).

    The pool is the rows whose tentative status is counted, awaiting_human_review or gate_not_run,
    selected per dataset with ``select_independent``. Selected rows get their ``scene_log`` entry in
    ``independence``. An unselected counted/awaiting row becomes ``independence_excluded``.
    """
    pool = [r for r in rows if r["_tentative"] in CANDIDATE_STATUSES]
    for dataset in sorted({r["dataset"] for r in pool}):
        part = [r for r in pool if r["dataset"] == dataset]
        selected = select_independent(part, min_level=min_level)
        chosen = {id(r) for r in selected}
        log = {e["scene_id"]: e for e in scene_log(selected)}
        position = {id(r): i for i, r in enumerate(part)}
        for r in part:
            if id(r) in chosen:
                r["independence"] = log[r["scene_id"]]
                continue
            blockers = [o for o in selected if position[id(o)] < position[id(r)] and not admissible(r, [o], min_level)]
            why = "; ".join(f"{o['scene_id']} ({'+'.join(conflict_kinds(r, o))}; its status {o['_tentative']})" for o in blockers)
            r["_independence_conflict"] = why
    for r in rows:
        status, reason = r["_tentative"], r["_tentative_reason"]
        why = r.pop("_independence_conflict", None)
        if why is not None and status in ("counted", "awaiting_human_review"):
            status, reason = "independence_excluded", f"fails {min_level} against earlier selected scene(s): {why}"
        elif why is not None:
            reason += f"; also fails {min_level}: {why}"
        r["v2_status"], r["v2_status_reason"] = status, reason
        r["counted"] = status == "counted"
        del r["_tentative"], r["_tentative_reason"]


def assert_ledger(rows: Sequence[Mapping]) -> None:
    """Invariants: counted rows carry a human accept and a log; supply rows are never counted."""
    for r in rows:
        if r["counted"]:
            review = r["human_review"]
            if r["v2_status"] != "counted" or review is None or review["decision"] != "accept":
                raise AssertionError(f"{r['scene_id']}: counted without human accept")
            if r["independence"] is None or r["independence"]["level"] == "L0":
                raise AssertionError(f"{r['scene_id']}: counted without independence >= L1")
        elif r["v2_status"] == "counted":
            raise AssertionError(f"{r['scene_id']}: status counted but counted flag false")
        if r["dataset"] != "inD" and not r.get("batch_label") and (r["counted"] or r["v2_status"] != "not_run"):
            raise AssertionError(f"{r['scene_id']}: supply row must be not_run and uncounted")
        t = r["tiers"]
        if t["reactive_smart"] == "pass" and t["log_replay"] != "pass":
            raise AssertionError(f"{r['scene_id']}: reactive_smart pass without log_replay pass")
        if t["reactive_smart"] == "review_pending" and t["log_replay"] not in GATE_OK_TIERS:
            raise AssertionError(f"{r['scene_id']}: reactive_smart review_pending but log_replay {t['log_replay']}")


# --------------------------------------------------------------------------- rows

def _common(**kw) -> dict:
    row = {"protocol_version": PROTOCOL_VERSION, "independence": None, "human_review": None}
    row.update(kw)
    return row


def ind_rows(candidates: Sequence[Mapping], baseline_rows: Sequence[Mapping], rejudge: Mapping[str, tuple[Mapping, str]],
             ped_a: Mapping[str, Mapping], reviews: Mapping[str, Mapping],
             prospective: Sequence[dict] = ()) -> list[dict]:
    """Build the 200 retrospective inD rows in v1 order and run the status rules (independence last).

    ``prospective`` rows (``prospective_ind_rows``) come from v2 batch runs. One with the scene_id of a
    retrospective row replaces it in place (a v1 primary re-gated under v2, keeping its v1 fields);
    the others follow in the given order. Independence is then settled over the whole sequence.

    ``rejudge`` maps candidate_id to (admission_v2 document, its sha256); ``ped_a`` maps candidate_id to
    the dry-run row; ``reviews`` is the output of ``index_reviews``. Every primary must join to its
    baseline row by identity hash, with matching recording, frames and (where listed) arm.
    """
    base = {}
    for b in baseline_rows:
        if b["kind"] == "primary":
            if b["sha"] in base:
                raise ValueError(f"duplicate baseline primary {b['sha']}")
            base[b["sha"]] = b
    rows = []
    for c in sorted(candidates, key=lambda c: (c["batch_number"], c["queue_index"])):
        cid, sha = c["candidate_id"], c["source_window_identity_sha256"]
        b = base.get(sha)
        if b is None:
            raise ValueError(f"{cid}: no baseline row with identity {sha}")
        for ours, theirs in (("recording", "recording"), ("first_frame", "first_frame"), ("last_frame", "last_frame"), ("arm", "arm")):
            if c[ours] != b[theirs]:
                raise ValueError(f"{cid}: {ours} {c[ours]!r} != baseline {b[theirs]!r}")
        doc, doc_sha = rejudge[cid]
        if doc["source_window_identity_sha256"] != sha or doc["candidate_id"] != cid:
            raise ValueError(f"{cid}: re-judge file belongs to another candidate")
        pa = ped_a[cid]
        physical = pa.get("physical_v2_status", pa.get("v2_physical_status"))
        if physical not in ("rejected", "review", "clear"):
            raise ValueError(f"{cid}: physical v2 status {physical!r}")
        failing = (doc.get("tier_checks", {}).get("log_replay", {}).get("failing") or [])
        row = _common(
            scene_id=cid, dataset="inD", arm=c["arm"], family=c["analysis_family"], recording=c["recording"],
            location_or_site=c["location"], ego_track_id=b["ego_track_id"], first_frame=c["first_frame"],
            last_frame=c["last_frame"], interaction_actor_ids=[] if b["actor"] is None else [b["actor"]],
            moving_track_ids=list(b["moving_track_ids"]), identity_sha256=sha,
            identity_namespace="ind_german_200_v1:source_window_identity_sha256", retrospective=True,
            tiers={"log_replay": doc["tiers"]["log_replay"], "reactive_smart": doc["tiers"]["reactive_smart"]},
            physical_v2_status=physical, physical_blocking_reasons=list(pa.get("v2_blocking_reasons") or []),
            geometry_status="rejected" if c["source_structural_reasons"] else "pass",
            geometry_reasons=list(c["source_structural_reasons"]),
            log_replay_failing_checks=list(failing) if doc["tiers"]["log_replay"] == "fail" else [],
            v1_primary_status=c["primary_status"], v1_batch_number=c["batch_number"], v1_queue_index=c["queue_index"],
            rejudge_file=f"runs/session_2/rejudge/{cid}/admission_v2.json", rejudge_file_sha256=doc_sha,
            v2_status=None, v2_status_reason=None, counted=False,
        )
        row["human_review"] = dict(reviews[cid]) if cid in reviews else None
        rows.append(row)
    position = {r["scene_id"]: i for i, r in enumerate(rows)}
    seen = set()
    for p in prospective:
        sid = p["scene_id"]
        if sid in seen:
            raise ValueError(f"{sid}: two prospective rows for one scene")
        seen.add(sid)
        p = dict(p)
        p["human_review"] = dict(reviews[sid]) if sid in reviews else None
        if sid in position:
            old = rows[position[sid]]
            if old["identity_sha256"] != p["identity_sha256"]:
                raise ValueError(f"{sid}: prospective identity differs from the v1 row")
            for key in ("family", "v1_primary_status", "v1_batch_number", "v1_queue_index"):
                p[key] = old.get(key)
            p["supersedes_retrospective"] = {"v2_status_inputs": "retrospective re-judge", "rejudge_file": old.get("rejudge_file")}
            rows[position[sid]] = p
        else:
            rows.append(p)
    for row in rows:
        row["_tentative"], row["_tentative_reason"] = classify(row)
    apply_independence(rows)
    return rows


def prospective_ind_rows(results: Sequence[Mapping], label: str, ledger_sha256: str) -> list[dict]:
    """Ledger rows from a v2 batch runner ledger (``run_german_200_batch`` or ``run_levelx_v2_batch``),
    in queue order. The dataset and identity namespace come from the frozen row (inD when absent)."""
    out = []
    for r in sorted(results, key=lambda r: int(r["queue_index"])):
        f = r["frozen_row"]
        status = r.get("status")
        physical = (r.get("source_preflight") or {}).get("physical") or {}
        physical_status = physical.get("physical_v2_status") or "not_run"
        if status == "source_physical_rejection":
            physical_status = "rejected"
        log_tier = r.get("log_replay_tier") or "not_run"
        react_tier = r.get("reactive_smart_tier") or "not_run"
        failing = ((r.get("admission_v2") or {}).get("failing") or {}).get("log_replay") or []
        actor = f.get("actor")
        row = _common(
            scene_id=r["candidate_id"], dataset=f.get("dataset", "inD"), arm=f["arm"], family=f.get("family"),
            recording=int(f["recording"]),
            location_or_site=f.get("location"), ego_track_id=int(f["ego_track_id"]), first_frame=int(f["first_frame"]),
            last_frame=int(f["last_frame"]), interaction_actor_ids=[] if actor is None else [int(actor)],
            moving_track_ids=[int(t) for t in f.get("moving_track_ids", [])], identity_sha256=f["source_window_identity_sha256"],
            identity_namespace=f.get("identity_namespace", "ind_german_200_v1:source_window_identity_sha256"),
            retrospective=False,
            tiers={"log_replay": log_tier, "reactive_smart": react_tier},
            physical_v2_status=physical_status,
            physical_blocking_reasons=list(r.get("reasons") or []) if status == "source_physical_rejection" else [],
            geometry_status="rejected" if status == "source_geometry_rejection" else ("pass" if physical_status != "not_run" else "not_run"),
            geometry_reasons=list(r.get("reasons") or []) if status == "source_geometry_rejection" else [],
            log_replay_failing_checks=list(failing) if log_tier == "fail" else [],
            v1_primary_status=None, v1_batch_number=None, v1_queue_index=None,
            batch_label=label, batch_queue_index=int(r["queue_index"]), batch_status=status,
            batch_ledger_sha256=ledger_sha256, scene_root=r.get("root"),
            v2_status=None, v2_status_reason=None, counted=False,
        )
        out.append(row)
    return out


def _supply(**kw) -> dict:
    return _common(arm=None, retrospective=False, tiers={"log_replay": "not_run", "reactive_smart": "not_run"},
                   physical_v2_status="not_run", physical_blocking_reasons=[], geometry_status="not_run",
                   geometry_reasons=[], log_replay_failing_checks=[], v2_status="not_run", v2_status_reason="supply row, no gate evidence", counted=False, **kw)


def exid_rows(pool_rows: Iterable[Mapping]) -> list[dict]:
    return [_supply(
        scene_id=f"exiD:{p['candidate_id']}", dataset="exiD", family=p["task_family"], recording=p["recording"],
        location_or_site=p["site"], ego_track_id=p["ego_source_id"], first_frame=p["first_source_frame"],
        last_frame=p["last_source_frame"], interaction_actor_ids=list(p["designated_actor_ids"]),
        moving_track_ids=list(p["full_source_moving_context_track_ids"]), identity_sha256=p["source_window_raw_sha256"],
        identity_namespace=p["identity_namespace"], supply_role=None) for p in pool_rows]


def round_rows(primaries: Iterable[Mapping], reserves: Iterable[Mapping], namespace: str) -> list[dict]:
    out = []
    for role, group in (("primary_batch", primaries), ("independent_reserve", reserves)):
        for p in group:
            target = p.get("target_track_id")
            out.append(_supply(
                scene_id=f"rounD:{p['identity_sha256']}", dataset="rounD", family=p["family"], recording=p["recording"],
                location_or_site=p["site"], ego_track_id=p["ego_track_id"], first_frame=p["first_frame"],
                last_frame=p["last_frame"], interaction_actor_ids=[] if target is None else [target],
                moving_track_ids=list(p["full_source_context_track_ids"]), identity_sha256=p["identity_sha256"],
                identity_namespace=namespace, supply_role=role))
    return out


# --------------------------------------------------------------------------- queries

_BUILTINS = {n: getattr(builtins, n) for n in (
    "sum", "len", "min", "max", "sorted", "set", "list", "dict", "tuple", "any", "all", "round", "abs",
    "int", "float", "str", "bool", "zip", "enumerate", "range", "isinstance")}


def jsonable(value):
    if isinstance(value, Mapping):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [jsonable(v) for v in (sorted(value, key=repr) if isinstance(value, (set, frozenset)) else value)]
    if hasattr(value, "item"):  # numpy scalar
        return value.item()
    return value


def boot(values: Sequence[float], clusters: Sequence) -> dict | None:
    """Cluster bootstrap of the mean (B=2000, seed 20261202); None for an empty sample."""
    return cluster_bootstrap(values, clusters, B=2000, seed=20261202) if len(values) else None


def project(supply: float, rate: Mapping | None, accept: Mapping | None) -> dict | None:
    """Crude projection: supply x rate x accept, interval ends multiplied (not a proper joint interval)."""
    if rate is None or accept is None:
        return None
    return {"point": supply * rate["estimate"] * accept["estimate"],
            "low": supply * rate["ci_low"] * accept["ci_low"], "high": supply * rate["ci_high"] * accept["ci_high"]}


def select_l1(rows: Sequence[Mapping]) -> list:
    return select_independent(list(rows), min_level="L1")


def query_namespace(rows: Sequence[Mapping], extra: Mapping | None = None) -> dict:
    ns = {"__builtins__": _BUILTINS, "rows": list(rows), "Counter": Counter, "boot": boot, "project": project,
          "scene_log": scene_log, "select_l1": select_l1, "N": {}}
    ns.update(extra or {})
    return ns


def evaluate_queries(queries: Mapping[str, str], namespace: dict) -> dict:
    """Evaluate each query string over ``namespace`` in order; later queries see earlier values in ``N``.

    Returns ``{name: {"query": text, "value": json-able value}}``.
    """
    out = {}
    N = namespace.setdefault("N", {})
    for name, query in queries.items():
        if "__" in query:
            raise ValueError(f"query {name!r} uses a dunder name")
        value = jsonable(eval(query, namespace))  # noqa: S307 - our own queries over a restricted namespace
        N[name] = value
        out[name] = {"query": query, "value": value}
    return out


# Iñigo, 2026-12-03 (option A): rounD rows with a named interaction count as Interactive100;
# the site-0 control rows count toward neither arm. A future rounD Random100 uses a
# task-agnostic draw (as exiD), not these family-selected rows.
ROUND_ARM_RULE = "round_arm_rule_v1"
ROUND_INTERACTIVE_FAMILIES = ("mapped_entry", "mapped_exit", "mapped_circulation", "vru_crosswalk_transit_copresence")


def round_arm(family: str | None) -> str | None:
    return "Interactive100" if family in ROUND_INTERACTIVE_FAMILIES else None


def apply_levelx_prospective(rows: list[dict], prospective: Sequence[dict], reviews: Mapping[str, Mapping]) -> None:
    """Put v2 LevelX batch rows into ``rows`` (in place): a row with the scene_id of a supply row
    replaces it at its position, others are appended; then statuses and independence (L1, per
    dataset, over the prospective LevelX rows in that order) are settled for those rows only."""
    position = {r["scene_id"]: i for i, r in enumerate(rows)}
    placed = []
    for p in prospective:
        p = dict(p)
        if p["dataset"] == "rounD" and p.get("arm") is None:
            p["arm"], p["arm_rule"] = round_arm(p.get("family")), ROUND_ARM_RULE
        p["human_review"] = dict(reviews[p["scene_id"]]) if p["scene_id"] in reviews else None
        if p["scene_id"] in position:
            old = rows[position[p["scene_id"]]]
            if old.get("batch_label"):
                raise ValueError(f"{p['scene_id']}: two prospective rows for one scene")
            p["supersedes_supply_row"] = {"identity_sha256": old["identity_sha256"], "supply_role": old.get("supply_role")}
            p["supply_role"] = old.get("supply_role")
            rows[position[p["scene_id"]]] = p
        else:
            p["supply_role"] = None
            position[p["scene_id"]] = len(rows)
            rows.append(p)
        placed.append(p)
    for p in placed:
        p["_tentative"], p["_tentative_reason"] = classify(p)
    apply_independence(placed)
