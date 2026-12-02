"""Read-only dry run of the physical-audit v2 ("pedestrian option A") rule over German-200 v1 evidence.

Reads each v1 primary's scene JSON, validation.json and saved physical_source_audit.json,
applies the v2 classification in memory and writes only summary.json / rows.jsonl under
<project>/runs/session_2/ped_a_dryrun/.
"""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from geotransfer_gap.config import PROJECT_ROOT
from geotransfer_gap.validation.audit_physical_source import (
    overlap_steps,
    physical_v2_report,
    point_box_distance,
)

INDEX = "runs/german_200_overnight/v1_final/primary_candidate_index.json"
OUT = "runs/session_2/ped_a_dryrun"


def v1_reasons(audit, ego_id):
    """The v1 batch-runner physical reasons (run_german_200_batch.py), on a saved audit."""
    reasons = []
    if ego_id in audit.get("source_box_boundary_contacts", {}):
        reasons.append("source_ego_box_boundary_contact")
    if any(
        not d.get("reviewable_annotation_overlap")
        for d in audit.get("source_box_actor_overlap_details", {}).values()
    ):
        reasons.append("unreviewable_source_box_overlap")
    return reasons


def v1_status(reasons, audit):
    if reasons:
        return "rejected"
    details = audit.get("source_box_actor_overlap_details", {}).values()
    return "review" if any(d.get("reviewable_annotation_overlap") for d in details) else "clear"


def vru_centre_inside(by_id, detail):
    """For a VRU-vehicle pair: does the VRU centre lie inside the vehicle box at an overlap step?"""
    a, b = (by_id[str(i)] for i in detail["track_ids"])
    if {a["type"] == "vehicle", b["type"] == "vehicle"} != {True, False}:
        return None
    vru, car = (b, a) if a["type"] == "vehicle" else (a, b)
    inside = any(
        point_box_distance((vru["position"][t]["x"], vru["position"][t]["y"]), car, t) == 0.0
        for t in overlap_steps(a, b)
    )
    return vru, inside


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", type=Path, default=Path(os.environ.get("GEOTRANSFER_PROJECT", PROJECT_ROOT)))
    project = ap.parse_args().project.resolve()
    out_dir = project / OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    candidates = json.loads((project / INDEX).read_text())["candidates"]

    rows, mismatches, count_mismatches, pair_stats = [], [], [], Counter()
    for cand in candidates:
        testing = Path(cand["output_root"]) / "testing"
        audit_path = testing / "physical_source_audit.json"
        if not audit_path.is_file():
            continue
        scene = json.loads(next(testing.glob("ind_*.json")).read_text())
        audit = json.loads(audit_path.read_text())
        validation = json.loads((testing / "validation.json").read_text())
        ego_id = str(validation.get("ego_track", validation.get("ego_track_id")))
        by_id = {str(o["id"]): o for o in scene["objects"]}

        reasons = v1_reasons(audit, ego_id)
        if reasons != cand["source_physical_reasons"]:
            mismatches.append(cand["candidate_id"])
        v2 = physical_v2_report(scene["objects"], audit, ego_id)
        for pid, rec in v2["pairs"].items():
            if any(rec["dimension_imputed"]) and len(
                overlap_steps(*(by_id[str(i)] for i in rec["track_ids"]))
            ) != audit["source_box_actor_overlaps"][pid]["count"]:
                count_mismatches.append((cand["candidate_id"], pid))

        details = audit.get("source_box_actor_overlap_details", {})
        blockers = {pid: p for pid, p in v2["pairs"].items() if not details[pid]["reviewable_annotation_overlap"]}
        ego_contact = "source_ego_box_boundary_contact" in reasons
        only_imputed_ped = (
            bool(blockers)
            and not ego_contact
            and all(
                any(f and t == "pedestrian" for f, t in zip(p["dimension_imputed"], p["types"]))
                for p in blockers.values()
            )
        )
        before, after = v1_status(reasons, audit), v2["physical_v2_status"]
        # Ped A may only relax imputed-VRU pairs, and only to review/clear.
        if before != "rejected":
            assert after == before, (cand["candidate_id"], before, after)
        elif after != "rejected":
            ok = {"imputed_box_contact"} if after == "clear" else {"imputed_box_contact", "review_imputed_vru"}
            assert not ego_contact and all(p["class"] in ok for p in blockers.values()), cand["candidate_id"]
        for pid, detail in details.items():
            hit = vru_centre_inside(by_id, detail)
            if hit and not detail["reviewable_annotation_overlap"]:
                vru, inside = hit
                pair_stats[(cand["primary_status"] == "source_physical_rejection", bool(vru.get("dimension_imputed")), inside)] += 1
        rows.append({
            "candidate_id": cand["candidate_id"],
            "primary_status": cand["primary_status"],
            "v1_reasons": reasons,
            "v1_physical_status": before,
            "v2_physical_status": after,
            "v2_blocking_reasons": v2["blocking_reasons"],
            "pair_classes": v2["pair_classes"],
            "only_v1_blocker_imputed_pedestrian": only_imputed_ped,
            "rejected_to_clear": before == "rejected" and after == "clear",
        })

    def where(subset):
        return dict(Counter(r["v2_physical_status"] for r in subset))

    p77 = [r for r in rows if r["primary_status"] == "source_physical_rejection"]
    ped19 = [r for r in p77 if r["only_v1_blocker_imputed_pedestrian"]]
    still = [r for r in p77 if r["v2_physical_status"] == "rejected"]
    pair_total = lambda in77: {  # noqa: E731
        "pairs": sum(v for (s, _, _), v in pair_stats.items() if s or not in77),
        "centre_inside": sum(v for (s, _, i), v in pair_stats.items() if i and (s or not in77)),
        "imputed_pairs": sum(v for (s, imp, _), v in pair_stats.items() if imp and (s or not in77)),
        "imputed_centre_inside": sum(v for (s, imp, i), v in pair_stats.items() if imp and i and (s or not in77)),
    }
    summary = {
        "rows": len(rows),
        "v1_reason_mismatches": mismatches,
        "overlap_count_mismatches": count_mismatches,
        "v1_to_v2_by_primary_status": {
            status: dict(Counter(f'{r["v1_physical_status"]}->{r["v2_physical_status"]}' for r in rows if r["primary_status"] == status))
            for status in sorted({r["primary_status"] for r in rows})
        },
        "source_physical_rejection_77": {
            "n": len(p77),
            "v2_status": where(p77),
            "still_rejected_reasons": dict(Counter("+".join(r["v2_blocking_reasons"]) for r in still)),
            "rejected_to_clear": sum(r["rejected_to_clear"] for r in p77),
        },
        "only_blocker_imputed_pedestrian": {"n": len(ped19), "v2_status": where(ped19)},
        "vru_vehicle_pairs_not_v1_reviewable": {
            "in_77_rows": pair_total(True),
            "all_200_rows": pair_total(False),
        },
        "gap_none_pairs": {
            "pairs": sum(r["pair_classes"].get("v1_rule_gap_none", 0) for r in rows),
            "rows": sum(1 for r in rows if r["pair_classes"].get("v1_rule_gap_none")),
            "rows_in_77": sum(1 for r in p77 if r["pair_classes"].get("v1_rule_gap_none")),
        },
        "rejected_to_clear_total": sum(r["rejected_to_clear"] for r in rows),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out_dir / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
