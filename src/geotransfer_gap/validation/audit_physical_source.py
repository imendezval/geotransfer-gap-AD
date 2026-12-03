"""Audit source-scale actor boxes against Lanelet2 boundaries and each other."""

from geotransfer_gap.maps import lanelet as map_geometry
from geotransfer_gap.config import PROJECT_ROOT, settings, project_path, tool_path
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from geotransfer_gap.validation.audit_parked_contacts import segment_hits_box
from geotransfer_gap.scene_source import scene_glob
from geotransfer_gap import scene_source


def corners(obj, t):
    pos = obj["position"][t]
    c, s = (math.cos(obj["heading"][t]), math.sin(obj["heading"][t]))
    return [
        (
            pos["x"] + a * obj["length"] / 2 * c - b * obj["width"] / 2 * s,
            pos["y"] + a * obj["length"] / 2 * s + b * obj["width"] / 2 * c,
        )
        for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1))
    ]


def boxes_overlap(a, b, t):
    ac, bc = (corners(a, t), corners(b, t))
    for poly in (ac, bc):
        for u, v in zip(poly, poly[1:] + poly[:1]):
            axis = (v[1] - u[1], u[0] - v[0])
            ap = [x * axis[0] + y * axis[1] for x, y in ac]
            bp = [x * axis[0] + y * axis[1] for x, y in bc]
            if max(ap) < min(bp) or max(bp) < min(ap):
                return False
    return True


def overlap_penetration_m(a, b, t):
    """Smallest translation that separates two overlapping source rectangles."""
    ac, bc = (corners(a, t), corners(b, t))
    penetration = float("inf")
    for poly in (ac, bc):
        for u, v in zip(poly, poly[1:] + poly[:1]):
            axis = (v[1] - u[1], u[0] - v[0])
            norm = math.hypot(*axis)
            ap = [x * axis[0] + y * axis[1] for x, y in ac]
            bp = [x * axis[0] + y * axis[1] for x, y in bc]
            penetration = min(
                penetration, (min(max(ap), max(bp)) - max(min(ap), min(bp))) / norm
            )
    return max(0.0, penetration)


def polygon_gap(a, b):
    """Minimum oriented-box separation; zero for contact or overlap."""
    for poly in (a, b):
        for u, v in zip(poly, poly[1:] + poly[:1]):
            axis = (v[1] - u[1], u[0] - v[0])
            ap = [x * axis[0] + y * axis[1] for x, y in a]
            bp = [x * axis[0] + y * axis[1] for x, y in b]
            if max(ap) < min(bp) or max(bp) < min(ap):
                break
        else:
            continue
        break
    else:
        return 0.0
    best = float("inf")
    for points, poly in ((a, b), (b, a)):
        for point in points:
            for u, v in zip(poly, poly[1:] + poly[:1]):
                dx, dy = (v[0] - u[0], v[1] - u[1])
                denom = dx * dx + dy * dy
                fraction = (
                    max(
                        0.0,
                        min(
                            1.0,
                            ((point[0] - u[0]) * dx + (point[1] - u[1]) * dy) / denom,
                        ),
                    )
                    if denom
                    else 0.0
                )
                best = min(
                    best, math.dist(point, (u[0] + fraction * dx, u[1] + fraction * dy))
                )
    return best


# --- Protocol v2: "pedestrian option A" -------------------------------------
# Decision (Inigo): "Keep the 0.6 m pedestrian box in the simulator. The physical
# audit judges an imputed-box contact by the pedestrian's centre point: centre
# outside the car is logged only; centre inside the car and >= 3 m from ego goes
# to human review; within 3 m of ego is still rejected."
# v2 only reclassifies overlap pairs in which an actor has an imputed box
# (`dimension_imputed`); everything else keeps its v1 outcome. v2 never admits
# a row: "clear" still needs the technical gate and human review.

EGO_GAP_REVIEW_MIN_M = 3.0


def point_box_distance(point, obj, t):
    """Distance from a point to the oriented box of `obj` at step t (0.0 if inside)."""
    pos = obj["position"][t]
    c, s = (math.cos(obj["heading"][t]), math.sin(obj["heading"][t]))
    dx, dy = (point[0] - pos["x"], point[1] - pos["y"])
    lx, ly = (dx * c + dy * s, -dx * s + dy * c)
    return math.hypot(
        max(abs(lx) - obj["length"] / 2, 0.0), max(abs(ly) - obj["width"] / 2, 0.0)
    )


def overlap_steps(a, b):
    """Steps at which two source boxes overlap (same SAT test as the v1 audit)."""
    return [
        t
        for t in range(len(a["valid"]))
        if a["valid"][t] and b["valid"][t] and boxes_overlap(a, b, t)
    ]


