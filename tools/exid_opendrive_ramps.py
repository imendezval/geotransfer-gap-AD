#!/usr/bin/env python3
"""OpenDRIVE ramp registration for exiD v2.1 Lanelet2 lanelets (protocol v5).

The ramp kind of a Lanelet2 lanelet comes only from this registration: the
lane centrelines of every OpenDRIVE <lane> whose type is one of
``onRamp``/``entry`` (entry kind) or ``offRamp``/``exit`` (exit kind) are
sampled at 0.5 m, every lanelet centreline is sampled at 0.5 m, and a lanelet
registers to a kind when at least 80% of its samples lie < 0.5 m from a lane
centreline of that kind. Registering to exactly one kind makes it a ramp.

Frozen constants (never tuned from counts): tolerance 0.5 m, step 0.5 m,
fraction 0.80, the four case-sensitive lane type strings.

Common frame: recording-local metres (UTM32 minus the site's recordingMeta
origin). OpenDRIVE coordinates are used as stored; the header offset must
equal that origin (<= 0.5 m) or registration fails loudly.

Supported planView geometry: line, arc, spiral (clothoid, numeric Gauss-Legendre
integration). Anything else (poly3, paramPoly3, lane <border>) fails loudly.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from pathlib import Path

import numpy as np

REGISTRATION_TOLERANCE_M = 0.5
SAMPLING_STEP_M = 0.5
MINIMUM_MATCHED_FRACTION = Fraction(4, 5)
ENTRY_LANE_TYPES = ("onRamp", "entry")
EXIT_LANE_TYPES = ("offRamp", "exit")
LANE_KIND = {**{name: "entry" for name in ENTRY_LANE_TYPES},
             **{name: "exit" for name in EXIT_LANE_TYPES}}
KINDS = ("entry", "exit", "both", "none")
RAMP_MAP_SCHEMA = "geotransfer-gap-w5a-exid-opendrive-ramp-map-v1"
ORIGIN_TOLERANCE_M = 0.5

_GL_NODES, _GL_WEIGHTS = np.polynomial.legendre.leggauss(8)


class OpenDriveError(ValueError):
    """Raised for map content this implementation refuses to interpret."""


# ---------------------------------------------------------------------------
# OpenDRIVE parsing and geometry
# ---------------------------------------------------------------------------

def _float(element, name, default=None):
    value = element.get(name)
    if value is None:
        if default is None:
            raise OpenDriveError(f"<{element.tag}> lacks attribute {name!r}")
        return default
    return float(value)


def _poly(element, offset_name):
    return (_float(element, offset_name), _float(element, "a"), _float(element, "b"),
            _float(element, "c"), _float(element, "d"))


def parse_opendrive_root(root: ET.Element) -> dict:
    """Parse the parts of an OpenDRIVE document needed for lane centrelines."""
    header = root.find("header")
    offset = header.find("offset") if header is not None else None
    if offset is None:
        raise OpenDriveError("OpenDRIVE header has no <offset>")
    geo = header.find("geoReference")
    roads = []
    lane_counts = Counter()
    section_count = 0
    for road in root.findall("road"):
        geometries = []
        for geometry in road.findall("planView/geometry"):
            children = [child for child in geometry if child.tag in
                        ("line", "arc", "spiral", "poly3", "paramPoly3")]
            if len(children) != 1:
                raise OpenDriveError(f"road {road.get('id')}: geometry needs exactly one shape")
            shape = children[0]
            if shape.tag not in ("line", "arc", "spiral"):
                raise OpenDriveError(
                    f"road {road.get('id')}: unsupported planView geometry <{shape.tag}>")
            record = {"s": _float(geometry, "s"), "x": _float(geometry, "x"),
                      "y": _float(geometry, "y"), "hdg": _float(geometry, "hdg"),
                      "length": _float(geometry, "length"), "kind": shape.tag}
            if shape.tag == "arc":
                record["curvature"] = _float(shape, "curvature")
            if shape.tag == "spiral":
                record["curv_start"] = _float(shape, "curvStart")
                record["curv_end"] = _float(shape, "curvEnd")
            geometries.append(record)
        if not geometries:
            raise OpenDriveError(f"road {road.get('id')} has no planView geometry")
        geometries.sort(key=lambda g: g["s"])
        lane_offsets = sorted(_poly(el, "s") for el in road.findall("lanes/laneOffset"))
        sections = []
        section_elements = road.findall("lanes/laneSection")
        starts = [_float(el, "s") for el in section_elements]
        road_length = _float(road, "length")
        for index, element in enumerate(section_elements):
            lanes = []
            for side_tag, sign in (("left", 1), ("center", 0), ("right", -1)):
                for side in element.findall(side_tag):
                    for lane in side.findall("lane"):
                        lane_type = lane.get("type")
                        lane_counts[lane_type] += 1
                        lane_id = int(lane.get("id"))
                        if (lane_id > 0) != (sign > 0) or (lane_id < 0) != (sign < 0):
                            raise OpenDriveError(
                                f"road {road.get('id')} lane id {lane_id} is on the wrong side")
                        if lane.find("border") is not None:
                            raise OpenDriveError(
                                f"road {road.get('id')} lane {lane_id}: <border> lanes unsupported")
                        widths = sorted(_poly(el, "sOffset") for el in lane.findall("width"))
                        if sign != 0 and not widths:
                            raise OpenDriveError(
                                f"road {road.get('id')} lane {lane_id} has no <width>")
                        lanes.append({"id": lane_id, "type": lane_type, "widths": widths})
            section_count += 1
            end = starts[index + 1] if index + 1 < len(starts) else road_length
            sections.append({"s": starts[index], "end": end, "lanes": lanes})
        roads.append({"id": road.get("id"), "length": road_length, "geometries": geometries,
                      "lane_offsets": lane_offsets, "sections": sections})
    return {"offset_xy": (float(offset.get("x")), float(offset.get("y"))),
            "offset_hdg": float(offset.get("hdg", "0")),
            "geo_reference": (geo.text or "").strip() if geo is not None else None,
            "roads": roads, "lane_counts_by_type": dict(sorted(lane_counts.items())),
            "lane_section_count": section_count}


def load_opendrive(path: Path) -> dict:
    return parse_opendrive_root(ET.parse(path).getroot())


def _integrate_trig(theta, ds):
    """Cumulative (int cos theta, int sin theta) from 0 to each ds (ds >= 0)."""
    ds = np.asarray(ds, dtype=float)
    top = float(ds.max()) if ds.size else 0.0
    edges = np.unique(np.concatenate([[0.0], ds, np.arange(0.0, top, 0.5)]))
    a, b = edges[:-1], edges[1:]
    mid, half = (a + b) / 2.0, (b - a) / 2.0
    points = mid[:, None] + half[:, None] * _GL_NODES[None, :]
    angle = theta(points)
    ix = (np.cos(angle) * _GL_WEIGHTS).sum(axis=1) * half
    iy = (np.sin(angle) * _GL_WEIGHTS).sum(axis=1) * half
    cumulative_x = np.concatenate([[0.0], np.cumsum(ix)])
    cumulative_y = np.concatenate([[0.0], np.cumsum(iy)])
    index = np.searchsorted(edges, ds)
    return cumulative_x[index], cumulative_y[index]


def geometry_xy_heading(geometry: dict, ds):
    """Position and heading on one planView geometry at distances ds from its start."""
    ds = np.asarray(ds, dtype=float)
    x0, y0, h0 = geometry["x"], geometry["y"], geometry["hdg"]
    kind = geometry["kind"]
    if kind == "line" or (kind == "arc" and abs(geometry["curvature"]) < 1e-12):
        return x0 + ds * math.cos(h0), y0 + ds * math.sin(h0), np.full_like(ds, h0)
    if kind == "arc":
        k = geometry["curvature"]
        heading = h0 + k * ds
        return (x0 + (np.sin(heading) - math.sin(h0)) / k,
                y0 + (math.cos(h0) - np.cos(heading)) / k, heading)
    if kind == "spiral":
        k0, k1, length = geometry["curv_start"], geometry["curv_end"], geometry["length"]
        slope = (k1 - k0) / length if length > 0 else 0.0

        def theta(u):
            return h0 + k0 * u + 0.5 * slope * u * u

        ix, iy = _integrate_trig(theta, ds)
        return x0 + ix, y0 + iy, theta(ds)
    raise OpenDriveError(f"unsupported geometry {kind}")


def road_reference_xy(road: dict, s):
    """Reference-line position and heading of a road at road coordinates s."""
    s = np.asarray(s, dtype=float)
    starts = np.array([g["s"] for g in road["geometries"]])
    index = np.clip(np.searchsorted(starts, s, side="right") - 1, 0, len(starts) - 1)
    x = np.empty_like(s)
    y = np.empty_like(s)
    heading = np.empty_like(s)
    for number, geometry in enumerate(road["geometries"]):
        mask = index == number
        if mask.any():
            x[mask], y[mask], heading[mask] = geometry_xy_heading(geometry, s[mask] - geometry["s"])
    return x, y, heading


def _piecewise_poly(pieces, s):
    """Evaluate the last polynomial piece whose start <= s (first piece before that)."""
    s = np.asarray(s, dtype=float)
    if not pieces:
        return np.zeros_like(s)
    starts = np.array([piece[0] for piece in pieces])
    index = np.clip(np.searchsorted(starts, s + 1e-9, side="right") - 1,
                    0, len(pieces) - 1)
    result = np.empty_like(s)
    for number, (start, a, b, c, d) in enumerate(pieces):
        mask = index == number
        if mask.any():
            u = s[mask] - start
            result[mask] = a + b * u + c * u * u + d * u ** 3
    return result


def section_samples(section: dict, step=SAMPLING_STEP_M):
    """Road coordinates s = start, start+step, ... plus the section end."""
    start, end = section["s"], section["end"]
    if end <= start:
        return np.array([start])
    values = np.arange(start, end, step)
    if end - values[-1] > 1e-9:
        values = np.append(values, end)
    return values


def lane_centreline_xy(road: dict, section: dict, lane: dict, step=SAMPLING_STEP_M):
    """Centreline polyline of one lane: reference line shifted laterally.

    t = laneOffset + widths of all inner lanes + half of the lane's own width,
    positive to the left of the reference line (lane id > 0), negative to the
    right (lane id < 0).
    """
    lane_id = lane["id"]
    if lane_id == 0:
        raise OpenDriveError("the centre lane has no drivable centreline")
    s = section_samples(section, step)
    relative = s - section["s"]
    sign = 1.0 if lane_id > 0 else -1.0
    inner = sorted((other for other in section["lanes"]
                    if other["id"] != 0 and (other["id"] > 0) == (lane_id > 0)
                    and abs(other["id"]) < abs(lane_id)), key=lambda other: abs(other["id"]))
    lateral = _piecewise_poly(road["lane_offsets"], s)
    for other in inner:
        lateral = lateral + sign * _piecewise_poly(other["widths"], relative)
    lateral = lateral + sign * 0.5 * _piecewise_poly(lane["widths"], relative)
    x, y, heading = road_reference_xy(road, s)
    return np.column_stack([x - lateral * np.sin(heading), y + lateral * np.cos(heading)])


def ramp_lane_centrelines(parsed: dict, step=SAMPLING_STEP_M) -> dict:
    """Entry-kind and exit-kind lane centreline polylines (any road, any laneSection)."""
    result = {"entry": [], "exit": []}
    for road in parsed["roads"]:
        for section in road["sections"]:
            for lane in section["lanes"]:
                kind = LANE_KIND.get(lane["type"])
                if kind is None or lane["id"] == 0:
                    continue
                result[kind].append({
                    "road": road["id"], "section_s": section["s"], "lane_id": lane["id"],
                    "type": lane["type"], "xy": lane_centreline_xy(road, section, lane, step)})
    return result


# ---------------------------------------------------------------------------
# Lanelet side
# ---------------------------------------------------------------------------

def lanelet_centreline(left, right) -> np.ndarray:
    """Midpoints of the left and right boundary polylines at equal arclength fractions.

    The midpoint curve is piecewise linear between the union of both boundaries'
    arclength fractions, so this polyline is exact.
    """
    left, right = np.asarray(left, float), np.asarray(right, float)

    def fractions(points):
        lengths = np.hypot(*np.diff(points, axis=0).T) if len(points) > 1 else np.zeros(0)
        cumulative = np.concatenate([[0.0], np.cumsum(lengths)])
        total = cumulative[-1]
        return (cumulative / total) if total > 0 else np.zeros(len(points)), total

    fl, tl = fractions(left)
    fr, tr = fractions(right)
    if tl <= 0 or tr <= 0:
        return np.array([(left[0] + right[0]) / 2.0])
    t = np.unique(np.concatenate([fl, fr]))
    lx, ly = np.interp(t, fl, left[:, 0]), np.interp(t, fl, left[:, 1])
    rx, ry = np.interp(t, fr, right[:, 0]), np.interp(t, fr, right[:, 1])
    centre = np.column_stack([(lx + rx) / 2.0, (ly + ry) / 2.0])
    keep = np.concatenate([[True], np.hypot(*np.diff(centre, axis=0).T) > 0])
    return centre[keep]


def resample_polyline(points, step=SAMPLING_STEP_M) -> np.ndarray:
    """Points at s = 0, step, 2 step, ... plus the end point."""
    points = np.asarray(points, float)
    if len(points) < 2:
        return points.copy()
    lengths = np.hypot(*np.diff(points, axis=0).T)
    cumulative = np.concatenate([[0.0], np.cumsum(lengths)])
    total = cumulative[-1]
    if total <= 0:
        return points[:1].copy()
    s = np.arange(0.0, total, step)
    if total - s[-1] > 1e-9:
        s = np.append(s, total)
    return np.column_stack([np.interp(s, cumulative, points[:, 0]),
                            np.interp(s, cumulative, points[:, 1])])


def _segments(polylines):
    starts, ends = [], []
    for polyline in polylines:
        polyline = np.asarray(polyline, float)
        if len(polyline) >= 2:
            starts.append(polyline[:-1])
            ends.append(polyline[1:])
        elif len(polyline) == 1:
            starts.append(polyline)
            ends.append(polyline)
    if not starts:
        return np.zeros((0, 2)), np.zeros((0, 2))
    return np.concatenate(starts), np.concatenate(ends)


def min_distance_to_segments(points, seg_a, seg_b, reach=REGISTRATION_TOLERANCE_M,
                             chunk=256) -> np.ndarray:
    """Distance from each point to the nearest segment (inf when nothing is within reach)."""
    points = np.asarray(points, float)
    result = np.full(len(points), np.inf)
    if not len(seg_a) or not len(points):
        return result
    lo = points.min(axis=0) - reach
    hi = points.max(axis=0) + reach
    keep = ((np.maximum(seg_a[:, 0], seg_b[:, 0]) >= lo[0])
            & (np.minimum(seg_a[:, 0], seg_b[:, 0]) <= hi[0])
            & (np.maximum(seg_a[:, 1], seg_b[:, 1]) >= lo[1])
            & (np.minimum(seg_a[:, 1], seg_b[:, 1]) <= hi[1]))
    a, b = seg_a[keep], seg_b[keep]
    if not len(a):
        return result
    d = b - a
    denom = (d * d).sum(axis=1)
    safe = np.where(denom > 0, denom, 1.0)
    for first in range(0, len(points), chunk):
        p = points[first:first + chunk]
        t = ((p[:, None, 0] - a[None, :, 0]) * d[None, :, 0]
             + (p[:, None, 1] - a[None, :, 1]) * d[None, :, 1]) / safe[None, :]
        t = np.where(denom[None, :] > 0, np.clip(t, 0.0, 1.0), 0.0)
        dx = p[:, None, 0] - (a[None, :, 0] + t * d[None, :, 0])
        dy = p[:, None, 1] - (a[None, :, 1] + t * d[None, :, 1])
        result[first:first + chunk] = np.sqrt(dx * dx + dy * dy).min(axis=1)
    return result


def registered_kind(entry_matched: int, exit_matched: int, samples: int) -> str:
    """entry / exit / both / none under the frozen >= 80% rule (exact integers)."""
    threshold_num, threshold_den = MINIMUM_MATCHED_FRACTION.numerator, MINIMUM_MATCHED_FRACTION.denominator
    entry = samples > 0 and entry_matched * threshold_den >= threshold_num * samples
    exit_ = samples > 0 and exit_matched * threshold_den >= threshold_num * samples
    if entry and exit_:
        return "both"
    if entry:
        return "entry"
    if exit_:
        return "exit"
    return "none"


def register_lanelets(bounds: dict, kind_polylines: dict, *,
                      tolerance=REGISTRATION_TOLERANCE_M, step=SAMPLING_STEP_M) -> dict:
    """Register lanelets to OpenDRIVE ramp kinds.

    ``bounds`` maps lanelet id -> (left_polyline, right_polyline) in the common
    frame. ``kind_polylines`` maps "entry"/"exit" -> list of lane centreline
    polylines (already sampled at the step). Returns id -> registration record.
    """
    segments = {kind: _segments(kind_polylines.get(kind, ())) for kind in ("entry", "exit")}
    records = {}
    for lanelet_id in sorted(bounds):
        left, right = bounds[lanelet_id]
        samples = resample_polyline(lanelet_centreline(left, right), step)
        n = len(samples)
        matched = {}
        max_distance = {}
        for kind in ("entry", "exit"):
            distance = min_distance_to_segments(samples, *segments[kind], reach=tolerance)
            hit = distance < tolerance
            matched[kind] = int(hit.sum())
            max_distance[kind] = float(distance[hit].max()) if hit.any() else None
        kind = registered_kind(matched["entry"], matched["exit"], n)
        registered = [k for k in ("entry", "exit") if kind in (k, "both")]
        overall = [max_distance[k] for k in registered if max_distance[k] is not None]
        records[int(lanelet_id)] = {
            "id": int(lanelet_id), "kind": kind, "sample_count": n,
            "matched_samples_entry": matched["entry"], "matched_samples_exit": matched["exit"],
            "matched_fraction_entry": matched["entry"] / n if n else 0.0,
            "matched_fraction_exit": matched["exit"] / n if n else 0.0,
            "max_matched_distance_m": max(overall) if overall else None,
            "max_matched_distance_by_kind_m": max_distance,
        }
    return records


def lanelet2_tag_kind(onramp, offramp) -> str:
    on, off = onramp == "yes", offramp == "yes"
    if on and off:
        return "both"
    if on:
        return "entry"
    if off:
        return "exit"
    return "none"


def check_origin(parsed: dict, origin_xy, limit=ORIGIN_TOLERANCE_M) -> float:
    """OpenDRIVE header offset vs recordingMeta UTM origin; fail loudly above the limit."""
    delta = math.dist(parsed["offset_xy"], (float(origin_xy[0]), float(origin_xy[1])))
    if delta > limit:
        raise OpenDriveError(
            f"OpenDRIVE header offset {parsed['offset_xy']} differs from the recordingMeta "
            f"origin {tuple(origin_xy)} by {delta:.3f} m (> {limit} m)")
    return delta


def build_ramp_map(*, site, parsed, bounds, relation_tags, origin_xy, files,
                   protocol_sha256=None) -> dict:
    """Assemble the per-site ramp map receipt (JSON-ready) and return it."""
    delta = check_origin(parsed, origin_xy)
    centrelines = ramp_lane_centrelines(parsed)
    registration = register_lanelets(
        bounds, {kind: [lane["xy"] for lane in lanes] for kind, lanes in centrelines.items()})
    table = {row: {col: 0 for col in KINDS} for row in KINDS}
    lanelets, disagreeing = [], []
    for lanelet_id, record in registration.items():
        tags = relation_tags.get(lanelet_id, {})
        onramp, offramp = tags.get("onramp"), tags.get("offramp")
        tag_kind = lanelet2_tag_kind(onramp, offramp)
        table[record["kind"]][tag_kind] += 1
        if record["kind"] != tag_kind:
            disagreeing.append(lanelet_id)
        lanelets.append({**record, "lanelet2_onramp": onramp, "lanelet2_offramp": offramp,
                         "lanelet2_tag_kind": tag_kind})
    counts = Counter(record["kind"] for record in registration.values())
    ramp_types = {name: parsed["lane_counts_by_type"].get(name, 0)
                  for name in (*ENTRY_LANE_TYPES, *EXIT_LANE_TYPES)}
    return {
        "schema": RAMP_MAP_SCHEMA, "site": int(site), "protocol_sha256": protocol_sha256,
        "parameters": {
            "registration_tolerance_m": REGISTRATION_TOLERANCE_M,
            "sampling_step_m": SAMPLING_STEP_M,
            "minimum_matched_length_fraction": float(MINIMUM_MATCHED_FRACTION),
            "entry_lane_types": list(ENTRY_LANE_TYPES), "exit_lane_types": list(EXIT_LANE_TYPES),
            "match_rule": "sample distance < tolerance to a lane centreline of the kind; "
                          "register at >= fraction of samples; one kind -> ramp, both/neither -> not",
        },
        "frame": {
            "name": "recording-local metres (UTM32 minus recordingMeta origin)",
            "recording_meta_origin_utm": [float(origin_xy[0]), float(origin_xy[1])],
            "opendrive_header_offset": list(parsed["offset_xy"]),
            "opendrive_offset_delta_m": delta,
            "opendrive_geo_reference": parsed["geo_reference"],
        },
        "files": files,
        "opendrive": {
            "road_count": len(parsed["roads"]),
            "lane_section_count": parsed["lane_section_count"],
            "lane_counts_by_type": parsed["lane_counts_by_type"],
            "ramp_lane_elements": ramp_types,
            "ramp_lane_centrelines": {kind: len(lanes) for kind, lanes in centrelines.items()},
        },
        "counts": {"lanelets_considered": len(registration),
                   **{kind: counts.get(kind, 0) for kind in KINDS}},
        "lanelets": lanelets,
        "cross_check": {
            "gating": False,
            "note": "Lanelet2 onramp/offramp tags never change kinds, eligibility or counts",
            "table_rows": "OpenDRIVE-registered kind", "table_columns": "Lanelet2 tag kind",
            "table": table,
            "disagreeing_lanelet_ids": sorted(disagreeing),
        },
    }


def ramp_kinds_from_map(ramp_map: dict) -> dict:
    """lanelet id -> "entry"/"exit" for lanelets that registered to exactly one kind."""
    return {int(row["id"]): row["kind"] for row in ramp_map["lanelets"]
            if row["kind"] in ("entry", "exit")}
