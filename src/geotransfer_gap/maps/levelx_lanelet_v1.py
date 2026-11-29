"""LevelX Lanelet2 conversion, isolated from the historical inD map producer."""

from pathlib import Path
import math
import subprocess
import xml.etree.ElementTree as ET

import numpy as np

from geotransfer_gap.maps.lanelet import (
    interpolate_polyline,
    lanelet_polygon,
    orient_road_boundaries,
    polyline_length,
)


def project_nodes(osm, origin_x, origin_y, utm_zone=32):
    nodes = osm.findall("node")
    payload = "".join((f"{n.get('lon')} {n.get('lat')}\n" for n in nodes))
    proc = subprocess.run(
        [
            "cs2cs",
            "-f",
            "%.7f",
            "+proj=longlat",
            "+datum=WGS84",
            "+to",
            "+proj=utm",
            f"+zone={int(utm_zone)}",
            "+datum=WGS84",
        ],
        input=payload,
        text=True,
        capture_output=True,
        check=True,
    )
    projected = [line.split() for line in proc.stdout.splitlines()]
    assert len(projected) == len(nodes)
    return {
        int(n.get("id")): (float(p[0]) - origin_x, float(p[1]) - origin_y)
        for n, p in zip(nodes, projected)
    }


def make_roads_from_path(
    lanelet_path,
    recording_meta,
    edge_mode="all",
    emit_crosswalks=False,
    road_subtypes=("road", "bus_lane"),
    utm_zone=32,
):
    """Convert one explicit Lanelet2 map into the BehaviorBench road schema."""
    lanelet_path = Path(lanelet_path)
    osm = ET.parse(lanelet_path).getroot()
    nodes = project_nodes(
        osm,
        float(recording_meta["xUtmOrigin"]),
        float(recording_meta["yUtmOrigin"]),
        utm_zone=utm_zone,
    )
    ways = {}
    way_nodes = {}
    way_types = {}
    for way in osm.findall("way"):
        wid = int(way.get("id"))
        way_nodes[wid] = [int(nd.get("ref")) for nd in way.findall("nd")]
        ways[wid] = [nodes[nid] for nid in way_nodes[wid]]
        way_types[wid] = {t.get("k"): t.get("v") for t in way.findall("tag")}
    lanes = {}
    for rel in osm.findall("relation"):
        tags = {t.get("k"): t.get("v") for t in rel.findall("tag")}
        if tags.get("type") != "lanelet" or tags.get("subtype") not in road_subtypes:
            continue
        refs = {
            m.get("role"): int(m.get("ref"))
            for m in rel.findall("member")
            if m.get("type") == "way"
        }
        if "left" not in refs or "right" not in refs:
            continue
        left_ids, right_ids = orient_road_boundaries(
            way_nodes[refs["left"]], way_nodes[refs["right"]], nodes
        )
        left, right = ([nodes[i] for i in left_ids], [nodes[i] for i in right_ids])
        n = max(
            2, math.ceil(max(polyline_length(left), polyline_length(right)) / 2) + 1
        )
        coords = []
        for t in np.linspace(0, 1, n):
            a, b = (
                interpolate_polyline(left, float(t)),
                interpolate_polyline(right, float(t)),
            )
            coords.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
        lanes[int(rel.get("id"))] = {
            "coords": coords,
            "refs": refs,
            "left_nodes": left_ids,
            "right_nodes": right_ids,
            "width": math.dist(
                interpolate_polyline(left, 0.5), interpolate_polyline(right, 0.5)
            ),
        }
    roads = []
    for lid, lane in lanes.items():
        end = lane["coords"][-1]
        a = np.array(lane["coords"][-1]) - np.array(lane["coords"][-2])
        exits = []
        for next_id, other in lanes.items():
            if lid == next_id:
                continue
            start = other["coords"][0]
            b = np.array(other["coords"][1]) - np.array(start)
            left_shared = lane["left_nodes"][-1] == other["left_nodes"][0]
            right_shared = lane["right_nodes"][-1] == other["right_nodes"][0]
            shared = left_shared and right_shared
            near = math.dist(end, start) <= 1.0
            aligned = np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)) > 0.5
            if aligned and shared and near:
                exits.append(next_id)
        roads.append(
            {
                "id": lid,
                "type": "lane",
                "map_element_id": 2,
                "geometry": [{"x": x, "y": y, "z": 0.0} for x, y in lane["coords"]],
                "width": lane["width"],
                "exit_lanes": sorted(exits),
            }
        )
    edge_types = {
        "all": ("road_border", "curbstone"),
        "road_border_only": ("road_border",),
        "none": (),
    }[edge_mode]
    for wid, coords in ways.items():
        if way_types[wid].get("type") in edge_types:
            roads.append(
                {
                    "id": wid,
                    "type": "road_edge",
                    "map_element_id": 15,
                    "geometry": [{"x": x, "y": y, "z": 0.0} for x, y in coords],
                }
            )
    if emit_crosswalks:
        for rel in osm.findall("relation"):
            rel_tags = {tag.get("k"): tag.get("v") for tag in rel.findall("tag")}
            if (
                rel_tags.get("type") != "lanelet"
                or rel_tags.get("subtype") != "crosswalk"
            ):
                continue
            refs = {
                member.get("role"): int(member.get("ref"))
                for member in rel.findall("member")
                if member.get("type") == "way"
            }
            if "left" not in refs or "right" not in refs:
                raise ValueError(
                    f"Crosswalk {rel.get('id')} lacks left/right boundaries"
                )
            polygon = lanelet_polygon(ways[refs["left"]], ways[refs["right"]])
            if len(polygon) < 4:
                raise ValueError(
                    f"Crosswalk {rel.get('id')} has fewer than four vertices"
                )
            roads.append(
                {
                    "id": int(rel.get("id")),
                    "type": "crosswalk",
                    "map_element_id": 18,
                    "geometry": [{"x": x, "y": y, "z": 0.0} for x, y in polygon],
                }
            )
    return roads, lanes
