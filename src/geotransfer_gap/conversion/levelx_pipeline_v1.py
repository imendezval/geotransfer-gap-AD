"""Versioned LevelX converter, isolated from the historical inD entry point."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from geotransfer_gap.config import settings
from geotransfer_gap.conversion.binary import load_source_writer, read_binary
from geotransfer_gap.conversion.pipeline import (
    ConversionConfig,
    Converter as InDConverter,
    enforce_actor_capacity,
)
from geotransfer_gap.maps.lanelet import point_polyline_distance
from geotransfer_gap.sources.levelx import LevelXSource


def file_fingerprint(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Producer source is missing: {path}")
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def levelx_producer_fingerprints():
    package = Path(__file__).resolve().parents[1]
    bench = settings().bench
    return {
        "converter": file_fingerprint(__file__),
        "source_adapter": file_fingerprint(package / "sources/levelx.py"),
        "source_interpolator": file_fingerprint(package / "sources/ind.py"),
        "lanelet_map_producer": file_fingerprint(package / "maps/levelx_lanelet_v1.py"),
        "binary_wrapper": file_fingerprint(package / "conversion/binary.py"),
        "behaviorbench_writer": file_fingerprint(bench / "pufferlib/ocean/drive/drive.py"),
        "behaviorbench_reader": file_fingerprint(bench / "pufferlib/prediction/binary_reader.py"),
    }


class LevelXConverter(InDConverter):
    """Use shared inD scene mechanics with an explicit LevelX reader and map."""

    def __init__(self, config, output_root, source_adapter):
        if source_adapter is None:
            raise ValueError("LevelXConverter requires an explicit dataset adapter")
        super().__init__(config, output_root)
        self.source_adapter = source_adapter
        self.scene_name = (
            f"{source_adapter.dataset}_{config.recording:02d}_track_"
            f"{config.ego}_frame_{config.first_frame}"
        )

    def validate(self, data, binary, lanes, recording_meta):
        assert binary["sdc_track_index"] == 0
        assert len(binary["objects"]) == len(data["objects"])
        assert len(binary["roads"]) == len(data["roads"])
        source_crosswalks = {
            road["id"]: road for road in data["roads"] if road["type"] == "crosswalk"
        }
        binary_crosswalks = {
            road["id"]: road for road in binary["roads"] if road["type"] == 8
        }
        assert source_crosswalks.keys() == binary_crosswalks.keys()
        for crosswalk_id, source_crosswalk in source_crosswalks.items():
            encoded = binary_crosswalks[crosswalk_id]
            assert len(encoded["polyline_x"]) == len(source_crosswalk["geometry"])
            for source_point, x, y in zip(
                source_crosswalk["geometry"],
                encoded["polyline_x"],
                encoded["polyline_y"],
            ):
                assert math.dist((source_point["x"], source_point["y"]), (x, y)) < 0.01
        assert len(self.frames) == 91 and float(recording_meta["frameRate"]) == 25.0
        _, opendrive_path = self.source_adapter.map_paths(
            recording_meta, self.config.recording
        )
        odr_header = ET.parse(opendrive_path).getroot().find("header")
        odr_offset = odr_header.find("offset")
        origin_delta = math.dist(
            (float(odr_offset.get("x")), float(odr_offset.get("y"))),
            (float(recording_meta["xUtmOrigin"]), float(recording_meta["yUtmOrigin"])),
        )
        assert origin_delta < 0.1
        errors = []
        for src, obj in zip(data["objects"], binary["objects"]):
            assert obj["id"] == src["id"]
            for axis in ("x", "y"):
                expected = np.array([p[axis] for p in src["position"]])
                actual = obj[f"traj_{axis}"]
                errors.append(float(np.max(abs(expected - actual))))
            assert np.array_equal(obj["traj_valid"], src["valid"])
            assert np.max(abs(np.array(src["heading"]) - obj["traj_heading"])) < 1e-05
            assert (
                np.max(
                    abs(np.array([v["x"] for v in src["velocity"]]) - obj["traj_vx"])
                )
                < 1e-05
            )
            assert np.max(
                abs(np.array([v["y"] for v in src["velocity"]]) - obj["traj_vy"])
            ) < 1e-05
            for field in ("width", "length"):
                if field in obj:
                    assert abs(float(src[field]) - float(obj[field])) < 1e-04
        ego = data["objects"][0]
        ego_pts = [(p["x"], p["y"]) for p in ego["position"]]
        lane_lines = [lane["coords"] for lane in lanes.values()]
        lane_distances = [
            min((point_polyline_distance(pt, line) for line in lane_lines))
            for pt in ego_pts
        ]
        lane_by_id = {r["id"]: r for r in binary["roads"] if r["type"] == 4}
        assert all(
            (e in lane_by_id for r in lane_by_id.values() for e in r["exit_lanes"])
        )
        goal_pt = (ego["goalPosition"]["x"], ego["goalPosition"]["y"])
        nearest_lanes = [
            min(
                lanes, key=lambda lid: point_polyline_distance(pt, lanes[lid]["coords"])
            )
            for pt in (ego_pts[0], goal_pt)
        ]
        reachable = {nearest_lanes[0]}
        frontier = [nearest_lanes[0]]
        while frontier:
            for next_id in lane_by_id[frontier.pop()]["exit_lanes"]:
                if next_id not in reachable:
                    reachable.add(next_id)
                    frontier.append(next_id)
        report = {
            "recording": self.config.recording,
            "location": int(recording_meta["locationId"]),
            "ego_track": self.config.ego,
            "first_frame": self.config.first_frame,
            "late_arriving_objects": sum(
                (not obj["valid"][0] for obj in data["objects"])
            ),
            "edge_mode": self.config.edge_mode,
            "source_hz": 25,
            "scenario_hz": 10,
            "duration_seconds": 9.0,
            "opendrive_csv_origin_delta_m": origin_delta,
            "objects": len(data["objects"]),
            "roads": len(data["roads"]),
            "emitted_crosswalk_ids": sorted(source_crosswalks),
            "imputed_dimension_track_ids": [
                obj["id"] for obj in data["objects"] if obj["dimension_imputed"]
            ],
            "lanes": len(lanes),
            "lane_connections": sum(
                (len(r["exit_lanes"]) for r in lane_by_id.values())
            ),
            "max_binary_position_error_m": max(errors),
            "ego_start": ego["position"][0],
            "ego_goal": ego["goalPosition"],
            "ego_start_goal_distance_m": math.dist(
                tuple((ego["position"][0][k] for k in ("x", "y"))),
                tuple((ego["goalPosition"][k] for k in ("x", "y"))),
            ),
            "ego_lane_distance_median_m": float(np.median(lane_distances)),
            "ego_lane_distance_max_m": max(lane_distances),
            "ego_start_lane": nearest_lanes[0],
            "ego_goal_lane": nearest_lanes[1],
            "ego_goal_lane_reachable_by_successors": nearest_lanes[1] in reachable,
            "binary_round_trip": "passed",
        }
        report["source_adapter"] = self.source_adapter.report_context(
            self.config.recording, recording_meta
        )
        source_masks = []
        for obj in sorted(data["objects"], key=lambda actor: actor["id"]):
            mask = [int(valid) for valid in obj["valid"]]
            source_masks.append(
                {
                    "id": obj["id"],
                    "valid_sample_count": sum(mask),
                    "invalid_sample_count": len(mask) - sum(mask),
                    "mask_sha256": hashlib.sha256(bytes(mask)).hexdigest(),
                }
            )
        report["source_validity"] = {
            "samples_per_actor": len(data["objects"][0]["valid"]),
            "actor_count": len(source_masks),
            "valid_sample_count": sum(x["valid_sample_count"] for x in source_masks),
            "invalid_sample_count": sum(
                x["invalid_sample_count"] for x in source_masks
            ),
            "aggregate_mask_sha256": hashlib.sha256(
                json.dumps(source_masks, separators=(",", ":"), sort_keys=True).encode()
            ).hexdigest(),
            "per_actor": source_masks,
        }
        report["source_dimensions"] = {
            "actors": len(data["objects"]),
            "source_supported_actor_count": sum(
                bool(obj.get("source_dimensions_supported"))
                for obj in data["objects"]
            ),
            "imputed_actor_ids": [
                obj["id"]
                for obj in data["objects"]
                if not obj.get("source_dimensions_supported")
            ],
            "source_classes": {
                cls: sum(
                    obj.get("source_class") == cls for obj in data["objects"]
                )
                for cls in sorted({obj.get("source_class") for obj in data["objects"]})
            },
            "per_actor": [
                {
                    "id": obj["id"],
                    "source_class": obj["source_class"],
                    "source_dimensions_m": obj["source_dimensions_m"],
                    "source_dimensions_supported": obj[
                        "source_dimensions_supported"
                    ],
                    "converted_length_m": obj["length"],
                    "converted_width_m": obj["width"],
                    "dimension_imputed": obj["dimension_imputed"],
                }
                for obj in sorted(data["objects"], key=lambda actor: actor["id"])
            ],
        }
        report["producer_fingerprints"] = levelx_producer_fingerprints()
        return report

    def plot_scene(self, data, lanes):
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(9, 8))
        for lane in lanes.values():
            x, y = zip(*lane["coords"])
            ax.plot(x, y, color="#888888", linewidth=0.7)
        for obj in data["objects"]:
            points = [p for p, valid in zip(obj["position"], obj["valid"]) if valid]
            if not points:
                continue
            color = "#d62728" if obj["id"] == self.config.ego else "#1f77b4"
            ax.plot(
                [p["x"] for p in points],
                [p["y"] for p in points],
                color=color,
                linewidth=2.5 if obj["id"] == self.config.ego else 0.9,
                alpha=0.9,
            )
        ego = data["objects"][0]
        ax.scatter(
            [ego["position"][0]["x"], ego["goalPosition"]["x"]],
            [ego["position"][0]["y"], ego["goalPosition"]["y"]],
            c=["green", "red"],
        )
        ax.set(
            xlabel="LevelX local x (m)",
            ylabel="LevelX local y (m)",
            title=f"{self.source_adapter.dataset} recording {self.config.recording:02d}, ego track {self.config.ego}, frames {self.config.first_frame}–{int(self.frames[-1])}",
        )
        ax.set_aspect("equal")
        ego_x = [p["x"] for p in ego["position"]]
        ego_y = [p["y"] for p in ego["position"]]
        ax.set_xlim(min(ego_x) - 50, max(ego_x) + 50)
        ax.set_ylim(min(ego_y) - 50, max(ego_y) + 50)
        fig.tight_layout()
        fig.savefig(self.output / "overlay.png", dpi=150)
        plt.close(fig)

    def run(self):
        self.output.mkdir(parents=True, exist_ok=True)
        tracks, meta, recording_meta = self.source_adapter.load_tracks(
            self.config, self.frames
        )
        actor_interpolator = self.source_adapter.interpolate_actor
        candidate_objects = []
        for track_id in sorted(tracks, key=lambda x: (x != self.config.ego, x)):
            obj = actor_interpolator(
                self.config, self.frames, track_id, tracks[track_id], meta[track_id]
            )
            if obj is not None:
                candidate_objects.append(obj)
        ego_positions = candidate_objects[0]["position"]
        objects = []
        excluded = []
        for obj in candidate_objects:
            valid_positions = [
                p for p, valid in zip(obj["position"], obj["valid"]) if valid
            ]
            path_length = sum(
                (
                    math.dist((a["x"], a["y"]), (b["x"], b["y"]))
                    for a, b in zip(valid_positions, valid_positions[1:])
                )
            )
            max_speed = max(
                (
                    math.hypot(v["x"], v["y"])
                    for v, valid in zip(obj["velocity"], obj["valid"])
                    if valid
                )
            )
            stationary = (
                path_length < 0.5
                and max_speed < 0.1
                and (obj["source_window_path_length_m"] < 0.5)
                and (obj["source_window_max_speed_mps"] < 0.1)
            )
            closest_to_ego = min(
                (
                    math.dist((p["x"], p["y"]), (ep["x"], ep["y"]))
                    for p, ep, valid in zip(
                        obj["position"], ego_positions, obj["valid"]
                    )
                    if valid
                )
            )
            if (
                self.config.parked_as_static_expert
                and obj["type"] == "vehicle"
                and stationary
            ):
                obj["mark_as_expert"] = 1
            if obj["id"] in self.config.exclude_track_ids or (
                obj["id"] != self.config.ego
                and stationary
                and (closest_to_ego > self.config.static_crop_radius)
            ):
                excluded.append(obj["id"])
            else:
                objects.append(obj)
        assert (
            objects and objects[0]["id"] == self.config.ego and all(objects[0]["valid"])
        )
        if self.config.background_goal_mode == "continue":
            for obj in objects[1:]:
                if obj["type"] == "vehicle" and (not obj["mark_as_expert"]):
                    obj["goalPosition"] = self.continued_background_goal(obj)
        enforce_actor_capacity(len(objects))
        source_late_ids = [obj["id"] for obj in objects if not obj["valid"][0]]
        if source_late_ids and self.config.late_mode == "reject":
            raise ValueError(
                f"Late arrivals need simulator spawn support: {source_late_ids}"
            )
        if source_late_ids and self.config.late_mode == "bootstrap_probe":
            for obj in objects:
                if obj["id"] in source_late_ids:
                    obj["valid"][0] = 1
        assert self.config.late_mode == "runtime_spawn" or all(
            (obj["valid"][0] for obj in objects)
        )
        objects[0]["goalPosition"] = objects[0]["position"][self.config.goal_sample]
        roads, lanes = self.source_adapter.make_roads(
            recording_meta,
            self.config.recording,
            self.config.edge_mode,
            self.config.emit_crosswalks,
        )
        data = {
            "name": self.scene_name,
            "scenario_id": self.scene_name,
            "metadata": {"sdc_track_index": 0, "tracks_to_predict": []},
            "objects": objects,
            "roads": roads,
            "tl_states": {},
        }
        json_path = self.output / f"{self.scene_name}.json"
        json_path.write_text(json.dumps(data, separators=(",", ":")))
        bin_path = self.output / "map_000000.bin"
        load_source_writer()(data, str(bin_path), 0, trajectory_length=91)
        binary = read_binary(bin_path)
        report = self.validate(data, binary, lanes, recording_meta)
        report["levelx_entrypoint_version"] = "v1"
        report["levelx_entrypoint_module"] = "geotransfer_gap.conversion.levelx_pipeline_v1"
        report["binary_sha256"] = hashlib.sha256(bin_path.read_bytes()).hexdigest()
        report["excluded_distant_static_track_ids"] = excluded
        report["static_crop_radius_m"] = self.config.static_crop_radius
        report["explicit_excluded_track_ids"] = sorted(self.config.exclude_track_ids)
        report["parked_as_static_expert_track_ids"] = [
            obj["id"] for obj in objects if obj["mark_as_expert"]
        ]
        report["stationary_rule"] = {
            "sampled_path_length_max_m": 0.5,
            "sampled_speed_max_mps": 0.1,
            "source_rate_path_length_max_m": 0.5,
            "source_rate_speed_max_mps": 0.1,
        }
        report["background_goal_mode"] = self.config.background_goal_mode
        report["background_goal_min_distance_m"] = (
            self.config.background_goal_min_distance
        )
        report["source_late_arriving_track_ids"] = source_late_ids
        report["late_mode"] = self.config.late_mode
        report["ego_goal_sample"] = self.config.goal_sample
        (self.output / "validation.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )
        with (self.output / "manifest.csv").open("w", newline="") as f:
            w = csv.DictWriter(
                f,
                fieldnames=[
                    "new_filename",
                    "original_filename",
                    "ego_agent_idx",
                    "map_id",
                ],
            )
            w.writeheader()
            w.writerow(
                {
                    "new_filename": bin_path.name,
                    "original_filename": bin_path.name,
                    "ego_agent_idx": 0,
                    "map_id": 0,
                }
            )
        self.plot_scene(data, lanes)
        print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Convert an explicit exiD or rounD source window."
    )
    parser.add_argument("--recording", type=int, required=True)
    parser.add_argument("--ego", type=int, required=True)
    parser.add_argument("--first-frame", type=int, required=True)
    parser.add_argument("--goal-sample", type=int, default=85)
    parser.add_argument(
        "--edge-mode", choices=["all", "road_border_only", "none"], default="all"
    )
    parser.add_argument(
        "--late-mode",
        choices=["reject", "bootstrap_probe", "runtime_spawn"],
        default="runtime_spawn",
    )
    parser.add_argument("--static-crop-radius", type=float, default=1000000.0)
    parser.add_argument("--exclude-track-ids", type=int, nargs="*", default=[])
    parser.add_argument(
        "--parked-as-static-expert", action=argparse.BooleanOptionalAction, default=True
    )
    parser.add_argument(
        "--background-goal-mode", choices=["source_end", "continue"], default="continue"
    )
    parser.add_argument("--background-goal-min-distance", type=float, default=5.0)
    parser.add_argument(
        "--emit-crosswalks", action=argparse.BooleanOptionalAction, default=True
    )
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--levelx-dataset", choices=["exid", "round"], required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    args = vars(parser.parse_args())
    output = args.pop("output_root")
    dataset = args.pop("levelx_dataset")
    source_root = args.pop("source_root")
    args["exclude_track_ids"] = tuple(args["exclude_track_ids"])
    source_adapter = LevelXSource(dataset, source_root)
    LevelXConverter(ConversionConfig(**args), output, source_adapter).run()


if __name__ == "__main__":
    main()
