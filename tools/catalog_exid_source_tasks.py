#!/usr/bin/env python3
"""Bounded source-only discovery and freeze for exiD v2.1 task phases.

This tool reads the licensed source tree and accepted W4 receipts only. It does
not convert scenes, load a simulator, inspect planner outcomes, or mutate source
files. Discovery geometry is deliberately exiD-specific; cohort/provenance
helpers are shared through geotransfer_gap.sources.levelx_task_selection.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
import resource
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import geotransfer_gap.sources.levelx as levelx_module
from geotransfer_gap.maps import lanelet as map_geometry
from geotransfer_gap.sources.levelx import LevelXSource, PROFILES
from geotransfer_gap.sources.levelx_task_selection import (
    canonical_sha256,
    full_source_context_ids,
    select_batched_cohort,
    source_mask_sha256,
    source_window_identity_sha256,
    source_window_rows_sha256,
)


REPO = Path(__file__).resolve().parents[1]


def main_repository() -> Path:
    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=REPO, text=True).strip()
    return Path(common).resolve().parent


MAIN_REPO = main_repository()
PROTOCOL_DEFAULT = REPO / "docs/audits/w5a_exid_source_expansion_protocol_v4.json"
SOURCE_DEFAULT = MAIN_REPO.parent / "data/levelxdata"
W4_HELPER_REL = Path(
    "runs/geographic_failure_multidataset/worktrees/levelx-native-pilot/src/"
    "geotransfer_gap/corpus/source_only_protocol.py"
)
W4_RECEIPT_REL = Path("runs/geographic_failure_multidataset/levelx_native_pilot/reports/exid_native_completion_v1.json")
W4_MAP_RECEIPTS = {
    "exid_site1": "163b57e6e6d64ba1ed1da4d5f094e76755753a7c702442b36ed1e5607e73e4cb",
    "exid_site4": "bb473e2db0f5bb188aef5849aca4e76fc7e6317dda730a9a3cc7de767cc63595",
    "exid_site6": "ad657a4271f388f37ac8acfbb618a2f8172b53dc87bd77fbf36c890c0ff7da1d",
}
WINDOW_FRAMES = 225
PHASE_ROWS = 226
OUTPUT_SAMPLES = 91
SAMPLE_SPACING = 2.5
EVENT_OFFSET = 50
MIN_FOLLOW_ROWS = math.ceil(PHASE_ROWS * 0.8)
MIN_MAP_ROWS = math.ceil(OUTPUT_SAMPLES * 0.95)
MIN_BRAKE_ROWS = 13
MIN_STOP_ROWS = 25
FAMILY_ORDER = (
    "uncontested_control", "longitudinal_following", "leader_braking",
    "leader_stop", "entry_merge", "exit", "lane_change_interaction",
)
FALLBACK_ORDER = (
    "longitudinal_following", "uncontested_control", "leader_braking",
    "leader_stop", "lane_change_interaction", "entry_merge", "exit",
)
BATCH_QUOTAS = {
    "uncontested_control": 2,
    "longitudinal_following": 2,
    "leader_braking": 2,
    "leader_stop": 1,
    "entry_merge": 2,
    "exit": 1,
    "lane_change_interaction": 2,
}
_PHASE_ROWS_CACHE = {}


def frame_to_row_entries(tracks):
    """Index raw rows by source frame without changing per-track row order."""
    index = defaultdict(list)
    for track_id, rows in tracks.items():
        track_id = int(track_id)
        for row in rows:
            index[int(row["frame"])].append((track_id, row))
    return index


class BudgetStop(RuntimeError):
    def __init__(self, reason, recording, evidence):
        super().__init__(reason)
        self.recording = int(recording)
        self.evidence = evidence


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_state(path: Path) -> dict:
    stat = path.stat()
    return {"device": stat.st_dev, "inode": stat.st_ino, "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns}


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def available_ram_bytes() -> dict:
    values = {}
    with Path("/proc/meminfo").open() as stream:
        for line in stream:
            key, value = line.split(":", 1)
            if key in {"MemAvailable", "MemTotal"}:
                values[key] = int(value.strip().split()[0]) * 1024
    return values


def parse_int(value, default=None):
    try:
        number = float(value)
        if not math.isfinite(number) or number != int(number):
            return default
        return int(number)
    except (TypeError, ValueError):
        return default


def parse_float(value, default=None):
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError):
        return default


def read_one_csv_row(path: Path) -> tuple[dict, str]:
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
    if len(rows) != 1:
        raise ValueError(f"expected one metadata row, found {len(rows)}: {path}")
    return rows[0], sha256(path)


def scan_tracks_csv(path: Path, expected_recording: int, *, size_cap: int) -> dict:
    """Hash/count one-record-per-line LevelX CSV before the bounded loader pass."""
    state_before = file_state(path)
    if state_before["size_bytes"] > size_cap:
        raise BudgetStop("tracks_csv_byte_cap", expected_recording, {
            "path": str(path), "size_bytes": state_before["size_bytes"], "cap_bytes": size_cap,
        })
    digest = hashlib.sha256()
    fields = None
    positions = {}
    rows = 0
    recording_ids = set()
    track_ids = set()
    frame_min, frame_max = None, None
    malformed = []
    with path.open("rb") as stream:
        for line_number, raw in enumerate(stream, 1):
            digest.update(raw)
            try:
                parsed = next(csv.reader([raw.decode("utf-8-sig")]))
            except (UnicodeDecodeError, csv.Error) as error:
                malformed.append({"line": line_number, "reason": f"csv_decode:{type(error).__name__}"})
                break
            if line_number == 1:
                fields = parsed
                positions = {name: fields.index(name) for name in ("recordingId", "trackId", "frame")
                             if name in fields}
                missing = {"recordingId", "trackId", "frame"} - set(positions)
                if missing:
                    malformed.append({"line": 1, "reason": "missing_required_columns", "columns": sorted(missing)})
                    break
                continue
            if not parsed or (len(parsed) == 1 and not parsed[0]):
                continue
            rows += 1
            if len(parsed) != len(fields):
                malformed.append({"line": line_number, "reason": "field_count_mismatch",
                                  "observed": len(parsed), "expected": len(fields)})
                break
            rec = parse_int(parsed[positions["recordingId"]])
            tid = parse_int(parsed[positions["trackId"]])
            frame = parse_int(parsed[positions["frame"]])
            if rec is None or tid is None or frame is None:
                malformed.append({"line": line_number, "reason": "invalid_record_identity_or_frame"})
                break
            recording_ids.add(rec)
            track_ids.add(tid)
            frame_min = frame if frame_min is None else min(frame_min, frame)
            frame_max = frame if frame_max is None else max(frame_max, frame)
    state_after = file_state(path)
    if state_before != state_after:
        raise RuntimeError(f"source changed while reading (read-only input contract): {path}")
    return {
        "sha256": digest.hexdigest(),
        "size_bytes": state_before["size_bytes"],
        "data_rows": rows,
        "recording_ids": sorted(recording_ids),
        "track_ids": sorted(track_ids),
        "frame_min": frame_min,
        "frame_max": frame_max,
        "malformed_rows": malformed,
        "state": state_after,
    }


def inventory_recordings(source_root: Path) -> tuple[list[dict], list[dict]]:
    data_dir = source_root / "exiD-dataset-v2.1" / "data"
    metadata_files = sorted(data_dir.glob("*_recordingMeta.csv"), key=lambda path: int(path.name.split("_", 1)[0]))
    inventory, exclusions = [], []
    if not metadata_files:
        raise FileNotFoundError(f"no exiD recording metadata under {data_dir}")
    seen = set()
    for path in metadata_files:
        filename_id = parse_int(path.name.split("_", 1)[0])
        try:
            meta, meta_sha = read_one_csv_row(path)
            recording = parse_int(meta.get("recordingId"))
            site = parse_int(meta.get("locationId"))
            rate = parse_float(meta.get("frameRate"))
            if recording is None or site is None:
                raise ValueError("recordingId/locationId is invalid")
            if filename_id != recording:
                raise ValueError(f"recordingId {recording} does not match filename ID {filename_id}")
            if recording in seen:
                raise ValueError(f"duplicate recording ID {recording}")
            seen.add(recording)
            data_dir = path.parent
            tracks_path = data_dir / f"{recording:02d}_tracks.csv"
            tracks_meta_path = data_dir / f"{recording:02d}_tracksMeta.csv"
            if not tracks_path.is_file() or not tracks_meta_path.is_file():
                exclusions.append({"recording": recording, "site": site,
                                   "reason": "recording_tracks_or_tracksMeta_missing",
                                   "tracks_csv_exists": tracks_path.is_file(),
                                   "tracks_meta_exists": tracks_meta_path.is_file()})
            inventory.append({
                "recording": recording,
                "site": site,
                "frame_rate_hz": rate,
                "duration_s": parse_float(meta.get("duration")),
                "num_tracks_meta": parse_int(meta.get("numTracks")),
                "num_vehicles_meta": parse_int(meta.get("numVehicles")),
                "num_vrus_meta": parse_int(meta.get("numVRUs")),
                "recording_meta_path": str(path),
                "recording_meta_sha256": meta_sha,
                "tracks_csv_path": str(tracks_path),
                "tracks_csv_size_bytes": tracks_path.stat().st_size if tracks_path.is_file() else None,
                "tracks_meta_csv_path": str(tracks_meta_path),
                "tracks_meta_csv_size_bytes": tracks_meta_path.stat().st_size if tracks_meta_path.is_file() else None,
                "source_meta": meta,
            })
        except (OSError, ValueError, csv.Error) as error:
            exclusions.append({"recording_filename": path.name,
                               "reason": "recording_metadata_invalid",
                               "detail": f"{type(error).__name__}: {error}"})
    inventory.sort(key=lambda row: (row["site"], row["recording"]))
    return inventory, exclusions


def select_recordings(inventory: list[dict]) -> list[dict]:
    by_site = defaultdict(list)
    for row in inventory:
        if row["site"] in range(7):
            by_site[int(row["site"])].append(row)
    chosen = []
    for site in sorted(by_site):
        rows = sorted(by_site[site], key=lambda row: int(row["recording"]))
        n = len(rows)
        indices = sorted(set((0, (n - 1) // 2, n - 1)))
        for rank, index in enumerate(indices):
            chosen.append({**rows[index], "selected_rank": rank, "site_recording_count": n,
                           "selected_sorted_index": index})
    chosen.sort(key=lambda row: (row["selected_rank"], row["site"], row["recording"]))
    return chosen


def load_full_context_helper(path: Path, expected_sha: str):
    actual = sha256(path)
    if actual != expected_sha:
        raise SystemExit(f"accepted W4 full-context helper changed: {actual}")
    spec = importlib.util.spec_from_file_location("accepted_w4_source_only_protocol", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.source_context_actors, actual


def token_set(tags: dict) -> set[str]:
    result = set()
    for key, value in tags.items():
        for text in (key, value):
            result.update(part for part in __import__("re").split(r"[^a-z0-9]+", str(text).lower()) if part)
    return result


def lane_change_edges(lanes: dict, osm_path: Path, relation_tags: dict) -> list[dict]:
    osm = ET.parse(osm_path).getroot()
    way_tags = {
        int(way.get("id")): {tag.get("k"): tag.get("v") for tag in way.findall("tag")}
        for way in osm.findall("way")
    }
    result = []
    for source_id, source in sorted(lanes.items()):
        if relation_tags.get(source_id, {}).get("subtype") != "highway":
            continue
        for target_id, target in sorted(lanes.items()):
            if source_id == target_id or relation_tags.get(target_id, {}).get("subtype") != "highway":
                continue
            for side, opposite in (("left", "right"), ("right", "left")):
                shared = source["refs"][side]
                if shared != target["refs"][opposite]:
                    continue
                if source[side + "_nodes"] != target[opposite + "_nodes"]:
                    continue
                marking = way_tags.get(shared, {})
                if marking.get("type") != "line_thin" or marking.get("subtype") != "dashed":
                    continue
                a = np.asarray(source["coords"][1]) - np.asarray(source["coords"][0])
                b = np.asarray(target["coords"][1]) - np.asarray(target["coords"][0])
                denom = float(np.linalg.norm(a) * np.linalg.norm(b))
                if denom <= 0 or float(np.dot(a, b) / denom) <= 0.5:
                    continue
                result.append({"source": int(source_id), "target": int(target_id),
                               "side": side, "shared_boundary_way": int(shared),
                               "marking": marking})
    counts = Counter((row["source"], row["side"]) for row in result)
    return [row for row in result if counts[(row["source"], row["side"])] == 1]


def explicit_ramp_kinds(relation_tags: dict) -> dict[int, str]:
    kinds = {}
    for lane_id, tags in relation_tags.items():
        tokens = token_set(tags)
        if {"on", "ramp"} <= tokens or {"entry", "ramp"} <= tokens or "on_ramp" in tokens:
            kinds[int(lane_id)] = "entry"
        elif {"off", "ramp"} <= tokens or {"exit", "ramp"} <= tokens or "off_ramp" in tokens:
            kinds[int(lane_id)] = "exit"
        elif "ramp" in tokens:
            kinds[int(lane_id)] = "ambiguous_ramp"
    return kinds


def make_map_data(source: LevelXSource, recording: int, recording_meta: dict) -> tuple[dict, dict]:
    lanelet_path, opendrive_path = source.map_paths(recording_meta, recording)
    osm = ET.parse(lanelet_path).getroot()
    relation_tags = {
        int(rel.get("id")): {tag.get("k"): tag.get("v") for tag in rel.findall("tag")}
        for rel in osm.findall("relation")
        if any(tag.get("k") == "type" and tag.get("v") == "lanelet" for tag in rel.findall("tag"))
    }
    road_features, lanes = source.make_roads(recording_meta, recording, edge_mode="none",
                                             emit_crosswalks=False)
    successors = {int(row["id"]): sorted(map(int, row["exit_lanes"]))
                  for row in road_features if row["type"] == "lane"}
    lateral = lane_change_edges(lanes, lanelet_path, relation_tags)
    ramp_kinds = explicit_ramp_kinds(relation_tags)
    context = source.report_context(recording, recording_meta)
    report = {
        "dataset": "exid", "version": "2.1", "site": int(recording_meta["locationId"]),
        "recording": int(recording),
        "lanelet2_path": str(lanelet_path), "lanelet2_sha256": sha256(lanelet_path),
        "opendrive_path": str(opendrive_path), "opendrive_sha256": sha256(opendrive_path),
        "map_registration": context["map_registration"],
        "lanelet_count": len(lanes),
        "directed_successor_count": sum(map(len, successors.values())),
        "dashed_same_direction_lane_change_count": len(lateral),
        "lanelet_subtype_counts": dict(sorted(Counter(tags.get("subtype", "<missing>")
                                                   for tags in relation_tags.values()).items())),
        "explicit_entry_lanelet_ids": sorted(lid for lid, kind in ramp_kinds.items() if kind == "entry"),
        "explicit_exit_lanelet_ids": sorted(lid for lid, kind in ramp_kinds.items() if kind == "exit"),
        "ambiguous_ramp_lanelet_ids": sorted(lid for lid, kind in ramp_kinds.items() if kind == "ambiguous_ramp"),
        "limitations": ["source topology only; no native map loader or route traversal",
                        "map IDs and exit connectivity are source serialization inputs, not native readbacks"],
    }
    obj = {"lanes": lanes, "successors": successors, "lateral_edges": lateral,
           "relation_tags": relation_tags, "ramp_kinds": ramp_kinds,
           "lanelet_path": lanelet_path, "opendrive_path": opendrive_path,
           "report": report}
    return obj, report


def lane_measure(point, heading_deg, lane):
    """Return minimum centerline distance and direction error for a lane."""
    coords = lane["coords"]
    best = None
    for a, b in zip(coords, coords[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        norm2 = dx * dx + dy * dy
        if norm2 <= 1e-12:
            continue
        fraction = min(1.0, max(0.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / norm2))
        projected = (a[0] + fraction * dx, a[1] + fraction * dy)
        distance = math.dist(point, projected)
        tangent = math.degrees(math.atan2(dy, dx))
        error = abs((float(heading_deg) - tangent + 180.0) % 360.0 - 180.0)
        if best is None or distance < best[0]:
            best = (distance, error, tangent)
    return best


def phase_rows(track_rows, first, last):
    cache_key = id(track_rows)
    cache_entry = _PHASE_ROWS_CACHE.get(cache_key)
    if cache_entry is None or cache_entry[0] is not track_rows:
        by_frame = {int(row["frame"]): row for row in track_rows}
        unique_frames = len(by_frame) == len(track_rows)
        _PHASE_ROWS_CACHE[cache_key] = (track_rows, by_frame, unique_frames)
    else:
        by_frame, unique_frames = cache_entry[1], cache_entry[2]
    if not unique_frames:
        return None
    if any(frame not in by_frame for frame in range(first, last + 1)):
        return None
    return [by_frame[frame] for frame in range(first, last + 1)]


def track_frame_map(track_rows, cache=None):
    """Return the exact last-row-per-frame mapping used by the source scan."""
    cache = _PHASE_ROWS_CACHE if cache is None else cache
    cache_key = id(track_rows)
    cache_entry = cache.get(cache_key)
    if cache_entry is None or cache_entry[0] is not track_rows:
        by_frame = {int(row["frame"]): row for row in track_rows}
        cache[cache_key] = (track_rows, by_frame, len(by_frame) == len(track_rows))
        return by_frame
    return cache_entry[1]


def interpolate_phase(source, recording, ego, first, rows, meta):
    frames = first + np.arange(OUTPUT_SAMPLES, dtype=float) * SAMPLE_SPACING
    config = SimpleNamespace(recording=int(recording), ego=int(ego))
    try:
        actor = interpolate_source_actor(source, config, frames, ego, rows, meta)
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        return None, f"accepted_interpolation_error:{type(error).__name__}:{error}"
    if actor is None:
        return None, "accepted_interpolation_returned_none"
    mask = [int(value) for value in actor["valid"]]
    if sum(mask) != OUTPUT_SAMPLES:
        return actor, "ego_interpolation_not_full"
    return actor, None


def interpolate_source_actor(source, config, frames, track_id, rows, track_meta):
    """Call the accepted LevelXSource interpolator with one actor's metadata row."""
    actor_meta = track_meta.get(int(track_id))
    if actor_meta is None:
        raise KeyError(f"missing track metadata for actor {int(track_id)}")
    return source.interpolate_actor(config, frames, int(track_id), rows, actor_meta)


