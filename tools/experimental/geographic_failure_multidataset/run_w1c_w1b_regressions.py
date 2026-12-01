#!/usr/bin/env python3
"""Recheck the two frozen W1b German windows with the approved W1c gate."""

from __future__ import annotations

import csv
import argparse
import hashlib
import importlib.util
import json
import math
import os
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import lanelet2
import numpy as np
from shapely.geometry import Point, Polygon

from geotransfer_gap.corpus.matching_w1c import (
    control_disposition,
    screen_control_lead,
    screen_control_map,
)
from geotransfer_gap.maps import lanelet as lanelet_geometry
from geotransfer_gap.sources.ind import interpolate_actor


PROTOCOL_SHA256 = "5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c"
W1B_HELPER_SHA256 = "617fef3efe530e2d450e6c99ee20027ac9ab8fbfe21068203092768def8ac607"
PAIR_SPECS = [
    {"scenario_id": "d62d57e3dbb6015d", "recording": 6, "ego": 378, "first": 26465, "last": 26690},
    {"scenario_id": "6a2cefc24625c08b", "recording": 5, "ego": 155, "first": 13011, "last": 13236},
]
EXPECTED = {
    "d62d57e3dbb6015d": {
        "regulatory_relation_ids": {1171},
        "crosswalk_steps": {1140: list(range(50, 55)), 1158: [84, 85]},
        "lead_steps": {377: 64, 376: 47},
    },
    "6a2cefc24625c08b": {
        "regulatory_relation_ids": {1173, 1171},
        "crosswalk_steps": {1140: list(range(47, 52))},
        "lead_steps": {},
    },
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def worktree_root() -> Path:
    return Path(__file__).resolve().parents[3]


def workspace_root() -> Path:
    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=worktree_root(),
        text=True,
    ).strip()
    return Path(common).resolve().parent


def load_old_audit(workspace: Path, output: Path) -> dict[str, Any]:
    helper = workspace / "runs/geographic_failure_multidataset/us_source_gate/audit_w1b_pairs.py"
    if sha(helper) != W1B_HELPER_SHA256:
        raise SystemExit("Pinned W1b German extraction helper changed")
    spec = importlib.util.spec_from_file_location("pinned_w1b_audit", helper)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load pinned W1b helper: {helper}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = workspace
    module.W1A = workspace / "runs/geographic_failure_multidataset/us_common_support"
    module.OUT = output
    module.main()
    return json.loads((output / "w1b_source_gate.json").read_text())


def tags(element: ET.Element) -> dict[str, str]:
    return {item.get("k", ""): item.get("v", "") for item in element.findall("tag")}


def wrap(a: float, b: float) -> float:
    return abs((float(a) - float(b) + math.pi) % (2 * math.pi) - math.pi)


def state_box(state: dict[str, Any]) -> Polygon:
    x, y, heading = float(state["x"]), float(state["y"]), float(state["heading"])
    half_length = float(state["length"]) / 2
    half_width = float(state["width"]) / 2
    cosine, sine = math.cos(heading), math.sin(heading)
    return Polygon(
        [
            (
                x + longitudinal * cosine - lateral * sine,
                y + longitudinal * sine + lateral * cosine,
            )
            for longitudinal, lateral in (
                (-half_length, -half_width),
                (half_length, -half_width),
                (half_length, half_width),
                (-half_length, half_width),
            )
        ]
    )


def lane_polygons(
    osm: ET.Element,
    lanes: dict[int, dict[str, Any]],
    origin_x: float,
    origin_y: float,
) -> tuple[dict[int, Polygon], dict[int, dict[str, Any]]]:
    nodes = lanelet_geometry.project_nodes(osm, origin_x, origin_y)
    polygons = {}
    for lane_id, lane in lanes.items():
        points = [nodes[node_id] for node_id in lane["left_nodes"]]
        points += [nodes[node_id] for node_id in reversed(lane["right_nodes"])]
        polygon = Polygon(points)
        polygons[int(lane_id)] = polygon if polygon.is_valid else polygon.buffer(0)
    return polygons, nodes


