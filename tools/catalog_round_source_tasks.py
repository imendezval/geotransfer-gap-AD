#!/usr/bin/env python3
"""Build a source-only rounD task catalog and immutable B1/B2 cohort.

The tool reads raw rounD v1.1 CSVs and the pinned Lanelet2 maps. It does not
read conversions, native traces, or planner outcomes. One 9-second window on a
20-second source-time grid is one task unit; at most one earliest eligible
source phase is assigned to that window. A later technical rejection never
changes this frozen order.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from geotransfer_gap.maps import lanelet as map_geometry
from geotransfer_gap.sources.levelx import LevelXSource
from geotransfer_gap.corpus.source_only_protocol import source_context_actors
from geotransfer_gap.sources.levelx_task_selection import (
    full_source_context_ids,
    independence_conflicts,
    select_batched_cohort,
    source_mask_sha256,
    source_window_identity_sha256,
    source_window_rows_sha256,
    stable_candidate_sort_key,
)


SOURCE_ROOT_DEFAULT = Path("/home/inigo/data/git/repo/student-project/data/levelxdata")
DATASET = "round"
VERSION = "1.1"
RECORDINGS = tuple(range(24))
WINDOW_FRAMES = 225
SAMPLE_COUNT = 91
SAMPLE_SPACING = 2.5
WINDOW_STRIDE = 500
MOVING_PATH_MIN_M = 1.0
EGO_PATH_MIN_M = 10.0
MAX_LANE_CENTERLINE_DISTANCE_M = 3.0
MAX_CROSSWALK_COPRESENCE_M = 25.0
MIN_CIRCULATION_ANGLE_DEG = 90.0
MIN_CIRCULATION_SAMPLES = 30
MIN_APPROACH_PROGRESS_M = 5.0
MIN_GAP_FRAMES = 250
FAMILY_QUOTAS = {
    "site0_mapped_control": 4,
    "mapped_approach_control": 2,
    "mapped_entry": 2,
    "mapped_circulation": 1,
    "mapped_exit": 1,
    "vru_crosswalk_transit_copresence": 2,
}
QUOTA_ORDER = (
    "site0_mapped_control",
    "mapped_approach_control",
    "mapped_entry",
    "mapped_circulation",
    "mapped_exit",
    "vru_crosswalk_transit_copresence",
)
FALLBACK_ORDER = (
    "mapped_entry",
    "mapped_exit",
    "mapped_circulation",
    "vru_crosswalk_transit_copresence",
    "mapped_approach_control",
    "site0_mapped_control",
)
MAX_PER_SITE = 14
MAX_PER_RECORDING = 6


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def point_in_polygon(point, polygon) -> bool:
    x, y = point
    inside = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        if (a[1] > y) != (b[1] > y):
            crossing = (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1] + 1e-30) + a[0]
            if x < crossing:
                inside = not inside
    return inside


def box_corners(x, y, heading_rad, length, width):
    c, s = math.cos(heading_rad), math.sin(heading_rad)
    return [
        (x + a * length / 2 * c - b * width / 2 * s,
         y + a * length / 2 * s + b * width / 2 * c)
        for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1))
    ]


def strongly_connected_components(graph):
    index = 0
    indices, low = {}, {}
    stack, on_stack, components = [], set(), []

    def visit(node):
        nonlocal index
        indices[node] = low[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in graph.get(node, ()):
            if nxt not in indices:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], indices[nxt])
        if low[node] == indices[node]:
            component = []
            while True:
                nxt = stack.pop()
                on_stack.remove(nxt)
                component.append(nxt)
                if nxt == node:
                    break
            components.append(component)

    for node in graph:
        if node not in indices:
            visit(node)
    return components


def reachable(graph, start, goal):
    if start not in graph or goal not in graph:
        return False
    pending, seen = [start], {start}
    while pending:
        node = pending.pop()
        if node == goal:
            return True
        for nxt in graph.get(node, ()):
            if nxt not in seen:
                seen.add(nxt)
                pending.append(nxt)
    return False


class LaneIndex:
    """Small deterministic grid index for nearest source-map lane centers."""

    def __init__(self, lanes: dict, cell_m: float = 12.0):
        self.lanes = lanes
        self.cell_m = cell_m
        self.cells = defaultdict(set)
        for lane_id, lane in lanes.items():
            coords = lane["coords"]
            x0 = min(p[0] for p in coords) - 8.0
            x1 = max(p[0] for p in coords) + 8.0
            y0 = min(p[1] for p in coords) - 8.0
            y1 = max(p[1] for p in coords) + 8.0
            for gx in range(math.floor(x0 / cell_m), math.floor(x1 / cell_m) + 1):
                for gy in range(math.floor(y0 / cell_m), math.floor(y1 / cell_m) + 1):
                    self.cells[(gx, gy)].add(int(lane_id))

    def nearest(self, point):
        gx, gy = math.floor(point[0] / self.cell_m), math.floor(point[1] / self.cell_m)
        candidates = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                candidates.update(self.cells.get((gx + dx, gy + dy), ()))
        if not candidates:
            candidates = set(self.lanes)
        choices = [
            (map_geometry.point_polyline_distance(point, self.lanes[lid]["coords"]), lid)
            for lid in candidates
        ]
        distance, lane_id = min(choices)
        return int(lane_id), float(distance)


def load_map(source: LevelXSource, recording: int, recording_meta: dict):
    lanelet_path, opendrive_path = source.map_paths(recording_meta, recording)
    osm = ET.parse(lanelet_path).getroot()
    origin_x, origin_y = float(recording_meta["xUtmOrigin"]), float(recording_meta["yUtmOrigin"])
    nodes = map_geometry.project_nodes(osm, origin_x, origin_y, utm_zone=32)
    ways = {
        int(way.get("id")): [nodes[int(node.get("ref"))] for node in way.findall("nd")]
        for way in osm.findall("way")
    }
    polygons = {}
    crosswalk_polygons = {}
    lanelet_subtypes = Counter()
    for relation in osm.findall("relation"):
        tags = {tag.get("k"): tag.get("v") for tag in relation.findall("tag")}
        if tags.get("type") != "lanelet":
            continue
        lanelet_subtypes[tags.get("subtype", "<missing>")] += 1
        refs = {member.get("role"): int(member.get("ref"))
                for member in relation.findall("member") if member.get("type") == "way"}
        if "left" not in refs or "right" not in refs:
            continue
        if tags.get("subtype") in ("road", "bus_lane"):
            polygons[int(relation.get("id"))] = map_geometry.lanelet_polygon(
                ways[refs["left"]], ways[refs["right"]]
            )
        elif tags.get("subtype") == "crosswalk":
            crosswalk_polygons[int(relation.get("id"))] = map_geometry.lanelet_polygon(
                ways[refs["left"]], ways[refs["right"]]
            )
    roads, lanes = source.make_roads(recording_meta, recording, "all", True)
    graph = {int(road["id"]): [int(x) for x in road["exit_lanes"]]
             for road in roads if road["type"] == "lane"}
    components = sorted(strongly_connected_components(graph), key=lambda row: (-len(row), min(row)))
    core = []
    core_center = None
    core_angle_coverage_deg = 0.0
    if components and len(components[0]) >= 6:
        proposed = set(map(int, components[0]))
        centers = {
            lane_id: (
                float(np.mean([point[0] for point in lanes[lane_id]["coords"]])),
                float(np.mean([point[1] for point in lanes[lane_id]["coords"]])),
            )
            for lane_id in proposed
        }
        core_center = (
            sum(x for x, _ in centers.values()) / len(centers),
            sum(y for _, y in centers.values()) / len(centers),
        )
        angles = sorted(math.atan2(y - core_center[1], x - core_center[0]) % (2 * math.pi)
                        for x, y in centers.values())
        gaps = [angles[(i + 1) % len(angles)] - angles[i] if i + 1 < len(angles)
                else angles[0] + 2 * math.pi - angles[i] for i in range(len(angles))]
        core_angle_coverage_deg = 360.0 - math.degrees(max(gaps))
        if core_angle_coverage_deg >= 240.0:
            core = sorted(proposed)
        else:
            core_center = None
    incoming = sorted({prior for prior, exits in graph.items()
                       for nxt in exits if nxt in core and prior not in core})
    outgoing = sorted({nxt for prior, exits in graph.items()
                       for nxt in exits if prior in core and nxt not in core})
    return {
        "lanelet_path": lanelet_path,
        "opendrive_path": opendrive_path,
        "polygons": polygons,
        "crosswalk_polygons": crosswalk_polygons,
        "lanelet_subtype_counts": dict(sorted(lanelet_subtypes.items())),
        "roads": roads,
        "lanes": lanes,
        "graph": graph,
        "lane_index": LaneIndex(lanes),
        "cycle_core_lane_ids": core,
        "cycle_core_center_xy_m": list(core_center) if core_center else None,
        "cycle_core_angle_coverage_deg": core_angle_coverage_deg,
        "cycle_incoming_lane_ids": incoming,
        "cycle_outgoing_lane_ids": outgoing,
        "lanelet2_sha256": sha256_file(lanelet_path),
        "opendrive_sha256": sha256_file(opendrive_path),
        "lanelet2_path": str(lanelet_path),
        "opendrive_path_str": str(opendrive_path),
    }


def source_context_meta(meta, class_map):
    mapped = {}
    for track_id, row in meta.items():
        mapped[int(track_id)] = dict(
            row,
            source_class=row.get("class"),
            **{"class": class_map.get(row.get("class"), "unsupported")},
        )
    return mapped


def sample_track(rows: np.ndarray, first_frame: int):
    grid = float(first_frame) + np.arange(SAMPLE_COUNT, dtype=float) * SAMPLE_SPACING
    if rows.ndim != 2 or len(rows) < 2 or grid[0] < rows[0, 0] or grid[-1] > rows[-1, 0]:
        return None
    headings = np.unwrap(np.deg2rad(rows[:, 3]))
    return {
        "grid": grid,
        "x": np.interp(grid, rows[:, 0], rows[:, 1]),
        "y": np.interp(grid, rows[:, 0], rows[:, 2]),
        "heading_rad": np.interp(grid, rows[:, 0], headings),
        "vx": np.interp(grid, rows[:, 0], rows[:, 4]),
        "vy": np.interp(grid, rows[:, 0], rows[:, 5]),
    }


def inside_any(point, polygons):
    return any(point_in_polygon(point, polygon) for polygon in polygons.values())


def source_box_map_gate(sample, length, width, polygons):
    outside = []
    for index, (x, y, heading) in enumerate(zip(sample["x"], sample["y"], sample["heading_rad"])):
        if any(not inside_any(point, polygons)
               for point in box_corners(float(x), float(y), float(heading), length, width)):
            outside.append(index)
    return outside


def lane_trace(sample, lane_index, cycle_ids):
    lane_ids, distances = [], []
    for x, y in zip(sample["x"], sample["y"]):
        lane_id, distance = lane_index.nearest((float(x), float(y)))
        lane_ids.append(lane_id if distance <= MAX_LANE_CENTERLINE_DISTANCE_M else None)
        distances.append(distance)
    core = set(cycle_ids)
    lane_sequence = []
    for lane_id in lane_ids:
        if lane_id is not None and (not lane_sequence or lane_id != lane_sequence[-1]):
            lane_sequence.append(lane_id)
    return lane_ids, distances, lane_sequence, core


def map_phase_events(sample, lane_ids, distances, graph, cycle_ids, core_center, incoming, outgoing):
    core = set(cycle_ids)
    events = []
    if not core:
        return events, {"core_sample_count": 0, "core_path_m": 0.0,
                        "angular_span_deg": 0.0, "lane_sequence": [x for x in lane_ids if x is not None]}
    for index in range(1, len(lane_ids)):
        prior, current = lane_ids[index - 1], lane_ids[index]
        if prior is None or current is None or prior == current:
            continue
        if current in core and prior in incoming and current in graph.get(prior, ()):
            events.append({"family": "mapped_entry", "phase": "incoming_to_cycle_directed_lane_edge",
                           "sample_index": index, "event_frame": float(sample["grid"][index]),
                           "lane_before": prior, "lane_after": current,
                           "lane_center_distance_m": float(distances[index])})
        if prior in core and current in outgoing and current in graph.get(prior, ()):
            events.append({"family": "mapped_exit", "phase": "cycle_to_outgoing_directed_lane_edge",
                           "sample_index": index, "event_frame": float(sample["grid"][index]),
                           "lane_before": prior, "lane_after": current,
                           "lane_center_distance_m": float(distances[index])})
    core_indices = [index for index, lane_id in enumerate(lane_ids) if lane_id in core]
    core_path = sum(math.dist((float(sample["x"][a]), float(sample["y"][a])),
                              (float(sample["x"][b]), float(sample["y"][b])))
                    for a, b in zip(core_indices, core_indices[1:]) if b == a + 1)
    angular_span = 0.0
    if core_center and len(core_indices) >= 2:
        angles = np.unwrap(np.arctan2(sample["y"][core_indices] - core_center[1],
                                     sample["x"][core_indices] - core_center[0]))
        angular_span = float(abs(angles[-1] - angles[0]))
    core_measure = {"core_sample_count": len(core_indices), "core_path_m": core_path,
                    "angular_span_deg": math.degrees(angular_span),
                    "lane_sequence": lane_sequence_from_ids(lane_ids)}
    if (not any(row["family"] in ("mapped_entry", "mapped_exit") for row in events)
            and len(core_indices) >= MIN_CIRCULATION_SAMPLES
            and math.degrees(angular_span) >= MIN_CIRCULATION_ANGLE_DEG):
        events.append({"family": "mapped_circulation", "phase": "cycle_lane_angular_travel",
                       "sample_index": core_indices[0], "event_frame": float(sample["grid"][core_indices[0]]),
                       "core_sample_count": len(core_indices), "core_path_m": core_path,
                       "angular_span_deg": math.degrees(angular_span)})
    return events, core_measure


def lane_sequence_from_ids(lane_ids):
    sequence = []
    for lane_id in lane_ids:
        if lane_id is not None and (not sequence or lane_id != sequence[-1]):
            sequence.append(int(lane_id))
    return sequence


def crosswalk_transits(window_rows, track_meta, crosswalk_polygons):
    events = []
    if not crosswalk_polygons:
        return events
    for track_id, rows in window_rows.items():
        meta = track_meta.get(track_id)
        if (not meta or meta.get("class") not in ("pedestrian", "bicycle")
                or len(rows) < 3 or np.any(np.diff(rows[:, 0]) != 1)):
            continue
        rows = rows[np.argsort(rows[:, 0])]
        points = list(zip(rows[:, 1].astype(float), rows[:, 2].astype(float)))
        for crosswalk_id, polygon in crosswalk_polygons.items():
            inside = [point_in_polygon(point, polygon) for point in points]
            index = 0
            while index < len(inside):
                if not inside[index]:
                    index += 1
                    continue
                first = index
                while index + 1 < len(inside) and inside[index + 1]:
                    index += 1
                last = index
                index += 1
                if first == 0 or last >= len(inside) - 1:
                    continue
                before = points[first - 1]
                after = points[last + 1]
                crossing_span = math.dist(before, after)
                if not (not inside[first - 1] and not inside[last + 1] and crossing_span >= 1.0):
                    continue
                path_inside = sum(math.dist(a, b) for a, b in zip(points[first - 1:last + 2],
                                                                   points[first:last + 2]))
                events.append({
                    "family": "vru_crosswalk_transit_copresence",
                    "phase": "source_center_enters_and_exits_emitted_crosswalk_polygon",
                    "target_track_id": int(track_id),
                    "target_source_class": meta["class"],
                    "crosswalk_id": int(crosswalk_id),
                    "event_frame": float(rows[first, 0]),
                    "crosswalk_entry_frame": float(rows[first, 0]),
                    "crosswalk_exit_frame": float(rows[last, 0]),
                    "crosswalk_inside_raw_sample_count": int(last - first + 1),
                    "outside_to_outside_center_span_m": crossing_span,
                    "sampled_path_through_polygon_m": path_inside,
                })
    return sorted(events, key=lambda row: (row["event_frame"], row["crosswalk_id"], row["target_track_id"]))


def context_measurements(context, tracks, first_frame):
    grid = first_frame + np.arange(SAMPLE_COUNT, dtype=float) * SAMPLE_SPACING
    masks = {}
    by_id = {int(row["track_id"]): row for row in context}
    for raw_id, rows in tracks.items():
        track_id = int(raw_id)
        if track_id not in by_id:
            continue
        frame_values = rows[:, 0]
        mask = [int(frame_values[0] <= sample <= frame_values[-1]) for sample in grid]
        masks[str(track_id)] = {"bits": "".join(map(str, mask)), "sha256": source_mask_sha256(mask)}
    return masks


def recording_file_inputs(source, recording, recording_meta, source_map):
    base = source.root / "data"
    paths = {
        "tracks_csv": base / f"{recording:02d}_tracks.csv",
        "tracks_meta_csv": base / f"{recording:02d}_tracksMeta.csv",
        "recording_meta_csv": base / f"{recording:02d}_recordingMeta.csv",
    }
    return {
        key: {"path": str(path), "sha256": sha256_file(path)} for key, path in paths.items()
    } | {
        "lanelet2_map": {"path": source_map["lanelet2_path"], "sha256": source_map["lanelet2_sha256"]},
        "opendrive_map": {"path": source_map["opendrive_path_str"], "sha256": source_map["opendrive_sha256"]},
    }


def process_window(recording, site, first_frame, crop, meta, source_meta, map_data,
                   source_files, window_index, class_map, raw_window_rows):
    last_frame = first_frame + WINDOW_FRAMES
    tracks = {}
    for track_id, group in crop.groupby("trackId", sort=True):
        group = group.sort_values("frame", kind="stable")
        tracks[int(track_id)] = group[["frame", "xCenter", "yCenter", "heading", "xVelocity", "yVelocity"]].to_numpy(dtype=float)
    identity_base = {"dataset": DATASET, "version": VERSION, "site": site,
                     "recording": recording, "first_frame": first_frame,
                     "last_frame": last_frame}
    # The source-context helper uses the converter's class/support/path rule.
    context_row = dict(identity_base, location=site, ego_track_id=-1, family="context")
    mapped_meta = source_context_meta(meta, class_map)
    context = source_context_actors(context_row, tracks, mapped_meta)
    context_by_id = {int(row["track_id"]): dict(row, source_class=meta.get(int(row["track_id"]), {}).get("class"))
                     for row in context}
    moving_context_ids = [int(row["track_id"]) for row in context if row["moving"]]
    masks_by_id = context_measurements(context, tracks, first_frame)
    all_window_gaps = {}
    for track_id, rows in tracks.items():
        if len(rows) > 1 and np.any(np.diff(rows[:, 0]) != 1):
            all_window_gaps[str(track_id)] = [int(x) for x in np.flatnonzero(np.diff(rows[:, 0]) != 1)[:50]]

    site0 = site == 0
    core = set(map(int, map_data["cycle_core_lane_ids"]))
    incoming, outgoing = set(map(int, map_data["cycle_incoming_lane_ids"])), set(map(int, map_data["cycle_outgoing_lane_ids"]))
    grid = first_frame + np.arange(SAMPLE_COUNT, dtype=float) * SAMPLE_SPACING
    ego_records = []
    candidate_vehicles = []
    for track_id, actor in context_by_id.items():
        raw_class = actor.get("source_class")
        if raw_class in ("pedestrian", "bicycle"):
            continue
        if not actor["moving"] or actor["source_window_path_m"] < EGO_PATH_MIN_M or actor["valid_samples"] != SAMPLE_COUNT:
            continue
        dimensions = meta.get(track_id, {})
        length, width = float(dimensions.get("length", 0)), float(dimensions.get("width", 0))
        if length <= 0 or width <= 0:
            continue
        sample = sample_track(tracks[track_id], first_frame)
        if sample is None:
            continue
        lane_ids, lane_distances, lane_sequence, _ = lane_trace(
            sample, map_data["lane_index"], map_data["cycle_core_lane_ids"]
        )
        center_supported = [inside_any((float(x), float(y)), map_data["polygons"])
                            for x, y in zip(sample["x"], sample["y"])]
        start_lane = next((x for x in lane_ids if x is not None), None)
        goal_lane = next((x for x in reversed(lane_ids) if x is not None), None)
        route_ok = (reachable(map_data["graph"], start_lane, goal_lane)
                    if start_lane is not None and goal_lane is not None else False)
        events, core_measure = map_phase_events(
            sample, lane_ids, lane_distances, map_data["graph"],
            map_data["cycle_core_lane_ids"], map_data["cycle_core_center_xy_m"],
            map_data["cycle_incoming_lane_ids"], map_data["cycle_outgoing_lane_ids"],
        )
        if not site0 and not events and core and not any(lane_id in incoming for lane_id in lane_ids):
            continue
        if not site0 and not events and core and incoming:
            incoming_samples = [i for i, lane_id in enumerate(lane_ids) if lane_id in incoming]
            if len(incoming_samples) >= 10:
                core_lanes = [map_data["lanes"][lane_id] for lane_id in core]
                progress = []
                for i in incoming_samples:
                    point = (float(sample["x"][i]), float(sample["y"][i]))
                    progress.append(min(map_geometry.point_polyline_distance(point, lane["coords"])
                                        for lane in core_lanes))
                improvement = progress[0] - progress[-1]
                if improvement >= MIN_APPROACH_PROGRESS_M:
                    events.append({"family": "mapped_approach_control",
                                   "phase": "incoming_lane_approach_without_cycle_entry",
                                   "sample_index": incoming_samples[0],
                                   "event_frame": float(sample["grid"][incoming_samples[0]]),
                                   "approach_distance_reduction_m": improvement,
                                   "source_start_distance_to_cycle_m": progress[0],
                                   "source_end_distance_to_cycle_m": progress[-1]})
        if site0:
            events = [{"family": "site0_mapped_control", "phase": "moving_vehicle_on_supported_map_at_site_without_cycle_component",
                       "sample_index": 45, "event_frame": float(sample["grid"][45]),
                       "cycle_semantics_supported": False}]
        source_path = float(actor["source_window_path_m"])
        heading_change = float(abs(sample["heading_rad"][-1] - sample["heading_rad"][0]))
        vehicle = {
                "ego_track_id": track_id,
                "source_class": raw_class,
                "mapped_class": class_map.get(raw_class),
                "length_m": length,
                "width_m": width,
                "sample": sample,
                "lane_ids": lane_ids,
                "lane_distances_m": lane_distances,
                "lane_sequence": lane_sequence,
                "center_map_support_fraction": sum(center_supported) / SAMPLE_COUNT,
                "start_lane_id": start_lane,
                "goal_lane_id": goal_lane,
                "directed_start_goal_reachable": route_ok,
                "source_path_m": source_path,
                "source_center_displacement_m": math.dist((sample["x"][0], sample["y"][0]), (sample["x"][-1], sample["y"][-1])),
                "source_heading_abs_change_rad": heading_change,
                "source_max_speed_mps": float(np.hypot(sample["vx"], sample["vy"]).max()),
                "core_measure": core_measure,
            }
        candidate_vehicles.append(vehicle)
        for event in events:
            event_index = int(event.get("sample_index", 45))
            ego_records.append({**vehicle, "event": event,
                               "event_index": event_index,
                               "event_frame": float(event["event_frame"])})

    # Crosswalk labels require an actual center-path transit through a mapped
    # polygon. Vehicle distance only pairs the source crossing with a vehicle;
    # it is not a yielding or right-of-way label.
    transits = crosswalk_transits(tracks, meta, map_data["crosswalk_polygons"])
    for transit in transits:
        target_id = int(transit["target_track_id"])
        target_ctx = context_by_id.get(target_id)
        if not target_ctx or target_ctx["valid_samples"] < 2 or not target_ctx["moving"]:
            continue
        target_rows = tracks[target_id]
        target_at = target_rows[np.argmin(np.abs(target_rows[:, 0] - transit["event_frame"]))]
        pair_choices = []
        for ego in candidate_vehicles:
            event_index = min(range(SAMPLE_COUNT), key=lambda i: abs(float(grid[i]) - transit["event_frame"]))
            distance = math.dist((float(ego["sample"]["x"][event_index]), float(ego["sample"]["y"][event_index])),
                                 (float(target_at[1]), float(target_at[2])))
            if distance <= MAX_CROSSWALK_COPRESENCE_M:
                pair_choices.append((distance, int(ego["ego_track_id"]), ego, event_index))
        for distance, ego_id, ego, event_index in sorted(pair_choices, key=lambda row: (row[0], row[1])):
            crossing = dict(transit,
                            family="vru_crosswalk_transit_copresence",
                            phase="mapped_vru_crosswalk_transit_with_concurrent_vehicle_source_track",
                            event_frame=float(transit["event_frame"]),
                            vehicle_vru_center_distance_m=distance,
                            right_of_way="unknown; source geometry and co-presence do not establish right-of-way or yielding")
            ego_records.append(dict(ego, event=crossing, event_index=event_index,
                                    event_frame=float(transit["event_frame"]),
                                    designated_target_track_id=target_id))

    # A task window gets one phase: earliest measured event; exact time ties
    # use the versioned family order, then stable actor IDs.
    family_priority = {name: i for i, name in enumerate((
        "vru_crosswalk_transit_copresence", "mapped_entry", "mapped_exit",
        "mapped_circulation", "mapped_approach_control", "site0_mapped_control"))}
    ego_records.sort(key=lambda row: (row["event_frame"], family_priority.get(row["event"]["family"], 99),
                                      row["ego_track_id"], row.get("designated_target_track_id", -1)))
    exclusions = Counter()
    selected = None
    selected_physical = None
    for candidate in ego_records:
        ego_id = candidate["ego_track_id"]
        target_id = candidate.get("designated_target_track_id")
        identity = dict(identity_base, ego_track_id=ego_id, family=candidate["event"]["family"])
        # A hard source map gate uses the original source dimensions and 10 Hz
        # oriented footprint at every eligible ego sample.
        outside = source_box_map_gate(candidate["sample"], candidate["length_m"],
                                      candidate["width_m"], map_data["polygons"])
        if outside:
            exclusions["ego_box_outside_supported_road_polygon"] += 1
            continue
        if candidate["center_map_support_fraction"] < 1.0:
            exclusions["ego_center_outside_supported_road_polygon"] += 1
            continue
        if not candidate["directed_start_goal_reachable"] and candidate["event"]["family"] not in ("mapped_entry", "mapped_exit", "mapped_circulation"):
            exclusions["source_start_goal_route_unreachable"] += 1
            continue
        if target_id is not None:
            target_rows = tracks.get(target_id)
            target = context_by_id.get(target_id)
            if target_rows is None or target is None or not target["moving"] or target["valid_samples"] < 2:
                exclusions["designated_vru_not_converter_context"] += 1
                continue
            if np.any(np.diff(target_rows[:, 0]) != 1):
                exclusions["designated_vru_source_gap"] += 1
                continue
        selected, selected_physical = candidate, {
            "ego_box_outside_sample_indices": outside,
            "ego_box_supported_all_samples": not outside,
            "ego_source_center_supported_fraction": candidate["center_map_support_fraction"],
            "source_route_directed_start_goal_reachable": candidate["directed_start_goal_reachable"],
        }
        break
    if selected is None:
        reason = ",".join(sorted(exclusions)) or "no_source_measured_eligible_phase"
        return None, {"window_index": window_index, "first_frame": first_frame,
                      "last_frame": last_frame, "source_raw_row_count": len(raw_window_rows),
                      "reason": reason, "exclusion_counts": dict(sorted(exclusions.items())),
                      "source_context_actor_count": len(context),
                      "source_moving_context_actor_count": len(moving_context_ids),
                      "adapter_gap_blocker_track_ids": sorted(map(int, all_window_gaps))[:100]}

    ego_id = int(selected["ego_track_id"])
    target_id = selected.get("designated_target_track_id")
    family = selected["event"]["family"]
    identity = dict(identity_base, ego_track_id=ego_id, family=family)
    identity_sha = source_window_identity_sha256(identity)
    row_ids = full_source_context_ids(
        context,
        designated_track_ids=[ego_id],
        stricter_track_ids=([int(target_id)] if target_id is not None else []),
    )
    context_actor_ids = sorted(context_by_id)
    selected_context = [context_by_id[track_id] for track_id in context_actor_ids]
    selected_masks = {track_id: masks_by_id[str(track_id)] for track_id in row_ids if str(track_id) in masks_by_id}
    # Detect converter-source gaps independently of family assignment; expose
    # these as later technical risk instead of replacing or hiding the row.
    gap_blockers = sorted(map(int, all_window_gaps))
    source_event = dict(selected["event"])
    source_event.update({
        "ego_source_class": selected["source_class"],
        "ego_dimensions_m": {"length": selected["length_m"], "width": selected["width_m"]},
        "ego_source_path_m": selected["source_path_m"],
        "ego_source_displacement_m": selected["source_center_displacement_m"],
        "ego_source_max_speed_mps": selected["source_max_speed_mps"],
        "ego_source_heading_abs_change_rad": selected["source_heading_abs_change_rad"],
        "ego_source_sample_coverage": SAMPLE_COUNT,
        "ego_start_lane_id": selected["start_lane_id"],
        "ego_goal_lane_id": selected["goal_lane_id"],
        "ego_lane_sequence": selected["lane_sequence"],
        "directed_start_goal_route_reachable": selected["directed_start_goal_reachable"],
        **selected["core_measure"],
        **selected_physical,
    })
    if target_id is not None:
        source_event["designated_target_track_id"] = int(target_id)
        source_event["designated_target_class"] = meta[int(target_id)]["class"]
    source_event["phase_rule"] = "per fixed 9-second crop, choose the earliest eligible measured source phase; ties use fixed family priority then ego/target IDs"
    row = {
        **identity,
        "identity_sha256": identity_sha,
        "dataset_identity": {"dataset": DATASET, "version": VERSION},
        "phase": source_event["phase"],
        "phase_event_frame": float(source_event["event_frame"]),
        "phase_event_time_s_from_recording_origin": float(source_event["event_frame"]) / 25.0,
        "target_track_id": int(target_id) if target_id is not None else None,
        "source_eligibility_status": "eligible_source_only",
        "source_eligibility_reasons": [
            "ego has 91/91 valid 10 Hz source samples",
            "ego source path is at least 10 m",
            "ego has positive source dimensions",
            "ego oriented source box remains inside supported road polygons for all 91 samples",
            "candidate phase is measured from source trajectory and pinned map geometry",
        ],
        "source_window_rows_sha256": source_window_rows_sha256(identity, raw_window_rows),
        "source_window_raw_row_count": len(raw_window_rows),
        "source_files": source_files,
        "source_recording_meta": {
            "frame_rate_hz": float(source_meta["frameRate"]),
            "source_origin_utm_m": {"x": float(source_meta["xUtmOrigin"]),
                                     "y": float(source_meta["yUtmOrigin"]), "zone": 32},
            "duration_s": float(source_meta["duration"]),
        },
        "source_map": {
            "lanelet2_path": map_data["lanelet2_path"],
            "opendrive_path": map_data["opendrive_path_str"],
            "lanelet2_sha256": map_data["lanelet2_sha256"],
            "opendrive_sha256": map_data["opendrive_sha256"],
            "lanelet_subtype_counts": map_data["lanelet_subtype_counts"],
            "cycle_core_lane_ids": map_data["cycle_core_lane_ids"],
            "cycle_core_center_xy_m": map_data["cycle_core_center_xy_m"],
            "cycle_core_angle_coverage_deg": map_data["cycle_core_angle_coverage_deg"],
            "cycle_incoming_lane_ids": map_data["cycle_incoming_lane_ids"],
            "cycle_outgoing_lane_ids": map_data["cycle_outgoing_lane_ids"],
            "crosswalk_ids": sorted(map_data["crosswalk_polygons"]),
        },
        "source_phase_evidence": source_event,
        "source_context_definition": {
            "tool": "geotransfer_gap.corpus.source_only_protocol.source_context_actors",
            "sample_spacing_source_frames": SAMPLE_SPACING,
            "sample_count": SAMPLE_COUNT,
            "context_crop_inclusive_source_frames": [first_frame, last_frame],
            "moving_path_min_m": MOVING_PATH_MIN_M,
            "ego_path_min_m": EGO_PATH_MIN_M,
            "full_source_context_track_ids": row_ids,
            "moving_source_context_track_ids": sorted(moving_context_ids),
            "converter_context_actor_ids": context_actor_ids,
            "moving_converter_context_track_ids": moving_context_ids,
            "context_actor_measurements": selected_context,
            "actor_sample_masks": selected_masks,
            "source_class_mapping": "raw rounD class mapped using LevelXSource.PROFILES[round] before the shared source-context helper",
            "radius_cut": False,
        },
        "known_source_converter_blockers": {
            "track_gap_track_ids": gap_blockers,
            "interpretation": "all source actors with an internal raw-frame gap in this crop; these are retained as explicit conversion risk, not silently removed or replaced",
        },
        "source_measurement_units": {
            "source_frame_rate_hz": 25,
            "source_time_s": "frame / 25",
            "position_path_dimensions_distance": "m",
            "velocity": "m/s",
            "heading_source": "degrees; converted to unwrapped radians for angle measurements",
        },
        "selection_score": {
            "phase_valid_fraction": 1.0,
            "map_support_fraction": float(selected["center_map_support_fraction"]),
            "evidence_fraction": 1.0,
            "event_strength": float(min(1.0, max(0.0, selected["source_path_m"] / 50.0))),
        },
        "selection_rank_key": list(stable_candidate_sort_key({**identity,
            "identity_sha256": identity_sha, "source_window_rows_sha256": source_window_rows_sha256(identity, raw_window_rows),
            "selection_score": {"phase_valid_fraction": 1.0,
                                "map_support_fraction": float(selected["center_map_support_fraction"]),
                                "evidence_fraction": 1.0,
                                "event_strength": float(min(1.0, max(0.0, selected["source_path_m"] / 50.0)))}})),
        "right_of_way_and_behavior_semantics": (
            "Unknown. Source co-presence, proximity, crosswalk transit, and map geometry do not establish right-of-way, yielding, intent, compliance, or safe behavior."
        ),
        "source_status": "preregistered_source_candidate_only",
        "native_status": "not_run",
        "conversion_status": "not_run",
    }
    row["full_source_context_track_ids"] = row_ids
    return row, {"window_index": window_index, "first_frame": first_frame,
                 "last_frame": last_frame, "source_raw_row_count": len(raw_window_rows),
                 "reason": None, "source_context_actor_count": len(context),
                 "source_moving_context_actor_count": len(moving_context_ids),
                 "adapter_gap_blocker_track_ids": gap_blockers,
                 "phase_family": family, "ego_track_id": ego_id,
                 "target_track_id": target_id, "identity_sha256": identity_sha}


def load_recording_files(source, recording):
    base = source.root / "data"
    meta_rows = read_csv_rows(base / f"{recording:02d}_tracksMeta.csv")
    meta = {int(row["trackId"]): row for row in meta_rows}
    record_meta = read_csv_rows(base / f"{recording:02d}_recordingMeta.csv")[0]
    return meta, record_meta


def catalog_recording(source, recording):
    meta, record_meta = load_recording_files(source, recording)
    unknown_classes = sorted({row["class"] for row in meta.values()} - set(source.profile["classes"]))
    if unknown_classes:
        raise ValueError(f"unsupported rounD source classes in recording {recording}: {unknown_classes}")
    site = int(record_meta["locationId"])
    if float(record_meta["frameRate"]) != 25.0:
        raise ValueError(f"unsupported rounD frame rate for recording {recording}: {record_meta['frameRate']}")
    map_data = load_map(source, recording, record_meta)
    source_files = recording_file_inputs(source, recording, record_meta, map_data)
    tracks_path = source.root / "data" / f"{recording:02d}_tracks.csv"
    frame = pd.read_csv(tracks_path, dtype=str, keep_default_na=False)
    raw_columns = list(frame.columns)
    if not set(("trackId", "frame", "xCenter", "yCenter", "heading", "xVelocity", "yVelocity")) <= set(frame.columns):
        raise ValueError(f"unexpected track schema in {tracks_path}")
    frame["frame_num"] = pd.to_numeric(frame["frame"], errors="raise").astype(np.int64)
    max_frame = int(frame["frame_num"].max())
    frame["window_start"] = (frame["frame_num"] // WINDOW_STRIDE) * WINDOW_STRIDE
    frame["window_offset"] = frame["frame_num"] - frame["window_start"]
    eligible = frame.loc[(frame["window_offset"] <= WINDOW_FRAMES)
                         & (frame["window_start"] + WINDOW_FRAMES <= max_frame)]
    window_rows, exclusions, all_candidates = [], [], []
    family_supply = Counter()
    total_windows = 0
    # Per-source recording crop; fixed 20-second starts provide a reproducible
    # temporal grid with at least 11 seconds between 9-second crops.
    for window_index, (first_frame, crop) in enumerate(
            eligible.groupby("window_start", sort=True, observed=True)):
        first_frame = int(first_frame)
        last_frame = first_frame + WINDOW_FRAMES
        if crop.empty:
            exclusions.append({"window_index": window_index, "first_frame": first_frame,
                               "last_frame": last_frame, "reason": "no_raw_source_rows_in_crop"})
            continue
        raw_window_rows = crop[raw_columns].to_dict(orient="records")
        crop_numeric = crop.copy()
        for column in ("xCenter", "yCenter", "heading", "xVelocity", "yVelocity"):
            crop_numeric[column] = pd.to_numeric(crop_numeric[column], errors="raise")
        candidate, summary = process_window(
            recording, site, first_frame, crop_numeric, meta, record_meta,
            map_data, source_files, window_index, source.profile["classes"], raw_window_rows,
        )
        total_windows += 1
        if candidate is None:
            exclusions.append(summary)
        else:
            all_candidates.append(candidate)
            family_supply[candidate["family"]] += 1
            window_rows.append(summary)
    # Compute release inputs and class/site inventory directly from raw source.
    class_counts = Counter(row["class"] for row in meta.values())
    return {
        "recording": recording,
        "site": site,
        "recording_meta": {
            "recordingId": int(record_meta["recordingId"]),
            "locationId": site,
            "frameRate": float(record_meta["frameRate"]),
            "duration_s": float(record_meta["duration"]),
            "numTracks": int(record_meta["numTracks"]),
            "numVehicles": int(record_meta["numVehicles"]),
            "numVRUs": int(record_meta["numVRUs"]),
            "source_origin_utm_m": {"x": float(record_meta["xUtmOrigin"]),
                                     "y": float(record_meta["yUtmOrigin"]), "zone": 32},
        },
        "source_files": source_files,
        "recording_file_sha256": {key: value["sha256"] for key, value in source_files.items()},
        "source_class_counts": dict(sorted(class_counts.items())),
        "map_summary": {
            "lanelet2_path": map_data["lanelet2_path"],
            "opendrive_path": map_data["opendrive_path_str"],
            "lanelet2_sha256": map_data["lanelet2_sha256"],
            "opendrive_sha256": map_data["opendrive_sha256"],
            "lanelet_subtype_counts": map_data["lanelet_subtype_counts"],
            "road_lanelet_count": len(map_data["lanes"]),
            "directed_link_count": sum(len(row) for row in map_data["graph"].values()),
            "directed_scc_sizes": sorted((len(row) for row in strongly_connected_components(map_data["graph"])), reverse=True)[:10],
            "cycle_core_lane_ids": map_data["cycle_core_lane_ids"],
            "cycle_core_center_xy_m": map_data["cycle_core_center_xy_m"],
            "cycle_core_angle_coverage_deg": map_data["cycle_core_angle_coverage_deg"],
            "cycle_incoming_lane_ids": map_data["cycle_incoming_lane_ids"],
            "cycle_outgoing_lane_ids": map_data["cycle_outgoing_lane_ids"],
            "crosswalk_ids": sorted(map_data["crosswalk_polygons"]),
        },
        "source_window_grid": {"window_source_frames_inclusive": [0, WINDOW_FRAMES],
                                "window_duration_s": WINDOW_FRAMES / 25.0,
                                "stride_source_frames": WINDOW_STRIDE,
                                "stride_s": WINDOW_STRIDE / 25.0,
                                "window_count_with_raw_rows": total_windows},
        "family_supply": dict(sorted(family_supply.items())),
        "candidate_count": len(all_candidates),
        "source_exclusion_counts": dict(sorted(Counter(row.get("reason", "unknown") for row in exclusions).items())),
        "source_exclusions": exclusions,
        "candidates": all_candidates,
    }


def independent_reserves(selection, minimum_gap_frames=MIN_GAP_FRAMES, limit=48):
    primaries = selection["primaries"]
    retained = list(primaries)
    out = []
    for row in selection["reserves"]:
        conflicts = independence_conflicts(row, retained, minimum_gap_frames)
        if conflicts:
            continue
        copy = dict(row)
        copy["independence_conflicts_with_primary_and_prior_reserves"] = []
        copy["replacement_authorized"] = False
        out.append(copy)
        retained.append(row)
        if len(out) >= limit:
            break
    return out


def compact_candidate(row):
    """Keep the complete candidate order while avoiding repeated actor arrays."""
    context = row["source_context_definition"]
    return {
        key: row[key] for key in (
            "dataset", "version", "site", "recording", "ego_track_id", "family",
            "first_frame", "last_frame", "identity_sha256", "dataset_identity",
            "candidate_preselection_order", "batch", "batch_rank", "global_selection_order",
            "reserve_order", "selection_disposition", "selection_reason",
            "independence_conflicts_with_primary", "replacement_authorized",
            "phase", "phase_event_frame", "phase_event_time_s_from_recording_origin",
            "target_track_id", "source_eligibility_status", "source_eligibility_reasons",
            "source_window_rows_sha256", "source_window_raw_row_count", "source_files",
            "source_recording_meta", "source_map", "source_phase_evidence",
            "known_source_converter_blockers", "source_measurement_units", "selection_score",
            "selection_rank_key", "right_of_way_and_behavior_semantics", "source_status",
            "native_status", "conversion_status",
        ) if key in row
    } | {
        "full_source_context_track_ids": row["full_source_context_track_ids"],
        "source_context_counts": {
            "converter_context_actor_count": len(context["converter_context_actor_ids"]),
            "moving_converter_context_actor_count": len(context["moving_converter_context_track_ids"]),
            "full_source_context_track_count": len(context["full_source_context_track_ids"]),
        },
        "actor_sample_mask_sha256": {
            track_id: measurement["sha256"]
            for track_id, measurement in context["actor_sample_masks"].items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=SOURCE_ROOT_DEFAULT)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--fresh", action="store_true", help="require a previously unused output directory")
    args = parser.parse_args()
    args.output_dir = args.output_dir.resolve()
    if args.fresh and args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise SystemExit(f"refusing to overwrite non-empty output directory: {args.output_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    source = LevelXSource(DATASET, args.source_root)
    recording_receipts, candidates = [], []
    for recording in RECORDINGS:
        receipt = catalog_recording(source, recording)
        candidates.extend(receipt.pop("candidates"))
        recording_receipts.append(receipt)
        print(f"recording={recording:02d} site={receipt['site']} candidate_rows={receipt['candidate_count']} family_supply={receipt['family_supply']}", flush=True)
    if not candidates:
        raise SystemExit("source-only catalog produced no eligible task candidates")
    candidates.sort(key=stable_candidate_sort_key)
    for candidate_order, row in enumerate(candidates, 1):
        row["candidate_preselection_order"] = candidate_order
    selection = select_batched_cohort(
        candidates,
        batch_quotas=FAMILY_QUOTAS,
        quota_order=QUOTA_ORDER,
        fallback_order=FALLBACK_ORDER,
        max_per_site=MAX_PER_SITE,
        max_per_recording=MAX_PER_RECORDING,
        minimum_gap_frames=MIN_GAP_FRAMES,
        batch_names=("B1", "B2"),
    )
    batch_ranks = Counter()
    for global_order, row in enumerate(selection["primaries"], 1):
        batch_ranks[row["batch"]] += 1
        row["global_selection_order"] = global_order
        row["batch_rank"] = batch_ranks[row["batch"]]
    independent = independent_reserves(selection)
    all_family_supply = Counter(row["family"] for row in candidates)
    site_supply = Counter(str(row["site"]) for row in candidates)
    recording_supply = Counter(str(row["recording"]) for row in candidates)
    primaries_by_batch = {batch: [row for row in selection["primaries"] if row["batch"] == batch]
                          for batch in ("B1", "B2")}
    primary_distribution = {
        batch: {
            "site": dict(sorted(Counter(int(row["site"]) for row in rows).items())),
            "recording": dict(sorted(Counter(int(row["recording"]) for row in rows).items())),
            "family": dict(sorted(Counter(row["family"] for row in rows).items())),
        }
        for batch, rows in primaries_by_batch.items()
    }
    selection_summary = {
        "schema": "geotransfer-gap-round-source-batch-v1",
        "namespace": "round_w5_source_batch_v1",
        "dataset_identity": {"dataset": DATASET, "version": VERSION},
        "selection_status": "frozen_source_only_no_outcomes",
        "primary_target_per_batch": sum(FAMILY_QUOTAS.values()),
        "primary_count": len(selection["primaries"]),
        "primary_count_by_batch": selection["batch_counts"],
        "primary_count_by_site": selection["site_counts"],
        "primary_count_by_recording": selection["recording_counts"],
        "primary_count_by_family": dict(sorted(Counter(row["family"] for row in selection["primaries"]).items())),
        "primary_distribution_by_batch": primary_distribution,
        "source_candidate_supply_by_family": dict(sorted(all_family_supply.items())),
        "source_candidate_supply_by_site": dict(sorted((int(k), v) for k, v in site_supply.items())),
        "source_candidate_supply_by_recording": dict(sorted((int(k), v) for k, v in recording_supply.items())),
        "batch_quotas_per_batch": FAMILY_QUOTAS,
        "batch_quota_order": list(QUOTA_ORDER),
        "fallback_order": list(FALLBACK_ORDER),
        "site_cap": MAX_PER_SITE,
        "recording_cap": MAX_PER_RECORDING,
        "site_weighting_policy": (
            "rounD has 22 site-0 recordings and one recording at each of sites 1 and 2. "
            "The global 14-per-site and 6-per-recording caps permit 12/6/6 or 14/5/5 "
            "at 24 rows while retaining site/recording diversity. The selector may return "
            "an exact source-supply shortfall; it does not relax independence."
        ),
        "minimum_gap_frames": MIN_GAP_FRAMES,
        "minimum_gap_seconds": MIN_GAP_FRAMES / 25.0,
        "window_frames_inclusive": WINDOW_FRAMES,
        "window_duration_s": WINDOW_FRAMES / 25.0,
        "window_stride_frames": WINDOW_STRIDE,
        "window_stride_s": WINDOW_STRIDE / 25.0,
        "phase_rule": "one phase per source window; earliest eligible event in the crop wins, with fixed family priority for exact-time ties and then ego/target IDs",
        "crosswalk_pairing_rule": f"target must traverse an emitted crosswalk polygon center path; choose the nearest fully source-supported moving vehicle ego at event frame within {MAX_CROSSWALK_COPRESENCE_M} m; label co-presence only, never yielding",
        "source_context_rule": "shared source_context_actors after rounD raw-to-native class mapping; all converter-context actors retained; no radius truncation; moving actors use >=1 m source path; ego and designated target are unioned into identity list",
        "moving_context_track_ids": "all full-source converter-context tracks with >=1.0 m raw path in the 226-row inclusive source crop; class/row/valid-sample rules from source_context_actors; the named ego and target are added even if a caller changes the moving threshold",
        "task_outcome_rule": "no source candidate receives a planner, policy, yielding, right-of-way, or success label",
        "reserves": {
            "reserve_order_count": len(selection["reserves"]),
            "independent_reserve_count": len(independent),
            "independent_reserve_limit": 48,
            "technical_replacement_authorized": False,
            "rule": "ordered reserve identities are immutable; no automatic technical replacements; any later use requires a separately reviewed prospective amendment",
        },
        "selection_helper": {
            "path": "src/geotransfer_gap/sources/levelx_task_selection.py",
            "sha256": sha256_file(Path(__file__).resolve().parents[1] / "src/geotransfer_gap/sources/levelx_task_selection.py"),
        },
        "candidate_selection_sha256": hashlib.sha256(json.dumps(
            [row["identity_sha256"] for row in selection["primaries"]], separators=(",", ":")
        ).encode()).hexdigest(),
        "independence_pass": selection["independence_pass"],
        "batch_shortfalls": selection["batch_shortfalls"],
        "limitations": [
            "The site-0 map has no multi-lane strongly connected cycle component and no emitted crosswalk polygons; its candidates are mapped moving controls without a roundabout-phase claim.",
            "Only sites 1 and 2 provide source-map cycle components and emitted crosswalk polygons in this representation.",
            "rounD tracks have no source laneletId; route/phase assignments use nearest supported lane geometry and exact directed map edges, with the distance and route evidence retained.",
            "Crosswalk co-presence does not establish legal right-of-way, driver perception, yielding intent, or compliance.",
            "W4 simulator/rollout outcomes and all converted outputs are excluded from this catalog; all technical stages remain not run.",
        ],
    }
    primary_lookup = {row["identity_sha256"]: row for row in selection["primaries"]}
    reserve_lookup = {row["identity_sha256"]: row for row in selection["reserves"]}
    catalog_rows = []
    for candidate in candidates:
        identity_sha = candidate["identity_sha256"]
        enriched = dict(candidate)
        if identity_sha in primary_lookup:
            selected_row = primary_lookup[identity_sha]
            enriched.update({key: selected_row[key] for key in (
                "batch", "batch_rank", "global_selection_order", "selection_reason"
            )})
            enriched["selection_disposition"] = "primary"
        else:
            reserved_row = reserve_lookup[identity_sha]
            enriched["reserve_order"] = reserved_row["reserve_order"]
            enriched["independence_conflicts_with_primary"] = reserved_row[
                "independence_conflicts_with_primary"
            ]
            enriched["replacement_authorized"] = False
            enriched["selection_disposition"] = "reserve_only"
        catalog_rows.append(compact_candidate(enriched))
    files = {
        "recording_inventory.json": {"recordings": recording_receipts},
        "candidate_catalog.json": {"schema": "geotransfer-gap-round-source-candidate-catalog-v1",
                                   "dataset_identity": {"dataset": DATASET, "version": VERSION},
                                   "candidate_count": len(candidates), "candidates": catalog_rows},
        "primary_batches.json": {"schema": "geotransfer-gap-round-source-primary-batches-v1",
                                 "selection": selection_summary,
                                 "primaries": selection["primaries"],
                                 "reserves": [compact_candidate(row) for row in selection["reserves"]],
                                 "independent_reserve_order": independent,
                                 "independence_pairs": selection["independence_pairs"]},
        "selection_summary.json": selection_summary,
    }
    # The output directory is immutable by design: every path must be fresh.
    for name, value in files.items():
        path = args.output_dir / name
        if path.exists():
            raise FileExistsError(f"refusing to overwrite frozen source output: {path}")
        write_json(path, value)
    worktree_root = Path(__file__).resolve().parents[1]
    project_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=worktree_root, check=True,
        text=True, capture_output=True,
    ).stdout.strip()
    dirty_status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=worktree_root, check=True,
        text=True, capture_output=True,
    ).stdout.strip()
    output_receipt = {
        "schema": "geotransfer-gap-round-source-run-receipt-v1",
        "source_root": str(source.root),
        "dataset_identity": source.identity,
        "project_commit": project_head,
        "project_worktree_dirty": bool(dirty_status),
        "source_selection_tool_sha256": sha256_file(Path(__file__)),
        "selection_helper_sha256": sha256_file(worktree_root / "src/geotransfer_gap/sources/levelx_task_selection.py"),
        "input_release_files": {name: sha256_file(source.root / "data" / name)
                                for name in ("00_recordingMeta.csv", "00_tracksMeta.csv")},
        "output_sha256": {path.name: sha256_file(path) for path in sorted(args.output_dir.glob("*.json"))},
        "selection_summary_sha256": sha256_file(args.output_dir / "selection_summary.json"),
        "primary_count": len(selection["primaries"]),
        "primary_count_by_batch": selection["batch_counts"],
        "independent_reserve_count": len(independent),
        "output_dir": str(args.output_dir),
    }
    receipt_path = args.output_dir / "run_receipt.json"
    if receipt_path.exists():
        raise FileExistsError(f"refusing to overwrite frozen source output: {receipt_path}")
    write_json(receipt_path, output_receipt)
    output_receipt["receipt_sha256"] = sha256_file(receipt_path)
    print(json.dumps(output_receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