def map_phase_support(rows, map_obj, actor, first_frame):
    count = 0
    reasons = Counter()
    by_frame = {int(row["frame"]): row for row in rows}
    for sample_index, position in enumerate(actor["position"]):
        source_frame = float(first_frame) + SAMPLE_SPACING * sample_index
        source_row = by_frame.get(int(math.floor(source_frame + .5)))
        row = source_row or by_frame.get(int(math.floor(source_frame)))
        if row is None:
            reasons["sample_lanelet_source_frame_missing"] += 1
            continue
        lane_id = parse_int(row.get("laneletId"))
        if lane_id not in map_obj["lanes"]:
            reasons["lanelet_id_not_in_highway_map"] += 1
            continue
        x, y = parse_float(position.get("x")), parse_float(position.get("y"))
        heading = (math.degrees(parse_float(actor["heading"][sample_index]))
                   if parse_float(actor["heading"][sample_index]) is not None else None)
        if x is None or y is None or heading is None:
            reasons["nonfinite_position_or_heading"] += 1
            continue
        measure = lane_measure((x, y), heading, map_obj["lanes"][lane_id])
        if measure is None:
            reasons["degenerate_lane_centerline"] += 1
            continue
        distance, heading_error, _ = measure
        lane = map_obj["lanes"][lane_id]
        if distance > float(lane["width"]) / 2.0 + 1.0:
            reasons["ego_center_outside_lane_support"] += 1
            continue
        if heading_error > 20.0:
            reasons["ego_heading_not_lane_aligned"] += 1
            continue
        count += 1
    fraction = count / OUTPUT_SAMPLES if OUTPUT_SAMPLES else 0.0
    return {"supported_rows": count, "total_rows": OUTPUT_SAMPLES,
            "fraction": fraction, "exclusion_counts": dict(sorted(reasons.items()))}


def route_support(rows, map_obj, family):
    lane_ids = [parse_int(row.get("laneletId")) for row in rows]
    if any(value is None for value in lane_ids):
        return False, [], "lanelet_id_missing"
    transitions = []
    for first, second in zip(lane_ids, lane_ids[1:]):
        if first == second:
            continue
        edge = {"from": first, "to": second}
        if edge not in transitions:
            transitions.append(edge)
    supported = []
    allowed_lateral = {(int(edge["source"]), int(edge["target"])) for edge in map_obj["lateral_edges"]}
    for edge in transitions:
        source_id, target_id = edge["from"], edge["to"]
        directed = target_id in map_obj["successors"].get(source_id, ())
        lateral = family == "lane_change_interaction" and (source_id, target_id) in allowed_lateral
        if not (directed or lateral):
            edge.update({"directed_successor": directed, "dashed_lateral": lateral})
            return False, transitions, "transition_not_in_supported_topology"
        edge.update({"directed_successor": directed, "dashed_lateral": lateral})
        supported.append(edge)
    return True, supported, None


def following_metrics(rows, track_rows, map_obj, track_map_cache=None):
    leader_ids = [parse_int(row.get("leadId")) for row in rows]
    leader_counts = Counter(value for value in leader_ids if value is not None and value >= 0)
    if not leader_counts:
        return None
    leader, occurrences = sorted(leader_counts.items(), key=lambda item: (-item[1], item[0]))[0]
    dhw = [parse_float(row.get("leadDHW")) for row in rows]
    valid_gap = [value for value in dhw if value is not None and 5.0 <= value <= 60.0]
    leader_rows_source = track_rows.get(leader, ())
    leader_rows = ({int(row["frame"]): row for row in leader_rows_source}
                   if track_map_cache is False
                   else track_frame_map(leader_rows_source, track_map_cache))
    joint = []
    jointly_valid = 0
    for ego_row in rows:
        frame = int(ego_row["frame"])
        leader_row = leader_rows.get(frame)
        if leader_row is None:
            continue
        ego_lane, lead_lane = parse_int(ego_row.get("laneletId")), parse_int(leader_row.get("laneletId"))
        if ego_lane is None or lead_lane is None:
            continue
        jointly_valid += 1
        if ego_lane == lead_lane or lead_lane in map_obj["successors"].get(ego_lane, ()):
            joint.append(frame)
    identity_fraction = occurrences / len(rows) if rows else 0.0
    gap_fraction = len(valid_gap) / len(rows) if rows else 0.0
    lane_fraction = len(joint) / jointly_valid if jointly_valid else 0.0
    accepted = identity_fraction >= .8 and gap_fraction >= .8 and lane_fraction >= .95
    return {
        "leader_track_id": leader, "leader_rows": occurrences,
        "leader_identity_fraction": identity_fraction,
        "lead_dhw_valid_rows": len(valid_gap), "lead_dhw_fraction": gap_fraction,
        "jointly_valid_lane_pair_rows": jointly_valid,
        "directed_same_lane_rows": len(joint), "directed_same_lane_fraction": lane_fraction,
        "median_lead_dhw_m": statistics.median(valid_gap) if valid_gap else None,
        "accepted": accepted,
    }


def leader_event_relation_supported(ego_by_frame, leader_by_frame, leader_id,
                                    first_frame, row_count, map_obj):
    for frame in range(int(first_frame), int(first_frame) + int(row_count)):
        ego_row, leader_row = ego_by_frame.get(frame), leader_by_frame.get(frame)
        if ego_row is None or leader_row is None:
            return False
        if parse_int(ego_row.get("leadId")) != int(leader_id):
            return False
        ego_lane, lead_lane = parse_int(ego_row.get("laneletId")), parse_int(leader_row.get("laneletId"))
        if ego_lane is None or lead_lane is None:
            return False
        if lead_lane != ego_lane and lead_lane not in map_obj["successors"].get(ego_lane, ()):
            return False
    return True


def earliest_following_phase(ego_rows, track_rows, map_obj, track_map_cache=None):
    frames = sorted(int(row["frame"]) for row in ego_rows)
    row_by_frame = {int(row["frame"]): row for row in ego_rows}
    for first in frames:
        rows = phase_rows(ego_rows, first, first + WINDOW_FRAMES)
        if rows is None:
            continue
        measured = following_metrics(rows, track_rows, map_obj, track_map_cache)
        if measured and measured["accepted"]:
            return {"family": "longitudinal_following", "first_frame": first,
                    "event_frame": None, "rows": rows, "following": measured,
                    "evidence_fraction": min(measured["leader_identity_fraction"],
                                              measured["lead_dhw_fraction"],
                                              measured["directed_same_lane_fraction"])}
    return None


