"""Read-only W1c WOMD source adapter, pinned to the frozen W1c protocol.

This module verifies the exact bounded W1a raw-record population before it
returns any of the ten historical W1a phenotype candidates.  Rich candidates
are projections of valid source observations and raw map features only; this
module does not assign lanes, infer a task, or decide eligibility.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path
from typing import Any, Iterator


W1C_SCHEMA = "geotransfer-gap-german-us-source-matching-w1c-v1"
W1C_PROTOCOL_SHA256 = "5706bfaa235f2b38e37a88f88d6eed2f5ccb18d8ea8f3b1846ba61e523e66f9c"
W1A_PROTOCOL_SHA256 = "404a4028c84cde683e93a34d48bb98797c91e9f6035d8a7d46f984ab2468e601"
W1A_RECEIPT_SHA256 = "5c02c088f6b18a068e593cf4ae67aae579f6fe7dd4ab8ebd341e47c4a7a0f0f4"
W1A_STAGE1_SHA256 = "c88bceb6cdc6bc96438f85789cf340076af422b3e6e33b4212db8109ebdbd22e"
W1A_STAGE2_SHA256 = "9888e99ee0affaa90060e71af1347ea9b693ffd71fc33d5f5a0e0e17358ff0a7"
W1A_CSV_SHA256 = "417eb14afd8ffc46b089115a71b63cf0d3547ca9462aba052bce8c204a74ea2b"

WOMD_SHARDS = (1, 10, 19, 29, 38, 47, 57, 66, 76, 85, 94, 104, 113, 122, 132, 141)
STAGE1_RANGE = (0, 7)
STAGE2_RANGE = (8, 31)
STAGE1_COUNT = 128
STAGE2_COUNT = 384
RICH_CANDIDATE_COUNT = 10
MAX_SOURCE_STEP = 90
UNKNOWN_RECORDING_ID = "not represented in local Waymo Scenario proto"


class W1cSourceError(ValueError):
    """The frozen W1c source contract failed closed."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _file_sha256(path: Path) -> str:
    if not path.is_file():
        raise W1cSourceError(f"required source file is missing: {path}")
    return _sha256(path)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise W1cSourceError(f"cannot read frozen JSON input {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise W1cSourceError(f"expected JSON object in {path}")
    return value


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise W1cSourceError(message)


def _load_protocol(path: Path) -> dict[str, Any]:
    protocol_bytes = path.read_bytes()
    actual = hashlib.sha256(protocol_bytes).hexdigest()
    _require(actual == W1C_PROTOCOL_SHA256, f"frozen W1c protocol SHA-256 mismatch: {actual}")
    protocol = json.loads(protocol_bytes)
    _require(protocol.get("schema") == W1C_SCHEMA, "unsupported W1c protocol schema")
    return protocol


def _verify_predecessor_inputs(
    protocol: dict[str, Any], stage1_path: Path, stage2_path: Path
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    _require(stage1_path.parent.resolve() == stage2_path.parent.resolve(), "W1a stage scans must share one frozen run directory")
    w1a_dir = stage1_path.parent.resolve()
    w1a_protocol_path = w1a_dir / "predeclared_protocol.json"
    w1a_receipt_path = w1a_dir / "receipt.json"
    w1a_protocol = _read_json(w1a_protocol_path)
    receipt = _read_json(w1a_receipt_path)
    stage1 = _read_json(stage1_path)
    stage2 = _read_json(stage2_path)

    frozen = protocol.get("frozen_predecessor_inputs", {})
    expected = {
        "w1a_predeclared_protocol_sha256": W1A_PROTOCOL_SHA256,
        "w1a_receipt_sha256": W1A_RECEIPT_SHA256,
        "w1a_us_scan_stage1_sha256": W1A_STAGE1_SHA256,
        "w1a_us_scan_stage2_sha256": W1A_STAGE2_SHA256,
    }
    for key, pinned in expected.items():
        _require(frozen.get(key) == pinned, f"W1c protocol has unexpected predecessor pin: {key}")
    paths_and_hashes = (
        (w1a_protocol_path, W1A_PROTOCOL_SHA256),
        (w1a_receipt_path, W1A_RECEIPT_SHA256),
        (stage1_path, W1A_STAGE1_SHA256),
        (stage2_path, W1A_STAGE2_SHA256),
    )
    for path, pinned in paths_and_hashes:
        actual = _file_sha256(path)
        _require(actual == pinned, f"frozen W1a input SHA-256 mismatch for {path.name}: {actual}")

    _require(receipt.get("protocol_sha256") == W1A_PROTOCOL_SHA256, "W1a receipt protocol identity mismatch")
    artifacts = receipt.get("artifacts", {})
    for name, pinned in (
        ("predeclared_protocol.json", W1A_PROTOCOL_SHA256),
        ("us_scan_stage1.json", W1A_STAGE1_SHA256),
        ("us_scan_stage2.json", W1A_STAGE2_SHA256),
    ):
        _require(artifacts.get(name, {}).get("sha256") == pinned, f"W1a receipt artifact pin mismatch: {name}")
    _require(stage1.get("protocol_sha256") == W1A_PROTOCOL_SHA256, "stage1 is not bound to the pinned W1a protocol")
    _require(stage2.get("protocol_sha256") == W1A_PROTOCOL_SHA256, "stage2 is not bound to the pinned W1a protocol")

    csv_pin = w1a_protocol.get("source_inputs_sha256", {}).get("data/WOMD/validation_json_order.csv")
    _require(csv_pin == W1A_CSV_SHA256, "pinned W1a source protocol does not contain the accepted WOMD CSV pin")
    _require(receipt.get("source_input_checks", {}).get("data/WOMD/validation_json_order.csv") == W1A_CSV_SHA256,
             "W1a receipt does not bind the accepted WOMD CSV")
    return w1a_protocol, receipt, stage1, stage2


def _verify_protocol_population(protocol: dict[str, Any], w1a_protocol: dict[str, Any]) -> None:
    population = protocol.get("population", {})
    _require(population.get("womd_raw_records") == STAGE1_COUNT + STAGE2_COUNT, "W1c raw-record denominator changed")
    _require(population.get("womd_selected_shards") == list(WOMD_SHARDS), "W1c selected WOMD shards changed")
    _require(population.get("womd_stage1_local_indices_inclusive") == list(STAGE1_RANGE), "W1c stage1 local range changed")
    _require(population.get("womd_stage2_local_indices_inclusive") == list(STAGE2_RANGE), "W1c stage2 local range changed")
    _require(population.get("womd_stage_record_counts") == {"stage1": STAGE1_COUNT, "stage2": STAGE2_COUNT},
             "W1c stage counts changed")
    _require(population.get("womd_rich_candidate_count") == RICH_CANDIDATE_COUNT, "W1c rich-candidate count changed")
    scan = w1a_protocol.get("womd_scan", {})
    _require(scan.get("stage1_shard_ids") == list(WOMD_SHARDS), "W1a stage1 shard plan does not match W1c")
    _require(scan.get("stage2_shard_ids") == list(WOMD_SHARDS), "W1a stage2 shard plan does not match W1c")
    _require(scan.get("stage1_local_record_indices_inclusive") == list(STAGE1_RANGE), "W1a stage1 range does not match W1c")
    _require(scan.get("stage2_local_record_indices_inclusive") == list(STAGE2_RANGE), "W1a stage2 range does not match W1c")


def _expected_stage_records(stage: dict[str, Any], stage_number: int, count: int) -> list[dict[str, Any]]:
    records = stage.get("records")
    _require(stage.get("stage") == stage_number, f"incorrect W1a stage number: {stage.get('stage')}")
    _require(isinstance(records, list) and len(records) == count, f"W1a stage{stage_number} denominator mismatch")
    _require(stage.get("stage_record_cap") == count, f"W1a stage{stage_number} recorded cap mismatch")
    _require(stage.get("unique_scenario_ids") == count, f"W1a stage{stage_number} unique-ID count mismatch")
    _require(len({str(row.get("scenario_id")) for row in records}) == count, f"W1a stage{stage_number} has duplicate scenario IDs")
    counts = Counter(str(row.get("status")) for row in records)
    _require(stage.get("counts_by_status") == dict(counts), f"W1a stage{stage_number} status denominator mismatch")
    return records


def _verify_scan_rows(
    protocol: dict[str, Any], receipt: dict[str, Any], stage1: dict[str, Any], stage2: dict[str, Any]
) -> tuple[dict[tuple[int, int], dict[str, Any]], list[dict[str, Any]], dict[str, int], list[dict[str, Any]]]:
    records1 = _expected_stage_records(stage1, 1, STAGE1_COUNT)
    records2 = _expected_stage_records(stage2, 2, STAGE2_COUNT)
    all_records = records1 + records2
    _require(receipt.get("records_scanned") == len(all_records), "W1a receipt record denominator mismatch")

    status_counts: Counter[str] = Counter()
    candidates: list[dict[str, Any]] = []
    identities: list[dict[str, Any]] = []
    rows_by_coordinate: dict[tuple[int, int], dict[str, Any]] = {}
    globally_seen: set[str] = set()
    stage_specs = (
        (records1, 1, STAGE1_RANGE),
        (records2, 2, STAGE2_RANGE),
    )
    for records, stage_num, index_range in stage_specs:
        for offset, row in enumerate(records):
            expected_order = offset
            shard_index, local_offset = divmod(offset, index_range[1] - index_range[0] + 1)
            expected_shard = WOMD_SHARDS[shard_index]
            expected_local_index = index_range[0] + local_offset
            _require(row.get("stage") == stage_num, f"W1a record has wrong stage at order {expected_order}")
            _require(row.get("scan_order") == expected_order, f"W1a scan order changed at stage{stage_num} offset {offset}")
            _require(row.get("shard_id") == expected_shard, f"W1a shard order changed at scan order {expected_order}")
            _require(row.get("record_index_in_shard") == expected_local_index,
                     f"W1a local record index changed at scan order {expected_order}")
            scenario_id = str(row.get("scenario_id", ""))
            _require(bool(scenario_id), f"W1a scenario ID missing at scan order {expected_order}")
            _require(scenario_id not in globally_seen, f"W1a population contains duplicate scenario ID: {scenario_id}")
            globally_seen.add(scenario_id)
            coordinate = (expected_shard, expected_local_index)
            _require(coordinate not in rows_by_coordinate, f"duplicate source coordinate: {coordinate}")
            rows_by_coordinate[coordinate] = row
            status_counts[str(row.get("status"))] += 1
            identity = {
                "stage": stage_num,
                "scan_order": expected_order,
                "shard_id": expected_shard,
                "record_index_in_shard": expected_local_index,
                "scenario_id": scenario_id,
                "raw_record_sha256": row.get("raw_record_sha256"),
            }
            _require(isinstance(identity["raw_record_sha256"], str) and len(identity["raw_record_sha256"]) == 64,
                     f"W1a raw payload hash missing at scan order {expected_order}")
            identities.append(identity)
            if row.get("candidate_eligible_for_new_count") is True:
                _require(row.get("status") == "source_task_candidate", "W1a rich prefilter contradicts its source status")
                _require(row.get("previously_inspected_pilot_scenario_id") is False,
                         "W1a rich prefilter includes previously inspected WOMD scenario")
                _require(row.get("duplicate_scenario_id_in_current_stage") is False,
                         "W1a rich prefilter includes a duplicate scenario")
                candidates.append(row)

    _require(len(rows_by_coordinate) == STAGE1_COUNT + STAGE2_COUNT, "W1a source coordinate denominator mismatch")
    _require(sum(stage.get("new_source_candidate_count", -1) for stage in (stage1, stage2)) == len(candidates),
             "W1a candidate counts disagree with source rows")
    _require(len(candidates) == RICH_CANDIDATE_COUNT, "historical W1a phenotype prefilter count changed")
    _require(receipt.get("source_task_candidates") == len(candidates), "W1a receipt candidate count mismatch")
    return rows_by_coordinate, candidates, dict(status_counts), identities


def _read_csv_linkage(data_root: Path) -> dict[str, str]:
    csv_path = data_root / "validation_json_order.csv"
    actual = _file_sha256(csv_path)
    _require(actual == W1A_CSV_SHA256, f"frozen WOMD validation CSV changed: {actual}")
    try:
        with csv_path.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
    except (OSError, UnicodeError, csv.Error) as exc:
        raise W1cSourceError(f"cannot parse WOMD validation CSV: {exc}") from exc
    links: dict[str, str] = {}
    for row in rows:
        json_name = row.get("json_filename", "")
        binary_name = row.get("binary_filename", "")
        _require(bool(json_name) and bool(binary_name), "WOMD validation CSV contains an empty source link")
        _require(Path(json_name).name == json_name and Path(binary_name).name == binary_name,
                 "WOMD validation CSV contains a non-basename path")
        _require(json_name not in links, f"WOMD validation CSV contains duplicate JSON link: {json_name}")
        links[json_name] = binary_name
    return links


def _source_paths(data_root: Path, row: dict[str, Any], csv_links: dict[str, str]) -> tuple[Path, Path, str]:
    scenario_id = str(row["scenario_id"])
    json_name = f"WOMD_v1.3_{scenario_id}.json"
    binary_name = csv_links.get(json_name)
    _require(bool(binary_name), f"candidate JSON is absent from the pinned validation CSV: {json_name}")
    _require(row.get("csv_binary_filename") == binary_name, f"W1a linked binary name changed for {scenario_id}")
    json_path = data_root / "gpudrive" / "validation" / json_name
    binary_path = data_root / "binaries" / "validation" / binary_name
    for key, expected_path in (("json_path", json_path), ("binary_path", binary_path)):
        recorded = row.get(key)
        _require(isinstance(recorded, str) and Path(recorded).name == expected_path.name,
                 f"W1a {key} basename does not match scenario/CSV for {scenario_id}")
    _require(_file_sha256(json_path) == row.get("json_sha256"), f"candidate JSON pin mismatch for {scenario_id}")
    _require(_file_sha256(binary_path) == row.get("binary_sha256"), f"candidate binary pin mismatch for {scenario_id}")
    return json_path, binary_path, binary_name


def _enum_name(field: Any, number: int) -> str:
    try:
        return field.enum_type.values_by_number[int(number)].name
    except (AttributeError, KeyError, TypeError, ValueError):
        return f"unknown_enum_{number}"


def _finite(value: Any, label: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise W1cSourceError(f"non-finite source value in {label}")
    return result


def _point(point: Any, label: str) -> dict[str, float]:
    return {
        "x": _finite(point.x, f"{label}.x"),
        "y": _finite(point.y, f"{label}.y"),
        "z": _finite(point.z, f"{label}.z"),
    }


def _points(points: Any, label: str) -> list[dict[str, float]]:
    return [_point(point, f"{label}[{index}]") for index, point in enumerate(points)]


def _segments(segments: Any) -> list[dict[str, Any]]:
    return [
        {
            "lane_start_index": int(item.lane_start_index),
            "lane_end_index": int(item.lane_end_index),
            "boundary_feature_id": int(item.boundary_feature_id),
            "boundary_type": int(item.boundary_type),
            "boundary_type_name": _enum_name(item.DESCRIPTOR.fields_by_name["boundary_type"], item.boundary_type),
        }
        for item in segments
    ]


def _neighbors(neighbors: Any) -> list[dict[str, Any]]:
    return [
        {
            "feature_id": int(item.feature_id),
            "self_start_index": int(item.self_start_index),
            "self_end_index": int(item.self_end_index),
            "neighbor_start_index": int(item.neighbor_start_index),
            "neighbor_end_index": int(item.neighbor_end_index),
            "boundaries": _segments(item.boundaries),
        }
        for item in neighbors
    ]


def _map_projection(scenario: Any) -> dict[str, Any]:
    lane_features: dict[int, dict[str, Any]] = {}
    stop_signs: dict[int, dict[str, Any]] = {}
    crosswalks: dict[int, list[dict[str, float]]] = {}
    static_features: dict[int, dict[str, Any]] = {}
    for feature in scenario.map_features:
        feature_id = int(feature.id)
        if feature_id in static_features:
            raise W1cSourceError(f"duplicate source map feature ID: {feature_id}")
        kind = feature.WhichOneof("feature_data")
        if kind is None:
            raise W1cSourceError(f"map feature {feature_id} has no source feature type")
        body = getattr(feature, kind)
        feature_type = kind
        value: dict[str, Any] = {"feature_type": feature_type}
        if kind == "lane":
            lane_features[feature_id] = {
                "centerline": _points(body.polyline, f"lane[{feature_id}].polyline"),
                "entry_lanes": [int(x) for x in body.entry_lanes],
                "exit_lanes": [int(x) for x in body.exit_lanes],
                "left_neighbor": _neighbors(body.left_neighbors),
                "right_neighbor": _neighbors(body.right_neighbors),
                "left_boundary_segments": _segments(body.left_boundaries),
                "right_boundary_segments": _segments(body.right_boundaries),
                "speed_limit_mph": _finite(body.speed_limit_mph, f"lane[{feature_id}].speed_limit_mph"),
                "lane_type": int(body.type),
                "lane_type_name": _enum_name(body.DESCRIPTOR.fields_by_name["type"], body.type),
                "interpolating": bool(body.interpolating),
            }
            value.update(lane_features[feature_id])
        elif kind == "stop_sign":
            stop_signs[feature_id] = {
                "position": _point(body.position, f"stop_sign[{feature_id}].position"),
                "lane_ids": [int(x) for x in body.lane],
            }
            value.update(stop_signs[feature_id])
        elif kind == "crosswalk":
            crosswalks[feature_id] = _points(body.polygon, f"crosswalk[{feature_id}].polygon")
            value["polygon"] = crosswalks[feature_id]
        elif kind in ("road_line", "road_edge"):
            value["polyline"] = _points(body.polyline, f"{kind}[{feature_id}].polyline")
            value["type"] = int(body.type)
            value["type_name"] = _enum_name(body.DESCRIPTOR.fields_by_name["type"], body.type)
        elif kind in ("speed_bump", "driveway"):
            value["polygon"] = _points(body.polygon, f"{kind}[{feature_id}].polygon")
        else:
            raise W1cSourceError(f"unsupported raw map feature type {kind!r}")
        static_features[feature_id] = value

    dynamic_lane_states: dict[int, list[dict[str, Any]]] = {}
    for step, frame in enumerate(scenario.dynamic_map_states[: MAX_SOURCE_STEP + 1]):
        lane_states: list[dict[str, Any]] = []
        for state in frame.lane_states:
            lane_states.append({
                "lane_id": int(state.lane),
                "state": int(state.state),
                "state_name": _enum_name(state.DESCRIPTOR.fields_by_name["state"], state.state),
                "stop_point": _point(state.stop_point, f"dynamic_map_states[{step}].stop_point"),
            })
        dynamic_lane_states[step] = lane_states
    return {
        "lane_features": lane_features,
        "stop_signs": stop_signs,
        "crosswalks": crosswalks,
        "static_features": static_features,
        "dynamic_lane_states": dynamic_lane_states,
    }


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _actors_projection(scenario: Any) -> tuple[dict[int, dict[str, Any]], int, str]:
    track_field = scenario.tracks[0].DESCRIPTOR.fields_by_name["object_type"] if scenario.tracks else None
    actors: dict[int, dict[str, Any]] = {}
    for track in scenario.tracks:
        actor_id = int(track.id)
        if actor_id in actors:
            raise W1cSourceError(f"duplicate actor ID in source scenario: {actor_id}")
        actor_type = (_enum_name(track_field, track.object_type).lower()
                      if track_field is not None else str(int(track.object_type)))
        states: dict[int, dict[str, Any]] = {}
        valid_steps: list[int] = []
        for step, state in enumerate(track.states[: MAX_SOURCE_STEP + 1]):
            if not state.valid:
                continue
            fields = {
                "x": _finite(state.center_x, f"actor[{actor_id}].states[{step}].x"),
                "y": _finite(state.center_y, f"actor[{actor_id}].states[{step}].y"),
                "heading": _finite(state.heading, f"actor[{actor_id}].states[{step}].heading"),
                "vx": _finite(state.velocity_x, f"actor[{actor_id}].states[{step}].vx"),
                "vy": _finite(state.velocity_y, f"actor[{actor_id}].states[{step}].vy"),
                "length": _finite(state.length, f"actor[{actor_id}].states[{step}].length"),
                "width": _finite(state.width, f"actor[{actor_id}].states[{step}].width"),
            }
            dimensions_supported = fields["length"] > 0.0 and fields["width"] > 0.0
            fields["dimension_supported"] = dimensions_supported
            states[step] = fields
            valid_steps.append(step)
        warmup = [states[step] for step in valid_steps if step <= 10]
        dimension_source = "waymo_scenario_valid_states_0_10_median"
        if not warmup:
            warmup = [states[step] for step in valid_steps]
            dimension_source = "waymo_scenario_valid_states_0_90_median"
        lengths = [state["length"] for state in warmup if state["length"] > 0.0]
        widths = [state["width"] for state in warmup if state["width"] > 0.0]
        actor_dimensions_supported = bool(valid_steps) and all(
            states[step]["dimension_supported"] for step in valid_steps
        )
        actors[actor_id] = {
            "type": actor_type,
            "length_m": _median(lengths),
            "width_m": _median(widths),
            "dimension_supported": actor_dimensions_supported,
            "dimension_source": dimension_source if lengths and widths else "unavailable_source_dimensions",
            "valid_steps": valid_steps,
            "states": states,
        }
    ego_index = int(scenario.sdc_track_index)
    if ego_index < 0 or ego_index >= len(scenario.tracks):
        raise W1cSourceError("source scenario has an invalid SDC track index")
    ego_id = int(scenario.tracks[ego_index].id)
    return actors, ego_id, actors[ego_id]["type"]


def _w1a_feature_projection(row: dict[str, Any]) -> dict[str, Any]:
    identity_fields = {
        "stage", "scan_order", "shard_id", "record_index", "record_index_in_shard", "scenario_id",
        "raw_record_sha256", "raw_record_bytes", "json_path", "json_sha256", "binary_path", "binary_sha256",
        "csv_binary_filename", "recording_or_log_id",
    }
    return {key: value for key, value in row.items() if key not in identity_fields}


def _candidate_from_scenario(
    scenario: Any,
    row: dict[str, Any],
    data_root: Path,
    csv_links: dict[str, str],
    shard_entry: dict[str, Any],
) -> dict[str, Any]:
    scenario_id = str(row["scenario_id"])
    _require(str(scenario.scenario_id) == scenario_id, f"parsed candidate scenario ID mismatch: {scenario_id}")
    actors, ego_id, ego_type = _actors_projection(scenario)
    _require(ego_id == int(row.get("ego_id", -1)), f"W1a SDC actor ID changed for {scenario_id}")
    _require(ego_type == row.get("ego_object_type"), f"W1a SDC object type changed for {scenario_id}")
    json_path, binary_path, binary_name = _source_paths(data_root, row, csv_links)
    identity = {
        "scenario_id": scenario_id,
        "stage": int(row["stage"]),
        "scan_order": int(row["scan_order"]),
        "shard_id": int(row["shard_id"]),
        "record_index_in_shard": int(row["record_index_in_shard"]),
        "raw_record_sha256": str(row["raw_record_sha256"]),
        "raw_path": str(shard_entry["path"]),
        "raw_shard_sha256": str(shard_entry["sha256"]),
        "json_path": str(json_path),
        "json_sha256": str(row["json_sha256"]),
        "binary_path": str(binary_path),
        "binary_sha256": str(row["binary_sha256"]),
        "csv_binary_filename": binary_name,
        "recording_or_log_id": row.get("recording_or_log_id", UNKNOWN_RECORDING_ID),
    }
    _require(identity["recording_or_log_id"] == UNKNOWN_RECORDING_ID,
             f"unexpected WOMD recording/log identity representation for {scenario_id}")
    return {
        "identity": identity,
        "w1a_features": _w1a_feature_projection(row),
        "candidate_statuses": dict(row.get("candidate_statuses", {})),
        "ego_id": ego_id,
        "actors": actors,
        "map": _map_projection(scenario),
    }


def _iter_shard_payloads(shard_path: Path, count: int) -> Iterator[bytes]:
    """Read one shard sequentially; configured for CPU and one TF reader."""
    _configure_reader_environment()
    import tensorflow as tf

    try:
        tf.config.set_visible_devices([], "GPU")
    except RuntimeError:
        if tf.config.get_visible_devices("GPU"):
            raise W1cSourceError("W1c WOMD reader requires CPU-only TensorFlow")
    try:
        tf.config.threading.set_inter_op_parallelism_threads(1)
        tf.config.threading.set_intra_op_parallelism_threads(1)
    except RuntimeError:
        # Environment limits above are set before import; do not reconfigure a
        # TensorFlow runtime already initialized by the caller.
        pass
    options = tf.data.Options()
    options.threading.private_threadpool_size = 1
    options.threading.max_intra_op_parallelism = 1
    dataset = tf.data.TFRecordDataset(str(shard_path), num_parallel_reads=1).with_options(options).take(count)
    for raw in dataset:
        yield bytes(raw.numpy())


def _configure_reader_environment() -> None:
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    os.environ.setdefault("TF_NUM_INTEROP_THREADS", "1")
    os.environ.setdefault("TF_NUM_INTRAOP_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")


class _VerifiedCandidates:
    def __init__(self, candidates: list[dict[str, Any]], population_summary: dict[str, Any]):
        self._iterator = iter(candidates)
        self.population_summary = population_summary

    def __iter__(self) -> "_VerifiedCandidates":
        return self

    def __next__(self) -> dict[str, Any]:
        return next(self._iterator)


def iter_w1c_womd_candidates(
    protocol_path: str | Path,
    data_root: str | Path,
    scan_stage1_path: str | Path,
    scan_stage2_path: str | Path,
) -> _VerifiedCandidates:
    """Verify W1a's 512-record prefix and return its ten rich candidates.

    The operation is synchronous and fail-closed: no candidate is exposed until
    every pinned raw identity has been re-read and verified.  The returned
    iterator carries a compact `.population_summary` suitable for a receipt;
    it never contains trajectory or map coordinate arrays.
    """
    _configure_reader_environment()
    from waymo_open_dataset.protos import scenario_pb2

    protocol_file = Path(protocol_path).resolve()
    protocol = _load_protocol(protocol_file)
    data_root_path = Path(data_root).resolve()
    _require(data_root_path.is_dir(), f"WOMD data root is missing: {data_root_path}")
    w1a_protocol, receipt, stage1, stage2 = _verify_predecessor_inputs(
        protocol, Path(scan_stage1_path).resolve(), Path(scan_stage2_path).resolve()
    )
    _verify_protocol_population(protocol, w1a_protocol)
    rows_by_coordinate, candidates, status_counts, identities = _verify_scan_rows(protocol, receipt, stage1, stage2)

    shard_entries: dict[int, dict[str, Any]] = {}
    receipt_shards = {int(row["shard_id"]): row for row in receipt.get("selected_shards", [])}
    expected_sizes = w1a_protocol["womd_scan"]["selected_shard_sizes_bytes"]
    for scan in (stage1, stage2):
        for entry in scan.get("selected_shards", []):
            shard_id = int(entry["shard_id"])
            previous = shard_entries.get(shard_id)
            if previous is not None:
                _require((previous.get("bytes"), previous.get("sha256"), Path(previous.get("path", "")).name) ==
                         (entry.get("bytes"), entry.get("sha256"), Path(entry.get("path", "")).name),
                         f"W1a stage shard provenance differs for shard {shard_id}")
            shard_entries[shard_id] = entry
    _require(set(shard_entries) == set(WOMD_SHARDS), "W1a shard manifest differs from the frozen 16-shard plan")
    for shard_id in WOMD_SHARDS:
        entry = shard_entries[shard_id]
        receipt_entry = receipt_shards.get(shard_id, {})
        expected_path = data_root_path / "uncompressed" / "validation" / f"validation.tfrecord-{shard_id:05d}-of-00150"
        _require(Path(str(entry.get("path", ""))).name == expected_path.name, f"W1a shard path mismatch for shard {shard_id}")
        _require(int(entry.get("bytes", -1)) == int(expected_sizes[str(shard_id)]), f"pinned shard size mismatch for shard {shard_id}")
        _require(entry.get("bytes") == receipt_entry.get("bytes") and entry.get("sha256") == receipt_entry.get("sha256"),
                 f"W1a shard/receipt identity mismatch for shard {shard_id}")
        _require(expected_path.is_file(), f"planned raw WOMD shard is missing: {expected_path}")
        _require(expected_path.stat().st_size == int(entry["bytes"]), f"raw WOMD shard size changed: {expected_path}")
        entry["path"] = str(expected_path)

    csv_links = _read_csv_linkage(data_root_path)
    row_by_candidate_coord = {
        (int(row["shard_id"]), int(row["record_index_in_shard"])): row for row in candidates
    }
    shard_hashes = {shard_id: str(entry["sha256"]) for shard_id, entry in shard_entries.items()}
    output_candidates: list[dict[str, Any]] = []
    verified_identity_by_coordinate: dict[tuple[int, int], dict[str, Any]] = {}
    status_counts_rechecked: Counter[str] = Counter()
    stage_orders = {1: 0, 2: 0}
    for shard_id in WOMD_SHARDS:
        shard_path = Path(shard_entries[shard_id]["path"])
        payloads = _iter_shard_payloads(shard_path, STAGE2_RANGE[1] + 1)
        payload_count = 0
        for local_index, payload in enumerate(payloads):
            payload_count += 1
            stage_num = 1 if local_index <= STAGE1_RANGE[1] else 2
            coordinate = (shard_id, local_index)
            row = rows_by_coordinate.get(coordinate)
            _require(row is not None, f"raw source coordinate absent from W1a receipt: {coordinate}")
            _require(local_index >= STAGE1_RANGE[0] and local_index <= STAGE2_RANGE[1],
                     f"reader produced an out-of-plan local index: {coordinate}")
            expected_stage = 1 if local_index <= STAGE1_RANGE[1] else 2
            _require(stage_num == expected_stage == int(row["stage"]), f"raw source stage mismatch: {coordinate}")
            scan_order = stage_orders[stage_num]
            _require(int(row["scan_order"]) == scan_order, f"raw source scan order mismatch: {coordinate}")
            digest = hashlib.sha256(payload).hexdigest()
            _require(digest == row.get("raw_record_sha256"), f"raw payload hash changed at {coordinate}")
            _require(len(payload) == int(row.get("raw_record_bytes", -1)), f"raw payload size changed at {coordinate}")
            try:
                scenario = scenario_pb2.Scenario()
                scenario.ParseFromString(payload)
            except Exception as exc:
                raise W1cSourceError(f"cannot parse raw WOMD scenario at {coordinate}: {exc}") from exc
            scenario_id = str(scenario.scenario_id)
            _require(scenario_id == str(row["scenario_id"]), f"raw scenario ID changed at {coordinate}")
            identity = {
                "stage": stage_num,
                "scan_order": scan_order,
                "shard_id": shard_id,
                "record_index_in_shard": local_index,
                "scenario_id": scenario_id,
                "raw_record_sha256": digest,
            }
            verified_identity_by_coordinate[coordinate] = identity
            status_counts_rechecked[str(row.get("status"))] += 1
            candidate_row = row_by_candidate_coord.get(coordinate)
            if candidate_row is not None:
                _require(candidate_row.get("candidate_eligible_for_new_count") is True,
                         "candidate source row escaped the pinned W1a prefilter")
                output_candidates.append(
                    _candidate_from_scenario(scenario, candidate_row, data_root_path, csv_links,
                                             {"path": str(shard_path), "sha256": shard_hashes[shard_id]})
                )
            stage_orders[stage_num] += 1
        _require(payload_count == STAGE2_RANGE[1] + 1, f"raw shard did not contain the frozen 32-record prefix: {shard_path}")

    _require(len(verified_identity_by_coordinate) == STAGE1_COUNT + STAGE2_COUNT,
             "re-read raw population size mismatch")
    verified_identities = [
        verified_identity_by_coordinate[(int(identity["shard_id"]), int(identity["record_index_in_shard"]))]
        for identity in identities
    ]
    _require(verified_identities == identities, "re-read raw identities differ from the frozen W1a scans")
    _require(dict(status_counts_rechecked) == status_counts, "re-read raw status denominators differ from W1a")
    _require(len(output_candidates) == RICH_CANDIDATE_COUNT, "rich candidate extraction count mismatch")
    output_candidates.sort(key=lambda candidate: (candidate["identity"]["stage"], candidate["identity"]["scan_order"]))
    summary = {
        "schema": "geotransfer-gap-w1c-womd-verified-population-v1",
        "w1c_protocol_sha256": W1C_PROTOCOL_SHA256,
        "w1a_protocol_sha256": W1A_PROTOCOL_SHA256,
        "w1a_receipt_sha256": W1A_RECEIPT_SHA256,
        "w1a_stage1_sha256": W1A_STAGE1_SHA256,
        "w1a_stage2_sha256": W1A_STAGE2_SHA256,
        "raw_record_count": STAGE1_COUNT + STAGE2_COUNT,
        "stage_counts": {"stage1": STAGE1_COUNT, "stage2": STAGE2_COUNT},
        "stage_status_counts": {
            "stage1": dict(Counter(str(row["status"]) for row in stage1["records"])),
            "stage2": dict(Counter(str(row["status"]) for row in stage2["records"])),
        },
        "status_counts": status_counts,
        "w1a_historical_prefilter": {
            "flag": "candidate_eligible_for_new_count",
            "count": RICH_CANDIDATE_COUNT,
            "prefilter_scope": protocol["population"]["womd_upstream_prefilter_limit"],
            "population_claim": "no population-wide absence claim; the W1a phenotype and source restrictions may exclude additional windows",
        },
        "selected_shards": [
            {
                "shard_id": shard_id,
                "path": shard_entries[shard_id]["path"],
                "bytes": int(shard_entries[shard_id]["bytes"]),
                "sha256": shard_hashes[shard_id],
            }
            for shard_id in WOMD_SHARDS
        ],
        "selected_shard_hash_verification": {
            "historical_sha256": "copied from the pinned W1a scan/receipt; not recomputed over each full shard",
            "current_file_check": "rechecked each selected shard path and byte length",
            "current_prefix_check": "re-read and recomputed SHA-256 for all 512 planned record payloads",
        },
        "verified_raw_identities": verified_identities,
        "rich_candidate_ids_in_w1a_order": [candidate["identity"]["scenario_id"] for candidate in output_candidates],
        "recording_or_log_identity": UNKNOWN_RECORDING_ID,
    }
    return _VerifiedCandidates(output_candidates, summary)


__all__ = ["W1cSourceError", "iter_w1c_womd_candidates"]
