#!/usr/bin/env python3
"""Build the v2 scene ledger and tally numbers (read-only on every input).

    GEOTRANSFER_PROJECT=<repo> PYTHONPATH=src python tools/build_ledger_v2.py [--out-dir runs/session_3]

Writes ``ledger_v2.jsonl`` and ``tally_v2.json`` to ``--out-dir`` (default ``runs/session_3``; the
Session 2 snapshot in ``runs/session_2`` is kept). Prospective inD rows come from every v2 batch
ledger ``runs/ind_v2_batches/*/batch_ledger.json`` (or the ``--batch-ledger`` files given), in
name order. Re-run it as human reviews arrive in ``configs/reviews_human_v1/``; the tally records
each review file's SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from geotransfer_gap.corpus import ledger_v2 as L

ARMS = ("Interactive100", "Random100")
AUTO_OK = ("counted", "awaiting_human_review", "human_rejected", "independence_excluded")
LITERAL_OK = ("counted", "awaiting_human_review")

INPUTS = {
    "primary_index": "runs/german_200_overnight/v1_final/primary_candidate_index.json",
    "rejudge_summary": "runs/session_2/rejudge/summary.json",
    "ped_a_rows": "runs/session_2/ped_a_dryrun/rows.jsonl",
    "ped_a_summary": "runs/session_2/ped_a_dryrun/summary.json",
    "independence_baseline_rows": "runs/session_2/independence_supply_baseline_rows.json",
    "independence_supply": "runs/session_2/independence_supply.json",
    "exid_pool": "runs/session_1/exid_v6/candidate_pool.json",
    "round_batches": "runs/geographic_failure_multidataset/round_batch/source_scan_001/primary_batches.json",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    data = path.read_bytes()
    return json.loads(data), sha256_bytes(data)


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_reviews(root: Path, identities: dict):
    files = []
    for path in sorted((root / "configs" / "reviews_human_v1").glob("*.json")):
        data = path.read_bytes()  # one read: the hash and the parsed content are the same bytes
        try:
            doc = json.loads(data)
        except ValueError:
            doc = None
        files.append((str(path.relative_to(root)), sha256_bytes(data), doc))
    reviews, ignored = L.index_reviews(files, identities)
    return reviews, ignored, [(f, s) for f, s, _ in files]


def queries() -> dict:
    q = {}
    inD = "r['dataset']=='inD'"
    for a in ARMS:
        arm = f"{inD} and r['arm']=='{a}'"
        q[f"counted.retrospective.{a}"] = f"sum(r['counted'] and r['arm']=='{a}' and r['retrospective'] for r in rows)"
        q[f"counted.prospective.{a}"] = f"sum(r['counted'] and r['arm']=='{a}' and not r['retrospective'] for r in rows)"
        q[f"gap.{a}"] = f"100 - sum(r['counted'] and r['arm']=='{a}' for r in rows)"
        q[f"status.inD.{a}"] = f"dict(Counter(r['v2_status'] for r in rows if {arm}))"
        q[f"reactive_smart_pass.inD.{a}"] = f"sum(r['tiers']['reactive_smart']=='pass' for r in rows if {arm})"
        q[f"tiers.log_replay.inD.{a}"] = f"dict(Counter(r['tiers']['log_replay'] for r in rows if {arm}))"
        q[f"reasons.physical.inD.{a}"] = (f"dict(Counter(x for r in rows if {arm} and r['v2_status']=='rejected_physical' "
                                           "for x in r['physical_blocking_reasons']))")
        q[f"reasons.geometry.inD.{a}"] = (f"dict(Counter(x for r in rows if {arm} and r['v2_status']=='rejected_geometry' "
                                           "for x in r['geometry_reasons']))")
        q[f"reasons.log_replay_failing_checks.inD.{a}"] = (f"dict(Counter(x for r in rows if {arm} and "
                                                            "r['v2_status']=='rejected_log_replay' for x in r['log_replay_failing_checks']))")
    for d in ("exiD", "rounD"):
        q[f"status.{d}"] = f"dict(Counter(r['v2_status'] for r in rows if r['dataset']=='{d}'))"
        q[f"status.{d}.prospective_by_arm"] = (f"{{str(a): dict(Counter(r['v2_status'] for r in rows if r['dataset']=='{d}' "
                                               f"and r.get('batch_label') and str(r['arm'])==a)) for a in sorted({{str(r['arm']) for r in rows "
                                               f"if r['dataset']=='{d}' and r.get('batch_label')}})}}")
    q["rows.by_dataset"] = "dict(Counter(r['dataset'] for r in rows))"
    q["independence.counted_corpus_levels"] = "dict(Counter(e['level'] for e in scene_log([r for r in rows if r['counted']])))"
    q["independence.counted_plus_awaiting_levels"] = ("dict(Counter(e['level'] for e in scene_log([r for r in rows if "
                                                      "r['v2_status'] in ('counted','awaiting_human_review')])))")
    q["independence.selected_pool_levels_in_ledger"] = ("dict(Counter(r['independence']['level'] for r in rows "
                                                         "if r['independence'] is not None))")
    sets = {"all": inD, **{a: f"{inD} and r['arm']=='{a}'" for a in ARMS}}
    for name, f in sets.items():
        q[f"rate_a.log_replay_ok_among_gated.{name}"] = (
            f"boot([int(r['tiers']['log_replay'] in ('pass','review_pending')) for r in rows if {f} and r['tiers']['log_replay']!='not_run'], "
            f"[r['recording'] for r in rows if {f} and r['tiers']['log_replay']!='not_run'])")
        q[f"rate_b.human_accept_among_reviewed.{name}"] = (
            f"boot([int(r['human_review']['decision']=='accept') for r in rows if {f} and r['human_review'] is not None], "
            f"[r['recording'] for r in rows if {f} and r['human_review'] is not None])")
        q[f"rate_c.countable_if_accepted.{name}"] = (
            f"boot([int(r['v2_status'] in {AUTO_OK}) for r in rows if {f}], [r['recording'] for r in rows if {f}])")
        q[f"rate_c_literal.counted_or_awaiting.{name}"] = (
            f"boot([int(r['v2_status'] in {LITERAL_OK}) for r in rows if {f}], [r['recording'] for r in rows if {f}])")
        q[f"rate_d.v1_technical_pass_or_review_blocked.{name}"] = (
            f"boot([int(r['v1_primary_status'] in ('awaiting_human_review','review_blocked')) for r in rows if {f}], "
            f"[r['recording'] for r in rows if {f}])")
    for a in ARMS:
        q[f"supply.inD.L1_net_of_reservations.{a}"] = f"SUPPLY['L1_with_222_reservations'][{a!r}]"
        q[f"supply.inD.L1_literal_minus_100_used.{a}"] = f"SUPPLY['L1_with_222_reservations'][{a!r}] - 100"
    q["supply.exiD.pool_total"] = "sum(r['dataset']=='exiD' for r in rows)"
    q["supply.exiD.pool_by_family"] = "dict(Counter(r['family'] for r in rows if r['dataset']=='exiD'))"
    q["supply.exiD.L1_selectable_in_pool_order"] = "len(select_l1([r for r in rows if r['dataset']=='exiD']))"
    q["supply.exiD.L1_selectable_by_family"] = "dict(Counter(r['family'] for r in select_l1([r for r in rows if r['dataset']=='exiD'])))"
    q["supply.rounD.total"] = "sum(r['dataset']=='rounD' for r in rows)"
    q["supply.rounD.primaries_by_family"] = ("dict(Counter(r['family'] for r in rows if r['dataset']=='rounD' "
                                             "and r['supply_role']=='primary_batch'))")
    q["supply.rounD.reserves_by_family"] = ("dict(Counter(r['family'] for r in rows if r['dataset']=='rounD' "
                                            "and r['supply_role']=='independent_reserve'))")
    q["supply.rounD.L1_selectable_in_ledger_order"] = "len(select_l1([r for r in rows if r['dataset']=='rounD']))"
    for a in ARMS:
        q[f"projection.inD.{a}"] = (f"project(N['supply.inD.L1_net_of_reservations.{a}'], "
                                     f"N['rate_c.countable_if_accepted.{a}'], N['rate_b.human_accept_among_reviewed.{a}'])")
        q[f"projection.inD_literal.{a}"] = (f"project(N['supply.inD.L1_literal_minus_100_used.{a}'], "
                                             f"N['rate_c.countable_if_accepted.{a}'], N['rate_b.human_accept_among_reviewed.{a}'])")
    q["projection.exiD_assumed_pooled_inD_rates"] = (
        "project(N['supply.exiD.L1_selectable_in_pool_order'], N['rate_c.countable_if_accepted.all'], "
        "N['rate_b.human_accept_among_reviewed.all'])")
    q["projection.rounD_assumed_pooled_inD_rates"] = (
        "project(N['supply.rounD.total'], N['rate_c.countable_if_accepted.all'], N['rate_b.human_accept_among_reviewed.all'])")
    return q


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", default=os.environ.get("GEOTRANSFER_PROJECT"), help="repo root (default $GEOTRANSFER_PROJECT)")
    ap.add_argument("--out-dir", default="runs/session_3", help="output folder relative to the repo root")
    ap.add_argument("--batch-ledger", action="append", type=Path, help="v2 batch ledger(s); default all under runs/ind_v2_batches/")
    args = ap.parse_args(argv)
    if not args.project:
        ap.error("set --project or GEOTRANSFER_PROJECT")
    root = Path(args.project).resolve()
    out_dir = root / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    batch_paths = args.batch_ledger or (sorted((root / "runs" / "ind_v2_batches").glob("*/batch_ledger.json"))
                                        + sorted((root / "runs" / "levelx_v2_batches").glob("*/batch_ledger.json")))

    docs, shas = {}, {}
    for key, rel in INPUTS.items():
        path = root / rel
        shas[rel] = sha256_bytes(path.read_bytes())
        if rel.endswith(".jsonl"):
            docs[key] = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        else:
            docs[key] = json.loads(path.read_bytes())
    candidates = docs["primary_index"]["candidates"]
    if len(candidates) != 200:
        raise SystemExit(f"expected 200 primaries, got {len(candidates)}")
    rejudge = {}
    for c in candidates:
        path = root / "runs" / "session_2" / "rejudge" / c["candidate_id"] / "admission_v2.json"
        data = path.read_bytes()
        rejudge[c["candidate_id"]] = (json.loads(data), sha256_bytes(data))
    ped_a = {r["candidate_id"]: r for r in docs["ped_a_rows"]}
    identities = {c["candidate_id"]: c["source_window_identity_sha256"] for c in candidates}
    prospective, levelx_prospective, batches = [], [], {}
    for path in batch_paths:
        data = Path(path).read_bytes()
        ledger = json.loads(data)
        rel = str(Path(path).resolve().relative_to(root))
        batches[rel] = {"sha256": sha256_bytes(data), "results": len(ledger["results"]), "protocol": ledger.get("protocol")}
        if ledger.get("protocol") not in ("german_ind_batch_admission_v2", "levelx_batch_admission_v2"):
            raise SystemExit(f"{rel}: not a v2 batch ledger ({ledger.get('protocol')!r})")
        for row in L.prospective_ind_rows(ledger["results"], Path(path).parent.name, batches[rel]["sha256"]):
            if identities.setdefault(row["scene_id"], row["identity_sha256"]) != row["identity_sha256"]:
                raise SystemExit(f"{row['scene_id']}: identity differs between inputs")
            (prospective if row["dataset"] == "inD" else levelx_prospective).append(row)
    reviews, ignored, review_files = load_reviews(root, identities)

    rows = L.ind_rows(candidates, docs["independence_baseline_rows"]["rows"], rejudge, ped_a, reviews, prospective)
    rows += L.exid_rows(docs["exid_pool"]["rows"])
    rb = docs["round_batches"]
    rows += L.round_rows(rb["primaries"], rb["independent_reserve_order"], rb["selection"]["namespace"])
    L.apply_levelx_prospective(rows, levelx_prospective, reviews)
    L.assert_ledger(rows)

    ledger_path = out_dir / "ledger_v2.jsonl"
    write_atomic(ledger_path, "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows))

    supply = docs["independence_supply"]["counts"]["with_222_reservations"]["L1"]["by_arm"]
    ns = L.query_namespace(rows, {"SUPPLY": {"L1_with_222_reservations": supply}})
    numbers = L.evaluate_queries(queries(), ns)

    tally = {
        "schema": "geotransfer_ledger_tally_v2",
        "protocol_version": "v2",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "batch_ledgers": batches,
        "ledger": {"path": str(ledger_path.relative_to(root)), "rows": len(rows),
                   "sha256": sha256_bytes(ledger_path.read_bytes())},
        "input_sha256": shas,
        "review_files_sha256": {f: s for f, s in review_files},
        "reviews_used": [{"file": v["file"], "sha256": v["sha256"], "decision": v["decision"]} for v in reviews.values()],
        "reviews_ignored": ignored,
        "notes": [
            "retrospective rows are v1 primaries re-judged under v2 from saved evidence; prospective rows come from v2 batch "
            "runs (runs/ind_v2_batches/). A v1 primary re-gated in a v2 batch is one prospective row that replaces its "
            "retrospective row in place (field supersedes_retrospective).",
            "rate_c: end-to-end 'countable if accepted' = automated gates allow counting = status counted, "
            "awaiting_human_review, human_rejected or independence_excluded; rate_c_literal restricts to counted or awaiting "
            "and drops human_rejected rows as reviews arrive.",
            "supply.inD.L1_net_of_reservations: independence_supply.json counted L1 scenes with the 222 reservations "
            "(including the 200 primaries) pre-selected, so the 200 are already excluded; *_literal_minus_100_used subtracts 100 per arm again.",
            "projection: supply x rate_c x rate_b with the bootstrap interval ends multiplied; crude, not a joint interval. "
            "exiD and rounD have no gate evidence yet: applying the pooled inD yield and accept rate is an assumption.",
            "exiD L1 selection runs in candidate_pool.json row order; rounD rows are 24 primaries then 48 reserves in file order.",
            "inD independence pool: counted, awaiting_human_review and gate_not_run rows in v1 order (batch_number, queue_index); "
            "awaiting rows hold their slot until a review rejects them, so independence_excluded can change as reviews arrive.",
        ],
        "numbers": numbers,
    }
    write_atomic(out_dir / "tally_v2.json", json.dumps(tally, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"ledger rows {len(rows)}; reviews used {len(reviews)}, ignored {len(ignored)}; "
          f"counted {sum(r['counted'] for r in rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