def leader_event_phase(ego_rows, track_rows, map_obj, following, family,
                       track_map_cache=None, brake_rows=MIN_BRAKE_ROWS):
    if not following:
        return None
    leader_id = following["following"]["leader_track_id"]
    leader_by_frame = track_frame_map(track_rows.get(leader_id, ()), track_map_cache)
    ego_by_frame = track_frame_map(ego_rows, track_map_cache)
    frames = sorted(leader_by_frame)
    events = []
    for frame in frames:
        if family == "leader_braking":
            interval = [leader_by_frame.get(value) for value in range(frame, frame + brake_rows)]
            if any(row is None for row in interval):
                continue
            acc = [parse_float(row.get("lonAcceleration")) for row in interval]
            speed = [parse_float(row.get("lonVelocity")) for row in interval]
            if (all(value is not None and value <= -1.0 for value in acc)
                    and all(value is not None for value in speed) and speed[0] - speed[-1] >= 1.5):
                events.append(frame)
                break
        else:
            interval = [leader_by_frame.get(value) for value in range(frame, frame + MIN_STOP_ROWS)]
            prior = [leader_by_frame.get(value) for value in range(frame - MIN_STOP_ROWS, frame)]
            if any(row is None for row in interval + prior):
                continue
            stationary = [parse_float(row.get("lonVelocity")) for row in interval]
            before = [parse_float(row.get("lonVelocity")) for row in prior]
            if (all(value is not None and abs(value) <= .5 for value in stationary)
                    and any(value is not None and abs(value) >= 3.0 for value in before)):
                events.append(frame)
                break
    for event in events:
        first = event - EVENT_OFFSET
        rows = phase_rows(ego_rows, first, first + WINDOW_FRAMES)
        leader_phase = phase_rows(track_rows.get(leader_id, ()), first, first + WINDOW_FRAMES)
        if rows is None or leader_phase is None:
            continue
        relation = following_metrics(rows, track_rows, map_obj, track_map_cache)
        if not relation or not relation["accepted"] or relation["leader_track_id"] != leader_id:
            continue
        event_rows = brake_rows if family == "leader_braking" else MIN_STOP_ROWS
        if not leader_event_relation_supported(ego_by_frame, leader_by_frame, leader_id,
                                               event, event_rows, map_obj):
            continue
        return {"family": family, "first_frame": first, "event_frame": event,
                "rows": rows, "following": relation, "leader_phase_rows": leader_phase,
                "evidence_fraction": (brake_rows / PHASE_ROWS if family == "leader_braking" else 25 / PHASE_ROWS),
                "event_strength": (max(0.0, parse_float(leader_by_frame[event].get("lonVelocity"), 0.0)
                                       - parse_float(leader_by_frame[event + (brake_rows - 1)].get("lonVelocity"), 0.0))
                                   if family == "leader_braking" else 0.5)}
    return None


def lane_change_events(ego_rows, map_obj):
    by_frame = {int(row["frame"]): row for row in ego_rows}
    edges = {(int(edge["source"]), int(edge["target"])): edge for edge in map_obj["lateral_edges"]}
    events = []
    for frame in sorted(by_frame):
        row = by_frame[frame]
        lane_id = parse_int(row.get("laneletId"))
        prior = by_frame.get(frame - 1)
        next_lane = parse_int(row.get("laneletId"))
        previous_lane = parse_int(prior.get("laneletId")) if prior else None
        changed = flag_is_set(row.get("laneChange"))
        if changed and previous_lane is not None and lane_id is not None and (previous_lane, lane_id) in edges:
            events.append({"frame": frame, "from_lane": previous_lane,
                           "to_lane": lane_id, "edge": edges[(previous_lane, lane_id)]})
    return events


def local_context_at_phase(ego_id, ego_rows, all_tracks, all_meta, frame_rows=None):
    ego_by_frame = {int(row["frame"]): row for row in ego_rows}
    simultaneous = defaultdict(set)
    if frame_rows is not None:
        for frame, ego_row in ego_by_frame.items():
            ex, ey = parse_float(ego_row.get("xCenter")), parse_float(ego_row.get("yCenter"))
            if ex is None or ey is None:
                continue
            for entry in frame_rows.get(frame, ()):
                if isinstance(entry, tuple):
                    track_id, row = entry
                else:
                    track_id = int(entry)
                    row = track_frame_map(all_tracks.get(track_id, ())).get(frame)
                    if row is None:
                        continue
                if int(track_id) == int(ego_id):
                    continue
                meta = all_meta.get(int(track_id), {})
                if PROFILES["exid"]["classes"].get(meta.get("class")) not in {"car", "truck_bus", "pedestrian", "bicycle"}:
                    continue
                x, y = parse_float(row.get("xCenter")), parse_float(row.get("yCenter"))
                vx, vy = parse_float(row.get("xVelocity")), parse_float(row.get("yVelocity"))
                if None in (x, y, vx, vy):
                    continue
                if math.hypot(vx, vy) > .5 and math.hypot(x - ex, y - ey) <= 50.0:
                    simultaneous[int(track_id)].add(int(frame))
        return sorted(track_id for track_id, frames in simultaneous.items() if len(frames) >= 5)
    for track_id, rows in all_tracks.items():
        if int(track_id) == int(ego_id):
            continue
        meta = all_meta.get(int(track_id), {})
        if PROFILES["exid"]["classes"].get(meta.get("class")) not in {"car", "truck_bus", "pedestrian", "bicycle"}:
            continue
        for row in rows:
            frame = int(row["frame"])
            ego_row = ego_by_frame.get(frame)
            if ego_row is None:
                continue
            x, y = parse_float(row.get("xCenter")), parse_float(row.get("yCenter"))
            ex, ey = parse_float(ego_row.get("xCenter")), parse_float(ego_row.get("yCenter"))
            vx, vy = parse_float(row.get("xVelocity")), parse_float(row.get("yVelocity"))
            if None in (x, y, ex, ey, vx, vy):
                continue
            if math.hypot(vx, vy) > .5 and math.hypot(x - ex, y - ey) <= 50.0:
                simultaneous[int(track_id)].add(frame)
    return sorted(track_id for track_id, frames in simultaneous.items() if len(frames) >= 5)


def source_context_window(context_helper, context_row, helper_tracks, helper_meta,
                          frame_rows, first_frame, last_frame, named_track_ids=()):
    """Call the accepted context helper on exact active source-window slices.

    Only actors with a raw row inside the helper's inclusive crop can be
    returned by the helper. Slicing their arrays first preserves the helper's
    row set and masks while avoiding a full-recording scan for every ego.
    """
    active_ids = set(map(int, named_track_ids))
    for frame in range(int(first_frame), int(last_frame) + 1):
        for entry in frame_rows.get(frame, ()):
            active_ids.add(int(entry[0]) if isinstance(entry, tuple) else int(entry))
    window_tracks = {}
    for track_id in sorted(active_ids):
        raw_track = helper_tracks.get(track_id)
        if raw_track is None:
            continue
        rows = raw_track[(raw_track[:, 0] >= first_frame) & (raw_track[:, 0] <= last_frame)]
        if len(rows):
            window_tracks[track_id] = rows
    return context_helper(context_row, window_tracks, helper_meta)


def target_lane_witness(event, family, ego_rows, all_tracks, all_meta, map_obj,
                        frame_rows=None, track_order=None):
    destination = event["to_lane"]
    acceptable_lanes = {destination, *map_obj["successors"].get(destination, ())}
    ego_by_frame = {int(row["frame"]): row for row in ego_rows}
    center = int(event["frame"])
    witness = Counter()
    evidence = []
    indexed_rows = None
    if frame_rows is not None:
        indexed_rows = {}
        possible_track_ids = set()
        for frame in range(center - 12, center + 13):
            rows_by_track = {}
            for track_id, row in frame_rows.get(frame, ()):
                rows_by_track[int(track_id)] = row
            indexed_rows[frame] = rows_by_track
            possible_track_ids.update(rows_by_track)
        order = track_order or {int(track_id): index for index, track_id in enumerate(all_tracks)}
        candidate_ids = sorted(possible_track_ids, key=lambda track_id: order.get(track_id, math.inf))
    else:
        candidate_ids = all_tracks
    for track_id in candidate_ids:
        rows = all_tracks.get(track_id, ())
        if int(track_id) == int(event.get("ego_track_id", -1)):
            continue
        mapped = PROFILES["exid"]["classes"].get(all_meta.get(int(track_id), {}).get("class"))
        if mapped not in {"car", "truck_bus"}:
            continue
        by_frame = ({frame: indexed_rows[frame].get(int(track_id))
                     for frame in range(center - 12, center + 13)}
                    if indexed_rows is not None
                    else {int(row["frame"]): row for row in rows})
        frames_seen = []
        for frame in range(center - 12, center + 13):
            ego = ego_by_frame.get(frame)
            other = by_frame.get(frame)
            if ego is None or other is None or parse_int(other.get("laneletId")) not in acceptable_lanes:
                continue
            ex, ey = parse_float(ego.get("xCenter")), parse_float(ego.get("yCenter"))
            ox, oy = parse_float(other.get("xCenter")), parse_float(other.get("yCenter"))
            heading = parse_float(ego.get("heading"))
            if None in (ex, ey, ox, oy, heading):
                continue
            theta = math.radians(heading)
            longitudinal = abs((ox - ex) * math.cos(theta) + (oy - ey) * math.sin(theta))
            if longitudinal <= 50.0:
                frames_seen.append(frame)
        if len(frames_seen) >= 5:
            witness[int(track_id)] += len(frames_seen)
            evidence.append({"track_id": int(track_id), "frames": frames_seen,
                             "mapped_class": mapped})
    return sorted(witness), evidence


def transition_events(ego_rows, map_obj):
    by_frame = {int(row["frame"]): row for row in ego_rows}
    kinds = map_obj["ramp_kinds"]
    events = []
    for frame in sorted(by_frame):
        current = by_frame[frame]
        prior = by_frame.get(frame - 1)
        if prior is None:
            continue
        source_lane = parse_int(prior.get("laneletId"))
        target_lane = parse_int(current.get("laneletId"))
        if source_lane is None or target_lane is None or source_lane == target_lane:
            continue
        directed = target_lane in map_obj["successors"].get(source_lane, ())
        source_kind = kinds.get(source_lane)
        target_kind = kinds.get(target_lane)
        source_highway = map_obj["relation_tags"].get(source_lane, {}).get("subtype") == "highway"
        target_highway = map_obj["relation_tags"].get(target_lane, {}).get("subtype") == "highway"
        if directed and source_kind == "entry" and target_highway and not target_kind:
            events.append({"family": "entry_merge", "frame": frame,
                           "from_lane": source_lane, "to_lane": target_lane,
                           "source_ramp_kind": source_kind, "directed_successor": True})
        if directed and source_highway and target_kind == "exit":
            events.append({"family": "exit", "frame": frame,
                           "from_lane": source_lane, "to_lane": target_lane,
                           "target_ramp_kind": target_kind, "directed_successor": True})
    return events


def flag_is_set(value):
    if value is None:
        return False
    text = str(value).strip().lower()
    return text not in {"", "0", "0.0", "false", "none", "nan", "no"}


