#!/usr/bin/env python3
"""exiD v2.1 source screen, protocol v5: census and eligible candidate pool.

v5 is v4 with only the changes frozen in
``docs/audits/w5a_exid_source_expansion_protocol_v5.json``:

* ``leader_braking`` spans N = ceil(1.2 s x frameRate) + 1 consecutive frames
  (31 at 25 Hz, 13 at 10 Hz) instead of v4's fixed 13;
* the ramp kind of a lanelet comes only from OpenDRIVE registration
  (``exid_opendrive_ramps``), never from Lanelet2 tags;
* scope is all 93 recordings and the output is a census plus the eligible
  candidate pool. Nothing is selected (no primaries, batches, quotas or reserves).

Everything else is the v4 implementation, imported from
``catalog_exid_source_tasks`` and called unchanged. The tool is resumable:
each completed recording is recorded in ``receipt.json`` with the hash of every
file it wrote and is skipped (after hash verification) on a rerun.

Usage:
  catalog_exid_source_tasks_v5.py                         # all 93 -> runs/session_1/exid_v5
  catalog_exid_source_tasks_v5.py --recordings 18,28 --out runs/session_1/exid_v5_pilot
  catalog_exid_source_tasks_v5.py --v4-regression --recordings 28
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import resource
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog_exid_source_tasks as v4  # noqa: E402
import exid_opendrive_ramps as ramps  # noqa: E402
from geotransfer_gap.maps.levelx_lanelet_v1 import project_nodes  # noqa: E402
from geotransfer_gap.sources.levelx import LevelXSource  # noqa: E402

REPO = v4.REPO
MAIN_REPO = v4.MAIN_REPO
PROTOCOL_V5_REL = Path("docs/audits/w5a_exid_source_expansion_protocol_v5.json")
PROTOCOL_V5_SHA256 = "07eb68693f258f616903b5dbd5a51005099e9e7d22dff9331441927e2cc0f17a"
PROTOCOL_V5_SCHEMA = "geotransfer-gap-w5a-exid-source-discovery-v5"
PROTOCOL_V4_SHA256 = "bd6974d060a226b7dc20a9772b6f0a4606cb9f3fcfa326d693d5922886ae2e07"
OUTPUT_DEFAULT = Path("runs/session_1/exid_v5")
REGRESSION_OUTPUT_DEFAULT = Path("runs/session_1/exid_v4_regression")
OUTPUT_ALLOWED_ROOT = Path("runs/session_1")
EXPECTED_SITE_COUNTS = {0: 19, 1: 20, 2: 14, 3: 8, 4: 12, 5: 5, 6: 15}
FAMILIES = v4.FAMILY_ORDER
POOL_SCHEMA = "geotransfer-gap-w5a-exid-source-candidate-pool-v5"
CENSUS_SCHEMA = "geotransfer-gap-w5a-exid-candidate-census-v5"
RECEIPT_SCHEMA = "geotransfer-gap-w5a-exid-execution-receipt-v5"
INVENTORY_SCHEMA = "geotransfer-gap-w5a-exid-recording-inventory-v5"
EVIDENCE_SCHEMA = "geotransfer-gap-w5a-exid-candidate-evidence-v1"
SELECTION_KEYS = frozenset({
    "batch", "selection_rank", "reserve_order", "selection_score", "selection_reason",
    "primaries", "reserves", "batches", "source_exclusion_reasons",
    "cohort_independence_receipt_sha256", "site_map_preflight_path",
    "site_map_preflight_sha256", "batch_quotas"})
UNSUPPORTED_RAMP_DEFINITION = (
    "entry_merge: an observed ego transition from an entry-kind (OpenDRIVE-registered) lanelet into "
    "a non-ramp lanelet that is not an explicit directed successor; exit: an observed ego transition "
    "into an exit-kind lanelet that is not an explicit directed successor. Directed transitions are "
    "counted as events; events that yield no phase option (no full 226-frame window, no target-lane "
    "witness) are events minus phase options. A site with no entry-kind (exit-kind) lanelets has every "
    "entry_merge (exit) opportunity unsupported by the map."
)


# ---------------------------------------------------------------------------
# small pure helpers
# ---------------------------------------------------------------------------

def brake_frame_count(frame_rate) -> int:
    """N = ceil(1.2 s x frameRate) + 1, in exact arithmetic from the decimal frame rate."""
    rate = Fraction(Decimal(str(frame_rate).strip()))
    if rate <= 0:
        raise ValueError(f"frame rate must be positive: {frame_rate!r}")
    return math.ceil(Fraction(6, 5) * rate) + 1


def parse_recordings_arg(text: str | None, available) -> list[int] | None:
    if text is None:
        return None
    try:
        wanted = sorted({int(part) for part in text.split(",") if part.strip() != ""})
    except ValueError:
        raise SystemExit(f"--recordings must be a comma list of integer ids: {text!r}")
    unknown = [value for value in wanted if value not in set(available)]
    if not wanted or unknown:
        raise SystemExit(f"--recordings names unknown or no recordings: {unknown}")
    return wanted


def canonical_dump(payload, *, indent=2) -> str:
    safe = v4.json_safe(payload)
    if indent:
        return json.dumps(safe, indent=indent, sort_keys=True, ensure_ascii=False,
                          allow_nan=False) + "\n"
    return json.dumps(safe, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")) + "\n"


def atomic_write(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rel_path(out: Path, path: Path) -> str:
    try:
        return path.relative_to(MAIN_REPO).as_posix()
    except ValueError:
        return str(path)


def reset_peak_rss() -> bool:
    try:
        Path("/proc/self/clear_refs").write_text("5")
        return True
    except OSError:
        return False


def peak_rss_kib() -> int:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


# ---------------------------------------------------------------------------
# ramp map construction (per site) and its map hook
# ---------------------------------------------------------------------------

def relation_tags_of(osm_root) -> dict:
    return {
        int(rel.get("id")): {tag.get("k"): tag.get("v") for tag in rel.findall("tag")}
        for rel in osm_root.findall("relation")
        if any(tag.get("k") == "type" and tag.get("v") == "lanelet" for tag in rel.findall("tag"))}


def build_site_ramp_map(source: LevelXSource, recording_meta: dict, recording: int,
                        protocol_sha256: str) -> dict:
    lanelet_path, opendrive_path = source.map_paths(recording_meta, recording)
    origin = (float(recording_meta["xUtmOrigin"]), float(recording_meta["yUtmOrigin"]))
    osm = ET.parse(lanelet_path).getroot()
    nodes = project_nodes(osm, origin[0], origin[1], utm_zone=32)
    _, lanes = source.make_roads(recording_meta, recording, edge_mode="none",
                                 emit_crosswalks=False)
    bounds = {int(lane_id): ([nodes[i] for i in lane["left_nodes"]],
                             [nodes[i] for i in lane["right_nodes"]])
              for lane_id, lane in lanes.items()}
    parsed = ramps.load_opendrive(opendrive_path)
    files = {"lanelet2_path": str(lanelet_path), "lanelet2_sha256": v4.sha256(lanelet_path),
             "opendrive_path": str(opendrive_path), "opendrive_sha256": v4.sha256(opendrive_path)}
    return ramps.build_ramp_map(
        site=int(recording_meta["locationId"]), parsed=parsed, bounds=bounds,
        relation_tags=relation_tags_of(osm), origin_xy=origin, files=files,
        protocol_sha256=protocol_sha256)


def apply_ramp_kinds(map_obj: dict, map_report: dict, ramp_map: dict, recording_meta: dict) -> None:
    """Replace the (empty) Lanelet2-tag ramp kinds of a v4 map object by the OpenDRIVE ones."""
    origin = ramp_map["frame"]["recording_meta_origin_utm"]
    here = (float(recording_meta["xUtmOrigin"]), float(recording_meta["yUtmOrigin"]))
    if math.dist(origin, here) > 1e-6:
        raise RuntimeError(
            f"recording {recording_meta.get('recordingId')} origin {here} differs from the site "
            f"ramp map origin {tuple(origin)}; one origin per site is required")
    registered = {int(row["id"]) for row in ramp_map["lanelets"]}
    if registered != {int(lane_id) for lane_id in map_obj["lanes"]}:
        raise RuntimeError("ramp map lanelet set differs from the lanelets make_roads emitted")
    kinds = ramps.ramp_kinds_from_map(ramp_map)
    map_obj["ramp_kinds"] = kinds
    map_report["explicit_entry_lanelet_ids"] = sorted(i for i, k in kinds.items() if k == "entry")
    map_report["explicit_exit_lanelet_ids"] = sorted(i for i, k in kinds.items() if k == "exit")
    map_report["ambiguous_ramp_lanelet_ids"] = []
    map_report["ramp_source"] = "opendrive_registration"


def ramp_transition_diagnostics(ego_rows, map_obj) -> Counter:
    """Count ramp transitions per ego: directed events and unsupported (undirected) ones."""
    counts = Counter()
    by_frame = {int(row["frame"]): row for row in ego_rows}
    kinds = map_obj["ramp_kinds"]
    for event in v4.transition_events(ego_rows, map_obj):
        counts[f"{event['family']}_directed_events"] += 1
        if event["family"] == "exit":
            counts[f"exit_directed_events_from_{kinds.get(event['from_lane'], 'non_ramp')}_lanelet"] += 1
    for frame in sorted(by_frame):
        prior = by_frame.get(frame - 1)
        if prior is None:
            continue
        source_lane = v4.parse_int(prior.get("laneletId"))
        target_lane = v4.parse_int(by_frame[frame].get("laneletId"))
        if source_lane is None or target_lane is None or source_lane == target_lane:
            continue
        if target_lane in map_obj["successors"].get(source_lane, ()):
            continue
        source_kind, target_kind = kinds.get(source_lane), kinds.get(target_lane)
        highway = map_obj["relation_tags"]
        if (source_kind == "entry" and highway.get(target_lane, {}).get("subtype") == "highway"
                and not target_kind):
            counts["entry_merge_unsupported_not_directed"] += 1
        if highway.get(source_lane, {}).get("subtype") == "highway" and target_kind == "exit":
            counts["exit_unsupported_not_directed"] += 1
    return counts


# ---------------------------------------------------------------------------
# per-recording outputs
# ---------------------------------------------------------------------------

def candidate_pool_row(candidate: dict, *, protocol_sha256: str, ramp_path: str,
                       ramp_sha256: str) -> dict:
    """One pool row: the v4 candidate row minus selection fields plus the ramp map binding.

    ``candidate_evidence_path``/``candidate_evidence_sha256`` are filled in once the
    evidence file has been written.
    """
    phase = candidate["task_phase"]
    return {
        "schema": POOL_SCHEMA,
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
        "output_sample_count": v4.OUTPUT_SAMPLES,
        "output_sample_spacing_source_frames": v4.SAMPLE_SPACING,
        "source_status": "source_eligible",
        "source_eligibility_evidence": {
            "path": None, "sha256": None,
            "source_gate_measurements": candidate["source_eligibility_evidence"].get(
                "source_gate_measurements", {})},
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
        "candidate_evidence_path": None,
        "candidate_evidence_sha256": None,
        "source_protocol_sha256": protocol_sha256,
        "technical_status": "not_run_source_only",
        "ramp_map_receipt_path": ramp_path,
        "ramp_map_receipt_sha256": ramp_sha256,
    }


def evidence_payload(candidate: dict, evidence: dict) -> dict:
    return {
        "schema": EVIDENCE_SCHEMA,
        "candidate_id": candidate["identity_sha256"],
        "identity": v4.identity_fields(candidate),
        "identity_hash_recipe": "shared source_window_identity_sha256: canonical normalized identity JSON; sorted keys; compact separators; UTF-8; SHA-256",
        "source_window_raw_hash_recipe": "shared source_window_rows_sha256 over exactly 226 inclusive ego CSV DictReader rows, values cast to strings and keys sorted",
        "candidate": evidence,
        "technical_status": "not_run_source_only",
    }


def family_counts(result: dict) -> dict:
    """Per-family phase options, candidates after the one-phase rule, eligible, excluded."""
    options = result.get("phase_opportunity_counts", {})
    eligible = Counter(r["candidate"]["task_family"] for r in result["candidate_rows"])
    excluded_rows = result["excluded_rows"]
    excluded = Counter(r["candidate"]["task_family"] for r in excluded_rows)
    families = {}
    for family in FAMILIES:
        reasons = Counter(reason for r in excluded_rows
                          if r["candidate"]["task_family"] == family
                          for reason in r["candidate"]["source_exclusion_reasons"])
        chosen = int(options.get(f"{family}:chosen", 0))
        if chosen != eligible[family] + excluded[family]:
            raise RuntimeError(f"{family}: chosen {chosen} != eligible+excluded")
        families[family] = {
            "phase_options": int(options.get(family, 0)),
            "candidates_after_one_phase_rule": chosen,
            "eligible": eligible[family], "excluded": excluded[family],
            "exclusion_reasons": dict(sorted(reasons.items())),
        }
    return families


def recording_census_record(result: dict, row: dict, brake_rows: int, diagnostics: Counter,
                            ramp_map: dict | None) -> dict:
    base = result["recording_census"]
    record = {
        "recording": int(row["recording"]), "site": int(row["site"]),
        "frame_rate_hz": row["frame_rate_hz"],
        "leader_braking_frame_count_N": brake_rows,
        "status": base.get("recording_status"),
        "recording_exclusion_reasons": base.get("recording_exclusion_reasons", []),
        "logical_csv_rows": base.get("tracks_csv_data_rows"),
        "track_ids_with_source_rows": base.get("track_ids_with_source_rows"),
        "ego_tracks_without_candidate_phase": base.get("ego_tracks_without_candidate_phase_counts", {}),
        "families": family_counts(result),
        "source_exclusion_reason_counts": base.get("source_exclusion_reason_counts", {}),
    }
    if result.get("map_preflight"):
        mp = result["map_preflight"]
        record["map"] = {
            "lanelet_count": mp["lanelet_count"],
            "directed_successor_count": mp["directed_successor_count"],
            "dashed_same_direction_lane_change_count": mp["dashed_same_direction_lane_change_count"],
            "opendrive_offset_delta_m": mp["map_registration"]["opendrive_offset_delta_m"],
            "map_registration_accepted": mp["map_registration_accepted"],
            "entry_ramp_lanelets": len(mp["explicit_entry_lanelet_ids"]),
            "exit_ramp_lanelets": len(mp["explicit_exit_lanelet_ids"]),
            "ramp_source": mp.get("ramp_source"),
        }
    record["unsupported_ramp_opportunities"] = {
        "entry_merge": {
            "directed_events": diagnostics.get("entry_merge_directed_events", 0),
            "phase_options": record["families"]["entry_merge"]["phase_options"],
            "unsupported_not_directed": diagnostics.get("entry_merge_unsupported_not_directed", 0)},
        "exit": {
            "directed_events": diagnostics.get("exit_directed_events", 0),
            "directed_events_from_non_ramp_lanelet": diagnostics.get(
                "exit_directed_events_from_non_ramp_lanelet", 0),
            "directed_events_from_entry_lanelet": diagnostics.get(
                "exit_directed_events_from_entry_lanelet", 0),
            "directed_events_from_exit_lanelet": diagnostics.get(
                "exit_directed_events_from_exit_lanelet", 0),
            "phase_options": record["families"]["exit"]["phase_options"],
            "unsupported_not_directed": diagnostics.get("exit_unsupported_not_directed", 0)},
        "site_has_entry_kind_lanelets": (ramp_map["counts"]["entry"] > 0) if ramp_map else None,
        "site_has_exit_kind_lanelets": (ramp_map["counts"]["exit"] > 0) if ramp_map else None,
    }
    return record


def aggregate(records: list[dict]) -> dict:
    """Sum recording census records (any grouping) into one aggregate."""
    total = {"recordings": len(records),
             "recordings_processed": sum(r["status"] == "processed" for r in records),
             "recordings_excluded": sum(r["status"] != "processed" for r in records),
             "families": {f: {"phase_options": 0, "candidates_after_one_phase_rule": 0,
                              "eligible": 0, "excluded": 0, "exclusion_reasons": Counter()}
                          for f in FAMILIES},
             "unsupported_ramp_opportunities": Counter(),
             "ego_tracks_without_candidate_phase": Counter()}
    for record in records:
        for family, values in record["families"].items():
            slot = total["families"][family]
            for key in ("phase_options", "candidates_after_one_phase_rule", "eligible", "excluded"):
                slot[key] += values[key]
            slot["exclusion_reasons"].update(values["exclusion_reasons"])
        for kind in ("entry_merge", "exit"):
            for key, value in record["unsupported_ramp_opportunities"][kind].items():
                total["unsupported_ramp_opportunities"][f"{kind}.{key}"] += value
        total["ego_tracks_without_candidate_phase"].update(record["ego_tracks_without_candidate_phase"])
    for slot in total["families"].values():
        slot["exclusion_reasons"] = dict(sorted(slot["exclusion_reasons"].items()))
    total["unsupported_ramp_opportunities"] = dict(sorted(total["unsupported_ramp_opportunities"].items()))
    total["ego_tracks_without_candidate_phase"] = dict(sorted(total["ego_tracks_without_candidate_phase"].items()))
    return total


def build_census(records: list[dict], *, protocol_sha256: str, scope: dict) -> dict:
    records = sorted(records, key=lambda r: r["recording"])
    by_site = {}
    for record in records:
        by_site.setdefault(record["site"], []).append(record)
    return {
        "schema": CENSUS_SCHEMA, "protocol_sha256": protocol_sha256, "scope": scope,
        "families": list(FAMILIES),
        "counting": {
            "phase_options": "family phase options before the one_phase_rule, exactly as in v4",
            "candidates_after_one_phase_rule": "one chosen phase per ego track",
            "eligible/excluded": "chosen candidates that passed / failed the source gates",
            "unsupported_ramp_opportunity": UNSUPPORTED_RAMP_DEFINITION},
        "leader_braking_frame_count_N": dict(sorted(
            (str(r["frame_rate_hz"]), r["leader_braking_frame_count_N"]) for r in records)),
        "recordings": records,
        "sites": {str(site): {"recording_ids": [r["recording"] for r in rows], **aggregate(rows)}
                  for site, rows in sorted(by_site.items())},
        "overall": aggregate(records),
        "selection": "none (census only; selection happens in Session 2 under the v2 independence rules)",
    }


# ---------------------------------------------------------------------------
# resumable scan
# ---------------------------------------------------------------------------

def _verify_hashes(out: Path, hashes: dict, what: str) -> None:
    for relative, expected in hashes.items():
        path = out / relative
        if not path.is_file():
            raise SystemExit(f"resume check failed: {what} output missing: {relative}")
        if v4.sha256(path) != expected:
            raise SystemExit(f"resume check failed: {what} output hash changed: {relative}")


def load_receipt(out: Path) -> dict | None:
    path = out / "receipt.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def scan(out: Path, plan: list[dict], process_fn, *, protocol_sha256: str, all_recordings: list[int],
         extra_receipt: dict | None = None, ramp_map_state: dict | None = None,
         log=lambda message: print(message, file=sys.stderr, flush=True)) -> dict:
    """Process ``plan`` recordings in ascending id order; skip verified completed ones.

    ``process_fn(row, order)`` returns ``{"census", "pool_rows", "evidence", "input_hashes",
    "logical_csv_rows", "status", "ramp_maps"}`` where ``evidence`` maps candidate id -> payload.
    ``ramp_map_state`` maps site -> {"path", "sha256"} and is updated by ``process_fn``.
    Returns the final receipt (also written to ``receipt.json``).
    """
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    start_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    previous = load_receipt(out)
    ramp_map_state = {} if ramp_map_state is None else ramp_map_state
    entries = {}
    if previous is None:
        if any(p.name != "recording_inventory.json" for p in out.iterdir()):
            raise SystemExit(f"refusing to use a nonempty output root without a receipt: {out}")
    else:
        if previous["protocol"]["sha256"] != protocol_sha256:
            raise SystemExit("resume check failed: receipt was written under a different protocol")
        for entry in previous["recordings"]:
            _verify_hashes(out, entry["output_sha256"], f"recording {entry['recording']}")
            entries[int(entry["recording"])] = entry
        for site, binding in previous.get("ramp_maps", {}).items():
            _verify_hashes(out, {binding["path_relative"]: binding["sha256"]}, f"ramp map site {site}")
            ramp_map_state[int(site)] = dict(binding)
        log(f"W5A_V5_RESUME verified={len(entries)} completed recordings")
    stop = None
    session_done = []

    def write_receipt(status: str, extra: dict | None = None) -> dict:
        ordered = [entries[key] for key in sorted(entries)]
        included = [entry["recording"] for entry in ordered]
        receipt = {
            "schema": RECEIPT_SCHEMA, "status": status,
            "protocol": {"path": PROTOCOL_V5_REL.as_posix(), "sha256": protocol_sha256},
            "scope": {
                "subset": sorted(included) != sorted(all_recordings),
                "recordings_included": included,
                "recordings_not_included": sorted(set(all_recordings) - set(included)),
                "expected_recording_count": len(all_recordings),
                "statement": ("all recordings in the inventory" if sorted(included) == sorted(all_recordings)
                              else "SUBSET RUN: not every recording in the inventory is included; "
                                   "totals below cover only the included recordings"),
            },
            "recordings": ordered,
            "ramp_maps": {str(site): ramp_map_state[site] for site in sorted(ramp_map_state)},
            "last_invocation": {"start_utc": start_utc,
                                "finish_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "elapsed_seconds": round(time.monotonic() - started, 3),
                                "recordings_processed_this_invocation": list(session_done),
                                "recordings_skipped_as_complete": sorted(
                                    set(entries) - set(session_done)),
                                "command": sys.argv},
            "no_conversion_native_or_model_execution": True,
            "selection": "none",
            **(extra_receipt or {}), **(extra or {}),
        }
        atomic_write(out / "receipt.json", canonical_dump(receipt))
        return receipt

    for order, row in enumerate(plan, 1):
        recording = int(row["recording"])
        if recording in entries:
            log(f"W5A_V5_SKIP recording={recording} (complete, hashes verified)")
            continue
        log(f"W5A_V5_START order={order}/{len(plan)} site={row['site']} recording={recording}")
        reset_peak_rss()
        began = time.monotonic()
        try:
            result = process_fn(row, order)
        except v4.BudgetStop as budget:
            stop = {"reason": str(budget), "recording": budget.recording, "detail": budget.evidence}
            log(f"W5A_V5_STOP recording={budget.recording} reason={budget}")
            break
        pool_rows = result["pool_rows"]
        output_hashes = {}
        for candidate_id, payload in sorted(result["evidence"].items()):
            relative = f"candidate_evidence/{candidate_id}.json"
            digest = atomic_write(out / relative, canonical_dump(payload, indent=None))
            output_hashes[relative] = digest
        for pool_row in pool_rows:
            relative = f"candidate_evidence/{pool_row['candidate_id']}.json"
            location = rel_path(out, out / relative)
            pool_row["candidate_evidence_path"] = location
            pool_row["candidate_evidence_sha256"] = output_hashes[relative]
            pool_row["source_eligibility_evidence"]["path"] = location
            pool_row["source_eligibility_evidence"]["sha256"] = output_hashes[relative]
        relative = f"recordings/rec{recording:02d}_pool.json"
        output_hashes[relative] = atomic_write(out / relative, canonical_dump(pool_rows, indent=None))
        relative = f"recordings/rec{recording:02d}_census.json"
        output_hashes[relative] = atomic_write(out / relative, canonical_dump(result["census"]))
        for site, binding in result.get("ramp_maps", {}).items():
            ramp_map_state[int(site)] = binding
            output_hashes[binding["path_relative"]] = binding["sha256"]
        elapsed = time.monotonic() - began
        entries[recording] = {
            "recording": recording, "site": int(row["site"]), "frame_rate_hz": row["frame_rate_hz"],
            "status": result["status"],
            "leader_braking_frame_count_N": result["census"]["leader_braking_frame_count_N"],
            "logical_csv_rows": result["logical_csv_rows"],
            "tracks_csv_size_bytes": result.get("tracks_csv_size_bytes"),
            "eligible_candidates": len(pool_rows),
            "input_sha256": result["input_hashes"],
            "elapsed_seconds": round(elapsed, 3),
            "peak_rss_kib": peak_rss_kib(),
            "peak_rss_scope": "process high-water mark since the start of this recording",
            "output_sha256": dict(sorted(output_hashes.items())),
        }
        session_done.append(recording)
        write_receipt("in_progress")
        log(f"W5A_V5_DONE recording={recording} elapsed_seconds={elapsed:.1f} "
            f"eligible={len(pool_rows)} peak_rss_kib={entries[recording]['peak_rss_kib']}")
        del result, pool_rows
        gc.collect()
    return finalize(out, entries, ramp_map_state, write_receipt, protocol_sha256, stop, all_recordings)


def finalize(out, entries, ramp_map_state, write_receipt, protocol_sha256, stop, all_recordings):
    """Aggregate the per-recording files into candidate_census.json and candidate_pool.json."""
    records, pool_rows = [], []
    for recording in sorted(entries):
        records.append(json.loads((out / f"recordings/rec{recording:02d}_census.json").read_text()))
        pool_rows.extend(json.loads((out / f"recordings/rec{recording:02d}_pool.json").read_text()))
    included = sorted(entries)
    scope = {"subset": included != sorted(all_recordings), "recordings_included": included,
             "expected_recording_count": len(all_recordings)}
    census = build_census(records, protocol_sha256=protocol_sha256, scope=scope)
    pool = {"schema": POOL_SCHEMA, "protocol_sha256": protocol_sha256, "scope": scope,
            "row_count": len(pool_rows),
            "selection": "none: every eligible candidate, no batch, rank, quota or reserve",
            "rows": pool_rows}
    extra_hashes = {
        "candidate_census.json": atomic_write(out / "candidate_census.json", canonical_dump(census)),
        "candidate_pool.json": atomic_write(out / "candidate_pool.json", canonical_dump(pool, indent=None)),
    }
    inventory = out / "recording_inventory.json"
    if inventory.is_file():
        extra_hashes["recording_inventory.json"] = v4.sha256(inventory)
    output_sha256 = dict(extra_hashes)
    for entry in entries.values():
        output_sha256.update(entry["output_sha256"])
    for binding in ramp_map_state.values():
        output_sha256[binding["path_relative"]] = binding["sha256"]
    resources = {
        "max_peak_rss_kib": max((e["peak_rss_kib"] for e in entries.values()), default=0),
        "total_recording_elapsed_seconds": round(sum(e["elapsed_seconds"] for e in entries.values()), 3),
        "total_logical_csv_rows": sum(int(e["logical_csv_rows"] or 0) for e in entries.values()),
        "total_tracks_csv_bytes": sum(int(e.get("tracks_csv_size_bytes") or 0) for e in entries.values()),
        "max_numeric_threads": 1, "worker_processes": 1,
        "numeric_thread_environment": {key: os.environ.get(key) for key in (
            "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
    }
    complete = stop is None and included == sorted(all_recordings)
    status = ("budget_stopped" if stop else ("complete" if complete else "complete_subset"))
    receipt = write_receipt(status, extra={
        "output_sha256": dict(sorted(output_sha256.items())),
        "resources": resources, "budget_stop": stop,
        "eligible_candidate_count": len(pool_rows),
        "overall_families": census["overall"]["families"]})
    receipt_sha = v4.sha256(out / "receipt.json")
    (out / "receipt.sha256").write_text(f"{receipt_sha}  receipt.json\n")
    return receipt


# ---------------------------------------------------------------------------
# real processor and entry point
# ---------------------------------------------------------------------------

class RecordingProcessor:
    """Binds v4.process_recording to the v5 rules for one run."""

    def __init__(self, *, source, context_helper, resource_budget, protocol_sha256, out,
                 budget_state, ramp_map_state):
        self.source, self.context_helper = source, context_helper
        self.resource_budget, self.protocol_sha256 = resource_budget, protocol_sha256
        self.out, self.budget_state = out, budget_state
        self.ramp_map_state = ramp_map_state
        self.ramp_maps = {}

    def ramp_map_for(self, row) -> tuple[dict, dict]:
        site = int(row["site"])
        if site not in self.ramp_maps:
            meta = row["source_meta"]
            ramp_map = build_site_ramp_map(self.source, meta, int(row["recording"]),
                                           self.protocol_sha256)
            text = canonical_dump(ramp_map)
            relative = f"ramp_maps/site{site}.json"
            path = self.out / relative
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if path.is_file() and v4.sha256(path) != digest:
                raise SystemExit(f"ramp map for site {site} differs from the file already written")
            if not path.is_file():
                atomic_write(path, text)
            binding = {"path": rel_path(self.out, path), "path_relative": relative, "sha256": digest}
            recorded = self.ramp_map_state.get(site)
            if recorded and recorded["sha256"] != digest:
                raise SystemExit(f"ramp map for site {site} no longer matches the receipt")
            self.ramp_maps[site] = (ramp_map, binding)
        ramp_map, binding = self.ramp_maps[site]
        return ramp_map, binding

    def __call__(self, row: dict, order: int) -> dict:
        ramp_map, binding = self.ramp_map_for(row)
        brake_rows = brake_frame_count(row["source_meta"]["frameRate"])
        diagnostics = Counter()
        hooks = {
            "map_data": lambda map_obj, map_report, meta: apply_ramp_kinds(
                map_obj, map_report, ramp_map, meta),
            "ego": lambda ego_id, tracks, meta, map_obj: diagnostics.update(
                ramp_transition_diagnostics(tracks[ego_id], map_obj)),
        }
        v4_row = {**row, "selected_rank": 0}
        result = v4.process_recording(
            self.source, v4_row, order, self.out, Path(rel_path(self.out, self.out)),
            self.context_helper, self.budget_state, self.resource_budget, None,
            brake_rows=brake_rows, hooks=hooks)
        census = recording_census_record(result, row, brake_rows, diagnostics, ramp_map)
        base = result["recording_census"]
        input_hashes = {
            "recording_meta_csv_sha256": base.get("recording_meta_csv_sha256"),
            "tracks_csv_sha256": base.get("tracks_csv_sha256"),
            "tracks_meta_csv_sha256": base.get("tracks_meta_csv_sha256"),
            "lanelet2_sha256": ramp_map["files"]["lanelet2_sha256"],
            "opendrive_sha256": ramp_map["files"]["opendrive_sha256"],
        }
        pool_rows, evidence = [], {}
        for record in result["candidate_rows"]:
            candidate = record["candidate"]
            pool_rows.append(candidate_pool_row(
                candidate, protocol_sha256=self.protocol_sha256, ramp_path=binding["path"],
                ramp_sha256=binding["sha256"]))
            evidence[candidate["identity_sha256"]] = evidence_payload(candidate, record["evidence"])
        return {"census": census, "pool_rows": pool_rows, "evidence": evidence,
                "input_hashes": input_hashes, "status": base.get("recording_status"),
                "logical_csv_rows": base.get("tracks_csv_data_rows"),
                "tracks_csv_size_bytes": base.get("tracks_csv_size_bytes"),
                "ramp_maps": {int(row["site"]): binding}}


def verify_protocol(path: Path) -> tuple[dict, str]:
    sha = v4.sha256(path)
    if sha != PROTOCOL_V5_SHA256:
        raise SystemExit(f"frozen W5a v5 protocol SHA changed: {sha}")
    protocol = json.loads(path.read_text())
    if protocol["schema"] != PROTOCOL_V5_SCHEMA or protocol["version"] != "v5":
        raise SystemExit("unsupported protocol schema/version")
    if protocol["provenance"]["v4_protocol_sha256"] != PROTOCOL_V4_SHA256:
        raise SystemExit("v5 provenance names a different v4 protocol")
    v4_path = MAIN_REPO / protocol["provenance"]["v4_protocol_path"]
    if v4.sha256(v4_path) != PROTOCOL_V4_SHA256:
        raise SystemExit("v4 protocol file changed")
    return protocol, sha


def verify_preserved_attempts(protocol: dict) -> dict:
    bound = {}
    for key, path_key, sha_key in (("prior_v1_failure_preservation", "receipt_path", "receipt_sha256"),
                                   ("prior_v2_interrupted_attempt", "checkpoint_path", "checkpoint_sha256"),
                                   ("prior_v3_interrupted_attempt", "checkpoint_path", "checkpoint_sha256")):
        path = MAIN_REPO / protocol[key][path_key]
        if v4.sha256(path) != protocol[key][sha_key]:
            raise SystemExit(f"preserved {key} file hash mismatch")
        bound[key] = {"path": str(path), "sha256": protocol[key][sha_key]}
    return bound


def verify_inventory(inventory: list[dict], exclusions: list[dict], protocol: dict) -> list[int]:
    if exclusions:
        raise SystemExit(f"inventory has exclusions; stopping before any recording: {exclusions[:3]}")
    counts = Counter(int(row["site"]) for row in inventory)
    if len(inventory) != 93 or dict(counts) != EXPECTED_SITE_COUNTS:
        raise SystemExit(f"inventory differs from the frozen 93-recording layout: {dict(counts)}")
    # recordingMeta set hash recipe from the protocol's v5_changes evidence
    evidence = next(change["evidence"] for change in protocol["v5_changes"]
                    if change["id"] == "leader_braking_rate_aware")
    lines = "".join(f"{Path(row['recording_meta_path']).name}\t{row['recording_meta_sha256']}\n"
                    for row in sorted(inventory, key=lambda r: Path(r["recording_meta_path"]).name))
    digest = hashlib.sha256(lines.encode("utf-8")).hexdigest()
    if digest != evidence["recording_meta_set_sha256"]:
        raise SystemExit(f"recordingMeta set hash differs from the protocol: {digest}")
    return sorted(int(row["recording"]) for row in inventory)


def plan_rows(inventory: list[dict], requested: list[int] | None) -> list[dict]:
    by_site = {}
    for row in sorted(inventory, key=lambda r: int(r["recording"])):
        by_site.setdefault(int(row["site"]), []).append(row)
    index = {int(r["recording"]): (position, len(rows))
             for rows in by_site.values() for position, r in enumerate(rows)}
    plan = []
    for row in sorted(inventory, key=lambda r: int(r["recording"])):
        if requested is not None and int(row["recording"]) not in requested:
            continue
        position, count = index[int(row["recording"])]
        plan.append({**row, "selected_sorted_index": position, "site_recording_count": count})
    return plan


def resolve_out(out: Path, default: Path) -> Path:
    out = Path(out) if out is not None else default
    if not out.is_absolute():
        out = MAIN_REPO / out
    out = out.resolve()
    try:
        out.relative_to((MAIN_REPO / OUTPUT_ALLOWED_ROOT).resolve())
    except ValueError:
        raise SystemExit(f"output must be beneath {OUTPUT_ALLOWED_ROOT}: {out}")
    return out


def run(args) -> int:
    out = resolve_out(args.out, OUTPUT_DEFAULT)
    protocol_path = args.protocol if args.protocol.is_absolute() else MAIN_REPO / args.protocol
    protocol, protocol_sha = verify_protocol(protocol_path)
    source_root = Path(args.source_root).resolve()
    context_helper, w4_binding = v4.verify_accepted_w4({}, protocol)
    preserved = verify_preserved_attempts(protocol)
    inventory, exclusions = v4.inventory_recordings(source_root)
    all_recordings = verify_inventory(inventory, exclusions, protocol)
    requested = parse_recordings_arg(args.recordings, all_recordings)
    plan = plan_rows(inventory, requested)
    available = v4.available_ram_bytes()
    resource_budget = protocol["resource_budget"]
    if available.get("MemAvailable", 0) < int(resource_budget["minimum_available_ram_bytes_before_candidate_parsing"]):
        raise SystemExit(f"available RAM below the preregistered minimum: {available}")
    inventory_payload = {
        "schema": INVENTORY_SCHEMA,
        "dataset": {"name": "exid", "version": "2.1", "source_root": str(source_root)},
        "processing_order": [int(r["recording"]) for r in sorted(inventory, key=lambda r: int(r["recording"]))],
        "all_recordings": sorted(inventory, key=lambda r: int(r["recording"])),
        "rule": protocol["recording_inventory_and_order"],
    }
    inventory_text = canonical_dump(inventory_payload)
    inventory_path = out / "recording_inventory.json"
    bindings = v4.source_file_bindings(source_root, protocol_path)
    extra_code = [REPO / "tools/catalog_exid_source_tasks_v5.py", REPO / "tools/exid_opendrive_ramps.py",
                  REPO / "src/geotransfer_gap/maps/levelx_lanelet_v1.py"]
    bindings["code"] += [{"path": str(p), "sha256": v4.sha256(p)} for p in extra_code]
    bindings["v4_protocol"] = {"path": str(MAIN_REPO / protocol["provenance"]["v4_protocol_path"]),
                               "sha256": PROTOCOL_V4_SHA256}
    bindings["preserved_attempts"] = preserved
    bindings["recording_meta_set_sha256"] = next(
        change["evidence"]["recording_meta_set_sha256"] for change in protocol["v5_changes"]
        if change["id"] == "leader_braking_rate_aware")
    out.mkdir(parents=True, exist_ok=True)
    existing = load_receipt(out)
    if existing is None and any(p.name != "recording_inventory.json" for p in out.iterdir()):
        raise SystemExit(f"refusing to use a nonempty output root without a receipt: {out}")
    if inventory_path.is_file():
        if inventory_path.read_text(encoding="utf-8") != inventory_text:
            raise SystemExit("recording inventory changed since the previous invocation")
    else:
        atomic_write(inventory_path, inventory_text)
    budget_state = {"track_csv_bytes": 0, "track_csv_rows": 0}
    if existing:
        for entry in existing["recordings"]:
            budget_state["track_csv_bytes"] += int(entry.get("tracks_csv_size_bytes") or 0)
            budget_state["track_csv_rows"] += int(entry.get("logical_csv_rows") or 0)
    source = LevelXSource("exid", source_root)
    ramp_map_state = {}
    processor = RecordingProcessor(
        source=source, context_helper=context_helper, resource_budget=resource_budget,
        protocol_sha256=protocol_sha, out=out, budget_state=budget_state,
        ramp_map_state=ramp_map_state)
    receipt = scan(
        out, plan, processor, protocol_sha256=protocol_sha, all_recordings=all_recordings,
        extra_receipt={"input_bindings": bindings, "source_root": str(source_root),
                       "output_root": str(out), "inventory_sha256": v4.sha256(inventory_path),
                       "w4_accepted_inputs": {
                           "completion_receipt_sha256": v4.sha256(MAIN_REPO / v4.W4_RECEIPT_REL),
                           "full_context_helper_sha256": w4_binding["full_context_helper_sha256"],
                           "native_map_receipt_sha256s": w4_binding["native_map_receipt_sha256s"]}},
        ramp_map_state=ramp_map_state)
    print(json.dumps({"output_root": str(out), "status": receipt["status"],
                      "recordings": [e["recording"] for e in receipt["recordings"]],
                      "eligible_candidates": receipt["eligible_candidate_count"],
                      "scope_subset": receipt["scope"]["subset"],
                      "receipt_sha256": v4.sha256(out / "receipt.json")}, sort_keys=True))
    return 3 if receipt["status"] == "budget_stopped" else 0


# ---------------------------------------------------------------------------
# v4 regression (v4 code path, v4 protocol, compared with the saved v4 census)
# ---------------------------------------------------------------------------

def run_v4_regression(args) -> int:
    out = resolve_out(args.out, REGRESSION_OUTPUT_DEFAULT)
    v4_protocol_path = MAIN_REPO / "docs/audits/w5a_exid_source_expansion_protocol_v4.json"
    if v4.sha256(v4_protocol_path) != PROTOCOL_V4_SHA256:
        raise SystemExit("v4 protocol changed")
    protocol = json.loads(v4_protocol_path.read_text())
    saved_root = MAIN_REPO / "runs/geographic_failure_multidataset/exid_batch_v4"
    saved = json.loads((saved_root / "candidate_census.json").read_text())
    saved_manifest = json.loads((saved_root / "candidate_manifest.json").read_text())
    binding = protocol["resource_budget"]["selected_row_count_preflight"]
    preflight_path = MAIN_REPO / binding["path"]
    if v4.sha256(preflight_path) != binding["sha256"]:
        raise SystemExit("v4 row-count preflight hash mismatch")
    preflight = json.loads(preflight_path.read_text())
    source_root = Path(args.source_root).resolve()
    context_helper, _ = v4.verify_accepted_w4({}, protocol)
    inventory, _ = v4.inventory_recordings(source_root)
    selected = v4.select_recordings(inventory)
    wanted = [int(x) for x in args.recordings.split(",")] if args.recordings else [28]
    saved_by_recording = {int(r["recording"]): r for r in saved["recording_census"]}
    family_counts_saved = {int(r["recording"]): r for r in saved["recording_family_counts"]}
    manifest_rows = {}
    selection = saved_manifest["selection"]
    for group in ("primaries", "reserves", "excluded"):
        for manifest_row in selection[group]:
            manifest_rows.setdefault(int(manifest_row["recording"]), {})[
                manifest_row["candidate_id"]] = manifest_row
    source = LevelXSource("exid", source_root)
    out.mkdir(parents=True, exist_ok=True)
    report = {"schema": "geotransfer-gap-w5a-exid-v4-regression-v1",
              "protocol_sha256": PROTOCOL_V4_SHA256, "recordings": [], "all_identical": True}
    rows_by_id = {}
    for order, (row, count_row, audit_row) in enumerate(
            zip(selected, preflight["selected_order"], preflight["row_counts"]), 1):
        rows_by_id[int(row["recording"])] = (order, row, audit_row)
    for recording in wanted:
        order, row, audit_row = rows_by_id[recording]
        began = time.monotonic()
        budget_state = {"track_csv_bytes": 0, "track_csv_rows": 0}
        result = v4.process_recording(source, row, order, out, Path(rel_path(out, out)),
                                      context_helper, budget_state, protocol["resource_budget"],
                                      audit_row)
        census = result["recording_census"]
        expected = saved_by_recording[recording]
        checks = {
            "candidate_opportunity_counts": census["candidate_opportunity_counts"]
                == expected["candidate_opportunity_counts"],
            "candidate_source_status_counts": census["candidate_source_status_counts"]
                == expected["candidate_source_status_counts"],
            "source_exclusion_reason_counts": census["source_exclusion_reason_counts"]
                == expected["source_exclusion_reason_counts"],
            "ego_tracks_without_candidate_phase_counts":
                census["ego_tracks_without_candidate_phase_counts"]
                == expected["ego_tracks_without_candidate_phase_counts"],
            "eligible_by_family": dict(sorted(Counter(
                r["candidate"]["task_family"] for r in result["candidate_rows"]).items()))
                == family_counts_saved[recording]["eligible"],
            "excluded_by_family": dict(sorted(Counter(
                r["candidate"]["task_family"] for r in result["excluded_rows"]).items()))
                == family_counts_saved[recording]["source_excluded"],
        }
        mine = {r["candidate"]["identity_sha256"]: r["candidate"]
                for r in result["candidate_rows"] + result["excluded_rows"]}
        theirs = manifest_rows.get(recording, {})
        checks["candidate_id_set"] = set(mine) == set(theirs)
        checks["raw_window_and_context_hashes"] = all(
            mine[key]["source_window_raw_sha256"] == theirs[key]["source_window_raw_sha256"]
            and mine[key]["full_context_bundle_sha256"] == theirs[key]["full_context_bundle_sha256"]
            and mine[key]["ego_source_mask_sha256"] == theirs[key]["ego_source_mask_sha256"]
            for key in mine if key in theirs)
        ignore = {"processing_elapsed_seconds", "map_preflight", "map_preflight_path"}
        checks["recording_census_remaining_fields"] = (
            {k: v for k, v in census.items() if k not in ignore}
            == {k: v for k, v in expected.items() if k not in ignore})
        identical = all(checks.values())
        report["all_identical"] = report["all_identical"] and identical
        report["recordings"].append({
            "recording": recording, "site": int(row["site"]), "identical": identical,
            "checks": checks, "elapsed_seconds": round(time.monotonic() - began, 3),
            "phase_options_and_chosen": census["candidate_opportunity_counts"],
            "saved_phase_options_and_chosen": expected["candidate_opportunity_counts"],
            "eligible_by_family": dict(sorted(Counter(
                r["candidate"]["task_family"] for r in result["candidate_rows"]).items())),
            "excluded_by_family": dict(sorted(Counter(
                r["candidate"]["task_family"] for r in result["excluded_rows"]).items())),
            "saved_eligible_by_family": family_counts_saved[recording]["eligible"],
            "saved_excluded_by_family": family_counts_saved[recording]["source_excluded"],
        })
        atomic_write(out / f"recording{recording:02d}_census.json",
                     canonical_dump({k: v for k, v in census.items() if k != "map_preflight"}))
        del result
        gc.collect()
    atomic_write(out / "regression_report.json", canonical_dump(report))
    print(json.dumps({"output_root": str(out), "all_identical": report["all_identical"],
                      "recordings": [r["recording"] for r in report["recordings"]]}))
    return 0 if report["all_identical"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-root", type=Path, default=v4.SOURCE_DEFAULT)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL_V5_REL)
    parser.add_argument("--out", type=Path, default=None,
                        help=f"output root beneath {OUTPUT_ALLOWED_ROOT} (default {OUTPUT_DEFAULT})")
    parser.add_argument("--recordings", default=None,
                        help="comma list of recording ids (default: all 93); a subset run says so in its receipt")
    parser.add_argument("--v4-regression", action="store_true",
                        help="run the unchanged v4 code path on --recordings (default 28) and compare "
                             "with the saved v4 census")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return run_v4_regression(args) if args.v4_regression else run(args)


if __name__ == "__main__":
    raise SystemExit(main())
