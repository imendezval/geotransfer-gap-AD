#!/usr/bin/env python3
"""Extract W2a paired evidence from the accepted B2b/B3 artifacts.

This is a provenance check and join over existing evaluator samples and saved
trace states. It does not execute a simulator, model, or metric implementation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def evidence_path(repo: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else repo / path


def finite_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


def circular_degrees(a: float, b: float) -> float:
    d = (a - b + math.pi) % (2 * math.pi) - math.pi
    return abs(math.degrees(d))


def sustained_runs(samples: list[dict[str, Any]], field: str, threshold: float) -> list[dict[str, Any]]:
    """Return qualifying >=3-sample intervals, requiring consecutive 10 Hz keys."""
    values = [s for s in samples if s["step"] >= 11]
    qualifying: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for row in values:
        above = row[field] >= threshold
        consecutive = (
            current
            and row["step"] == current[-1]["step"] + 1
            and abs((row["time_s"] - current[-1]["time_s"]) - 0.1) <= 1e-8
        )
        if above:
            if not consecutive:
                if len(current) >= 3:
                    qualifying.append(current)
                current = []
            current.append(row)
        else:
            if len(current) >= 3:
                qualifying.append(current)
            current = []
    if len(current) >= 3:
        qualifying.append(current)
    return [
        {
            "onset_step": run[0]["step"],
            "onset_time_s": run[0]["time_s"],
            "last_qualifying_step": run[-1]["step"],
            "sample_count": len(run),
            "max_value": max(row[field] for row in run),
        }
        for run in qualifying
    ]


def exact_metrics(result: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    metrics = result.get("episode_metrics", {}).get("metrics", [])
    for m in metrics:
        if m.get("window") != "primary":
            continue
        if m.get("metric_id") in {
            "safety.footprint_clearance",
            "safety.ttc",
            "safety.near_miss_exposure",
            "safety.footprint_overlap",
        }:
            out[m["metric_id"]] = m
    return out


def metric_map_records(metric: dict[str, Any] | None, key: str) -> dict[tuple[int, float], Any]:
    if not metric:
        return {}
    values = metric.get("value") or {}
    seq = values.get(key)
    if not isinstance(seq, list):
        return {}
    return {(int(row["step"]), float(row["time_s"])): row for row in seq}


def clearance_pair(p: dict[str, Any] | None, s: dict[str, Any] | None, shared_keys: set[tuple[int, float]]) -> dict[str, Any]:
    pp = metric_map_records(p, "samples")
    ss = metric_map_records(s, "samples")
    rows = []
    for k in sorted(shared_keys & pp.keys() & ss.keys()):
        a, b = pp[k], ss[k]
        aa, bb = a.get("closest_actor") or {}, b.get("closest_actor") or {}
        same_actor = (aa.get("source_id"), aa.get("lifetime_generation")) == (
            bb.get("source_id"), bb.get("lifetime_generation")
        )
        if not same_actor or not (finite_num(a.get("clearance_m")) and finite_num(b.get("clearance_m"))):
            continue
        rows.append({
            "step": k[0], "time_s": k[1], "closest_actor": aa,
            "ppo_clearance_m": a["clearance_m"], "smart_clearance_m": b["clearance_m"],
            "ppo_coverage_complete": a.get("coverage_complete"),
            "smart_coverage_complete": b.get("coverage_complete"),
        })
    witness_rows = {}
    for role, field in (("ppo", "ppo_clearance_m"), ("smart", "smart_clearance_m")):
        row = min(rows, key=lambda r: r[field], default=None)
        witness_rows[role] = ({"step": row["step"], "time_s": row["time_s"], "closest_actor": row["closest_actor"],
                               "clearance_m": row[field], "coverage_complete": row[role + "_coverage_complete"]}
                              if row else None)
    return {
        "status": "valid" if rows else "unavailable_no_exact_same_closest_actor_samples",
        "sample_count": len(rows),
        "minimum_shared_clearance_witness": witness_rows,
        "ppo_mean_m": mean(r["ppo_clearance_m"] for r in rows) if rows else None,
        "smart_mean_m": mean(r["smart_clearance_m"] for r in rows) if rows else None,
        "min_of_existing_per_frame_minima_ppo_m": min((r["ppo_clearance_m"] for r in rows), default=None),
        "min_of_existing_per_frame_minima_smart_m": min((r["smart_clearance_m"] for r in rows), default=None),
        "interpretation": "Intersection of existing per-frame minimum-clearance rows only when the evaluator identifies the same closest source actor and lifetime; not a new clearance computation.",
    }


def ttc_pair(p: dict[str, Any] | None, s: dict[str, Any] | None, shared_keys: set[tuple[int, float]]) -> dict[str, Any]:
    psteps = metric_map_records(p, "pair_samples")
    ssteps = metric_map_records(s, "pair_samples")
    joined_count = 0
    interps: Counter[str] = Counter()
    finite_count: Counter[str] = Counter()
    finite: dict[str, tuple[float, dict[str, Any]] | None] = {"ppo": None, "smart": None}
    for k in sorted(shared_keys & psteps.keys() & ssteps.keys()):
        def pairs(row: dict[str, Any]) -> dict[tuple[int, int], dict[str, Any]]:
            return {
                (int(q.get("actor", {}).get("source_id", -1)), int(q.get("actor", {}).get("lifetime_generation", -1))): q
                for q in row.get("actor_pairs", [])
            }
        pa, sa = pairs(psteps[k]), pairs(ssteps[k])
        for ident in sorted(pa.keys() & sa.keys()):
            pv = (pa[ident].get("horizons") or {}).get("5.0") or {}
            sv = (sa[ident].get("horizons") or {}).get("5.0") or {}
            joined_count += 1
            for role, value in (("ppo", pv), ("smart", sv)):
                interps[role + ":" + str(value.get("interpretation", "missing"))] += 1
                if finite_num(value.get("ttc_s")):
                    finite_count[role] += 1
                    candidate = (float(value["ttc_s"]), {"step": k[0], "time_s": k[1], "actor_source_id": ident[0],
                                                          "actor_lifetime_generation": ident[1], "ttc_s": float(value["ttc_s"]),
                                                          "interpretation": value.get("interpretation")})
                    if finite[role] is None or candidate[0] < finite[role][0]:
                        finite[role] = candidate
    return {
        "status": "valid" if joined_count else "unavailable_no_exact_same_actor_pair_samples",
        "same_actor_pair_samples": joined_count,
        "finite_ttc_counts_and_minimum_witness": {role: {"finite_sample_count": finite_count[role],
                                                        "minimum": finite[role][1] if finite[role] else None}
                                                  for role in ("ppo", "smart")},
        "interpretation_counts": dict(sorted(interps.items())),
        "interpretation": "Existing 5 s fixed-heading/constant-world-velocity evaluator records intersected by exact step/time and actor source ID/lifetime; projected TTC is a threat metric, not an observed collision.",
    }


def get_ego_state(trace: dict[str, Any], source_id: int, binary_index: int, expected_gen: int, step: int, time_s: float) -> dict[str, Any]:
    matches = []
    for frame in trace["frames"]:
        if int(frame.get("step", -1)) != step:
            continue
        state = frame.get("state") or {}
        if abs(float(state.get("time_s", float("nan"))) - time_s) > 1e-8:
            continue
        assignment = [a for a in frame.get("actors", [])
                      if a.get("role") == "ego" and a.get("source_id") == source_id
                      and a.get("binary_index") == binary_index]
        if len(assignment) != 1 or assignment[0].get("lifetime_generation") != expected_gen:
            continue
        for actor in state.get("actors", []):
            if actor.get("id") == source_id and actor.get("binary_index") == binary_index and actor.get("present") is True:
                if all(finite_num(actor.get(k)) for k in ("x", "y", "heading")):
                    matches.append({"x": float(actor["x"]), "y": float(actor["y"]), "heading": float(actor["heading"])})
    if len(matches) != 1:
        raise ValueError(f"expected one identity/time-bound ego pose at {source_id}/{binary_index}/{step}/{time_s}, got {len(matches)}")
    return matches[0]


def build_pair(scene: str, campaign_by: dict[tuple[str, str], dict[str, Any]],
               b3_by: dict[tuple[str, str], dict[str, Any]], verified: dict[tuple[str, str], dict[str, Any]],
               repo: Path, goal_by: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    entries: dict[str, dict[str, Any]] = {}
    sources = []
    for role in ("ppo", "smart"):
        c = campaign_by[(scene, role)]
        r = b3_by[(scene, role)]
        v = verified[(scene, role)]
        trace_path = repo / v["trace_path"]
        result_path = repo / v["evaluation_result_path"]
        capture_path = evidence_path(repo, v["capture_path"])
        event_path = evidence_path(repo, v["evaluation_events_path"])
        attempt_path = evidence_path(repo, c["attempt_record"])
        for path, expected, key in (
            (trace_path, v["hashes"]["trace"], "trace"),
            (capture_path, v["hashes"]["capture"], "capture"),
            (result_path, v["hashes"]["evaluation_result"], "evaluation_result"),
            (event_path, v["hashes"]["evaluation_events"], "evaluation_events"),
            (attempt_path, v["hashes"]["attempt"], "attempt"),
        ):
            if sha256(path) != expected:
                raise ValueError(f"{key} input hash changed for {scene}/{role}: {path}")
        if r.get("trace_sha256") != v["hashes"]["trace"]:
            raise ValueError(f"B3 trace binding changed for {scene}/{role}")
        result = read_json(result_path)
        trace = read_json(trace_path)
        identity = c["manifest_identity"]
        ego_id = int(identity["ego_source_id"])
        ego_bin = int(identity["ego_binary_index"])
        matched = result["episode_metrics"]["secondary_metrics"]["reference_deviation"]["matched_samples"]
        sample_map: dict[tuple[int, float], dict[str, Any]] = {}
        for m in matched:
            step, time_s = int(m["step"]), float(m["time_s"])
            if not 10 <= step <= 85:
                continue
            gen = int(m["predicted_lifetime_generation"])
            if int(m["reference_lifetime_generation"]) != gen:
                continue
            pose = get_ego_state(trace, ego_id, ego_bin, gen, step, time_s)
            sample_map[(step, time_s)] = {**pose, "step": step, "time_s": time_s, "error_m": float(m["error_m"]),
                                          "lifetime_generation": gen}
        if len(sample_map) != len([m for m in matched if 10 <= int(m["step"]) <= 85 and int(m["predicted_lifetime_generation"]) == int(m["reference_lifetime_generation"])]):
            raise ValueError(f"unmatched evaluator sample/trace state for {scene}/{role}")
        task = result["episode_metrics"]["task"]
        metrics = exact_metrics(result)
        # B4's independently saved, source-goal-bound last-pose distance is reused as-is.
        goal = goal_by[(scene, role)]
        if goal["trace_sha256"] != v["hashes"]["trace"] or goal["evaluation_result_sha256"] != v["hashes"]["evaluation_result"]:
            raise ValueError(f"B4 last-pose evidence hash mismatch for {scene}/{role}")
        entries[role] = {
            "campaign_identity": identity,
            "trace_path": v["trace_path"], "trace_sha256": v["hashes"]["trace"],
            "capture_path": v["capture_path"], "capture_sha256": v["hashes"]["capture"],
            "evaluation_result_path": v["evaluation_result_path"], "evaluation_result_sha256": v["hashes"]["evaluation_result"],
            "evaluation_events_path": v["evaluation_events_path"], "evaluation_events_sha256": v["hashes"]["evaluation_events"],
            "attempt_path": str(attempt_path), "attempt_sha256": v["hashes"]["attempt"],
            "matched_samples": sample_map,
            "original": {
                "ade": r.get("reference_deviation", {}).get("ade"),
                "fde": r.get("reference_deviation", {}).get("fde"),
                "source_reference_coverage": r.get("reference_deviation", {}).get("coverage"),
                "terminal": r.get("terminal"), "task_outcome": r.get("task_outcome"),
                "bounded_completion": r.get("bounded_completion"), "task_completion_basis": r.get("task_completion_basis"),
                "native_goal_event": r.get("native_goal_event"), "goal_visibility": r.get("goal_visibility"),
                "last_valid_pose_goal_distance_b4": goal,
                "route_context": r.get("route_context"), "route_progress_primary": r.get("route_progress_primary"),
                "map_context": r.get("map_context"), "map_identity": r.get("map_identity"),
                "native_collision_primary": r.get("native_collision_primary"),
                "native_offroad_primary": r.get("native_offroad_primary"),
                "footprint_clearance_primary": r.get("footprint_clearance_primary"),
                "ttc_primary": r.get("ttc_primary"), "near_miss_exposure_primary": r.get("near_miss_exposure_primary"),
                "events": r.get("events"), "interaction_summary": r.get("interaction_summary"),
                "driving_outcome": r.get("driving_outcome"), "observed_distance_primary": r.get("observed_distance_primary"),
                "stationary_duration_primary": r.get("stationary_duration_primary"),
                "goal_distance_status": r.get("goal_distance_status"),
                "raw_bounded_task_completion": task.get("bounded_task_completion"),
                "raw_planner_goal_visibility": task.get("planner_goal_visibility"),
                "raw_route_progress": task.get("route_progress"),
                "raw_interactions": result["episode_metrics"].get("interactions"),
                "metric_statuses": {k: {"status": v.get("status"), "reason": v.get("reason"),
                                         "eligible_samples": v.get("eligible_samples"),
                                         "eligible_duration_s": v.get("eligible_duration_s")}
                                    for k, v in metrics.items()},
            },
        }
        sources.append(identity)

    a, b = entries["ppo"]["matched_samples"], entries["smart"]["matched_samples"]
    common = sorted(a.keys() & b.keys())
    samples = []
    for step, time_s in common:
        p, s = a[(step, time_s)], b[(step, time_s)]
        if p["lifetime_generation"] != s["lifetime_generation"]:
            raise ValueError(f"paired lifetime mismatch {scene} step {step}")
        samples.append({
            "step": step, "time_s": time_s, "source_lifetime_generation": p["lifetime_generation"],
            "ppo": {"x": p["x"], "y": p["y"], "heading_rad": p["heading"], "source_error_m": p["error_m"]},
            "smart": {"x": s["x"], "y": s["y"], "heading_rad": s["heading"], "source_error_m": s["error_m"]},
            "pair_position_separation_m": math.hypot(p["x"] - s["x"], p["y"] - s["y"]),
            "pair_heading_difference_deg": circular_degrees(p["heading"], s["heading"]),
        })
    shared_keys = {(r["step"], r["time_s"]) for r in samples}
    if len(common) < 1:
        raise ValueError(f"no common source support in {scene}")
    for role in ("ppo", "smart"):
        entries[role]["original"].pop("raw_interactions", None)
        entries[role]["original"]["common_source_ade"] = {
            "status": "valid", "value_m": mean(r[role]["source_error_m"] for r in samples),
            "sample_count": len(samples), "support_first_step": samples[0]["step"],
            "support_last_step": samples[-1]["step"],
            "method": "mean of already computed B3 per-observation reference_deviation.error_m over exact SMART/PPO source-valid timestamp/lifetime intersection",
        }
    # Matched safety values are joins over existing evaluator per-sample records.
    pm = exact_metrics(read_json(repo / entries["ppo"]["evaluation_result_path"]))
    sm = exact_metrics(read_json(repo / entries["smart"]["evaluation_result_path"]))
    pair_safety = {
        "footprint_clearance": clearance_pair(pm.get("safety.footprint_clearance"), sm.get("safety.footprint_clearance"), shared_keys),
        "ttc_5s": ttc_pair(pm.get("safety.ttc"), sm.get("safety.ttc"), shared_keys),
        "near_miss": {
            "status": "original_episode_only",
            "reason": "Saved threshold-duration fields are episode aggregates and do not expose actor/time rows for exact paired exposure; both original statuses/support remain in each controller record.",
        },
    }
    for role in ("ppo", "smart"):
        entries[role].pop("matched_samples", None)
    source_identity = sources[0]
    source_types = source_identity.get("interaction_types", [])
    detailed_family = source_types[0] if source_types else "control"
    if detailed_family.startswith("pedestrian_crossing"):
        family = "pedestrian_crossing"
    elif detailed_family.startswith("cyclist_crossing"):
        family = "cyclist_crossing"
    elif detailed_family.startswith("lead_vehicle"):
        family = "following"
    else:
        family = "control"
    position_onsets = sustained_runs(samples, "pair_position_separation_m", 2.0)
    heading_onsets = sustained_runs(samples, "pair_heading_difference_deg", 15.0)
    return {
        "scene_id": scene, "source_ego_id": source_identity["ego_source_id"],
        "recording": source_identity["recording"], "location": source_identity["location"],
        "source_split": source_identity["source_split"], "family": family,
        "source_interaction_types": source_types,
        "source_detailed_interaction_type": detailed_family,
        "source_interaction_actor_ids": source_identity.get("interaction_actor_ids", []),
        "source_window": {k: source_identity[k] for k in ("first_source_frame", "last_source_frame", "source_json", "source_json_sha256", "binary_sha256_expected")},
        "paired_support": {
            "count": len(samples), "first_step": samples[0]["step"], "first_time_s": samples[0]["time_s"],
            "last_step": samples[-1]["step"], "last_time_s": samples[-1]["time_s"],
            "span_s": round(samples[-1]["time_s"] - samples[0]["time_s"], 9),
            "source_window_steps": [10, 85], "source_period_s": 0.1,
            "key_rule": "step + exact stored time_s + same evaluator source lifetime generation + pinned source ID/binary slot present finite trace pose for both",
        },
        "position_divergence_2m_three_samples": {
            "criterion": "SMART-PPO centre separation >=2.0 m for 3 consecutive exact 10 Hz common samples, onset at first; evaluated from step 11 (after first policy transition 10->11). Descriptive, not a failure/safety label.",
            "onsets": position_onsets,
        },
        "heading_divergence_15deg_three_samples": {
            "criterion": "wrapped absolute SMART-PPO heading difference >=15 degrees for 3 consecutive exact 10 Hz common samples, onset at first; evaluated from step 11. Descriptive, not a validated control/safety threshold.",
            "onsets": heading_onsets,
        },
        "paired_trajectory_summary": {
            "mean_position_separation_m": mean(r["pair_position_separation_m"] for r in samples),
            "max_position_separation_m": max(r["pair_position_separation_m"] for r in samples),
            "mean_heading_difference_deg": mean(r["pair_heading_difference_deg"] for r in samples),
            "max_heading_difference_deg": max(r["pair_heading_difference_deg"] for r in samples),
            "ppo_common_source_ade_m": entries["ppo"]["original"]["common_source_ade"]["value_m"],
            "smart_common_source_ade_m": entries["smart"]["original"]["common_source_ade"]["value_m"],
        },
        "pair_common_safety": pair_safety,
        "controllers": entries,
        "paired_samples": samples,
    }


def summarize(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    by_family: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_recording: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    by_location: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for p in pairs:
        by_family[p["family"]].append(p)
        by_recording[(p["location"], p["recording"])].append(p)
        by_location[p["location"]].append(p)
    fam = {}
    for family, rows in sorted(by_family.items()):
        one = {"scene_count": len(rows)}
        for controller in ("ppo", "smart"):
            originals = [r["controllers"][controller]["original"] for r in rows]
            completed = sum(bool(o["native_goal_event"].get("observed")) for o in originals)
            collisions = sum(int((o.get("native_collision_primary") or {}).get("value", {}).get("observed_onset_count", 0) or 0) > 0 for o in originals)
            offroads = sum(int((o.get("native_offroad_primary") or {}).get("value", {}).get("observed_onset_count", 0) or 0) > 0 for o in originals)
            terminals = Counter((o.get("terminal") or {}).get("cause", "unknown") for o in originals)
            common_ades = [o["common_source_ade"]["value_m"] for o in originals if o.get("common_source_ade", {}).get("status") == "valid"]
            cells = [o.get("interaction_summary") or [] for o in originals]
            realization = Counter(x[0].get("actual_realization", "unavailable") if x else "not_recorded" for x in cells)
            outcomes = Counter(x[0].get("interaction_outcome", "unavailable") if x else "not_recorded" for x in cells)
            one[controller] = {
                "denominator_scenes": len(rows), "native_goal_counter_positive": completed,
                "native_collision_scene_count": collisions, "native_offroad_scene_count": offroads,
                "terminal_causes": dict(sorted(terminals.items())),
                "common_source_ade_mean_m_scene_weighted_descriptive": mean(common_ades) if common_ades else None,
                "encounter_realization_counts": dict(sorted(realization.items())),
                "interaction_outcome_counts": dict(sorted(outcomes.items())),
            }
        fam[family] = one
    recordings = []
    for (location, recording), rows in sorted(by_recording.items()):
        recordings.append({"location": location, "recording": recording,
                           "scene_count": len(rows), "scenes": [r["scene_id"] for r in rows],
                           "families": dict(sorted(Counter(r["family"] for r in rows).items())),
                           "controller_completion": {c: sum(bool(r["controllers"][c]["original"]["native_goal_event"].get("observed")) for r in rows) for c in ("ppo", "smart")}})
    locations = [{"location": loc, "scene_count": len(rows), "recording_count": len({r["recording"] for r in rows}),
                  "scenes": [r["scene_id"] for r in rows]} for loc, rows in sorted(by_location.items())]
    return {"family_summary": fam, "recording_clusters": recordings, "location_summary": locations,
            "recording_cluster_count": len(recordings), "location_count": len(locations)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--protocol", type=Path, required=True)
    ap.add_argument("--input-manifest", type=Path, required=True)
    args = ap.parse_args()
    repo = args.repo.resolve()
    protocol_path = args.protocol.resolve()
    input_manifest_path = args.input_manifest.resolve()
    protocol = read_json(protocol_path)
    im = read_json(input_manifest_path)
    b2_index_path = repo / "runs/german_200_overnight/planner_diagnostics/campaign_b2b/campaign_index.json"
    counter_review_path = repo / "runs/german_200_overnight/planner_diagnostics/campaign_b2b/campaign_index_reviewed.json"
    b3_json_path = repo / "runs/german_200_overnight/planner_diagnostics/evaluations_b3/per_cell_b3.json"
    b3_receipt_path = repo / "runs/german_200_overnight/planner_diagnostics/evaluations_b3/evaluation_receipt_b3.json"
    family_path = repo / "runs/german_200_overnight/planner_diagnostics/evaluations_b3/family_coverage_b3.json"
    last_pose_path = repo / "runs/german_200_overnight/planner_diagnostics/evaluations_b3/last_pose_goal_distance_b4.json"
    for k, path in (("source_campaign_index_sha256", b2_index_path),
                    ("source_corrected_counter_receipt_sha256", counter_review_path),
                    ("source_b3_per_cell_manifest_sha256", b3_json_path),
                    ("source_b3_evaluation_receipt_sha256", b3_receipt_path)):
        if sha256(path) != im[k]:
            raise ValueError(f"accepted evidence input hash changed: {path}")
    if sha256(family_path) != "046450a70f2c395cd79ec5d0795007f22367d860b29bbcd9d6a9ad94b50ad6bc":
        raise ValueError(f"accepted B3 family coverage hash changed: {family_path}")
    if sha256(last_pose_path) != "345d77befd3bbaa2723f913f474583575f0aba55b785a404410bd53756000b76":
        raise ValueError(f"accepted B4 last-pose receipt hash changed: {last_pose_path}")
    campaign = read_json(b2_index_path)
    per_cell = read_json(b3_json_path)["records"]
    verified = {(r["scene_id"], r["controller"]): r for r in im["rows"] if r["controller"] in ("ppo", "smart")}
    campaign_by = {(c["scene"], c["ego_controller"]): c for c in campaign["cells"] if c["ego_controller"] in ("ppo", "smart")}
    b3_by = {(r["scene_id"], r["ego_controller"]): r for r in per_cell if r["ego_controller"] in ("ppo", "smart")}
    goal = read_json(last_pose_path)
    goal_by = {(r["scene_id"], r["ego_controller"]): r for r in goal["rows"] if r["ego_controller"] in ("ppo", "smart")}
    if len(verified) != 32 or len(campaign_by) != 32 or len(b3_by) != 32 or len(goal_by) != 32:
        raise ValueError("expected exact 16 x PPO/SMART accepted cell joins")
    scenes = sorted({scene for scene, _ in b3_by})
    pairs = [build_pair(s, campaign_by, b3_by, verified, repo, goal_by) for s in scenes]
    out = {
        "schema_version": 1,
        "purpose": "W2a paired source/observed exposure extraction from accepted B2b traces and B3 evaluator outputs; no native/model/metric engine executed.",
        "base_commit": protocol["analysis_base_commit"],
        "protocol_sha256": sha256(protocol_path),
        "accepted_input_manifest_sha256": sha256(input_manifest_path),
        "input_hashes": {
            "campaign_index": sha256(b2_index_path), "corrected_counter_receipt": sha256(counter_review_path),
            "b3_evaluation_receipt": sha256(b3_receipt_path), "b3_per_cell_json": sha256(b3_json_path),
            "b3_family_coverage": sha256(family_path), "b4_last_pose_goal_distance": sha256(last_pose_path),
        },
        "cells": {"source_scenes": len(scenes), "paired_scenes": len(pairs), "accepted_controller_cells": 32,
                  "controllers": ["ppo", "smart"], "all_source_rows_hash_verified": True,
                  "recording_clusters": "counted from B2b source manifest identities; not independent episode units"},
        **summarize(pairs),
        "pairs": pairs,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(args.output), "sha256": sha256(args.output), "pairs": len(pairs),
                      "recording_clusters": out["recording_cluster_count"], "locations": out["location_count"],
                      "family_counts": {k: v["scene_count"] for k, v in out["family_summary"].items()},
                      "paired_support_counts": dict(sorted(Counter(str(p['paired_support']['count']) for p in pairs).items()))}, sort_keys=True))


if __name__ == "__main__":
    main()