def family_phase_options(ego_id, ego_rows, tracks, meta, map_obj,
                         frame_rows=None, track_order=None, track_map_cache=None,
                         brake_rows=MIN_BRAKE_ROWS):
    options = []
    following = earliest_following_phase(ego_rows, tracks, map_obj, track_map_cache)
    if following:
        options.append(following)
        for family in ("leader_braking", "leader_stop"):
            event_phase = leader_event_phase(ego_rows, tracks, map_obj, following, family,
                                             track_map_cache, brake_rows)
            if event_phase:
                options.append(event_phase)
    for event in transition_events(ego_rows, map_obj):
        first = event["frame"] - EVENT_OFFSET
        rows = phase_rows(ego_rows, first, first + WINDOW_FRAMES)
        if rows is None:
            continue
        if event["family"] == "entry_merge":
            witness_ids, witness_rows = target_lane_witness(
                {"frame": event["frame"], "to_lane": event["to_lane"], "ego_track_id": ego_id},
                event["family"], rows, tracks, meta, map_obj, frame_rows, track_order)
            if not witness_ids:
                continue
            options.append({"family": event["family"], "first_frame": first,
                            "event_frame": event["frame"], "rows": rows,
                            "designated_actor_ids": witness_ids, "interaction_evidence": witness_rows,
                            "evidence_fraction": min(1.0, max(len(row["frames"]) for row in witness_rows) / 25),
                            "event_strength": 1.0})
        else:
            options.append({"family": event["family"], "first_frame": first,
                            "event_frame": event["frame"], "rows": rows,
                            "designated_actor_ids": [], "transition": event,
                            "evidence_fraction": 1.0, "event_strength": 1.0})
    change_edges = {(edge["source"], edge["target"]): edge for edge in map_obj["lateral_edges"]}
    for event in lane_change_events(ego_rows, map_obj):
        first = event["frame"] - EVENT_OFFSET
        rows = phase_rows(ego_rows, first, first + WINDOW_FRAMES)
        if rows is None or (event["from_lane"], event["to_lane"]) not in change_edges:
            continue
        witness_ids, witness_rows = target_lane_witness(
            {"frame": event["frame"], "to_lane": event["to_lane"], "ego_track_id": ego_id},
            "lane_change_interaction", rows, tracks, meta, map_obj, frame_rows, track_order)
        if not witness_ids:
            continue
        options.append({"family": "lane_change_interaction", "first_frame": first,
                        "event_frame": event["frame"], "rows": rows,
                        "designated_actor_ids": witness_ids,
                        "interaction_evidence": witness_rows,
                        "transition": event,
                        "evidence_fraction": min(1.0, max(len(row["frames"]) for row in witness_rows) / 25),
                        "event_strength": 1.0})
    for first_frame in sorted(int(row["frame"]) for row in ego_rows):
        rows = phase_rows(ego_rows, first_frame, first_frame + WINDOW_FRAMES)
        if rows is None:
            continue
        lane_ids = [parse_int(row.get("laneletId")) for row in rows]
        if (any(value is None for value in lane_ids) or len(set(lane_ids)) != 1
                or any(flag_is_set(row.get("laneChange")) for row in rows)
                or any(parse_int(row.get("leadId"), -1) not in (-1, None) for row in rows)
                or transition_events(rows, map_obj)):
            continue
        if local_context_at_phase(ego_id, rows, tracks, meta, frame_rows):
            continue
        options.append({"family": "uncontested_control", "first_frame": first_frame,
                        "event_frame": None, "rows": rows, "evidence_fraction": 1.0,
                        "event_strength": 0.0})
        break
    return options


def make_candidate(ego_id, phase, source, map_obj, tracks, meta, recording, recording_meta,
                   inventory_row, context_helper, context_inputs, context_caches):
    family = phase["family"]
    first = int(phase["first_frame"])
    last = first + WINDOW_FRAMES
    rows = phase["rows"]
    identity = {"dataset": "exid", "version": "2.1", "site": int(recording_meta["locationId"]),
                "recording": int(recording), "ego_track_id": int(ego_id), "family": family,
                "first_frame": first, "last_frame": last}
    identity_sha = source_window_identity_sha256(identity)
    exclusion = []
    evidence = {
        "identity": identity, "family_phase": {key: value for key, value in phase.items() if key != "rows"},
        "raw_phase_row_count": len(rows), "source_gate_measurements": {},
    }
    ego_metadata = meta.get(int(ego_id))
    if ego_metadata is None:
        exclusion.append("ego_track_metadata_missing")
    elif PROFILES["exid"]["classes"].get(ego_metadata.get("class")) is None:
        exclusion.append("ego_source_class_unsupported")
    for field in ("length", "width"):
        if parse_float((ego_metadata or {}).get(field), 0.0) <= 0:
            exclusion.append(f"ego_{field}_nonpositive_or_missing")
    frames = [parse_int(row.get("frame")) for row in rows]
    if frames != list(range(first, last + 1)):
        exclusion.append("ego_source_frame_identity_gap_or_duplicate")
    for field in ("xCenter", "yCenter", "heading", "xVelocity", "yVelocity"):
        if any(parse_float(row.get(field)) is None for row in rows):
            exclusion.append(f"ego_nonfinite_{field}")
    actor, interpolation_error = interpolate_phase(source, recording, ego_id, first, rows, meta)
    if interpolation_error:
        exclusion.append(interpolation_error)
    mask = actor["valid"] if actor else [0] * OUTPUT_SAMPLES
    evidence["ego_source_mask"] = mask
    evidence["ego_source_mask_sha256"] = source_mask_sha256(mask)
    map_support = map_phase_support(rows, map_obj, actor, first) if actor else {
        "supported_rows": 0, "total_rows": OUTPUT_SAMPLES, "fraction": 0.0,
        "exclusion_counts": {"accepted_interpolation_unavailable": OUTPUT_SAMPLES}}
    evidence["source_gate_measurements"]["map_support"] = map_support
    if map_support["fraction"] < .95:
        exclusion.append("phase_map_lane_heading_support_below_95_percent")
    if map_obj["report"]["map_registration"]["opendrive_offset_delta_m"] > .5:
        exclusion.append("map_registration_delta_above_0_5m")
    route_ok, route_edges, route_error = route_support(rows, map_obj, family)
    evidence["source_gate_measurements"]["route_support"] = {
        "transitions": route_edges, "accepted": route_ok, "reason": route_error}
    if not route_ok:
        exclusion.append("route_transition_not_supported_by_map_topology")
    helper_tracks, helper_meta, frame_rows = context_inputs
    local_ids = local_context_at_phase(ego_id, rows, tracks, meta, frame_rows)
    evidence["local_interaction_track_ids"] = local_ids
    if family == "uncontested_control":
        lane_ids = [parse_int(row.get("laneletId")) for row in rows]
        lane_change = any(flag_is_set(row.get("laneChange")) for row in rows)
        lead_relation = any(parse_int(row.get("leadId"), -1) not in (-1, None) for row in rows)
        transitions = len(set(lane_ids)) > 1
        any_event = any(event["family"] in {"entry_merge", "exit"}
                        for event in transition_events(rows, map_obj))
        if lane_change or lead_relation or transitions or any_event or local_ids:
            exclusion.append("control_phase_has_source_interaction_or_event")
    if family == "longitudinal_following" or family in {"leader_braking", "leader_stop"}:
        following = phase.get("following")
        if not following or not following.get("accepted"):
            exclusion.append("following_source_relation_gate_failed")
        else:
            evidence["source_gate_measurements"]["following"] = following
    designated = sorted(set(map(int, phase.get("designated_actor_ids", ()))))
    if "following" in phase and phase["following"].get("leader_track_id") is not None:
        designated = sorted(set(designated + [int(phase["following"]["leader_track_id"])]))
    for actor_id in designated:
        actor_meta = meta.get(actor_id)
        if actor_meta is None:
            exclusion.append(f"designated_actor_{actor_id}_metadata_missing")
            continue
        actor_phase_rows = phase_rows(tracks.get(actor_id, ()), first, last)
        if actor_phase_rows is None:
            exclusion.append(f"designated_actor_{actor_id}_source_frame_gap_or_duplicate")
            continue
        for field in ("length", "width"):
            if parse_float(actor_meta.get(field), 0.0) <= 0:
                exclusion.append(f"designated_actor_{actor_id}_{field}_nonpositive_or_missing")
        for field in ("xCenter", "yCenter", "heading", "xVelocity", "yVelocity"):
            if any(parse_float(row.get(field)) is None for row in actor_phase_rows):
                exclusion.append(f"designated_actor_{actor_id}_nonfinite_{field}")
    if phase.get("event_frame") is not None and family == "lane_change_interaction":
        if not phase.get("interaction_evidence"):
            exclusion.append("lane_change_interaction_witness_missing")
    raw_rows = [{key: row.get(key, "") for key in sorted(row)} for row in rows]
    raw_sha = source_window_rows_sha256(identity, raw_rows)
    # The accepted W4 helper sees every source row from the recording crop; the
    # selected source parser's arrays preserve frame,x,y,heading,vx,vy columns.
    context_row = {"recording": int(recording), "location": int(recording_meta["locationId"]),
                   "ego_track_id": int(ego_id), "first_frame": first, "last_frame": last}
    context_key = int(first)
    if context_key not in context_caches["source_context_rows"]:
        context_caches["source_context_rows"][context_key] = source_context_window(
            context_helper, context_row, helper_tracks, helper_meta, frame_rows,
            first, last, set(designated) | set(local_ids))
    context_rows = context_caches["source_context_rows"][context_key]
    full_context_ids = full_source_context_ids(
        context_rows, designated_track_ids=designated, stricter_track_ids=local_ids)
    context_hashes = []
    context_seen = set()
    sample_frames = first + np.arange(OUTPUT_SAMPLES, dtype=float) * SAMPLE_SPACING
    config = SimpleNamespace(recording=int(recording), ego=int(ego_id))
    for context in context_rows:
        track_id = int(context["track_id"])
        if not context["moving"] and track_id not in designated and track_id not in local_ids:
            continue
        cache_key = (int(first), track_id)
        cached_actor = context_caches["actor_window"].get(cache_key)
        if cached_actor is not None:
            context_hashes.append(dict(cached_actor))
            context_seen.add(track_id)
            continue
        context_track_rows = [row for row in tracks.get(track_id, ()) if first <= int(row["frame"]) <= last]
        context_info = {key: value for key, value in context.items()}
        context_info["raw_window_rows_sha256"] = canonical_sha256([
            {key: row.get(key, "") for key in sorted(row)} for row in context_track_rows])
        try:
            context_actor = interpolate_source_actor(source, config, sample_frames, track_id,
                                                     context_track_rows, meta)
            context_mask = context_actor["valid"] if context_actor else [0] * OUTPUT_SAMPLES
            context_info["interpolation_status"] = "ok" if context_actor else "returned_none"
            context_info["interpolation_mask"] = [int(value) for value in context_mask]
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            context_info["interpolation_status"] = f"error:{type(error).__name__}:{error}"
            context_info["interpolation_mask"] = [0] * OUTPUT_SAMPLES
        context_info["interpolation_mask_sha256"] = source_mask_sha256(context_info["interpolation_mask"])
        context_caches["actor_window"][cache_key] = dict(context_info)
        context_hashes.append(context_info)
        context_seen.add(track_id)
    for track_id in sorted((set(designated) | set(local_ids)) - context_seen):
        cache_key = (int(first), track_id)
        cached_actor = context_caches["actor_window"].get(cache_key)
        if cached_actor is not None:
            context_hashes.append(dict(cached_actor))
            continue
        actor_rows = [row for row in tracks.get(track_id, ()) if first <= int(row["frame"]) <= last]
        actor_meta = meta.get(track_id, {})
        try:
            actor = interpolate_source_actor(source, config, sample_frames, track_id, actor_rows, meta)
            actor_mask = actor["valid"] if actor else [0] * OUTPUT_SAMPLES
            actor_status = "ok" if actor else "returned_none"
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            actor_mask = [0] * OUTPUT_SAMPLES
            actor_status = f"error:{type(error).__name__}:{error}"
        context_info = {
            "track_id": track_id, "class": actor_meta.get("class"),
            "moving": False, "named_actor_without_full_context_helper_row": True,
            "raw_rows_in_window": len(actor_rows), "raw_window_rows_sha256": canonical_sha256([
                {key: row.get(key, "") for key in sorted(row)} for row in actor_rows]),
            "interpolation_status": actor_status,
            "interpolation_mask": [int(value) for value in actor_mask],
            "interpolation_mask_sha256": source_mask_sha256(actor_mask),
        }
        context_caches["actor_window"][cache_key] = dict(context_info)
        context_hashes.append(context_info)
    designated_set = set(designated)
    if family in {"entry_merge", "lane_change_interaction"} and not designated_set.intersection(full_context_ids):
        # Stationary or locally screened named actors are explicitly unioned in
        # the set even when the moving-context helper omits them.
        if not designated_set.issubset(set(full_context_ids)):
            exclusion.append("designated_interaction_actor_missing_from_context_bundle")
    context_hashes = json_safe(context_hashes)
    evidence["full_source_context"] = context_hashes
    evidence["full_source_context_track_ids"] = full_context_ids
    evidence["full_context_bundle_sha256"] = canonical_sha256(context_hashes)
    evidence["source_window_raw_sha256"] = raw_sha
    evidence["source_status"] = "source_eligible" if not exclusion else "source_excluded"
    evidence["source_exclusion_reasons"] = sorted(set(exclusion))
    ego_record = {
        **identity, "ego_source_id": int(ego_id), "task_family": family,
        "task_phase": {"start_frame": first, "end_frame": last,
                       "event_frame": phase.get("event_frame"),
                       "designated_actor_ids": designated},
        "source_window_raw_sha256": raw_sha,
        "ego_source_mask": mask, "ego_source_mask_sha256": evidence["ego_source_mask_sha256"],
        "designated_actor_ids": designated, "full_source_moving_context_track_ids": full_context_ids,
        "local_interaction_track_ids": local_ids,
        "full_context_bundle_sha256": evidence["full_context_bundle_sha256"],
        "source_eligibility_evidence": evidence,
        "source_exclusion_reasons": evidence["source_exclusion_reasons"],
        "selection_score": {
            "phase_valid_fraction": sum(mask) / OUTPUT_SAMPLES,
            "map_support_fraction": map_support["fraction"],
            "evidence_fraction": float(phase.get("evidence_fraction", 0.0)),
            "event_strength": float(phase.get("event_strength", 0.0)),
        },
    }
    ego_record["identity_sha256"] = identity_sha
    ego_record["raw_window_sha256"] = raw_sha
    return ego_record, evidence


