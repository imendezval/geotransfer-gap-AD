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
SCREEN_METHODS_SHA256 = "19c6c713e65544214b6a4a7a0d16bae330d3b15e06b13529fc58f4d0b3a3ed29"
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


def load_ind_recording_rows(
    specs: list[dict[str, int]], source: Path
) -> dict[str, Any]:
    """Read the selected recording tracks once, retaining only frozen windows."""
    if not specs:
        raise ValueError("at least one frozen inD window is required")
    recording = int(specs[0]["recording"])
    if any(int(spec["recording"]) != recording for spec in specs):
        raise ValueError("one recording cache cannot mix recordings")
    meta_path = source / f"data/{recording:02d}_tracksMeta.csv"
    tracks_path = source / f"data/{recording:02d}_tracks.csv"
    metadata = {
        int(row["trackId"]): row
        for row in csv.DictReader(meta_path.open(newline=""))
    }
    intervals = sorted(
        (int(spec["first"]), int(spec["last"])) for spec in specs
    )
    rows_by_actor: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in csv.DictReader(tracks_path.open(newline="")):
        frame = int(row["frame"])
        if any(first <= frame <= last for first, last in intervals):
            rows_by_actor[int(row["trackId"])].append(row)
    return {
        "recording": recording,
        "tracks_path": tracks_path,
        "tracks_meta_path": meta_path,
        "metadata": metadata,
        "rows_by_actor": dict(rows_by_actor),
    }


def load_ind_map_assets(spec: dict[str, int], source: Path) -> dict[str, Any]:
    """Load original Lanelet2 geometry and native directed routing once per recording."""
    rec = int(spec["recording"])
    recmeta_path = source / f"data/{rec:02d}_recordingMeta.csv"
    recmeta = next(csv.DictReader(recmeta_path.open(newline="")))
    osm_path, odr_path = lanelet_geometry.map_paths(recmeta, rec)
    osm = ET.parse(osm_path).getroot()
    roads, lanes = lanelet_geometry.make_roads(recmeta, rec)
    polygons, node_positions = lane_polygons(
        osm,
        lanes,
        float(recmeta["xUtmOrigin"]),
        float(recmeta["yUtmOrigin"]),
    )
    native_map, errors = lanelet2.io.loadRobust(
        str(osm_path), lanelet2.projection.UtmProjector(lanelet2.io.Origin(50.0, 6.0))
    )
    if errors:
        raise RuntimeError(f"Lanelet2 map load errors for recording {rec}: {errors}")
    rules = lanelet2.traffic_rules.create(
        lanelet2.traffic_rules.Locations.Germany,
        lanelet2.traffic_rules.Participants.Vehicle,
    )
    routing = lanelet2.routing.RoutingGraph(native_map, rules)
    following: dict[int, list[int]] = {}
    routing_failures = []
    for lane_id in lanes:
        try:
            following[int(lane_id)] = [
                int(target.id)
                for target in routing.following(native_map.laneletLayer[int(lane_id)])
            ]
        except Exception as exc:
            following[int(lane_id)] = []
            routing_failures.append(
                {"lanelet_id": int(lane_id), "operation": "following", "error": type(exc).__name__}
            )
    return {
        "recording": rec,
        "recording_meta_path": recmeta_path,
        "recording_meta": recmeta,
        "osm_path": osm_path,
        "odr_path": odr_path,
        "osm": osm,
        "roads": roads,
        "lanes": lanes,
        "polygons": polygons,
        "node_positions": node_positions,
        "native_map": native_map,
        "routing": routing,
        "following": following,
        "routing_failures": routing_failures,
    }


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
    *,
    recording_rows: dict[int, list[dict[str, Any]]] | None = None,
    track_metadata: dict[int, dict[str, str]] | None = None,
) -> dict[int, dict[str, Any]]:
    rec = int(spec["recording"])
    first, last = int(spec["first"]), int(spec["last"])
    meta_path = source / f"data/{rec:02d}_tracksMeta.csv"
    tracks_path = source / f"data/{rec:02d}_tracks.csv"
    metadata = track_metadata or {
        int(row["trackId"]): row
        for row in csv.DictReader(meta_path.open(newline=""))
    }
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    if recording_rows is None:
        for row in csv.DictReader(tracks_path.open(newline="")):
            frame = int(row["frame"])
            if first <= frame <= last:
                grouped[int(row["trackId"])].append(row)
    else:
        for actor_id, rows in recording_rows.items():
            selected = [row for row in rows if first <= int(row["frame"]) <= last]
            if selected:
                grouped[int(actor_id)] = selected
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