def classify_overlap_pair_v2(a, b, detail):
    """Classify one overlap pair from its scene objects and its v1 detail record."""
    imputed = [bool(a.get("dimension_imputed")), bool(b.get("dimension_imputed"))]
    gap = detail.get("minimum_ego_box_gap_m")
    inside, closest = (set(), None)
    steps = overlap_steps(a, b) if any(imputed) else []
    for obj, other, flag in ((a, b, imputed[0]), (b, a, imputed[1])):
        if not flag:
            continue
        for t in steps:
            pos = obj["position"][t]
            dist = point_box_distance((pos["x"], pos["y"]), other, t)
            if dist == 0.0:
                inside.add(t)
            if closest is None or dist < closest[1]:
                closest = (t, dist)
    if detail.get("reviewable_annotation_overlap"):
        cls, blocks, review = ("v1_reviewable", False, True)
    elif not any(imputed):
        cls, blocks, review = ("v1_rule", True, False)
    elif gap is None:
        cls, blocks, review = ("v1_rule_gap_none", True, False)
    elif gap < EGO_GAP_REVIEW_MIN_M:
        cls, blocks, review = ("rejected_near_ego", True, False)
    elif inside:
        cls, blocks, review = ("review_imputed_vru", False, True)
    else:
        cls, blocks, review = ("imputed_box_contact", False, False)
    return {
        "class": cls,
        "track_ids": [a["id"], b["id"]],
        "dimension_imputed": imputed,
        "types": [a["type"], b["type"]],
        "minimum_ego_box_gap_m": gap,
        "centre_inside_steps": sorted(inside),
        "closest_centre_step": closest[0] if closest else None,
        "closest_centre_distance_m": closest[1] if closest else None,
        "blocks": blocks,
        "needs_review": review,
    }


def physical_v2_report(objects, v1_report, ego_id):
    """Row-level v2 physical verdict from scene objects and the v1 audit report."""
    by_id = {str(obj["id"]): obj for obj in objects}
    pairs = {}
    for pair_id, detail in v1_report.get("source_box_actor_overlap_details", {}).items():
        a_id, b_id = detail["track_ids"]
        pairs[pair_id] = classify_overlap_pair_v2(
            by_id[str(a_id)], by_id[str(b_id)], detail
        )
    reasons = []
    if str(ego_id) in v1_report.get("source_box_boundary_contacts", {}):
        reasons.append("source_ego_box_boundary_contact")
    blocking = {p["class"] for p in pairs.values() if p["blocks"]}
    if blocking & {"v1_rule", "v1_rule_gap_none"}:
        reasons.append("unreviewable_source_box_overlap")
    if "rejected_near_ego" in blocking:
        reasons.append("rejected_near_ego")
    if reasons:
        status = "rejected"
    elif any(p["needs_review"] for p in pairs.values()):
        status = "review"
    else:
        status = "clear"
    return {
        "protocol_version": "v2",
        "physical_v2_status": status,
        "blocking_reasons": reasons,
        "ego_track_id": str(ego_id),
        "pair_classes": dict(Counter(p["class"] for p in pairs.values())),
        "pairs": pairs,
    }