def read_tracks_meta(path: Path) -> tuple[dict, dict]:
    before = file_state(path)
    digest = sha256(path)
    rows = []
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if before != file_state(path):
        raise RuntimeError(f"source changed while reading metadata: {path}")
    meta = {}
    duplicate_ids = []
    invalid_ids = []
    for row in rows:
        track_id = parse_int(row.get("trackId"))
        if track_id is None:
            invalid_ids.append(row.get("trackId"))
            continue
        if track_id in meta:
            duplicate_ids.append(track_id)
            continue
        meta[track_id] = row
    return meta, {"sha256": digest, "size_bytes": before["size_bytes"],
                  "data_rows": len(rows), "duplicate_track_ids": sorted(set(duplicate_ids)),
                  "invalid_track_ids": invalid_ids, "state": before}


def source_file_bindings(source_root: Path, protocol_path: Path = PROTOCOL_DEFAULT) -> dict:
    dataset_root = source_root / "exiD-dataset-v2.1"
    release_files = []
    for path in sorted(dataset_root.iterdir(), key=lambda value: value.name):
        name = path.name.lower()
        if path.is_file() and (name == "license" or name.startswith("license.")
                               or "changelog" in name or name.startswith("readme")):
            release_files.append({"path": str(path), "sha256": sha256(path),
                                  "size_bytes": path.stat().st_size})
    code_paths = [
        REPO / "src/geotransfer_gap/sources/levelx.py",
        REPO / "src/geotransfer_gap/sources/ind.py",
        REPO / "src/geotransfer_gap/maps/lanelet.py",
        REPO / "src/geotransfer_gap/sources/levelx_task_selection.py",
        REPO / "tools/catalog_exid_source_tasks.py",
        REPO / "tools/audit_exid_selected_row_counts.py",
    ]
    return {
        "dataset_release_files": release_files,
        "code": [{"path": str(path), "sha256": sha256(path)} for path in code_paths],
        "protocol": {"path": str(protocol_path), "sha256": sha256(protocol_path)},
        "w4_completion_receipt": {"path": str(MAIN_REPO / W4_RECEIPT_REL),
                                   "sha256": sha256(MAIN_REPO / W4_RECEIPT_REL)},
        "w4_full_context_helper": {"path": str(MAIN_REPO / W4_HELPER_REL),
                                   "sha256": sha256(MAIN_REPO / W4_HELPER_REL)},
        "w4_native_map_receipts": [
            {"site_key": key,
             "path": str(MAIN_REPO / "runs/geographic_failure_multidataset/levelx_native_pilot/native_map_v3"
                         / f"{key}.json"),
             "sha256": sha256(MAIN_REPO / "runs/geographic_failure_multidataset/levelx_native_pilot/native_map_v3"
                              / f"{key}.json")}
            for key in sorted(W4_MAP_RECEIPTS)
        ],
    }


def verify_accepted_w4(bindings: dict, protocol: dict) -> tuple[object, dict]:
    receipt = MAIN_REPO / W4_RECEIPT_REL
    helper_path = MAIN_REPO / W4_HELPER_REL
    if sha256(receipt) != protocol["dataset"]["w4_completion_receipt_sha256"]:
        raise SystemExit("accepted W4 exiD completion receipt hash changed")
    if sha256(helper_path) != protocol["dataset"]["w4_full_context_helper_sha256"]:
        raise SystemExit("accepted W4 full-context helper hash changed")
    receipt_data = json.loads(receipt.read_text())
    native_rows = {row["site_key"]: row for row in receipt_data["loaded_native_maps"]}
    expected_map_keys = {"exid_site1", "exid_site4", "exid_site6"}
    if set(native_rows) != expected_map_keys:
        raise SystemExit("accepted W4 map receipt site set changed")
    for key, expected_hash in W4_MAP_RECEIPTS.items():
        path = MAIN_REPO / "runs/geographic_failure_multidataset/levelx_native_pilot/native_map_v3" / f"{key}.json"
        if sha256(path) != expected_hash:
            raise SystemExit(f"accepted W4 native map receipt changed: {key}")
    context_helper, helper_hash = load_full_context_helper(
        helper_path, protocol["dataset"]["w4_full_context_helper_sha256"])
    return context_helper, {"completion_receipt": receipt_data,
                            "full_context_helper_sha256": helper_hash,
                            "native_map_receipt_sha256s": dict(sorted(W4_MAP_RECEIPTS.items()))}


def select_phase(options: list[dict]) -> dict | None:
    precedence = {family: index for index, family in enumerate((
        "leader_braking", "leader_stop", "entry_merge", "exit",
        "lane_change_interaction", "longitudinal_following", "uncontested_control"))}
    if not options:
        return None
    return min(options, key=lambda row: (int(row["first_frame"]), precedence[row["family"]],
                                         int(row.get("event_frame") or -1)))


