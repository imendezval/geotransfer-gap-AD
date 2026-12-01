"""Synthetic, source-free tests for the frozen W1c WOMD adapter."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")
WORKTREE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKTREE / "src"))

import pytest
scenario_pb2 = pytest.importorskip("waymo_open_dataset.protos.scenario_pb2")

from geotransfer_gap.corpus import matching_w1c_womd as adapter


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _state(track, step: int, *, valid: bool = True, length: float = 4.5, width: float = 1.9):
    state = track.states.add()
    state.valid = valid
    state.center_x = float(step)
    state.center_y = float(step) / 10.0
    state.heading = 0.1
    state.velocity_x = 2.0
    state.velocity_y = 0.25
    state.length = length
    state.width = width
    return state


def _candidate_scenario(scenario_id: str, ego_id: int) -> bytes:
    scenario = scenario_pb2.Scenario()
    scenario.scenario_id = scenario_id
    scenario.sdc_track_index = 0
    scenario.timestamps_seconds.extend(index / 10.0 for index in range(92))
    track = scenario.tracks.add()
    track.id = ego_id
    track.object_type = 1
    for step in range(92):
        _state(track, step, valid=step != 20, length=0.0 if step == 15 else 4.5)

    lane_feature = scenario.map_features.add()
    lane_feature.id = 100
    lane = lane_feature.lane
    for x, y in ((0.0, 0.0), (10.0, 0.5)):
        point = lane.polyline.add()
        point.x, point.y = x, y
    lane.entry_lanes.append(99)
    lane.exit_lanes.append(101)
    left_boundary = lane.left_boundaries.add()
    left_boundary.lane_start_index = 0
    left_boundary.lane_end_index = 1
    left_boundary.boundary_feature_id = 200
    left_neighbor = lane.left_neighbors.add()
    left_neighbor.feature_id = 101
    left_neighbor.self_start_index = 0
    left_neighbor.self_end_index = 1
    left_neighbor.neighbor_start_index = 2
    left_neighbor.neighbor_end_index = 3

    stop_feature = scenario.map_features.add()
    stop_feature.id = 300
    stop_feature.stop_sign.lane.append(100)
    stop_feature.stop_sign.position.x = 8.0
    stop_feature.stop_sign.position.y = 1.0

    crosswalk_feature = scenario.map_features.add()
    crosswalk_feature.id = 400
    for x, y in ((1.0, 1.0), (2.0, 1.0), (2.0, 2.0), (1.0, 2.0)):
        point = crosswalk_feature.crosswalk.polygon.add()
        point.x, point.y = x, y

    line_feature = scenario.map_features.add()
    line_feature.id = 200
    line_feature.road_line.type = 1
    line_point = line_feature.road_line.polyline.add()
    line_point.x, line_point.y = 0.0, 1.0

    bump_feature = scenario.map_features.add()
    bump_feature.id = 500
    bump_point = bump_feature.speed_bump.polygon.add()
    bump_point.x, bump_point.y = 5.0, 2.0

    dynamic = scenario.dynamic_map_states.add()
    lane_state = dynamic.lane_states.add()
    lane_state.lane = 100
    lane_state.state = 1
    lane_state.stop_point.x = 7.0
    lane_state.stop_point.y = 0.5
    return scenario.SerializeToString()


def _id_only_scenario(scenario_id: str) -> bytes:
    scenario = scenario_pb2.Scenario()
    scenario.scenario_id = scenario_id
    return scenario.SerializeToString()


def _write_json(path: Path, value: dict) -> bytes:
    payload = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    path.write_bytes(payload)
    return payload


def _synthetic_population(tmp_path: Path, monkeypatch, *, bad_stage_order: bool = False):
    data_root = tmp_path / "data" / "WOMD"
    raw_root = data_root / "uncompressed" / "validation"
    json_root = data_root / "gpudrive" / "validation"
    binary_root = data_root / "binaries" / "validation"
    for directory in (raw_root, json_root, binary_root):
        directory.mkdir(parents=True)
    csv_path = data_root / "validation_json_order.csv"

    candidate_positions = {
        (1, 0): "ae0532d70d1198c",
        (47, 1): "acd4038d1dc2bd6a",
        (94, 4): "fcff79597d67538f",
        (104, 0): "b7aecab551323318",
        (57, 19): "14d513dbcce3c816",
        (66, 28): "6a2cefc24625c08b",
        (104, 14): "d62d57e3dbb6015d",
        (113, 14): "5d7f7ecaf96f3e3",
        (113, 27): "3ab226436973775d",
        (122, 26): "2bbda45bffc6d3fa",
    }
    payloads_by_shard: dict[str, list[bytes]] = {}
    stage_records = {1: [], 2: []}
    scan_order = {1: 0, 2: 0}
    csv_rows = []
    candidate_counter = 0

    for shard_id in adapter.WOMD_SHARDS:
        shard_name = f"validation.tfrecord-{shard_id:05d}-of-00150"
        payloads: list[bytes] = []
        for local_index in range(32):
            stage_num = 1 if local_index <= 7 else 2
            coord = (shard_id, local_index)
            is_candidate = coord in candidate_positions
            record_order = scan_order[stage_num] + (
                1 if bad_stage_order and stage_num == 2 and scan_order[stage_num] == 0 else 0
            )
            scenario_id = candidate_positions.get(
                coord, f"synthetic-{stage_num}-{scan_order[stage_num]:03d}"
            )
            if is_candidate:
                payload = _candidate_scenario(scenario_id, 4000 + candidate_counter)
                binary_name = f"map_{candidate_counter:06d}.bin"
                json_name = f"WOMD_v1.3_{scenario_id}.json"
                json_path = json_root / json_name
                binary_path = binary_root / binary_name
                json_bytes = json.dumps({"scenario_id": scenario_id}, sort_keys=True).encode()
                binary_bytes = f"binary fixture {candidate_counter}".encode()
                json_path.write_bytes(json_bytes)
                binary_path.write_bytes(binary_bytes)
                csv_rows.append({"json_filename": json_name, "binary_filename": binary_name})
                status = "source_task_candidate"
                candidate_statuses = {
                    "longitudinal_following": candidate_counter == 0,
                    "uncontested_control": candidate_counter != 0,
                }
                following_lead = (
                    {"id": 80, "subtype": "braking_response", "response": {"step": 42}}
                    if candidate_counter == 0 else None
                )
                row = {
                    "stage": stage_num,
                    "scan_order": record_order,
                    "shard_id": shard_id,
                    "record_index": scan_order[stage_num],
                    "record_index_in_shard": local_index,
                    "scenario_id": scenario_id,
                    "raw_record_sha256": _sha(payload),
                    "raw_record_bytes": len(payload),
                    "status": status,
                    "candidate_eligible_for_new_count": True,
                    "candidate_statuses": candidate_statuses,
                    "previously_inspected_pilot_scenario_id": False,
                    "duplicate_scenario_id_in_current_stage": False,
                    "duplicate_scenario_id_in_stage1": False,
                    "ego_id": 4000 + candidate_counter,
                    "ego_object_type": "type_vehicle",
                    "json_path": str(json_path),
                    "json_sha256": _sha(json_bytes),
                    "binary_path": str(binary_path),
                    "binary_sha256": _sha(binary_bytes),
                    "csv_binary_filename": binary_name,
                    "recording_or_log_id": adapter.UNKNOWN_RECORDING_ID,
                    "geometry_class": "straight" if candidate_counter < 6 else "curved_or_turning",
                    "following_lead": following_lead,
                    "traffic_composition_buckets": {"type_vehicle": "2+"},
                    "route_lane_ids_within_5m": [100],
                }
                candidate_counter += 1
            else:
                payload = _id_only_scenario(scenario_id)
                row = {
                    "stage": stage_num,
                    "scan_order": record_order,
                    "shard_id": shard_id,
                    "record_index": scan_order[stage_num],
                    "record_index_in_shard": local_index,
                    "scenario_id": scenario_id,
                    "raw_record_sha256": _sha(payload),
                    "raw_record_bytes": len(payload),
                    "status": "no_source_task_candidate",
                    "candidate_eligible_for_new_count": False,
                    "candidate_statuses": {"longitudinal_following": False, "uncontested_control": False},
                    "previously_inspected_pilot_scenario_id": False,
                    "duplicate_scenario_id_in_current_stage": False,
                    "duplicate_scenario_id_in_stage1": False,
                }
            payloads.append(payload)
            stage_records[stage_num].append(row)
            scan_order[stage_num] += 1
        shard_path = raw_root / shard_name
        shard_bytes = f"raw shard fixture {shard_id}".encode()
        shard_path.write_bytes(shard_bytes)
        payloads_by_shard[shard_name] = payloads

    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("json_filename", "binary_filename"))
        writer.writeheader()
        writer.writerows(csv_rows)
    csv_hash = _sha(csv_path.read_bytes())
    monkeypatch.setattr(adapter, "W1A_CSV_SHA256", csv_hash)

    selected_shards = []
    shard_sizes = {}
    for shard_id in adapter.WOMD_SHARDS:
        shard_name = f"validation.tfrecord-{shard_id:05d}-of-00150"
        shard_path = raw_root / shard_name
        shard_entry = {
            "shard_id": shard_id,
            "path": str(shard_path),
            "bytes": shard_path.stat().st_size,
            "sha256": _sha(shard_path.read_bytes()),
        }
        shard_sizes[str(shard_id)] = shard_entry["bytes"]
        selected_shards.append(shard_entry)

    w1a_dir = tmp_path / "w1a"
    w1a_dir.mkdir()
    w1a_protocol = {
        "source_inputs_sha256": {"data/WOMD/validation_json_order.csv": csv_hash},
        "womd_scan": {
            "stage1_shard_ids": list(adapter.WOMD_SHARDS),
            "stage2_shard_ids": list(adapter.WOMD_SHARDS),
            "stage1_local_record_indices_inclusive": list(adapter.STAGE1_RANGE),
            "stage2_local_record_indices_inclusive": list(adapter.STAGE2_RANGE),
            "selected_shard_sizes_bytes": shard_sizes,
        },
    }
    w1a_protocol_bytes = _write_json(w1a_dir / "predeclared_protocol.json", w1a_protocol)
    w1a_protocol_hash = _sha(w1a_protocol_bytes)
    monkeypatch.setattr(adapter, "W1A_PROTOCOL_SHA256", w1a_protocol_hash)

    stage_paths = {}
    stage_hashes = {}
    for stage_num, count in ((1, adapter.STAGE1_COUNT), (2, adapter.STAGE2_COUNT)):
        records = stage_records[stage_num]
        stage_value = {
            "schema_version": 1,
            "protocol_sha256": w1a_protocol_hash,
            "stage": stage_num,
            "stage_record_cap": count,
            "unique_scenario_ids": len({row["scenario_id"] for row in records}),
            "counts_by_status": dict(Counter(row["status"] for row in records)),
            "new_source_candidate_count": sum(row["candidate_eligible_for_new_count"] for row in records),
            "selected_shards": [dict(entry, stage=stage_num) for entry in selected_shards],
            "records": records,
        }
        path = w1a_dir / f"us_scan_stage{stage_num}.json"
        payload = _write_json(path, stage_value)
        stage_paths[stage_num] = path
        stage_hashes[stage_num] = _sha(payload)
    monkeypatch.setattr(adapter, "W1A_STAGE1_SHA256", stage_hashes[1])
    monkeypatch.setattr(adapter, "W1A_STAGE2_SHA256", stage_hashes[2])

    receipt = {
        "protocol_sha256": w1a_protocol_hash,
        "records_scanned": adapter.STAGE1_COUNT + adapter.STAGE2_COUNT,
        "source_task_candidates": adapter.RICH_CANDIDATE_COUNT,
        "source_input_checks": {"data/WOMD/validation_json_order.csv": csv_hash},
        "selected_shards": [
            {key: entry[key] for key in ("shard_id", "bytes", "sha256")}
            for entry in selected_shards
        ],
        "artifacts": {
            "predeclared_protocol.json": {"sha256": w1a_protocol_hash},
            "us_scan_stage1.json": {"sha256": stage_hashes[1]},
            "us_scan_stage2.json": {"sha256": stage_hashes[2]},
        },
    }
    receipt_bytes = _write_json(w1a_dir / "receipt.json", receipt)
    receipt_hash = _sha(receipt_bytes)
    monkeypatch.setattr(adapter, "W1A_RECEIPT_SHA256", receipt_hash)

    w1c_protocol = {
        "schema": adapter.W1C_SCHEMA,
        "frozen_predecessor_inputs": {
            "w1a_predeclared_protocol_sha256": w1a_protocol_hash,
            "w1a_receipt_sha256": receipt_hash,
            "w1a_us_scan_stage1_sha256": stage_hashes[1],
            "w1a_us_scan_stage2_sha256": stage_hashes[2],
        },
        "population": {
            "womd_raw_records": adapter.STAGE1_COUNT + adapter.STAGE2_COUNT,
            "womd_selected_shards": list(adapter.WOMD_SHARDS),
            "womd_stage1_local_indices_inclusive": list(adapter.STAGE1_RANGE),
            "womd_stage2_local_indices_inclusive": list(adapter.STAGE2_RANGE),
            "womd_stage_record_counts": {"stage1": adapter.STAGE1_COUNT, "stage2": adapter.STAGE2_COUNT},
            "womd_rich_candidate_count": adapter.RICH_CANDIDATE_COUNT,
            "womd_upstream_prefilter_limit": "Synthetic fixture follows the frozen prefilter only.",
        },
    }
    w1c_protocol_path = tmp_path / "w1c.json"
    w1c_protocol_bytes = _write_json(w1c_protocol_path, w1c_protocol)
    monkeypatch.setattr(adapter, "W1C_PROTOCOL_SHA256", _sha(w1c_protocol_bytes))

    def fake_reader(path: Path, count: int):
        yield from payloads_by_shard[path.name][:count]

    monkeypatch.setattr(adapter, "_iter_shard_payloads", fake_reader)
    return {
        "protocol": w1c_protocol_path,
        "data_root": data_root,
        "stage1": stage_paths[1],
        "stage2": stage_paths[2],
        "payloads": payloads_by_shard,
        "candidates": list(candidate_positions.values()),
    }


def _run(case):
    return adapter.iter_w1c_womd_candidates(
        case["protocol"], case["data_root"], case["stage1"], case["stage2"]
    )


def test_full_synthetic_identity_population_and_source_projection(tmp_path, monkeypatch):
    case = _synthetic_population(tmp_path, monkeypatch)
    source_files = [case["stage1"], case["stage2"], case["data_root"] / "validation_json_order.csv"]
    before = {path: path.read_bytes() for path in source_files}

    candidates = _run(case)

    assert candidates.population_summary["raw_record_count"] == 512
    assert candidates.population_summary["stage_counts"] == {"stage1": 128, "stage2": 384}
    assert candidates.population_summary["status_counts"] == {"no_source_task_candidate": 502, "source_task_candidate": 10}
    assert candidates.population_summary["w1a_historical_prefilter"]["count"] == 10
    assert "not recomputed" in candidates.population_summary["selected_shard_hash_verification"]["historical_sha256"]
    assert candidates.population_summary["rich_candidate_ids_in_w1a_order"] == case["candidates"]
    assert len(candidates.population_summary["verified_raw_identities"]) == 512

    rich = list(candidates)
    assert [row["identity"]["scenario_id"] for row in rich] == case["candidates"]
    assert rich[0]["candidate_statuses"]["longitudinal_following"] is True
    assert rich[0]["w1a_features"]["following_lead"]["subtype"] == "braking_response"
    assert rich[0]["identity"]["recording_or_log_id"] == adapter.UNKNOWN_RECORDING_ID
    ego = rich[0]["actors"][rich[0]["ego_id"]]
    assert ego["type"] == "type_vehicle"
    assert ego["valid_steps"] == [step for step in range(91) if step != 20]
    assert 20 not in ego["states"] and 91 not in ego["states"]
    assert ego["states"][15]["dimension_supported"] is False
    assert ego["states"][15]["length"] == 0.0
    assert ego["dimension_supported"] is False
    assert ego["length_m"] == pytest.approx(4.5) and ego["width_m"] == pytest.approx(1.9)

    source_map = rich[0]["map"]
    assert source_map["lane_features"][100]["entry_lanes"] == [99]
    assert source_map["lane_features"][100]["exit_lanes"] == [101]
    assert source_map["lane_features"][100]["left_neighbor"][0]["feature_id"] == 101
    assert source_map["lane_features"][100]["centerline"][1]["x"] == 10.0
    assert source_map["lane_features"][100]["left_boundary_segments"][0]["boundary_feature_id"] == 200
    assert source_map["stop_signs"][300]["lane_ids"] == [100]
    assert len(source_map["crosswalks"][400]) == 4
    assert source_map["static_features"][500]["feature_type"] == "speed_bump"
    assert source_map["dynamic_lane_states"][0][0]["lane_id"] == 100
    assert {path: path.read_bytes() for path in source_files} == before


def test_wrong_raw_payload_identity_fails_before_returning_any_candidates(tmp_path, monkeypatch):
    case = _synthetic_population(tmp_path, monkeypatch)
    original = adapter._iter_shard_payloads

    def changed_payload(path: Path, count: int):
        payloads = list(original(path, count))
        if path.name.endswith("00001-of-00150"):
            payloads[0] = _id_only_scenario("changed-scenario-identity")
        yield from payloads

    monkeypatch.setattr(adapter, "_iter_shard_payloads", changed_payload)
    with pytest.raises(adapter.W1cSourceError, match="raw payload hash changed"):
        _run(case)


def test_changed_stage_order_is_rejected_before_source_reader(tmp_path, monkeypatch):
    case = _synthetic_population(tmp_path, monkeypatch, bad_stage_order=True)
    reader_called = False

    def forbidden_reader(_path: Path, _count: int):
        nonlocal reader_called
        reader_called = True
        return iter(())

    monkeypatch.setattr(adapter, "_iter_shard_payloads", forbidden_reader)
    with pytest.raises(adapter.W1cSourceError, match="scan order changed"):
        _run(case)
    assert not reader_called


def test_missing_candidate_json_csv_link_fails_closed(tmp_path, monkeypatch):
    case = _synthetic_population(tmp_path, monkeypatch)
    csv_path = case["data_root"] / "validation_json_order.csv"
    rows = list(csv.DictReader(csv_path.open(newline="", encoding="utf-8")))
    rows.pop(0)
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("json_filename", "binary_filename"))
        writer.writeheader()
        writer.writerows(rows)
    changed_csv_hash = _sha(csv_path.read_bytes())
    monkeypatch.setattr(adapter, "W1A_CSV_SHA256", changed_csv_hash)
    # Keep the fixture receipt's frozen predecessor graph consistent with this
    # mutated CSV so the failure reaches the exact candidate linkage check.
    w1a_protocol_path = case["stage1"].parent / "predeclared_protocol.json"
    w1a_protocol = json.loads(w1a_protocol_path.read_text())
    w1a_protocol["source_inputs_sha256"]["data/WOMD/validation_json_order.csv"] = changed_csv_hash
    protocol_bytes = _write_json(w1a_protocol_path, w1a_protocol)
    new_w1a_hash = _sha(protocol_bytes)
    monkeypatch.setattr(adapter, "W1A_PROTOCOL_SHA256", new_w1a_hash)
    # Update W1a stage protocol references and receipt pins/hashes in place.
    stage_hashes = {}
    for stage_num, stage_path in ((1, case["stage1"]), (2, case["stage2"])):
        stage = json.loads(stage_path.read_text())
        stage["protocol_sha256"] = new_w1a_hash
        payload = _write_json(stage_path, stage)
        stage_hashes[stage_num] = _sha(payload)
    monkeypatch.setattr(adapter, "W1A_STAGE1_SHA256", stage_hashes[1])
    monkeypatch.setattr(adapter, "W1A_STAGE2_SHA256", stage_hashes[2])
    receipt_path = case["stage1"].parent / "receipt.json"
    receipt = json.loads(receipt_path.read_text())
    receipt["protocol_sha256"] = new_w1a_hash
    receipt["source_input_checks"]["data/WOMD/validation_json_order.csv"] = changed_csv_hash
    receipt["artifacts"]["predeclared_protocol.json"]["sha256"] = new_w1a_hash
    receipt["artifacts"]["us_scan_stage1.json"]["sha256"] = stage_hashes[1]
    receipt["artifacts"]["us_scan_stage2.json"]["sha256"] = stage_hashes[2]
    receipt_bytes = _write_json(receipt_path, receipt)
    new_receipt_hash = _sha(receipt_bytes)
    monkeypatch.setattr(adapter, "W1A_RECEIPT_SHA256", new_receipt_hash)
    w1c_protocol_path = case["protocol"]
    w1c_protocol = json.loads(w1c_protocol_path.read_text())
    w1c_protocol["frozen_predecessor_inputs"].update({
        "w1a_predeclared_protocol_sha256": new_w1a_hash,
        "w1a_receipt_sha256": new_receipt_hash,
        "w1a_us_scan_stage1_sha256": stage_hashes[1],
        "w1a_us_scan_stage2_sha256": stage_hashes[2],
    })
    w1c_bytes = _write_json(w1c_protocol_path, w1c_protocol)
    monkeypatch.setattr(adapter, "W1C_PROTOCOL_SHA256", _sha(w1c_bytes))

    with pytest.raises(adapter.W1cSourceError, match="absent from the pinned validation CSV"):
        _run(case)


def test_truncated_source_shard_prefix_fails_closed(tmp_path, monkeypatch):
    case = _synthetic_population(tmp_path, monkeypatch)
    original = adapter._iter_shard_payloads

    def truncated_reader(path: Path, count: int):
        yield from original(path, count - 1) if path.name.endswith("00001-of-00150") else original(path, count)

    monkeypatch.setattr(adapter, "_iter_shard_payloads", truncated_reader)
    with pytest.raises(adapter.W1cSourceError, match="raw shard did not contain"):
        _run(case)