def analyze_ind_source_window(
    spec: dict[str, int],
    source: Path,
    recording_rows: dict[str, Any],
    map_assets: dict[str, Any],
) -> dict[str, Any]:
    """Shared source/map gate used by both W1b regressions and the 411 windows."""
    actors = source_actors(
        spec,
        source,
        map_assets["lanes"],
        map_assets["polygons"],
        recording_rows=recording_rows["rows_by_actor"],
        track_metadata=recording_rows["metadata"],
    )
    ego_id = int(spec["ego"])
    ego = actors.get(ego_id)
    if ego is None:
        return {
            "actors": actors,
            "ego_valid_sample_count_steps10_85": 0,
            "actor_lead_screens": [],
            "map": {
                "screen": {
                    "disposition": "coverage_unavailable",
                    "applicability": "coverage_unavailable",
                    "applicability_unresolved": True,
                }
            },
            "control_disposition": "coverage_unavailable",
            "directed_successors": map_assets["following"],
        }
    ego_valid_steps = [step for step in range(10, 86) if ego["valid"][step]]
    lead_screens = []
    for actor_id, actor in sorted(actors.items()):
        if actor_id == ego_id or actor["type"] != "vehicle" or not actor["states_10_85"]:
            continue
        screen = screen_control_lead(
            ego["states_10_85"],
            actor["states_10_85"],
            directed_successors=map_assets["following"],
        )
        if screen["disposition"] == "no_observed_lead_exposure":
            continue
        lead_screens.append({"track_id": actor_id, **screen})
    maps = map_context(
        spec,
        actors,
        map_assets["osm"],
        map_assets["lanes"],
        map_assets["polygons"],
        map_assets["native_map"],
        map_assets["routing"],
        map_assets["node_positions"],
        map_assets["routing_failures"],
    )
    return {
        "actors": actors,
        "ego_valid_sample_count_steps10_85": len(ego_valid_steps),
        "actor_lead_screens": lead_screens,
        "map": maps,
        "control_disposition": control_disposition(lead_screens, maps["screen"]),
        "directed_successors": map_assets["following"],
    }