def process_recording(source: LevelXSource, recording_row: dict, selected_order: int,
                      output_root: Path, output_rel: Path, context_helper, budget_state: dict,
                      resource_budget: dict, preflight_row: dict | None, *,
                      brake_rows: int = MIN_BRAKE_ROWS, hooks: dict | None = None) -> dict:
    """Scan one recording.

    ``brake_rows`` and ``hooks`` default to the v4 behaviour. v5 passes a
    rate-aware ``brake_rows`` and, via ``hooks``, ``map_data(map_obj, map_report,
    recording_meta)`` (called right after the map is built) and
    ``ego(ego_id, tracks, meta, map_obj)`` (called once per supported ego).
    ``preflight_row=None`` skips only the comparison against a prior row-count audit.
    """
    hooks = hooks or {}
    recording = int(recording_row["recording"])
    _PHASE_ROWS_CACHE.clear()
    tracks_path = Path(recording_row["tracks_csv_path"])
    tracks_meta_path = Path(recording_row["tracks_meta_csv_path"])
    recording_meta_path = Path(recording_row["recording_meta_path"])
    missing = [str(path) for path in (tracks_path, tracks_meta_path, recording_meta_path)
               if not path.is_file()]
    if missing:
        return {"recording_census": {
                    "recording": recording, "site": int(recording_row["site"]),
                    "selected_order": selected_order,
                    "selected_rank": int(recording_row["selected_rank"]),
                    "recording_status": "excluded",
                    "recording_exclusion_reasons": ["selected_source_file_missing"],
                    "missing_source_paths": missing,
                    "candidate_opportunity_counts": {},
                    "candidate_source_status_counts": {}},
                "candidate_rows": [], "excluded_rows": [], "phase_opportunity_counts": {},
                "map_preflight": None}
    tracks_meta, tracks_meta_binding = read_tracks_meta(tracks_meta_path)
    inventory_meta, inventory_meta_sha = read_one_csv_row(recording_meta_path)
    meta_track_ids = set(tracks_meta)
    malformed_meta = bool(tracks_meta_binding["duplicate_track_ids"] or tracks_meta_binding["invalid_track_ids"])
    if preflight_row is not None and file_state(tracks_path) != preflight_row["source_state"]:
        raise RuntimeError(f"source changed after v2 row-count audit: {tracks_path}")
    if preflight_row is not None and tracks_path.stat().st_size != int(preflight_row["size_bytes"]):
        raise RuntimeError(f"tracks CSV size changed after v2 row-count audit: {tracks_path}")
    available_before_load = available_ram_bytes()
    required_ram = int(resource_budget["minimum_available_ram_bytes_before_candidate_parsing"])
    if available_before_load.get("MemAvailable", 0) < required_ram:
        raise BudgetStop("available_ram_below_preregistered_minimum", recording,
                         {"selected_order": selected_order,
                          "available_ram_bytes": available_before_load,
                          "required_available_ram_bytes": required_ram})
    track_source = scan_tracks_csv(
        tracks_path, recording,
        size_cap=int(resource_budget["max_track_csv_bytes_per_recording"]))
    if preflight_row is not None and track_source["data_rows"] != int(preflight_row["logical_csv_records"]):
        raise RuntimeError(f"tracks CSV row count changed after v2 audit: {tracks_path}")
    size_total = budget_state["track_csv_bytes"] + track_source["size_bytes"]
    row_total = budget_state["track_csv_rows"] + track_source["data_rows"]
    if track_source["size_bytes"] > int(resource_budget["max_track_csv_bytes_per_recording"]):
        raise BudgetStop("tracks_csv_byte_cap", recording,
                         {"selected_order": selected_order, "track_csv": track_source,
                          "cumulative_size_bytes": size_total})
    if track_source["data_rows"] > int(resource_budget["max_track_rows_per_recording"]):
        raise BudgetStop("tracks_csv_row_cap", recording,
                         {"selected_order": selected_order, "track_csv": track_source,
                          "cumulative_rows": row_total})
    if size_total > int(resource_budget["max_track_csv_bytes_total"]):
        raise BudgetStop("tracks_csv_total_byte_cap", recording,
                         {"selected_order": selected_order, "track_csv": track_source,
                          "cumulative_size_bytes": size_total})
    if row_total > int(resource_budget["max_track_rows_total"]):
        raise BudgetStop("tracks_csv_total_row_cap", recording,
                         {"selected_order": selected_order, "track_csv": track_source,
                          "cumulative_rows": row_total})
    budget_state["track_csv_bytes"] = size_total
    budget_state["track_csv_rows"] = row_total
    base = {
        "recording": recording, "site": int(recording_row["site"]),
        "selected_order": selected_order, "selected_rank": int(recording_row["selected_rank"]),
        "selected_sorted_index": int(recording_row["selected_sorted_index"]),
        "inventory_site_recording_count": int(recording_row["site_recording_count"]),
        "recording_meta_csv_path": str(recording_meta_path),
        "recording_meta_csv_sha256": inventory_meta_sha,
        "tracks_meta_csv_path": str(tracks_meta_path),
        "tracks_meta_csv_sha256": tracks_meta_binding["sha256"],
        "tracks_csv_path": str(tracks_path),
        "tracks_csv_sha256": track_source["sha256"],
        "tracks_csv_size_bytes": track_source["size_bytes"],
        "tracks_csv_data_rows": track_source["data_rows"],
        "track_ids_with_source_rows": len(track_source["track_ids"]),
        "track_meta_rows": tracks_meta_binding["data_rows"],
        "track_meta_ids_without_source_rows": sorted(meta_track_ids - set(track_source["track_ids"])),
        "source_row_ids_without_track_meta": sorted(set(track_source["track_ids"]) - meta_track_ids),
        "duplicate_track_meta_ids": tracks_meta_binding["duplicate_track_ids"],
        "invalid_track_meta_ids": tracks_meta_binding["invalid_track_ids"],
        "track_meta_missing_or_nonpositive_dimensions": sorted(
            track_id for track_id, row in tracks_meta.items()
            if parse_float(row.get("length"), 0.0) <= 0 or parse_float(row.get("width"), 0.0) <= 0),
        "source_class_counts": dict(sorted(Counter(row.get("class", "<missing>")
                                                    for row in tracks_meta.values()).items())),
        "unsupported_source_classes": sorted({row.get("class", "<missing>") for row in tracks_meta.values()}
                                              - set(PROFILES["exid"]["classes"])),
        "source_row_malformed": track_source["malformed_rows"],
        "source_recording_ids": track_source["recording_ids"],
        "source_frame_min": track_source["frame_min"], "source_frame_max": track_source["frame_max"],
    }
    errors = []
    if inventory_meta_sha != recording_row["recording_meta_sha256"]:
        errors.append("recording_metadata_changed_since_inventory")
    if parse_int(inventory_meta.get("recordingId")) != recording:
        errors.append("recording_metadata_identity_mismatch")
    if parse_int(inventory_meta.get("locationId")) != int(recording_row["site"]):
        errors.append("recording_site_identity_mismatch")
    if parse_float(inventory_meta.get("frameRate")) != 25.0:
        errors.append("unsupported_frame_rate")
    if malformed_meta:
        errors.append("track_metadata_duplicate_or_invalid_ids")
    if track_source["malformed_rows"]:
        errors.append("tracks_csv_malformed")
    if track_source["recording_ids"] != [recording]:
        errors.append("tracks_csv_recording_id_mismatch")
    if base["source_row_ids_without_track_meta"]:
        errors.append("raw_track_ids_missing_track_metadata")
    if base["unsupported_source_classes"]:
        errors.append("unsupported_source_actor_class")
    if errors:
        return {"recording_census": {**base, "recording_status": "excluded",
                                     "recording_exclusion_reasons": errors,
                                     "map_preflight": None,
                                     "candidate_opportunity_counts": {},
                                     "candidate_source_status_counts": {}},
                "candidate_rows": [], "excluded_rows": [], "phase_opportunity_counts": {},
                "map_preflight": None}

    if track_source["frame_min"] is None or track_source["frame_max"] is None:
        return {"recording_census": {**base, "recording_status": "excluded",
                                     "recording_exclusion_reasons": ["tracks_csv_no_data_rows"],
                                     "map_preflight": None,
                                     "candidate_opportunity_counts": {},
                                     "candidate_source_status_counts": {}},
                "candidate_rows": [], "excluded_rows": [], "phase_opportunity_counts": {},
                "map_preflight": None}

    # LevelXSource.load_tracks hashes its three files after parsing. Reuse the
    # already computed hashes so the bounded file-read model remains one hash
    # pass plus one parser pass.
    cached_hashes = {
        tracks_path.resolve(): track_source["sha256"],
        tracks_meta_path.resolve(): tracks_meta_binding["sha256"],
        recording_meta_path.resolve(): inventory_meta_sha,
    }
    original_hash = levelx_module.sha256
    levelx_module.sha256 = lambda path: (
        cached_hashes[Path(path).resolve()]
        if Path(path).resolve() in cached_hashes else original_hash(path))
    try:
        config = SimpleNamespace(recording=recording, ego=min(track_source["track_ids"]))
        tracks, meta, loaded_recording_meta = source.load_tracks(
            config, np.asarray([track_source["frame_min"], track_source["frame_max"]], dtype=float))
    finally:
        levelx_module.sha256 = original_hash
    for track_rows in tracks.values():
        track_rows.sort(key=lambda row: int(row["frame"]))
    if source.recording_files.get("tracks_csv_sha256") != track_source["sha256"]:
        raise RuntimeError(f"LevelXSource hash binding mismatch for recording {recording}")
    if source.recording_files.get("tracks_meta_csv_sha256") != tracks_meta_binding["sha256"]:
        raise RuntimeError(f"LevelXSource metadata hash binding mismatch for recording {recording}")
    if parse_int(loaded_recording_meta.get("recordingId")) != recording:
        raise RuntimeError(f"LevelXSource recording metadata identity mismatch {recording}")
    map_obj, map_report = make_map_data(source, recording, loaded_recording_meta)
    if hooks.get("map_data"):
        hooks["map_data"](map_obj, map_report, loaded_recording_meta)
    map_report["recording_meta_csv_sha256"] = inventory_meta_sha
    map_report["map_source_tag_counts"] = dict(sorted(Counter(
        f"{key}={value}" for tags in map_obj["relation_tags"].values() for key, value in tags.items()).items()))
    map_report["directed_lane_transition_count_by_target"] = dict(sorted(
        (str(lane_id), len(map_obj["successors"].get(lane_id, ())))
        for lane_id in map_obj["successors"]))
    map_report["unsupported_ramp_semantics"] = {
        "highway_lanelet_count": sum(1 for tags in map_obj["relation_tags"].values()
                                      if tags.get("subtype") == "highway"),
        "explicit_entry_ramp_count": len(map_report["explicit_entry_lanelet_ids"]),
        "explicit_exit_ramp_count": len(map_report["explicit_exit_lanelet_ids"]),
        "ambiguous_ramp_count": len(map_report["ambiguous_ramp_lanelet_ids"]),
    }
    map_rel = output_rel / "site_map_preflight"
    map_report_path = map_rel / f"site{int(recording_row['site'])}_recording{recording:02d}.json"
    map_report["source_only"] = True
    map_report["native_map_receipt_bound"] = f"exid_site{recording_row['site']}" in W4_MAP_RECEIPTS
    map_report["map_registration_limit_m"] = .5
    map_report["map_registration_accepted"] = map_report["map_registration"]["opendrive_offset_delta_m"] <= .5
    if file_state(tracks_path) != track_source["state"]:
        raise RuntimeError(f"tracks CSV source changed during processing: {tracks_path}")
    if file_state(tracks_meta_path) != tracks_meta_binding["state"]:
        raise RuntimeError(f"tracksMeta CSV source changed during processing: {tracks_meta_path}")
    if sha256(tracks_meta_path) != tracks_meta_binding["sha256"]:
        raise RuntimeError(f"tracksMeta CSV hash changed during processing: {tracks_meta_path}")
    if not map_report["map_registration_accepted"]:
        base_map_exclusion = "map_registration_delta_above_0_5m"
    else:
        base_map_exclusion = None

    phase_counts = Counter()
    candidate_rows, excluded_rows = [], []
    candidate_status_counts = Counter()
    source_exclusion_counts = Counter()
    no_phase_counts = Counter()
    class_to_mapped = PROFILES["exid"]["classes"]
    helper_tracks = {
        int(track_id): np.asarray([
            [parse_float(row.get("frame"), np.nan), parse_float(row.get("xCenter"), np.nan),
             parse_float(row.get("yCenter"), np.nan), parse_float(row.get("heading"), np.nan),
             parse_float(row.get("xVelocity"), np.nan), parse_float(row.get("yVelocity"), np.nan)]
            for row in actor_rows], dtype=float)
        for track_id, actor_rows in tracks.items()}
    helper_meta = {
        int(track_id): dict(row, **{"class": class_to_mapped.get(row.get("class"))})
        for track_id, row in meta.items() if class_to_mapped.get(row.get("class")) is not None}
    frame_rows = frame_to_row_entries(tracks)
    track_order = {int(track_id): index for index, track_id in enumerate(tracks)}
    context_inputs = (helper_tracks, helper_meta, frame_rows)
    context_caches = {"source_context_rows": {}, "actor_window": {}}
    for ego_id in sorted(tracks):
        ego_meta = meta.get(int(ego_id))
        if not ego_meta or class_to_mapped.get(ego_meta.get("class")) is None:
            no_phase_counts["ego_metadata_or_class_unsupported"] += 1
            continue
        options = family_phase_options(int(ego_id), tracks[ego_id], tracks, meta, map_obj,
                                       frame_rows, track_order, _PHASE_ROWS_CACHE, brake_rows)
        if hooks.get("ego"):
            hooks["ego"](int(ego_id), tracks, meta, map_obj)
        phase_counts.update(option["family"] for option in options)
        chosen = select_phase(options)
        if chosen is None:
            no_phase_counts["no_supported_raw_phase_option"] += 1
            continue
        candidate, candidate_evidence = make_candidate(
            int(ego_id), chosen, source, map_obj, tracks, meta, recording,
            loaded_recording_meta, recording_row, context_helper, context_inputs,
            context_caches)
        candidate.update({
            "tracks_csv_path": str(tracks_path), "tracks_csv_sha256": track_source["sha256"],
            "tracks_meta_csv_path": str(tracks_meta_path),
            "tracks_meta_csv_sha256": tracks_meta_binding["sha256"],
            "recording_meta_csv_path": str(recording_meta_path),
            "recording_meta_csv_sha256": inventory_meta_sha,
            "lanelet2_map_path": str(map_obj["lanelet_path"]),
            "lanelet2_map_sha256": map_report["lanelet2_sha256"],
            "opendrive_map_path": str(map_obj["opendrive_path"]),
            "opendrive_map_sha256": map_report["opendrive_sha256"],
            "site_map_preflight_path": str(map_report_path),
        })
        if base_map_exclusion:
            candidate["source_exclusion_reasons"] = sorted(set(candidate["source_exclusion_reasons"] + [base_map_exclusion]))
            candidate["source_eligibility_evidence"]["source_status"] = "source_excluded"
            candidate["source_eligibility_evidence"]["source_exclusion_reasons"] = candidate["source_exclusion_reasons"]
        phase_counts[f"{chosen['family']}:chosen"] += 1
        candidate_status_counts[candidate["source_eligibility_evidence"]["source_status"]] += 1
        source_exclusion_counts.update(candidate["source_exclusion_reasons"])
        record = {"candidate": candidate, "evidence": candidate_evidence}
        (candidate_rows if not candidate["source_exclusion_reasons"] else excluded_rows).append(record)
    recording_census = {
        **base, "recording_status": "processed",
        "recording_exclusion_reasons": [],
        "map_preflight_path": str(map_report_path),
        "map_preflight": map_report,
        "candidate_opportunity_counts": dict(sorted(phase_counts.items())),
        "candidate_source_status_counts": dict(sorted(candidate_status_counts.items())),
        "source_exclusion_reason_counts": dict(sorted(source_exclusion_counts.items())),
        "ego_tracks_without_candidate_phase_counts": dict(sorted(no_phase_counts.items())),
        "source_map_semantic_support": map_report["unsupported_ramp_semantics"],
    }
    result = {"recording_census": recording_census, "candidate_rows": candidate_rows,
              "excluded_rows": excluded_rows, "phase_opportunity_counts": dict(phase_counts),
              "map_preflight": map_report}
    _PHASE_ROWS_CACHE.clear()
    return result


def identity_fields(candidate: dict) -> dict:
    return {"dataset": candidate["dataset"], "version": candidate["version"],
            "site": int(candidate["site"]), "recording": int(candidate["recording"]),
            "ego_track_id": int(candidate["ego_track_id"]), "family": candidate["family"],
            "first_frame": int(candidate["first_frame"]), "last_frame": int(candidate["last_frame"])}


def selection_input(candidate: dict) -> dict:
    keys = ("dataset", "version", "site", "recording", "ego_track_id", "family",
            "first_frame", "last_frame",
            "selection_score", "raw_window_sha256", "identity_sha256")
    result = {key: candidate[key] for key in keys}
    result["full_source_context_track_ids"] = list(
        candidate["full_source_moving_context_track_ids"])
    return result


def manifest_candidate_row(candidate: dict, status: str, *, batch=None,
                           selection_rank=None, reserve_order=None,
                           evidence_path=None, evidence_sha=None, protocol_sha=None,
                           independence_sha=None) -> dict:
    phase = candidate["task_phase"]
    eligibility = {
        "path": evidence_path, "sha256": evidence_sha,
        "source_gate_measurements": candidate["source_eligibility_evidence"].get("source_gate_measurements", {}),
        "selection_reason": candidate.get("selection_reason"),
    }
    return {
        "schema": "geotransfer-gap-w5a-exid-source-candidate-v1",
        "candidate_id": candidate["identity_sha256"],
        "identity_namespace": "exid-v2.1:w5a",
        "dataset": "exid", "version": "2.1", "site": int(candidate["site"]),
        "recording": int(candidate["recording"]),
        "ego_source_id": int(candidate["ego_source_id"]),
        "task_family": candidate["task_family"],
        "task_phase": phase,
        "event_source_frame": phase.get("event_frame"),
        "first_source_frame": int(candidate["first_frame"]),
        "last_source_frame": int(candidate["last_frame"]),
        "source_rate_hz": 25,
        "output_sample_count": OUTPUT_SAMPLES,
        "output_sample_spacing_source_frames": SAMPLE_SPACING,
        "batch": batch, "selection_rank": selection_rank, "reserve_order": reserve_order,
        "source_status": status,
        "source_exclusion_reasons": candidate["source_exclusion_reasons"],
        "source_eligibility_evidence": eligibility,
        "ego_source_mask": candidate["ego_source_mask"],
        "ego_source_mask_sha256": candidate["ego_source_mask_sha256"],
        "designated_actor_ids": candidate["designated_actor_ids"],
        "full_source_moving_context_track_ids": candidate["full_source_moving_context_track_ids"],
        "local_interaction_track_ids": candidate["local_interaction_track_ids"],
        "source_window_raw_sha256": candidate["source_window_raw_sha256"],
        "full_context_bundle_sha256": candidate["full_context_bundle_sha256"],
        "tracks_csv_path": candidate["tracks_csv_path"],
        "tracks_csv_sha256": candidate["tracks_csv_sha256"],
        "tracks_meta_csv_path": candidate["tracks_meta_csv_path"],
        "tracks_meta_csv_sha256": candidate["tracks_meta_csv_sha256"],
        "recording_meta_csv_path": candidate["recording_meta_csv_path"],
        "recording_meta_csv_sha256": candidate["recording_meta_csv_sha256"],
        "lanelet2_map_path": candidate["lanelet2_map_path"],
        "lanelet2_map_sha256": candidate["lanelet2_map_sha256"],
        "opendrive_map_path": candidate["opendrive_map_path"],
        "opendrive_map_sha256": candidate["opendrive_map_sha256"],
        "site_map_preflight_path": candidate["site_map_preflight_path"],
        "site_map_preflight_sha256": candidate["site_map_preflight_sha256"],
        "candidate_evidence_path": evidence_path,
        "candidate_evidence_sha256": evidence_sha,
        "source_protocol_sha256": protocol_sha,
        "cohort_independence_receipt_sha256": independence_sha,
        "technical_status": "not_run_source_only",
    }


