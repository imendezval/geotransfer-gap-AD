"""Independent native Germany/Vehicle check of conservative lateral permissions (inD, rounD and exiD maps)."""

from geotransfer_gap.provenance import converter_fingerprint
from geotransfer_gap.maps import lanelet as map_geometry
from geotransfer_gap.config import PROJECT_ROOT, settings, project_path, tool_path
from geotransfer_gap.artifacts import sha256 as sha
import csv
import hashlib
import json
from pathlib import Path
import lanelet2
from geotransfer_gap.conversion import pipeline as p
from geotransfer_gap.maps.source_lane_changes import edges

HERE = PROJECT_ROOT


def reachable(graph, start, goal):
    seen = {start}
    pending = [start]
    while pending:
        for target in graph.get(pending.pop(), []):
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return goal in seen


def levelx_sites():
    """(dataset, recording, recording meta, LevelXSource) for one recording per rounD/exiD map site."""
    from geotransfer_gap.sources.levelx import LevelXSource

    for dataset in ("round", "exid"):
        source = LevelXSource(dataset, settings().source.parent)
        seen_sites = set()
        for meta_path in sorted((source.root / "data").glob("*_recordingMeta.csv")):
            meta = next(csv.DictReader(meta_path.open()))
            site = int(meta["locationId"])
            if site in seen_sites:
                continue
            seen_sites.add(site)
            yield dataset, int(meta["recordingId"]), meta, source


def map_inputs():
    """Every inD map (by recording) then one recording per LevelX site, with lanes and lane-change subtypes."""
    for rec in range(33):
        meta = next(
            csv.DictReader(
                (settings().source / f"data/{rec:02d}_recordingMeta.csv").open()
            )
        )
        path, _ = map_geometry.map_paths(meta, rec)
        yield "ind", meta, path, (lambda m=meta, r=rec: map_geometry.make_roads(m, r)), ("road",)
    lane_subtypes = {"round": ("road",), "exid": ("highway",)}
    for dataset, rec, meta, source in levelx_sites():
        path, _ = source.map_paths(meta, rec)
        yield dataset, meta, path, (lambda m=meta, r=rec, s=source: s.make_roads(m, r, "all", False)), lane_subtypes[dataset]


def main():
    seen = set()
    reports = []
    fixture = None
    for dataset, meta, path, build_roads, lane_subtypes in map_inputs():
        if path in seen:
            continue
        seen.add(path)
        roads, lanes = build_roads()
        candidate = edges(lanes, path, lane_subtypes)
        native, errors = lanelet2.io.loadRobust(
            str(path), lanelet2.projection.UtmProjector(lanelet2.io.Origin(50.0, 6.0))
        )
        if errors:
            raise ValueError(errors)
        rules = lanelet2.traffic_rules.create(
            lanelet2.traffic_rules.Locations.Germany,
            lanelet2.traffic_rules.Participants.Vehicle,
        )
        routing = lanelet2.routing.RoutingGraph(native, rules)
        expected = set()
        forbidden = set()
        for lane in lanes:
            for method in (routing.left, routing.right):
                target = method(native.laneletLayer[lane])
                if target is not None:
                    expected.add((lane, target.id))
            for method in (routing.leftRelations, routing.rightRelations):
                for relation in method(native.laneletLayer[lane], False):
                    if str(relation.relationType).startswith("Adjacent"):
                        forbidden.add((lane, relation.lanelet.id))
        encoded = {(e["source"], e["target"]) for e in candidate}
        bad_permission = [
            (s, t)
            for s, t in encoded
            if not rules.canChangeLane(native.laneletLayer[s], native.laneletLayer[t])
        ]
        report = {
            "dataset": dataset,
            "lane_change_subtypes": list(lane_subtypes),
            "map": str(path),
            "source_sha256": sha(path),
            "encoded_edges": candidate,
            "extra_routing_edges": sorted(encoded - expected),
            "forbidden_edges_encoded": sorted(encoded & forbidden),
            "native_permission_failures": bad_permission,
            "conservative_omissions": sorted(expected - encoded),
        }
        reports.append(report)
        if dataset == "ind" and int(meta["locationId"]) == 4:
            graph = {
                r["id"]: set(r["exit_lanes"]) for r in roads if r["type"] == "lane"
            }
            before = reachable(graph, 1085, 1047)
            for s, t in encoded:
                graph[s].add(t)
            native_path = routing.shortestPath(
                native.laneletLayer[1085], native.laneletLayer[1047], 0, True
            )
            fixture = {
                "start": 1085,
                "goal": 1047,
                "following_only": before,
                "with_legal_changes": reachable(graph, 1085, 1047),
                "native_legal_path": (
                    [r.id for r in native_path] if native_path is not None else []
                ),
            }
    passed = all(
        (
            not r["extra_routing_edges"]
            and (not r["forbidden_edges_encoded"])
            and (not r["native_permission_failures"])
            for r in reports
        )
    )
    passed = (
        passed
        and fixture
        and (not fixture["following_only"])
        and fixture["with_legal_changes"]
        and bool(fixture["native_legal_path"])
    )
    result = {
        "lane_change_tool_sha256": sha(project_path("source_lane_changes.py")),
        "probe_sha256": sha(Path(__file__)),
        "converter_sha256": converter_fingerprint(),
        "oracle": "lanelet2==1.2.3 Germany Vehicle left/right and canChangeLane",
        "scope": "Conservative unambiguous dashed-boundary subset; omitted ambiguous/mixed markings remain unsupported. No lateral edges are inserted as IDM successors.",
        "maps": reports,
        "legal_route_fixture": fixture,
        "passed": bool(passed),
    }
    project_path("pilot/audits/source_lane_change_native_oracle.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "maps": len(reports),
                "lateral_edges": sum((len(r["encoded_edges"]) for r in reports)),
                "passed": bool(passed),
                "fixture": fixture,
            }
        )
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