def map_context(
    spec: dict[str, int],
    source_actors_by_id: dict[int, dict[str, Any]],
    osm: ET.Element,
    lanes: dict[int, dict[str, Any]],
    polygons: dict[int, Polygon],
    native_map: Any,
    routing: Any,
    node_positions: dict[int, tuple[float, float]],
    routing_failures: list[dict[str, Any]],
) -> dict[str, Any]:
    ego_id = int(spec["ego"])
    ego = source_actors_by_id[ego_id]
    ego_states = ego["states_10_85"]
    ego_lane_by_step = {step: state["lane_id"] for step, state in ego_states.items()}
    ego_center_lane_ids = {int(x) for x in ego_lane_by_step.values() if x is not None}
    ego_boxes = {
        step: state_box(state)
        for step, state in ego_states.items()
        if state.get("dimension_supported")
    }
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
    lanelet_relations: dict[int, ET.Element] = {}
    regulatory_elements: dict[int, ET.Element] = {}
    for relation in osm.findall("relation"):
        relation_id = int(relation.get("id"))
        relation_tags = tags(relation)
        if relation_tags.get("type") == "lanelet" and relation_tags.get("subtype") in ("road", "bus_lane"):
            lanelet_relations[relation_id] = relation
        elif relation_tags.get("type") == "regulatory_element":
            regulatory_elements[relation_id] = relation

    coverage_failures: list[dict[str, Any]] = []
    if len(ego_boxes) != len(ego_states):
        coverage_failures.append({"reason": "ego_measured_footprint_dimensions_unavailable"})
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
            coverage_failures.append(
                {"relation_id": int(relation.get("id")), "reason": "crosswalk_boundary_way_missing"}
            )
            continue
        boundary_nodes = ways[members["left"]]["nodes"] + ways[members["right"]]["nodes"]
        if any(node not in node_positions for node in boundary_nodes):
            coverage_failures.append(
                {"relation_id": int(relation.get("id")), "reason": "crosswalk_boundary_node_missing"}
            )
            continue
        points = [node_positions[node] for node in ways[members["left"]]["nodes"]]
        points += [node_positions[node] for node in reversed(ways[members["right"]]["nodes"])]
        polygon = Polygon(points)
        polygon = polygon if polygon.is_valid else polygon.buffer(0)
        if polygon.is_empty or not polygon.is_valid:
            coverage_failures.append(
                {"relation_id": int(relation.get("id")), "reason": "crosswalk_geometry_invalid"}
            )
            continue
        intersecting = [step for step, box in ego_boxes.items() if polygon.intersects(box)]
        if intersecting:
            crosswalks.append({"id": int(relation.get("id")), "ego_box_intersection_steps": intersecting})

    route_regulatory_refs: dict[int, set[int]] = defaultdict(set)
    for lane_id in route_occupied_lane_ids:
        lane_relation = lanelet_relations.get(int(lane_id))
        if lane_relation is None:
            coverage_failures.append(
                {"lanelet_id": int(lane_id), "reason": "route_lanelet_relation_missing"}
            )
            continue
        for member in lane_relation.findall("member"):
            if member.get("role") != "regulatory_element" or member.get("type") != "relation":
                continue
            regulatory_id = int(member.get("ref"))
            if regulatory_id not in regulatory_elements:
                coverage_failures.append(
                    {
                        "lanelet_id": int(lane_id),
                        "relation_id": regulatory_id,
                        "reason": "route_regulatory_relation_missing",
                    }
                )
                continue
            route_regulatory_refs[regulatory_id].add(int(lane_id))

    regs = []
    roles_by_lane: dict[int, set[str]] = defaultdict(set)
    route_linked_controls = []
    route_linked_stop_signs = set()
    for regulatory_id, relation in regulatory_elements.items():
        relation_tags = tags(relation)
        members = []
        way_members = []
        missing_regulatory_ways = []
        for member in relation.findall("member"):
            role = member.get("role", "")
            if member.get("type") == "relation":
                lane_id = int(member.get("ref"))
                roles_by_lane[lane_id].add(role)
                members.append({"lanelet_id": lane_id, "role": role})
            elif member.get("type") == "way":
                way_id = int(member.get("ref"))
                if way_id not in ways:
                    missing_regulatory_ways.append(
                        {
                            "relation_id": int(regulatory_id),
                            "way_id": way_id,
                            "reason": "regulatory_way_missing",
                        }
                    )
                    continue
                way_members.append(
                    {"way_id": way_id, "role": role, "tags": ways[way_id]["tags"]}
                )
        route_members = [row for row in members if row["lanelet_id"] in route_occupied_lane_ids]
        referenced_route_lanes = sorted(route_regulatory_refs.get(int(regulatory_id), ()))
        if route_members or referenced_route_lanes:
            coverage_failures.extend(missing_regulatory_ways)
            regs.append(
                {
                    "id": int(regulatory_id),
                    "tags": relation_tags,
                    "route_members": route_members,
                    "route_reference_lanelet_ids": referenced_route_lanes,
                    "way_members": way_members,
                }
            )
            for way_member in way_members:
                way_tags = way_member["tags"]
                route_linked_controls.append(
                    {
                        "regulatory_relation_id": int(regulatory_id),
                        **way_member,
                    }
                )
                if way_tags.get("type") == "traffic_sign" and way_tags.get("subtype") in ("de206", "stop"):
                    route_linked_stop_signs.add(int(way_member["way_id"]))
    role_conflict = any(
        {"yield", "right_of_way"}.issubset(roles)
        for lane_id, roles in roles_by_lane.items()
        if lane_id in route_occupied_lane_ids
    )
    conflicts = set()
    conflict_lookup_failures = []
    for lane_id in route_occupied_lane_ids:
        try:
            conflicts.update(
                int(other.id)
                for other in routing.conflicting(native_map.laneletLayer[int(lane_id)])
            )
        except Exception as exc:
            conflict_lookup_failures.append(
                {"lanelet_id": int(lane_id), "operation": "conflicting", "error": type(exc).__name__}
            )
    route_following_failures = [
        failure
        for failure in routing_failures
        if int(failure["lanelet_id"]) in route_occupied_lane_ids
    ]
    rule_member_lane_ids = {
        int(member["lanelet_id"])
        for relation in regs
        for member in relation["route_members"]
    }
    potential_conflict = bool(conflicts - rule_member_lane_ids)
    native_lookup_failures = [
        failure
        for failure in conflict_lookup_failures + route_following_failures
        if int(failure["lanelet_id"]) in route_occupied_lane_ids
    ]
    missing_route_lane_geometries = sorted(
        lane_id for lane_id in route_occupied_lane_ids if lane_id not in lanes or lane_id not in polygons
    )
    if missing_route_lane_geometries:
        coverage_failures.append(
            {
                "lanelet_ids": missing_route_lane_geometries,
                "reason": "route_lanelet_geometry_missing",
            }
        )
    evidence = {
        "coverage_complete": (
            len(ego_states) == 76
            and all(ego_lane_by_step.get(step) is not None for step in range(10, 86))
            and not coverage_failures
            and not native_lookup_failures
        ),
        "crosswalk_ego_box_intersection_steps": sorted(
            {step for row in crosswalks for step in row["ego_box_intersection_steps"]}
        ),
        "route_linked_regulatory_relations": regs,
        "route_linked_stop_signs": sorted(route_linked_stop_signs),
        "route_linked_control_features": route_linked_controls,
        "regulatory_role_conflict": role_conflict,
        "potential_conflict_without_resolved_control": potential_conflict,
        "coverage_failures": coverage_failures + native_lookup_failures,
    }
    return {
        "evidence": evidence,
        "screen": screen_control_map(evidence),
        "crosswalks": crosswalks,
        "route_occupied_lanelet_ids": sorted(route_occupied_lane_ids),
        "ego_center_lanelet_by_step": {str(k): v for k, v in sorted(ego_lane_by_step.items())},
        "regulatory_relations": regs,
        "route_linked_control_features": route_linked_controls,
        "regulatory_roles_by_occupied_lanelet": {
            str(lane_id): sorted(roles_by_lane[lane_id])
            for lane_id in sorted(route_occupied_lane_ids)
            if lane_id in roles_by_lane
        },
        "conflicting_lanelet_ids": sorted(conflicts),
        "coverage_failures": evidence["coverage_failures"],
    }