def run_catalog(args) -> int:
    source_root = Path(args.source_root).resolve()
    out = Path(args.out)
    if not out.is_absolute():
        out = MAIN_REPO / out
    out = out.resolve()
    try:
        out.relative_to(MAIN_REPO)
    except ValueError:
        raise SystemExit("output must be isolated beneath the main repository")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"refusing to overwrite nonempty output root: {out}")
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    start_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    protocol = json.loads(args.protocol.read_text())
    protocol_sha = sha256(args.protocol)
    expected_protocol_sha = "bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07"
    if protocol_sha != expected_protocol_sha:
        raise SystemExit(f"frozen W5a protocol SHA changed: {protocol_sha}")
    if protocol["schema"] != "geotransfer-gap-w5a-exid-source-discovery-v4":
        raise SystemExit("unsupported W5a protocol schema")
    output_rel = out.relative_to(MAIN_REPO)
    if output_rel.as_posix() != protocol["hashes_and_outputs"]["output_root"]:
        raise SystemExit("v4 output root does not match its frozen protocol namespace")
    resource_budget = protocol["resource_budget"]
    row_preflight_binding = resource_budget["selected_row_count_preflight"]
    row_preflight_path = MAIN_REPO / row_preflight_binding["path"]
    if sha256(row_preflight_path) != row_preflight_binding["sha256"]:
        raise SystemExit("v4 selected-row-count preflight hash mismatch")
    row_preflight = json.loads(row_preflight_path.read_text())
    if row_preflight.get("status") != "structural_row_count_only_no_candidate_discovery":
        raise SystemExit("v4 row-count preflight is not a structural-only receipt")
    context_helper, w4_binding = verify_accepted_w4({}, protocol)
    source = LevelXSource("exid", source_root)
    inventory, inventory_exclusions = inventory_recordings(source_root)
    selected = select_recordings(inventory)
    if len(selected) > 21:
        raise SystemExit(f"selected recording cap exceeded before scan: {len(selected)}")
    input_bindings = source_file_bindings(source_root, args.protocol)
    input_bindings["selected_row_count_preflight"] = {
        "path": str(row_preflight_path), "sha256": row_preflight_binding["sha256"]}
    v2_checkpoint = MAIN_REPO / protocol["prior_v2_interrupted_attempt"]["checkpoint_path"]
    if sha256(v2_checkpoint) != protocol["prior_v2_interrupted_attempt"]["checkpoint_sha256"]:
        raise SystemExit("preserved v2 interruption checkpoint hash mismatch")
    input_bindings["prior_v2_interrupted_checkpoint"] = {
        "path": str(v2_checkpoint),
        "sha256": protocol["prior_v2_interrupted_attempt"]["checkpoint_sha256"]}
    v3_checkpoint = MAIN_REPO / protocol["prior_v3_interrupted_attempt"]["checkpoint_path"]
    if sha256(v3_checkpoint) != protocol["prior_v3_interrupted_attempt"]["checkpoint_sha256"]:
        raise SystemExit("preserved v3 interruption checkpoint hash mismatch")
    input_bindings["prior_v3_interrupted_checkpoint"] = {
        "path": str(v3_checkpoint),
        "sha256": protocol["prior_v3_interrupted_attempt"]["checkpoint_sha256"]}
    # Recheck protocol and all accepted, immutable W4 inputs immediately before
    # selected source rows are scanned.
    if sha256(args.protocol) != protocol_sha:
        raise RuntimeError("W5a protocol changed between preflight and scan")
    verify_accepted_w4(input_bindings, protocol)
    if len(row_preflight.get("row_counts", [])) != len(selected):
        raise SystemExit("v4 row-count preflight selection count mismatch")
    preflight_by_recording = {}
    for selected_order, (selected_row, count_row, audit_row) in enumerate(
            zip(selected, row_preflight.get("selected_order", []), row_preflight.get("row_counts", [])), 1):
        identity = (int(selected_row["site"]), int(selected_row["recording"]),
                    int(selected_row["selected_rank"]), int(selected_row["selected_sorted_index"]))
        audited_identity = (int(count_row["site"]), int(count_row["recording"]),
                            int(count_row["selected_rank"]), int(count_row["selected_sorted_index"]))
        if identity != audited_identity or int(count_row["selected_order"]) != selected_order:
            raise SystemExit("v4 raw-row preflight no longer matches frozen selected order")
        preflight_by_recording[(int(selected_row["site"]), int(selected_row["recording"]))] = audit_row
    if row_preflight["summary"]["track_csv_total_logical_rows"] > int(resource_budget["max_track_rows_total"]):
        raise SystemExit("v4 preregistered total row cap is below the all-slot structural preflight")
    if row_preflight["summary"]["max_track_csv_logical_rows"] > int(resource_budget["max_track_rows_per_recording"]):
        raise SystemExit("v4 preregistered per-record row cap is below the all-slot structural preflight")
    available_before_scan = available_ram_bytes()
    required_ram = int(resource_budget["minimum_available_ram_bytes_before_candidate_parsing"])
    if available_before_scan.get("MemAvailable", 0) < required_ram:
        raise SystemExit(f"available RAM below v4 preregistered minimum: {available_before_scan}")
    inventory_path = out / "recording_inventory.json"
    write_json(inventory_path, {"schema": "geotransfer-gap-w5a-exid-recording-inventory-v1",
                                "dataset": {"name": "exid", "version": "2.1",
                                            "source_root": str(source_root)},
                                "all_recordings": inventory,
                                "inventory_exclusions": inventory_exclusions,
                                "selected_recordings": selected,
                                "selection_rule": protocol["recording_inventory_and_order"]})
    for path in (out / "candidate_evidence", out / "site_map_preflight"):
        path.mkdir(parents=True, exist_ok=True)
    budget_state = {"track_csv_bytes": 0, "track_csv_rows": 0}
    processed = []
    scan_stop = None
    for selected_index, row in enumerate(selected, 1):
        row_count = preflight_by_recording[(int(row["site"]), int(row["recording"]))]["logical_csv_records"]
        print(f"W5A_V4_START selected={selected_index}/{len(selected)} site={row['site']} "
              f"recording={row['recording']} rows={row_count}", file=sys.stderr, flush=True)
        recording_started = time.monotonic()
        try:
            result = process_recording(
                source, row, selected_index, out, output_rel, context_helper, budget_state,
                resource_budget, preflight_by_recording[(int(row["site"]), int(row["recording"]))])
        except BudgetStop as stop:
            scan_stop = {"reason": str(stop), "recording": stop.recording,
                         "detail": stop.evidence,
                         "completed_selected_recordings": len(processed)}
            print(f"W5A_V4_STOP recording={stop.recording} reason={stop}",
                  file=sys.stderr, flush=True)
            break
        elapsed = time.monotonic() - recording_started
        result["recording_census"]["processing_elapsed_seconds"] = round(elapsed, 3)
        processed.append(result)
        print(f"W5A_V4_DONE selected={selected_index}/{len(selected)} site={row['site']} "
              f"recording={row['recording']} elapsed_seconds={elapsed:.3f} "
              f"candidate_rows={len(result['candidate_rows']) + len(result['excluded_rows'])}",
              file=sys.stderr, flush=True)
        if result["map_preflight"] is not None:
            filename = f"site{int(row['site'])}_recording{int(row['recording']):02d}.json"
            write_json(out / "site_map_preflight" / filename, result["map_preflight"])

    flat_candidates = [record for result in processed for record in result["candidate_rows"]]
    flat_excluded = [record for result in processed for record in result["excluded_rows"]]
    source_candidates = [record["candidate"] for record in flat_candidates]
    selected_rows = [selection_input(candidate) for candidate in source_candidates]
    print(f"W5A_V4_SELECT eligible_candidates={len(selected_rows)} "
          f"excluded_candidates={len(flat_excluded)}", file=sys.stderr, flush=True)
    selection_result = select_batched_cohort(
        selected_rows, batch_quotas=BATCH_QUOTAS, quota_order=FAMILY_ORDER,
        fallback_order=FALLBACK_ORDER, max_per_site=4, max_per_recording=2,
        minimum_gap_frames=250, batch_names=("B1", "B2"))
    if not selection_result["independence_pass"]:
        raise RuntimeError("shared selector returned a conflicting primary cohort")
    print(f"W5A_V4_SELECTED primaries={len(selection_result['primaries'])} "
          f"reserves={len(selection_result['reserves'])}", file=sys.stderr, flush=True)
    candidate_by_id = {candidate["identity_sha256"]: candidate for candidate in source_candidates}
    excluded_by_id = {record["candidate"]["identity_sha256"]: record for record in flat_excluded}
    selected_by_id = {row["identity_sha256"]: row for row in selection_result["primaries"]}
    reserves_by_id = {row["identity_sha256"]: row for row in selection_result["reserves"]}
    evidence_index = {}
    for record in flat_candidates + flat_excluded:
        candidate = record["candidate"]
        identity_sha = candidate["identity_sha256"]
        relative = output_rel / "candidate_evidence" / f"{identity_sha}.json"
        evidence_payload = {
            "schema": "geotransfer-gap-w5a-exid-candidate-evidence-v1",
            "candidate_id": identity_sha,
            "identity": identity_fields(candidate),
            "identity_hash_recipe": "shared source_window_identity_sha256: canonical normalized identity JSON; sorted keys; compact separators; UTF-8; SHA-256",
            "source_window_raw_hash_recipe": "shared source_window_rows_sha256 over exactly 226 inclusive ego CSV DictReader rows, values cast to strings and keys sorted",
            "candidate": record["evidence"],
            "technical_status": "not_run_source_only",
        }
        path = MAIN_REPO / relative
        write_json(path, evidence_payload)
        evidence_index[identity_sha] = {"path": relative.as_posix(), "sha256": sha256(path)}

    for record in flat_candidates + flat_excluded:
        candidate = record["candidate"]
        identity_sha = candidate["identity_sha256"]
        site_map_path = candidate["site_map_preflight_path"]
        map_file = MAIN_REPO / site_map_path
        if not map_file.is_file():
            raise RuntimeError(f"candidate site-map preflight output is missing: {site_map_path}")
        candidate["site_map_preflight_sha256"] = sha256(map_file)

    inventory_sha = sha256(inventory_path)
    census_rel = output_rel / "candidate_census.json"
    census = {
        "schema": "geotransfer-gap-w5a-exid-candidate-census-v1",
        "protocol_sha256": protocol_sha,
        "source_scan_status": "budget_stopped" if scan_stop else "complete",
        "selected_recording_count": len(selected),
        "processed_recording_count": len(processed),
        "selected_recordings": [{"site": row["site"], "recording": row["recording"],
                                 "selected_rank": row["selected_rank"],
                                 "selected_sorted_index": row["selected_sorted_index"]}
                                for row in selected],
        "inventory_sha256": inventory_sha,
        "recording_census": [result["recording_census"] for result in processed],
        "phase_opportunity_counts_by_family": dict(sorted(Counter(
            family
            for result in processed
            for family in FAMILY_ORDER
            for _ in range(int(result["recording_census"].get("candidate_opportunity_counts", {}).get(family, 0)))
        ).items())),
        "recording_level_family_phase_opportunities": [
            {"site": result["recording_census"]["site"],
             "recording": result["recording_census"]["recording"],
             "counts": result["recording_census"]["candidate_opportunity_counts"]}
            for result in processed],
        "family_eligible_candidates": dict(sorted(Counter(
            record["candidate"]["task_family"] for record in flat_candidates).items())),
        "family_source_excluded_chosen_phases": dict(sorted(Counter(
            record["candidate"]["task_family"] for record in flat_excluded).items())),
        "source_exclusion_reasons": dict(sorted(Counter(
            reason for record in flat_excluded
            for reason in record["candidate"]["source_exclusion_reasons"]).items())),
        "site_family_counts": {
            str(site): dict(sorted(Counter(
                record["candidate"]["task_family"] for record in flat_candidates
                if int(record["candidate"]["site"]) == site).items()))
            for site in sorted({int(record["candidate"]["site"]) for record in flat_candidates})
        },
        "recording_family_counts": [
            {"site": result["recording_census"]["site"],
             "recording": result["recording_census"]["recording"],
             "eligible": dict(sorted(Counter(record["candidate"]["task_family"]
                                              for record in result["candidate_rows"]).items())),
             "source_excluded": dict(sorted(Counter(record["candidate"]["task_family"]
                                                     for record in result["excluded_rows"]).items()))}
            for result in processed],
        "map_semantic_support_by_site_recording": [
            {"site": result["recording_census"]["site"],
             "recording": result["recording_census"]["recording"],
             "support": result["recording_census"].get("source_map_semantic_support")}
            for result in processed],
        "budget_stop": scan_stop,
        "limitations": ["source-only opportunities and masks; no conversion or native planner outcomes",
                        "candidate opportunity counts follow the frozen one-phase-per-ego rule",
                        "source map topology is serialized input, not native route traversal"],
    }
    census_path = MAIN_REPO / census_rel
    write_json(census_path, census)
    census_sha = sha256(census_path)

    # Persist the complete pairwise independence evidence before constructing
    # manifest rows that bind its content hash.
    independence_rel = output_rel / "independence_receipt.json"
    primary_identity_rows = []
    for rank, selected_row in enumerate(selection_result["primaries"], 1):
        full = candidate_by_id[selected_row["identity_sha256"]]
        primary_identity_rows.append({"candidate_id": selected_row["identity_sha256"],
                                      "batch": selected_row["batch"],
                                      "selection_rank": rank,
                                      "identity": identity_fields(full),
                                      "ego_track_id": int(full["ego_track_id"]),
                                      "first_frame": int(full["first_frame"]),
                                      "last_frame": int(full["last_frame"]),
                                      "full_source_moving_context_track_ids": full["full_source_moving_context_track_ids"]})
    independence = {
        "schema": "geotransfer-gap-w5a-exid-independence-v1",
        "protocol_sha256": protocol_sha,
        "minimum_time_gap_frames": 250,
        "minimum_time_gap_seconds_at_25_hz": 10.0,
        "max_primaries_per_recording": 2, "max_primaries_per_site": 4,
        "primary_target": 24, "primary_count": len(primary_identity_rows),
        "primary_rows": primary_identity_rows,
        "ordered_pairwise_checks": selection_result["independence_pairs"],
        "pair_count": len(selection_result["independence_pairs"]),
        "conflicting_pair_count": sum(bool(row["conflicts"]) for row in selection_result["independence_pairs"]),
        "pass": selection_result["independence_pass"],
        "track_context_definition": protocol["moving_context_and_independence"]["full_source_moving_context"],
    }
    independence_path = MAIN_REPO / independence_rel
    write_json(independence_path, independence)
    independence_sha = sha256(independence_path)
    batch_rows = {"B1": [], "B2": []}
    primary_rows, reserve_rows, excluded_manifest_rows = [], [], []
    for rank, selected_row in enumerate(selection_result["primaries"], 1):
        candidate = candidate_by_id[selected_row["identity_sha256"]]
        row = manifest_candidate_row(candidate, "source_eligible_primary",
                                     batch=selected_row["batch"], selection_rank=rank,
                                     evidence_path=evidence_index[candidate["identity_sha256"]]["path"],
                                     evidence_sha=evidence_index[candidate["identity_sha256"]]["sha256"],
                                     protocol_sha=protocol_sha, independence_sha=independence_sha)
        row["selection_reason"] = selected_row["selection_reason"]
        primary_rows.append(row)
        batch_rows[row["batch"]].append(row)
    for selected_row in selection_result["reserves"]:
        candidate = candidate_by_id[selected_row["identity_sha256"]]
        row = manifest_candidate_row(candidate, "source_eligible_reserve",
                                     reserve_order=int(selected_row["reserve_order"]),
                                     evidence_path=evidence_index[candidate["identity_sha256"]]["path"],
                                     evidence_sha=evidence_index[candidate["identity_sha256"]]["sha256"],
                                     protocol_sha=protocol_sha, independence_sha=independence_sha)
        row["independence_conflicts_with_primary"] = selected_row["independence_conflicts_with_primary"]
        row["replacement_authorized"] = False
        reserve_rows.append(row)
    for identity_sha, record in sorted(excluded_by_id.items()):
        candidate = record["candidate"]
        row = manifest_candidate_row(candidate, "source_excluded",
                                     evidence_path=evidence_index[identity_sha]["path"],
                                     evidence_sha=evidence_index[identity_sha]["sha256"],
                                     protocol_sha=protocol_sha, independence_sha=independence_sha)
        excluded_manifest_rows.append(row)
    manifest_rel = output_rel / "candidate_manifest.json"
    manifest = {
        "schema": "geotransfer-gap-w5a-exid-candidate-manifest-v1",
        "dataset_identity": {"dataset": "exid", "version": "2.1",
                             "source_root": str(source_root),
                             "release_files": input_bindings["dataset_release_files"]},
        "protocol": {"path": str(args.protocol), "sha256": protocol_sha,
                     "identity_namespace": "exid-v2.1:w5a",
                     "candidate_id_recipe": "source_window_identity_sha256 from shared helper; normalized eight identity fields; sorted compact UTF-8 JSON; SHA-256",
                     "source_window_raw_sha256_recipe": "source_window_rows_sha256 over 226 inclusive ego rows; key-sorted string-valued DictReader rows",
                     "full_context_bundle_sha256_recipe": "canonical_sha256 of ID-ordered helper context plus named actor entries, each with 226-row raw hash and 91-sample mask/hash",
                     "one_phase_rule": protocol["source_task_unit"]["one_phase_rule"],
                     "minimum_gap_frames": 250},
        "source_census": {"path": census_rel.as_posix(), "sha256": census_sha,
                           "inventory_path": (output_rel / "recording_inventory.json").as_posix(),
                           "inventory_sha256": inventory_sha},
        "selection": {
            "batches": batch_rows, "primaries": primary_rows, "reserves": reserve_rows,
            "excluded": excluded_manifest_rows,
            "batch_shortfalls": selection_result["batch_shortfalls"],
            "batch_counts": selection_result["batch_counts"],
            "site_counts": selection_result["site_counts"],
            "recording_counts": selection_result["recording_counts"],
            "primary_target": selection_result["primary_target"],
            "source_scan_status": "budget_stopped" if scan_stop else "complete",
            "budget_stop": scan_stop,
            "no_outcome_reselection": True,
        },
        "independence_receipt": {"path": independence_rel.as_posix(), "sha256": independence_sha,
                                 "primary_count": len(primary_rows),
                                 "pair_count": len(selection_result["independence_pairs"]),
                                 "pass": selection_result["independence_pass"]},
        "technical_status": "not_run_source_only",
        "prior_v1_failure_preservation": protocol["prior_v1_failure_preservation"],
        "prior_v2_interrupted_attempt": protocol["prior_v2_interrupted_attempt"],
        "prior_v3_interrupted_attempt": protocol["prior_v3_interrupted_attempt"],
        "selected_row_count_preflight": {
            "path": row_preflight_binding["path"], "sha256": row_preflight_binding["sha256"],
            "selected_count": len(selected),
            "total_logical_rows": row_preflight["summary"]["track_csv_total_logical_rows"],
            "max_rows_per_recording": row_preflight["summary"]["max_track_csv_logical_rows"],
            "available_ram_bytes_before": row_preflight["available_ram_bytes_before"]},
        "w4_accepted_inputs": {"completion_receipt_sha256": sha256(MAIN_REPO / W4_RECEIPT_REL),
                               "full_context_helper_sha256": w4_binding["full_context_helper_sha256"],
                               "native_map_receipt_sha256s": w4_binding["native_map_receipt_sha256s"]},
        "source_code_bindings": input_bindings["code"],
    }
    manifest_path = MAIN_REPO / manifest_rel
    write_json(manifest_path, manifest)
    manifest_sha = sha256(manifest_path)
    map_paths = sorted((out / "site_map_preflight").glob("*.json"))
    evidence_paths = sorted((out / "candidate_evidence").glob("*.json"))
    output_hashes = {
        "recording_inventory.json": inventory_sha,
        "candidate_census.json": census_sha,
        "independence_receipt.json": independence_sha,
        "candidate_manifest.json": manifest_sha,
        **{f"site_map_preflight/{path.name}": sha256(path) for path in map_paths},
        **{f"candidate_evidence/{path.name}": sha256(path) for path in evidence_paths},
    }
    finished = time.monotonic()
    receipt = {
        "schema": "geotransfer-gap-w5a-exid-execution-receipt-v1",
        "status": "budget_stopped_source_only" if scan_stop else "complete_source_only",
        "start_utc": start_utc, "finish_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_seconds": round(finished - started, 3),
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "command": sys.argv, "numeric_thread_environment": {
            key: os.environ.get(key) for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
        "source_root": str(source_root), "output_root": str(out),
        "input_bindings": input_bindings,
        "inventory_sha256": inventory_sha,
        "processed_selected_recording_count": len(processed),
        "selected_recording_count": len(selected),
        "tracks_csv_bytes_scanned": budget_state["track_csv_bytes"],
        "tracks_csv_data_rows_scanned": budget_state["track_csv_rows"],
        "eligible_one_phase_candidate_count": len(flat_candidates),
        "source_excluded_one_phase_candidate_count": len(flat_excluded),
        "primary_count": len(primary_rows), "reserve_count": len(reserve_rows),
        "excluded_candidate_count": len(excluded_manifest_rows),
        "batch_counts": selection_result["batch_counts"],
        "batch_shortfalls": selection_result["batch_shortfalls"],
        "primary_independence_pass": selection_result["independence_pass"],
        "pairwise_independence_check_count": len(selection_result["independence_pairs"]),
        "source_scan_stop": scan_stop,
        "selected_row_count_preflight": {
            "path": row_preflight_binding["path"], "sha256": row_preflight_binding["sha256"],
            "selected_count": len(selected),
            "total_logical_rows": row_preflight["summary"]["track_csv_total_logical_rows"],
            "max_rows_per_recording": row_preflight["summary"]["max_track_csv_logical_rows"],
            "available_ram_bytes_before": row_preflight["available_ram_bytes_before"]},
        "prior_v1_failure_preservation": protocol["prior_v1_failure_preservation"],
        "prior_v2_interrupted_attempt": protocol["prior_v2_interrupted_attempt"],
        "prior_v3_interrupted_attempt": protocol["prior_v3_interrupted_attempt"],
        "output_sha256": output_hashes,
        "no_conversion_native_or_model_execution": True,
        "no_outcome_reselection": True,
    }
    receipt_path = out / "receipt.json"
    write_json(receipt_path, receipt)
    receipt_sha = sha256(receipt_path)
    (out / "receipt.sha256").write_text(f"{receipt_sha}  receipt.json\n")
    print(json.dumps({"output_root": str(out), "receipt_sha256": receipt_sha,
                      "manifest_sha256": manifest_sha,
                      "primary_count": len(primary_rows),
                      "batch_counts": selection_result["batch_counts"],
                      "eligible_count": len(flat_candidates),
                      "excluded_count": len(flat_excluded),
                      "reserve_count": len(reserve_rows), "elapsed_seconds": receipt["elapsed_seconds"],
                      "scan_stop": scan_stop}, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=SOURCE_DEFAULT)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL_DEFAULT)
    parser.add_argument("--out", type=Path,
                        default=Path("runs/geographic_failure_multidataset/exid_batch"))
    return parser


def main() -> int:
    return run_catalog(build_parser().parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