def audit(root, protocol="v1", v2_output=None):
    testing = root / "testing"
    validation = json.loads((testing / "validation.json").read_text())
    scene = json.loads(next(scene_glob(testing)).read_text())
    recording = validation["recording"]
    meta = scene_source.recording_meta(validation)
    osm_path, _ = scene_source.map_paths(validation, meta)
    osm = ET.parse(osm_path).getroot()
    nodes = map_geometry.project_nodes(
        osm, float(meta["xUtmOrigin"]), float(meta["yUtmOrigin"])
    )
    ways = {}
    for way in osm.findall("way"):
        tags = {tag.get("k"): tag.get("v") for tag in way.findall("tag")}
        if tags.get("type") not in ("road_border", "curbstone"):
            continue
        coords = [nodes[int(n.get("ref"))] for n in way.findall("nd")]
        ways[int(way.get("id"))] = {"tags": tags, "coords": coords}
    emitted = {road["id"] for road in scene["roads"] if road["type"] == "road_edge"}
    contacts = defaultdict(list)
    for obj in scene["objects"]:
        if obj["type"] != "vehicle":
            continue
        for t, valid in enumerate(obj["valid"]):
            if not valid:
                continue
            pos = obj["position"][t]
            center = (pos["x"], pos["y"])
            for wid in emitted:
                way = ways[wid]
                pts = way["coords"]
                if (
                    not pts
                    or min((x for x, _ in pts)) > center[0] + obj["length"]
                    or max((x for x, _ in pts)) < center[0] - obj["length"]
                ):
                    continue
                if any(
                    (
                        segment_hits_box(
                            a, b, center, obj["heading"][t], obj["length"], obj["width"]
                        )
                        for a, b in zip(pts, pts[1:])
                    )
                ):
                    contacts[str(obj["id"])].append(
                        {
                            "step": t,
                            "edge_id": wid,
                            "type": way["tags"].get("type"),
                            "subtype": way["tags"].get("subtype"),
                        }
                    )
    overlaps = defaultdict(list)
    objects = scene["objects"]
    for i, a in enumerate(objects):
        for b in objects[i + 1 :]:
            if a["type"] != "vehicle" and b["type"] != "vehicle":
                continue
            for t in range(len(a["valid"])):
                if not a["valid"][t] or not b["valid"][t]:
                    continue
                pa, pb = (a["position"][t], b["position"][t])
                if (
                    math.dist((pa["x"], pa["y"]), (pb["x"], pb["y"]))
                    > (
                        math.hypot(a["length"], a["width"])
                        + math.hypot(b["length"], b["width"])
                    )
                    / 2
                ):
                    continue
                if boxes_overlap(a, b, t):
                    overlaps[f"{a['id']}-{b['id']}"].append(t)
    pixel_scale_m = map_geometry.background_pixel_scale(meta)
    overlap_details = {}
    ego = objects[0]
    for pair_id, steps in overlaps.items():
        a_id, b_id = map(int, pair_id.split("-"))
        a = next((obj for obj in objects if obj["id"] == a_id))
        b = next((obj for obj in objects if obj["id"] == b_id))
        ego_gaps = [
            min((polygon_gap(corners(ego, t), corners(obj, t)) for obj in (a, b)))
            for t in range(len(ego["valid"]))
            if ego["valid"][t] and a["valid"][t] and b["valid"][t]
        ]
        stationary = all(
            (
                obj["source_window_path_length_m"] <= 0.5
                and obj["source_window_max_speed_mps"] <= 0.1
                and obj["mark_as_expert"]
                for obj in (a, b)
            )
        )
        depth = max((overlap_penetration_m(a, b, t) for t in steps))
        gap = min(ego_gaps) if ego_gaps else None
        overlap_details[pair_id] = {
            "track_ids": [a_id, b_id],
            "maximum_penetration_m": depth,
            "minimum_ego_box_gap_m": gap,
            "both_stationary_expert": stationary,
            "source_paths_m": [
                a["source_window_path_length_m"],
                b["source_window_path_length_m"],
            ],
            "source_max_speeds_mps": [
                a["source_window_max_speed_mps"],
                b["source_window_max_speed_mps"],
            ],
            "reviewable_annotation_overlap": bool(
                stationary
                and depth <= 3 * pixel_scale_m
                and (gap is not None)
                and (gap >= 3.0)
            ),
        }
    report = {
        "schema_version": 2,
        "binary_sha256": hashlib.sha256(
            (testing / "map_000000.bin").read_bytes()
        ).hexdigest(),
        "lanelet_source_sha256": hashlib.sha256(osm_path.read_bytes()).hexdigest(),
        "collision_scale": 1.0,
        "source_background_pixel_scale_m": pixel_scale_m,
        "stationary_overlap_tolerance_m": 3 * pixel_scale_m,
        "emitted_boundary_types": dict(
            Counter(
                (
                    f"{ways[wid]['tags'].get('type')}:{ways[wid]['tags'].get('subtype')}"
                    for wid in emitted
                )
            )
        ),
        "source_box_boundary_contacts": {
            k: {"count": len(v), "first": v[:10]} for k, v in contacts.items()
        },
        "source_box_actor_overlaps": {
            k: {"count": len(v), "first_steps": v[:10]} for k, v in overlaps.items()
        },
        "source_box_actor_overlap_details": overlap_details,
    }
    (testing / "physical_source_audit.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))
    if protocol == "v2":
        ego_id = validation.get("ego_track", validation.get("ego_track_id"))
        v2 = physical_v2_report(objects, report, ego_id)
        out = v2_output or testing / "physical_source_audit_v2.json"
        Path(out).write_text(json.dumps(v2, indent=2) + "\n")
        print(json.dumps(v2, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--protocol", choices=("v1", "v2"), default="v1")
    ap.add_argument("--v2-output", type=Path, default=None)
    args = ap.parse_args()
    audit(args.root.resolve(), args.protocol, args.v2_output)