def analyze_case(
    spec: dict[str, int],
    source: Path,
    old_pair: dict[str, Any],
    recording_rows: dict[str, Any] | None = None,
    map_assets: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rec = int(spec["recording"])
    if recording_rows is None:
        recording_rows = load_ind_recording_rows([spec], source)
    if map_assets is None:
        map_assets = load_ind_map_assets(spec, source)
    analysis = analyze_ind_source_window(spec, source, recording_rows, map_assets)
    actors = analysis["actors"]
    ego_id = int(spec["ego"])
    ego = actors.get(ego_id)
    lead_screens = []
    for row in analysis["actor_lead_screens"]:
        actor_id = int(row["track_id"])
        actor = actors[actor_id]
        screen = row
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
    maps = analysis["map"]
    old_german = old_pair["german"]
    for name, digest in old_german["input_hashes"].items():
        expected = {
            "recording_meta_csv_sha256": sha(map_assets["recording_meta_path"]),
            "tracks_csv_sha256": sha(recording_rows["tracks_path"]),
            "tracks_meta_csv_sha256": sha(recording_rows["tracks_meta_path"]),
            "lanelet2_map_sha256": sha(map_assets["osm_path"]),
        }.get(name)
        if expected is not None and expected != digest:
            raise RuntimeError(f"Pinned W1b {name} differs for recording {rec}")
    identity = old_german["identity"]
    return {
        "w1b_scenario_id": spec["scenario_id"],
        "identity": identity,
        "ego_valid_sample_count_steps10_85": analysis["ego_valid_sample_count_steps10_85"],
        "ego_lanelet_by_step": maps["ego_center_lanelet_by_step"],
        "actor_lead_screens": lead_screens,
        "map": maps,
        "control_disposition": analysis["control_disposition"],
        "following_reclassification": False,
        "following_note": "lead exposure is not assigned a braking-response subtype",
        "w1b_source_window_sha256": old_german["input_hashes"],
    }


def main(output_dir: Path | None = None) -> None:
    workspace = workspace_root()
    protocol = worktree_root() / "docs/protocols/german_us_source_matching_w1c.json"
    if sha(protocol) != PROTOCOL_SHA256:
        raise SystemExit("Committed W1c protocol SHA-256 mismatch")
    screen_methods = worktree_root() / "docs/protocols/german_us_source_matching_w1c_screen_methods.json"
    if sha(screen_methods) != SCREEN_METHODS_SHA256:
        raise SystemExit("Committed W1c screen methods SHA-256 mismatch")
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
        "screen_methods_sha256": SCREEN_METHODS_SHA256,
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