def nearest_centerline_lane(
    position: tuple[float, float],
    heading: float,
    lanes: dict[int, dict[str, Any]],
    polygons: dict[int, Polygon],
) -> int | None:
    point = Point(position)
    candidates = [
        lane_id
        for lane_id, polygon in polygons.items()
        if polygon.buffer(1e-5).covers(point)
    ]
    if not candidates:
        return None
    scored = []
    for lane_id in candidates:
        coords = lanes[lane_id]["coords"]
        best = (math.inf, math.inf)
        for a, b in zip(coords, coords[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            size2 = dx * dx + dy * dy
            if size2 == 0:
                continue
            t = max(0.0, min(1.0, ((position[0] - a[0]) * dx + (position[1] - a[1]) * dy) / size2))
            distance = math.hypot(position[0] - a[0] - t * dx, position[1] - a[1] - t * dy)
            lane_heading = math.atan2(dy, dx)
            score = (wrap(heading, lane_heading), distance)
            if score < best:
                best = score
        scored.append((best[0], best[1], lane_id))
    scored.sort()
    if not scored or scored[0][0] > math.radians(35.0):
        return None
    if len(scored) > 1 and scored[1][:2] == scored[0][:2]:
        return None
    return int(scored[0][2])


def contiguous_source_chunks(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    ordered = sorted(rows, key=lambda row: int(row["frame"]))
    chunks: list[list[dict[str, Any]]] = []
    for row in ordered:
        frame = int(row["frame"])
        if not chunks or frame != int(chunks[-1][-1]["frame"]) + 1:
            chunks.append([row])
        else:
            chunks[-1].append(row)
    return chunks


def source_actors(
    spec: dict[str, int],
    source: Path,
    lanes: dict[int, dict[str, Any]],
    polygons: dict[int, Polygon],
) -> dict[int, dict[str, Any]]:
    rec = int(spec["recording"])
    first, last = int(spec["first"]), int(spec["last"])
    meta_path = source / f"data/{rec:02d}_tracksMeta.csv"
    tracks_path = source / f"data/{rec:02d}_tracks.csv"
    metadata = {
        int(row["trackId"]): row
        for row in csv.DictReader(meta_path.open(newline=""))
    }
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in csv.DictReader(tracks_path.open(newline="")):
        frame = int(row["frame"])
        if first <= frame <= last:
            grouped[int(row["trackId"])].append(row)
    sample_frames = first + np.arange(91, dtype=float) * 2.5
    result: dict[int, dict[str, Any]] = {}
    for actor_id, rows in grouped.items():
        actor_meta = metadata.get(actor_id)
        if actor_meta is None:
            continue
        pieces = []
        for chunk in contiguous_source_chunks(rows):
            if len(chunk) >= 2:
                part = interpolate_actor(None, sample_frames, actor_id, chunk, actor_meta)
                if part is not None:
                    pieces.append(part)
        if not pieces:
            continue
        base = pieces[0]
        valid = [0] * 91
        for part in pieces:
            for step, is_valid in enumerate(part["valid"]):
                if is_valid:
                    if valid[step]:
                        raise ValueError(f"Overlapping source chunks for actor {actor_id} step {step}")
                    valid[step] = 1
                    base["position"][step] = part["position"][step]
                    base["velocity"][step] = part["velocity"][step]
                    base["heading"][step] = part["heading"][step]
        base["valid"] = valid
        lane_ids: dict[int, int | None] = {}
        states: dict[int, dict[str, Any]] = {}
        for step in range(10, 86):
            if not valid[step]:
                continue
            point = base["position"][step]
            heading = float(base["heading"][step])
            lane_id = nearest_centerline_lane((float(point["x"]), float(point["y"])), heading, lanes, polygons)
            lane_ids[step] = lane_id
            velocity = base["velocity"][step]
            states[step] = {
                "x": float(point["x"]),
                "y": float(point["y"]),
                "heading": heading,
                "vx": float(velocity["x"]),
                "vy": float(velocity["y"]),
                "length": float(base["length"]),
                "width": float(base["width"]),
                "dimension_supported": not bool(base["dimension_imputed"]),
                "lane_id": lane_id,
            }
        base["lane_ids_10_85"] = lane_ids
        base["states_10_85"] = states
        result[actor_id] = base
    return result


def map_context(
    spec: dict[str, int],
    source_actors_by_id: dict[int, dict[str, Any]],
    osm: ET.Element,
    lanes: dict[int, dict[str, Any]],
    polygons: dict[int, Polygon],
    native_map: Any,
    routing: Any,
) -> dict[str, Any]:
    ego_id = int(spec["ego"])
    ego = source_actors_by_id[ego_id]
    ego_states = ego["states_10_85"]
    ego_lane_by_step = {step: state["lane_id"] for step, state in ego_states.items()}
    ego_center_lane_ids = {int(x) for x in ego_lane_by_step.values() if x is not None}
    ego_boxes = {step: state_box(state) for step, state in ego_states.items()}
    route_occupied_lane_ids = set(ego_center_lane_ids)
    for step, box in ego_boxes.items():
        route_occupied_lane_ids.update(
            lane_id
            for lane_id, polygon in polygons.items()
            if polygon.intersects(box)
        )

    ways = {
        int(way.get("id")): {
            "nodes": [int(node.get("ref")) for node in way.findall("nd")],
            "tags": tags(way),
        }
        for way in osm.findall("way")
    }
    crosswalks = []
    for relation in osm.findall("relation"):
        relation_tags = tags(relation)
        if relation_tags.get("type") != "lanelet" or relation_tags.get("subtype") != "crosswalk":
            continue
        members = {
            member.get("role"): int(member.get("ref"))
            for member in relation.findall("member")
            if member.get("type") == "way"
        }
        if not all(role in members and members[role] in ways for role in ("left", "right")):
            continue
        # Map coordinates are in the same recording-local frame as actor states.
        node_positions = lanelet_geometry.project_nodes(
            osm,
            float(next(csv.DictReader((Path(os.environ["GEOTRANSFER_SOURCE"]) / f"data/{int(spec['recording']):02d}_recordingMeta.csv").open(newline="")))["xUtmOrigin"]),
            float(next(csv.DictReader((Path(os.environ["GEOTRANSFER_SOURCE"]) / f"data/{int(spec['recording']):02d}_recordingMeta.csv").open(newline="")))["yUtmOrigin"]),
        )
        points = [node_positions[node] for node in ways[members["left"]]["nodes"]]
        points += [node_positions[node] for node in reversed(ways[members["right"]]["nodes"])]
        polygon = Polygon(points)
        polygon = polygon if polygon.is_valid else polygon.buffer(0)
        intersecting = [step for step, box in ego_boxes.items() if polygon.intersects(box)]
        if intersecting:
            crosswalks.append({"id": int(relation.get("id")), "ego_box_intersection_steps": intersecting})

    regs = []
    roles_by_lane: dict[int, set[str]] = defaultdict(set)
    for relation in osm.findall("relation"):
        relation_tags = tags(relation)
        if relation_tags.get("type") != "regulatory_element":
            continue
        members = []
        for member in relation.findall("member"):
            if member.get("type") != "relation":
                continue
            lane_id = int(member.get("ref"))
            role = member.get("role", "")
            roles_by_lane[lane_id].add(role)
            members.append({"lanelet_id": lane_id, "role": role})
        route_members = [row for row in members if row["lanelet_id"] in route_occupied_lane_ids]
        if route_members:
            regs.append({"id": int(relation.get("id")), "tags": relation_tags, "route_members": route_members})
    role_conflict = any(
        {"yield", "right_of_way"}.issubset(roles)
        for lane_id, roles in roles_by_lane.items()
        if lane_id in route_occupied_lane_ids
    )
    conflicts = set()
    for lane_id in route_occupied_lane_ids:
        try:
            conflicts.update(
                int(other.id)
                for other in routing.conflicting(native_map.laneletLayer[int(lane_id)])
            )
        except Exception:
            continue
    rule_member_lane_ids = {
        int(member["lanelet_id"])
        for relation in regs
        for member in relation["route_members"]
    }
    potential_conflict = bool(conflicts - rule_member_lane_ids) and not regs
    evidence = {
        "coverage_complete": len(ego_states) == 76 and all(
            ego_lane_by_step.get(step) is not None for step in range(10, 86)
        ),
        "crosswalk_ego_box_intersection_steps": sorted(
            {step for row in crosswalks for step in row["ego_box_intersection_steps"]}
        ),
        "route_linked_regulatory_relations": regs,
        "regulatory_role_conflict": role_conflict,
        "potential_conflict_without_resolved_control": potential_conflict,
    }
    return {
        "evidence": evidence,
        "screen": screen_control_map(evidence),
        "crosswalks": crosswalks,
        "route_occupied_lanelet_ids": sorted(route_occupied_lane_ids),
        "ego_center_lanelet_by_step": {str(k): v for k, v in sorted(ego_lane_by_step.items())},
        "regulatory_relations": regs,
        "regulatory_roles_by_occupied_lanelet": {
            str(lane_id): sorted(roles_by_lane[lane_id])
            for lane_id in sorted(route_occupied_lane_ids)
            if lane_id in roles_by_lane
        },
        "conflicting_lanelet_ids": sorted(conflicts),
    }


def analyze_case(spec: dict[str, int], source: Path, old_pair: dict[str, Any]) -> dict[str, Any]:
    rec = int(spec["recording"])
    recmeta_path = source / f"data/{rec:02d}_recordingMeta.csv"
    recmeta = next(csv.DictReader(recmeta_path.open(newline="")))
    osm_path, _ = lanelet_geometry.map_paths(recmeta, rec)
    roads, lanes = lanelet_geometry.make_roads(recmeta, rec)
    osm = ET.parse(osm_path).getroot()
    polygons, _ = lane_polygons(
        osm,
        lanes,
        float(recmeta["xUtmOrigin"]),
        float(recmeta["yUtmOrigin"]),
    )
    native_map, errors = lanelet2.io.loadRobust(
        str(osm_path), lanelet2.projection.UtmProjector(lanelet2.io.Origin(50.0, 6.0))
    )
    if errors:
        raise RuntimeError(f"Lanelet2 map load errors: {errors}")
    rules = lanelet2.traffic_rules.create(
        lanelet2.traffic_rules.Locations.Germany,
        lanelet2.traffic_rules.Participants.Vehicle,
    )
    routing = lanelet2.routing.RoutingGraph(native_map, rules)
    following = {
        int(lane_id): [int(target.id) for target in routing.following(native_map.laneletLayer[int(lane_id)])]
        for lane_id in lanes
    }
    actors = source_actors(spec, source, lanes, polygons)
    ego_id = int(spec["ego"])
    ego = actors[ego_id]
    ego_valid_steps = [step for step in range(10, 86) if ego["valid"][step]]
    lead_screens = []
    for actor_id, actor in sorted(actors.items()):
        if actor_id == ego_id or actor["type"] != "vehicle" or not actor["states_10_85"]:
            continue
        screen = screen_control_lead(
            ego["states_10_85"],
            actor["states_10_85"],
            directed_successors=following,
        )
        if screen["disposition"] == "no_observed_lead_exposure":
            continue
        relation_counts = Counter(sample.get("lane_relation", "unknown") for sample in screen["samples"])
        gaps = [sample["signed_gap_m"] for sample in screen["samples"] if sample["signed_gap_m"] is not None]
        relative_speeds = [sample["relative_speed_mps"] for sample in screen["samples"]]
        lead_screens.append(
            {
                "track_id": actor_id,
                "disposition": screen["disposition"],
                "valid_sample_count_steps10_85": len(screen["observed_common_steps"]),
                "first_last_valid_common_step": [
                    min(screen["observed_common_steps"]),
                    max(screen["observed_common_steps"]),
                ],
                "longest_confirmed_run": screen["longest_confirmed_run"],
                "confirmed_sample_count": len(screen.get("confirmed_steps", ())),
                "potential_sample_count": len(screen.get("potential_steps", ())),
                "dimension_unknown_sample_count": len(screen.get("dimension_unknown_plausible_steps", ())),
                "same_lane_support_fraction_over_76": screen["same_lane_support_fraction_over_76"],
                "lane_relation_counts": dict(sorted(relation_counts.items())),
                "source_dimensions_m": {
                    "length": actor["length"],
                    "width": actor["width"],
                    "imputed": bool(actor["dimension_imputed"]),
                },
                "signed_gap_min_max_m": [min(gaps), max(gaps)] if gaps else None,
                "relative_speed_min_max_mps": [min(relative_speeds), max(relative_speeds)] if relative_speeds else None,
            }
        )
    maps = map_context(spec, actors, osm, lanes, polygons, native_map, routing)
    disposition = control_disposition(lead_screens, maps["screen"])
    old_german = old_pair["german"]
    for name, digest in old_german["input_hashes"].items():
        expected = {
            "recording_meta_csv_sha256": sha(recmeta_path),
            "tracks_csv_sha256": sha(source / f"data/{rec:02d}_tracks.csv"),
            "tracks_meta_csv_sha256": sha(source / f"data/{rec:02d}_tracksMeta.csv"),
            "lanelet2_map_sha256": sha(osm_path),
        }.get(name)
        if expected is not None and expected != digest:
            raise RuntimeError(f"Pinned W1b {name} differs for recording {rec}")
    identity = old_german["identity"]
    return {
        "w1b_scenario_id": spec["scenario_id"],
        "identity": identity,
        "ego_valid_sample_count_steps10_85": len(ego_valid_steps),
        "ego_lanelet_by_step": maps["ego_center_lanelet_by_step"],
        "actor_lead_screens": lead_screens,
        "map": maps,
        "control_disposition": disposition,
        "following_reclassification": False,
        "following_note": "lead exposure is not assigned a braking-response subtype",
        "w1b_source_window_sha256": old_german["input_hashes"],
    }


def main(output_dir: Path | None = None) -> None:
    workspace = workspace_root()
    protocol = worktree_root() / "docs/protocols/german_us_source_matching_w1c.json"
    if sha(protocol) != PROTOCOL_SHA256:
        raise SystemExit("Committed W1c protocol SHA-256 mismatch")
    output_root = workspace / "runs/geographic_failure_multidataset/integration_v1/matching"
    output = output_dir or (output_root / "w1b_regressions")
    if not output.is_absolute():
        output = worktree_root() / output
    output = output.resolve()
    if output_root.resolve() not in output.parents:
        raise SystemExit(f"Output must stay under the W1c matching namespace: {output_root}")
    output.mkdir(parents=True, exist_ok=True)
    for filename in ("w1b_source_gate.json", "w1c_w1b_regressions.json"):
        if (output / filename).exists():
            raise SystemExit(f"Refusing to overwrite existing output: {output / filename}")
    old = load_old_audit(workspace, output)
    source = Path(os.environ["GEOTRANSFER_SOURCE"]).resolve()
    cases = []
    for spec in PAIR_SPECS:
        pair = old["pairs"][spec["scenario_id"]]
        case = analyze_case(spec, source, pair)
        expected = EXPECTED[spec["scenario_id"]]
        actual_rule_ids = {int(row["id"]) for row in case["map"]["regulatory_relations"]}
        actual_crosswalk = {
            int(row["id"]): row["ego_box_intersection_steps"]
            for row in case["map"]["crosswalks"]
        }
        if not expected["regulatory_relation_ids"].issubset(actual_rule_ids):
            raise RuntimeError(f"Expected route-linked regulatory relations missing for {spec['scenario_id']}")
        if any(actual_crosswalk.get(cid) != steps for cid, steps in expected["crosswalk_steps"].items()):
            raise RuntimeError(f"Expected crosswalk phase evidence differs for {spec['scenario_id']}")
        for actor_id, valid_count in expected["lead_steps"].items():
            actor = next((row for row in case["actor_lead_screens"] if row["track_id"] == actor_id), None)
            if actor is None or actor["valid_sample_count_steps10_85"] != valid_count:
                raise RuntimeError(f"W1b partial lead regression missing for actor {actor_id}")
            if actor["disposition"] != "exposure":
                raise RuntimeError(f"W1b partial lead actor {actor_id} did not classify as exposure")
        if case["following_reclassification"]:
            raise RuntimeError("W1c control gate must not reclassify lead exposure as following")
        if not case["map"]["screen"]["applicability_unresolved"]:
            raise RuntimeError("W1b map rule applicability must remain unresolved")
        cases.append(case)

    receipt = {
        "schema": "geotransfer-gap-w1c-w1b-source-regression-v1",
        "protocol_sha256": PROTOCOL_SHA256,
        "w1b_helper_sha256": W1B_HELPER_SHA256,
        "scope": "two frozen W1b source windows only; no population pairing, model, worker, or native run",
        "cases": cases,
    }
    out_json = output / "w1c_w1b_regressions.json"
    out_json.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "output": str(output),
                "cases": len(cases),
                "all_expected_regressions_pass": True,
                "dispositions": {case["w1b_scenario_id"]: case["control_disposition"] for case in cases},
                "receipt_sha256": sha(out_json),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        help=(
            "new output directory under runs/geographic_failure_multidataset/"
            "integration_v1/matching (defaults to matching/w1b_regressions)"
        ),
    )
    main(parser.parse_args().output_dir)
