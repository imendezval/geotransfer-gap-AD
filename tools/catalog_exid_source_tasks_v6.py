#!/usr/bin/env python3
"""exiD v2.1 source screen, protocol v6: census and eligible candidate pool.

v6 is v5 with only the changes listed in ``v6_changes`` of
``docs/audits/w5a_exid_source_expansion_protocol_v6.json``:

* entry_merge / exit use a *highway lane* = a lanelet of the site ramp map whose
  registered OpenDRIVE ramp kind is exactly ``none``; ramp-internal transitions
  (entry->entry, exit->exit, entry->exit, ...) are never events and are counted;
* an entry-kind -> none (entry_merge) or none -> exit-kind (exit) transition is
  supported when it is a directed successor (v4/v5 rule) OR a lateral transition
  that passes, unchanged, the lane_change_interaction boundary test
  (``v4.lane_change_edges`` stored as ``map_obj["lateral_edges"]`` plus
  ``v4.lane_change_events`` with ``flag_is_set``); neither -> unsupported, counted;
* the route gate admits the lateral edge set for entry_merge and exit as it does
  for lane_change_interaction (protocol option A: anywhere in the 226-frame window);
* the census carries the v6 support-route split.

Nothing in ``catalog_exid_source_tasks`` (v4) or ``catalog_exid_source_tasks_v5``
is edited. v6 swaps the few v4/v5 module-level names it changes (``OVERRIDES``) for
the duration of a scan only (``v6_rules``) and restores them afterwards, so v4 and
v5 behave exactly as before when v6 is not running.

The tool REFUSES to run a protocol whose ``status`` is not a frozen status. The
protocol hash is computed at run time and bound into every output; if
``PROTOCOL_V6_SHA256`` is set (do this when the protocol is frozen) the file must
also match it.

Usage (only after v6 is approved and frozen):
  catalog_exid_source_tasks_v6.py                         # all 93 -> runs/session_1/exid_v6
  catalog_exid_source_tasks_v6.py --recordings 18,28 --out runs/session_1/exid_v6_pilot
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog_exid_source_tasks as v4  # noqa: E402
import catalog_exid_source_tasks_v5 as v5  # noqa: E402
from geotransfer_gap.sources.levelx import LevelXSource  # noqa: E402

REPO = v4.REPO
MAIN_REPO = v4.MAIN_REPO
PROTOCOL_V6_REL = Path("docs/audits/w5a_exid_source_expansion_protocol_v6.json")
PROTOCOL_V6_SCHEMA = "geotransfer-gap-w5a-exid-source-discovery-v6"
# Expected sha256 of the frozen v6 protocol. None while v6 is a draft (every run is
# refused by the status gate anyway); set it when the protocol is frozen. The hash
# actually bound into the outputs is always the one computed from the file at run time.
PROTOCOL_V6_SHA256: str | None = "de793ffebda9e32ad2a391004799171f2ebc887e08d581f66a6fabc63d444a59"
FROZEN_STATUSES = frozenset({"frozen_before_scan"})
OUTPUT_DEFAULT = Path("runs/session_1/exid_v6")
CENSUS_SCHEMA = "geotransfer-gap-w5a-exid-candidate-census-v6"
RAMP_KIND_VALUES = frozenset(("entry", "exit", "both", "none"))
# Families whose route gate may use map_obj["lateral_edges"] (v4: lane_change_interaction only).
LATERAL_ROUTE_FAMILIES = frozenset({"lane_change_interaction", "entry_merge", "exit"})
RAMP_EVENT_FAMILIES = ("entry_merge", "exit")
SUPPORT_LABELS = {(True, False): "directed_only", (False, True): "lateral_only", (True, True): "both"}
UNSUPPORTED_RAMP_DEFINITION = (
    "entry_merge: an observed ego transition from an entry-kind lanelet into a lanelet whose registered "
    "OpenDRIVE ramp kind is none; exit: from a lanelet of kind none into an exit-kind lanelet. Such a "
    "transition is an event when it is an explicit directed successor (directed_only), or a lateral "
    "transition passing the lane_change_interaction boundary test (lateral_only), or both; with neither it "
    "is unsupported. Events that yield no phase option (no full 226-frame window, no target-lane witness, "
    "lost to the one-phase rule) are events minus phase options. Every other transition touching a lanelet "
    "of kind entry, exit or both (entry->entry, exit->exit, entry->exit, none->entry, ...) is counted by "
    "(source kind, destination kind) in ramp_internal_by_kind_pair and is never an event."
)


# ---------------------------------------------------------------------------
# ramp transitions (replaces v4.transition_events and the v5 diagnostics)
# ---------------------------------------------------------------------------

def classify_ramp_transitions(ego_rows, map_obj) -> list[dict]:
    """Every consecutive-frame lanelet change that involves a ramp-kind lanelet.

    ``category`` is ``event_pair`` (entry->none or none->exit; carries ``support`` and
    ``supported``), ``ramp_internal`` (any other pair touching entry/exit/both) or
    ``unregistered`` (a ramp-kind lanelet next to a lanelet absent from the ramp map).
    none->none, none->unregistered and unregistered->unregistered changes are not ramp
    transitions and are not listed.
    """
    by_frame = {int(row["frame"]): row for row in ego_rows}
    kinds = map_obj["ramp_kind_registered"]
    found = []
    for frame in sorted(by_frame):
        prior = by_frame.get(frame - 1)
        if prior is None:
            continue
        source_lane = v4.parse_int(prior.get("laneletId"))
        target_lane = v4.parse_int(by_frame[frame].get("laneletId"))
        if source_lane is None or target_lane is None or source_lane == target_lane:
            continue
        pair = (kinds.get(source_lane), kinds.get(target_lane))
        base = {"frame": frame, "from_lane": source_lane, "to_lane": target_lane,
                "kind_pair": f"{pair[0] or 'unregistered'}>{pair[1] or 'unregistered'}"}
        if pair == ("entry", "none"):
            found.append({**base, "category": "event_pair", "family": "entry_merge",
                          "source_ramp_kind": "entry"})
        elif pair == ("none", "exit"):
            found.append({**base, "category": "event_pair", "family": "exit",
                          "target_ramp_kind": "exit"})
        elif pair == ("none", "none") or not (set(pair) & {"entry", "exit", "both"}):
            continue
        elif None in pair:
            found.append({**base, "category": "unregistered"})
        else:
            found.append({**base, "category": "ramp_internal"})
    pairs = [t for t in found if t["category"] == "event_pair"]
    if pairs:
        # The lateral test is the unchanged v4 one, evaluated once per call.
        lateral = {event["frame"]: event for event in v4.lane_change_events(ego_rows, map_obj)}
        for transition in pairs:
            directed = transition["to_lane"] in map_obj["successors"].get(transition["from_lane"], ())
            edge = lateral.get(transition["frame"])
            is_lateral = (edge is not None and edge["from_lane"] == transition["from_lane"]
                          and edge["to_lane"] == transition["to_lane"])
            transition.update(directed_successor=directed, lateral_edge=is_lateral,
                              supported=directed or is_lateral,
                              support=SUPPORT_LABELS.get((directed, is_lateral), "neither"))
            if is_lateral:
                transition["edge"] = edge["edge"]
    return found


def transition_events(ego_rows, map_obj) -> list[dict]:
    """v6 replacement for ``v4.transition_events``: supported entry_merge/exit events."""
    events = []
    for transition in classify_ramp_transitions(ego_rows, map_obj):
        if transition["category"] == "event_pair" and transition["supported"]:
            events.append({key: value for key, value in transition.items()
                           if key not in ("category", "supported")})
    return events


def ramp_transition_counts(ego_rows, map_obj) -> Counter:
    """Census tally for one ego track (all frames, before any phase window is applied)."""
    counts = Counter()
    for transition in classify_ramp_transitions(ego_rows, map_obj):
        if transition["category"] == "event_pair":
            family = transition["family"]
            if transition["supported"]:
                counts[f"{family}.events_{transition['support']}"] += 1
            else:
                counts[f"{family}.unsupported_neither"] += 1
        else:
            counts[f"{transition['category']}.{transition['kind_pair']}"] += 1
    return counts


def apply_ramp_kinds(map_obj: dict, map_report: dict, ramp_map: dict, recording_meta: dict) -> None:
    """v5 hook plus the full registered kind (entry/exit/both/none) of every lanelet."""
    _ORIGINAL[(v5, "apply_ramp_kinds")](map_obj, map_report, ramp_map, recording_meta)
    registered = {int(row["id"]): row["kind"] for row in ramp_map["lanelets"]}
    unknown = sorted(set(registered.values()) - RAMP_KIND_VALUES)
    if unknown:
        raise RuntimeError(f"ramp map has unknown lanelet kinds {unknown}")
    map_obj["ramp_kind_registered"] = registered


# ---------------------------------------------------------------------------
# route gate
# ---------------------------------------------------------------------------

def route_lateral_edges(rows, map_obj, family) -> list[dict]:
    """The lateral edges the route gate may use for ``family`` in this 226-row window.

    Protocol option A (recommended): entry_merge and exit get the same edge set as
    lane_change_interaction, usable at any transition in the window.

    Option B (lateral edge only at the event transition itself) would replace the
    ``LATERAL_ROUTE_FAMILIES`` return for entry_merge/exit by the edges equal to
    (lane of rows[v4.EVENT_OFFSET - 1], lane of rows[v4.EVENT_OFFSET]); this function is the
    only place that changes.
    """
    return list(map_obj["lateral_edges"]) if family in LATERAL_ROUTE_FAMILIES else []


def route_support(rows, map_obj, family):
    """v6 replacement for ``v4.route_support``; the v4 function does the actual check."""
    edges = route_lateral_edges(rows, map_obj, family)
    if not edges:
        return _ORIGINAL[(v4, "route_support")](rows, map_obj, family)
    return _ORIGINAL[(v4, "route_support")](rows, {**map_obj, "lateral_edges": edges},
                                            "lane_change_interaction")


# ---------------------------------------------------------------------------
# census (v6 fields)
# ---------------------------------------------------------------------------

def ramp_transition_block(counts: Counter, families: dict, ramp_map: dict | None) -> dict:
    block = {}
    for family in RAMP_EVENT_FAMILIES:
        directed, lateral, both = (counts.get(f"{family}.events_{label}", 0)
                                   for label in ("directed_only", "lateral_only", "both"))
        block[family] = {"events_directed_only": directed, "events_lateral_only": lateral,
                         "events_both": both, "events_total": directed + lateral + both,
                         "unsupported_neither": counts.get(f"{family}.unsupported_neither", 0),
                         "phase_options": families[family]["phase_options"]}
    for category, key in (("ramp_internal", "ramp_internal_by_kind_pair"),
                          ("unregistered", "unregistered_ramp_transitions_by_kind_pair")):
        prefix = f"{category}."
        block[key] = dict(sorted((name[len(prefix):], value) for name, value in counts.items()
                                 if name.startswith(prefix)))
    block["site_has_entry_kind_lanelets"] = (ramp_map["counts"]["entry"] > 0) if ramp_map else None
    block["site_has_exit_kind_lanelets"] = (ramp_map["counts"]["exit"] > 0) if ramp_map else None
    return block


def recording_census_record(result: dict, row: dict, brake_rows: int, diagnostics: Counter,
                            ramp_map: dict | None) -> dict:
    """v5 record with the v5 ramp block replaced by the v6 one (``ramp_transitions``)."""
    record = _ORIGINAL[(v5, "recording_census_record")](result, row, brake_rows, Counter(), ramp_map)
    del record["unsupported_ramp_opportunities"]
    record["ramp_transitions"] = ramp_transition_block(diagnostics, record["families"], ramp_map)
    return record


def aggregate(records: list[dict]) -> dict:
    """Sum recording census records (any grouping); the v5 sums plus ``ramp_transitions``."""
    shim = [{**record, "unsupported_ramp_opportunities": {"entry_merge": {}, "exit": {}}}
            for record in records]
    total = v5.aggregate(shim)
    del total["unsupported_ramp_opportunities"]
    ramp = {family: Counter() for family in RAMP_EVENT_FAMILIES}
    pairs = {"ramp_internal_by_kind_pair": Counter(), "unregistered_ramp_transitions_by_kind_pair": Counter()}
    for record in records:
        block = record["ramp_transitions"]
        for family in RAMP_EVENT_FAMILIES:
            ramp[family].update(block[family])
        for key in pairs:
            pairs[key].update(block[key])
    total["ramp_transitions"] = {
        **{family: dict(sorted(ramp[family].items())) for family in RAMP_EVENT_FAMILIES},
        **{key: dict(sorted(counter.items())) for key, counter in pairs.items()}}
    return total


def build_census(records: list[dict], *, protocol_sha256: str, scope: dict) -> dict:
    records = sorted(records, key=lambda r: r["recording"])
    by_site = {}
    for record in records:
        by_site.setdefault(record["site"], []).append(record)
    return {
        "schema": CENSUS_SCHEMA, "protocol_sha256": protocol_sha256, "scope": scope,
        "families": list(v5.FAMILIES),
        "counting": {
            "phase_options": "family phase options before the one_phase_rule, exactly as in v4",
            "candidates_after_one_phase_rule": "one chosen phase per ego track",
            "eligible/excluded": "chosen candidates that passed / failed the source gates",
            "ramp_transitions": UNSUPPORTED_RAMP_DEFINITION},
        "leader_braking_frame_count_N": dict(sorted(
            (str(r["frame_rate_hz"]), r["leader_braking_frame_count_N"]) for r in records)),
        "recordings": records,
        "sites": {str(site): {"recording_ids": [r["recording"] for r in rows], **aggregate(rows)}
                  for site, rows in sorted(by_site.items())},
        "overall": aggregate(records),
        "selection": "none (census only; selection happens in Session 2 under the v2 independence rules)",
    }


# ---------------------------------------------------------------------------
# scoped replacement of the v4/v5 names v6 changes
# ---------------------------------------------------------------------------

OVERRIDES = {
    (v4, "transition_events"): transition_events,           # entry_merge/exit definition
    (v4, "route_support"): route_support,                   # option A route gate
    (v5, "apply_ramp_kinds"): apply_ramp_kinds,             # keeps the none/both kinds
    (v5, "ramp_transition_diagnostics"): ramp_transition_counts,
    (v5, "recording_census_record"): recording_census_record,
    (v5, "build_census"): build_census,
    (v5, "PROTOCOL_V5_REL"): PROTOCOL_V6_REL,               # receipt protocol path
}
_ORIGINAL = {key: getattr(key[0], key[1]) for key in OVERRIDES}


@contextlib.contextmanager
def v6_rules():
    """Install the v6 rules for the duration of a scan; always restore v4/v5."""
    if any(getattr(module, name) is not _ORIGINAL[(module, name)] for module, name in OVERRIDES):
        raise RuntimeError("v6 rules already active (or v4/v5 names were replaced by something else)")
    try:
        for (module, name), value in OVERRIDES.items():
            setattr(module, name, value)
        yield
    finally:
        for (module, name), value in _ORIGINAL.items():
            setattr(module, name, value)


# ---------------------------------------------------------------------------
# protocol gate and entry point
# ---------------------------------------------------------------------------

def verify_protocol(path: Path, *, expected_sha256: str | None = None) -> tuple[dict, str]:
    """Return (protocol, sha256 computed now). Refuses anything not frozen."""
    protocol = json.loads(Path(path).read_text())
    status = protocol.get("status")
    if status not in FROZEN_STATUSES:
        raise SystemExit(
            f"refusing to run: protocol status is {status!r}, not a frozen status "
            f"{sorted(FROZEN_STATUSES)}. v6 must be approved and frozen before any scan; nothing was run.")
    sha = v4.sha256(Path(path))
    expected = PROTOCOL_V6_SHA256 if expected_sha256 is None else expected_sha256
    if expected is not None and sha != expected:
        raise SystemExit(f"frozen W5a v6 protocol SHA changed: {sha}")
    if protocol.get("schema") != PROTOCOL_V6_SCHEMA or protocol.get("version") != "v6":
        raise SystemExit("unsupported protocol schema/version")
    provenance = protocol["provenance"]
    for label, rel, sha_key, wanted in (
            ("v5", provenance["v5_protocol_path"], "v5_protocol_sha256", v5.PROTOCOL_V5_SHA256),
            ("v4", provenance["v4_protocol_path"], "v4_protocol_sha256", v5.PROTOCOL_V4_SHA256)):
        if provenance[sha_key] != wanted:
            raise SystemExit(f"v6 provenance names a different {label} protocol")
        if v4.sha256(MAIN_REPO / rel) != wanted:
            raise SystemExit(f"{label} protocol file changed")
    return protocol, sha


def run(args) -> int:
    protocol_path = args.protocol if args.protocol.is_absolute() else MAIN_REPO / args.protocol
    protocol, protocol_sha = verify_protocol(protocol_path)      # first: no side effects before this
    out = v5.resolve_out(args.out, OUTPUT_DEFAULT)
    source_root = Path(args.source_root).resolve()
    context_helper, w4_binding = v4.verify_accepted_w4({}, protocol)
    preserved = v5.verify_preserved_attempts(protocol)
    inventory, exclusions = v4.inventory_recordings(source_root)
    all_recordings = v5.verify_inventory(inventory, exclusions, protocol)
    requested = v5.parse_recordings_arg(args.recordings, all_recordings)
    plan = v5.plan_rows(inventory, requested)
    available = v4.available_ram_bytes()
    resource_budget = protocol["resource_budget"]
    if available.get("MemAvailable", 0) < int(resource_budget["minimum_available_ram_bytes_before_candidate_parsing"]):
        raise SystemExit(f"available RAM below the preregistered minimum: {available}")
    inventory_payload = {
        "schema": v5.INVENTORY_SCHEMA,
        "dataset": {"name": "exid", "version": "2.1", "source_root": str(source_root)},
        "processing_order": [int(r["recording"]) for r in sorted(inventory, key=lambda r: int(r["recording"]))],
        "all_recordings": sorted(inventory, key=lambda r: int(r["recording"])),
        "rule": protocol["recording_inventory_and_order"],
    }
    inventory_text = v5.canonical_dump(inventory_payload)
    inventory_path = out / "recording_inventory.json"
    bindings = v4.source_file_bindings(source_root, protocol_path)
    extra_code = [REPO / "tools/catalog_exid_source_tasks_v6.py", REPO / "tools/catalog_exid_source_tasks_v5.py",
                  REPO / "tools/exid_opendrive_ramps.py", REPO / "src/geotransfer_gap/maps/levelx_lanelet_v1.py"]
    bindings["code"] += [{"path": str(p), "sha256": v4.sha256(p)} for p in extra_code]
    bindings["v5_protocol"] = {"path": str(MAIN_REPO / protocol["provenance"]["v5_protocol_path"]),
                               "sha256": v5.PROTOCOL_V5_SHA256}
    bindings["v4_protocol"] = {"path": str(MAIN_REPO / protocol["provenance"]["v4_protocol_path"]),
                               "sha256": v5.PROTOCOL_V4_SHA256}
    bindings["preserved_attempts"] = preserved
    bindings["recording_meta_set_sha256"] = next(
        change["evidence"]["recording_meta_set_sha256"] for change in protocol["v5_changes"]
        if change["id"] == "leader_braking_rate_aware")
    out.mkdir(parents=True, exist_ok=True)
    existing = v5.load_receipt(out)
    if existing is None and any(p.name != "recording_inventory.json" for p in out.iterdir()):
        raise SystemExit(f"refusing to use a nonempty output root without a receipt: {out}")
    if inventory_path.is_file():
        if inventory_path.read_text(encoding="utf-8") != inventory_text:
            raise SystemExit("recording inventory changed since the previous invocation")
    else:
        v5.atomic_write(inventory_path, inventory_text)
    budget_state = {"track_csv_bytes": 0, "track_csv_rows": 0}
    if existing:
        for entry in existing["recordings"]:
            budget_state["track_csv_bytes"] += int(entry.get("tracks_csv_size_bytes") or 0)
            budget_state["track_csv_rows"] += int(entry.get("logical_csv_rows") or 0)
    source = LevelXSource("exid", source_root)
    ramp_map_state = {}
    processor = v5.RecordingProcessor(
        source=source, context_helper=context_helper, resource_budget=resource_budget,
        protocol_sha256=protocol_sha, out=out, budget_state=budget_state,
        ramp_map_state=ramp_map_state)
    with v6_rules():
        receipt = v5.scan(
            out, plan, processor, protocol_sha256=protocol_sha, all_recordings=all_recordings,
            extra_receipt={"input_bindings": bindings, "source_root": str(source_root),
                           "output_root": str(out), "inventory_sha256": v4.sha256(inventory_path),
                           "protocol_status": protocol["status"], "protocol_file_read": str(protocol_path),
                           "w4_accepted_inputs": {
                               "completion_receipt_sha256": v4.sha256(MAIN_REPO / v4.W4_RECEIPT_REL),
                               "full_context_helper_sha256": w4_binding["full_context_helper_sha256"],
                               "native_map_receipt_sha256s": w4_binding["native_map_receipt_sha256s"]}},
            ramp_map_state=ramp_map_state,
            log=lambda message: print(message.replace("W5A_V5_", "W5A_V6_"), file=sys.stderr, flush=True))
    print(json.dumps({"output_root": str(out), "status": receipt["status"],
                      "recordings": [e["recording"] for e in receipt["recordings"]],
                      "eligible_candidates": receipt["eligible_candidate_count"],
                      "scope_subset": receipt["scope"]["subset"],
                      "receipt_sha256": v4.sha256(out / "receipt.json")}, sort_keys=True))
    return 3 if receipt["status"] == "budget_stopped" else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-root", type=Path, default=v4.SOURCE_DEFAULT)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL_V6_REL)
    parser.add_argument("--out", type=Path, default=None,
                        help=f"output root beneath {v5.OUTPUT_ALLOWED_ROOT} (default {OUTPUT_DEFAULT})")
    parser.add_argument("--recordings", default=None,
                        help="comma list of recording ids (default: all 93); a subset run says so in its receipt")
    return parser


def main(argv=None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
