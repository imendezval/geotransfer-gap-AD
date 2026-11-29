"""Explicit source/map boundary for the exiD v2.1 and rounD v1.1 pilots."""

from __future__ import annotations

import csv
import hashlib
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from geotransfer_gap.maps.levelx_lanelet_v1 import make_roads_from_path
from geotransfer_gap.sources.ind import interpolate_actor


PROFILES = {
    "exid": {
        "version": "2.1",
        "folder": "exiD-dataset-v2.1",
        "lanelet_folder": "lanelet2",
        "map_sites": {
            0: "0_cologne_butzweiler",
            1: "1_cologne_fortiib",
            2: "2_aachen_brand",
            3: "3_bergheim_roemer",
            4: "4_cologne_klettenberg",
            5: "5_aachen_laurensberg",
            6: "6_merzenich_rather",
        },
        "road_subtypes": ("highway",),
        "classes": {
            "car": "car",
            "truck": "truck_bus",
            "van": "truck_bus",
            "motorcycle": "truck_bus",
        },
    },
    "round": {
        "version": "1.1",
        "folder": "round-dataset-v1.1",
        "lanelet_folder": "lanelets",
        "map_sites": {0: "0_neuweiler", 1: "1_kackertstrasse", 2: "2_thiergarten"},
        "road_subtypes": ("road", "bus_lane"),
        "classes": {
            "car": "car",
            "truck": "truck_bus",
            "van": "truck_bus",
            "bus": "truck_bus",
            "trailer": "truck_bus",
            "motorcycle": "truck_bus",
            "bicycle": "bicycle",
            "pedestrian": "pedestrian",
        },
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class LevelXSource:
    """Read one pinned dataset release without changing the inD source defaults."""

    def __init__(self, dataset: str, source_root: Path):
        if dataset not in PROFILES:
            raise ValueError(f"Unsupported LevelX dataset identity: {dataset!r}")
        self.dataset = dataset
        self.profile = PROFILES[dataset]
        self.root = Path(source_root).resolve() / self.profile["folder"]
        self.recording_files = {}

    @property
    def identity(self):
        return {"dataset": self.dataset, "version": self.profile["version"]}

    def _data_path(self, recording, suffix):
        path = self.root / "data" / f"{recording:02d}_{suffix}.csv"
        if not path.is_file():
            raise FileNotFoundError(f"Missing {self.dataset} source file: {path}")
        return path

    def map_paths(self, recording_meta, recording):
        site = int(recording_meta["locationId"])
        site_dir = self.profile["map_sites"].get(site)
        if site_dir is None:
            raise ValueError(f"Unknown {self.dataset} map site {site}")
        lanelet = (
            self.root
            / "maps"
            / self.profile["lanelet_folder"]
            / site_dir
            / f"location{site}.osm"
        )
        odr_stem = site_dir.split("_", 1)[1]
        opendrive = self.root / "maps" / "opendrive" / site_dir / f"{odr_stem}.xodr"
        if not lanelet.is_file() or not opendrive.is_file():
            raise FileNotFoundError(
                f"No {self.dataset} v{self.profile['version']} map pair for site {site}: "
                f"Lanelet2={lanelet}, OpenDRIVE={opendrive}"
            )
        return lanelet, opendrive

    def load_tracks(self, config, frames):
        if not len(frames) or not all(math.isfinite(float(frame)) for frame in frames):
            raise ValueError("Source frame window must be finite and nonempty")
        recording = config.recording
        tracks_path = self._data_path(recording, "tracks")
        meta_path = self._data_path(recording, "tracksMeta")
        recording_path = self._data_path(recording, "recordingMeta")
        with meta_path.open(newline="") as stream:
            meta = {int(row["trackId"]): row for row in csv.DictReader(stream)}
        if not meta:
            raise ValueError(f"No actor metadata in {meta_path}")
        unsupported = sorted(
            {row["class"] for row in meta.values()} - set(self.profile["classes"])
        )
        if unsupported:
            raise ValueError(f"Unsupported {self.dataset} actor classes: {unsupported}")
        with recording_path.open(newline="") as stream:
            recording_meta = next(csv.DictReader(stream))
        if float(recording_meta["frameRate"]) != 25.0:
            raise ValueError(
                f"Unsupported {self.dataset} frame rate: {recording_meta['frameRate']}"
            )
        self.map_paths(recording_meta, recording)

        first, last = float(frames[0]), float(frames[-1])
        tracks = {}
        with tracks_path.open(newline="") as stream:
            for row in csv.DictReader(stream):
                frame = int(row["frame"])
                if first <= frame <= math.ceil(last):
                    track_id = int(row["trackId"])
                    if track_id not in meta:
                        raise ValueError(
                            f"Track {track_id} has rows but no metadata in "
                            f"recording {recording}"
                        )
                    tracks.setdefault(track_id, []).append(row)
        if config.ego not in tracks:
            raise ValueError(f"Ego track {config.ego} has no source samples in requested window")
        self.recording_files = {
            "tracks_csv_sha256": sha256(tracks_path),
            "tracks_meta_csv_sha256": sha256(meta_path),
            "recording_meta_csv_sha256": sha256(recording_path),
            "tracks_csv_path": str(tracks_path),
            "tracks_meta_csv_path": str(meta_path),
            "recording_meta_csv_path": str(recording_path),
        }
        return tracks, meta, recording_meta

    def interpolate_actor(self, config, frames, track_id, rows, meta):
        source_class = meta["class"]
        mapped_class = self.profile["classes"].get(source_class)
        if mapped_class is None:
            raise ValueError(f"Unsupported {self.dataset} actor class {source_class!r}")
        rows = sorted(rows, key=lambda row: int(row["frame"]))
        source_frames = [int(row["frame"]) for row in rows]
        if len(source_frames) != len(set(source_frames)):
            raise ValueError(f"Duplicate source frames for {self.dataset} track {track_id}")
        if any(b - a != 1 for a, b in zip(source_frames, source_frames[1:])):
            raise ValueError(f"Source frame gap for {self.dataset} track {track_id}")
        mapped_meta = dict(meta, **{"class": mapped_class})
        actor = interpolate_actor(config, frames, track_id, rows, mapped_meta)
        if actor is None:
            return None
        source_length = float(meta["length"])
        source_width = float(meta["width"])
        actor["source_class"] = source_class
        actor["source_dimensions_m"] = {"length": source_length, "width": source_width}
        actor["source_dimensions_supported"] = source_length > 0 and source_width > 0
        actor["source_track_metadata"] = {
            key: meta[key]
            for key in ("initialFrame", "finalFrame", "numFrames", "class", "width", "length")
            if key in meta
        }
        return actor

    def make_roads(self, recording_meta, recording, edge_mode, emit_crosswalks):
        lanelet, _ = self.map_paths(recording_meta, recording)
        return make_roads_from_path(
            lanelet,
            recording_meta,
            edge_mode=edge_mode,
            emit_crosswalks=emit_crosswalks,
            road_subtypes=self.profile["road_subtypes"],
            utm_zone=32,
        )

    def report_context(self, recording, recording_meta):
        lanelet, opendrive = self.map_paths(recording_meta, recording)
        header = ET.parse(opendrive).getroot().find("header")
        offset = header.find("offset")
        delta = math.dist(
            (float(offset.get("x")), float(offset.get("y"))),
            (float(recording_meta["xUtmOrigin"]), float(recording_meta["yUtmOrigin"])),
        )
        return {
            "dataset_identity": self.identity,
            "source_site": int(recording_meta["locationId"]),
            "source_coordinate_origin": {
                "x_utm_m": float(recording_meta["xUtmOrigin"]),
                "y_utm_m": float(recording_meta["yUtmOrigin"]),
                "utm_zone": 32,
            },
            "map_registration": {
                "lanelet2_path": str(lanelet),
                "lanelet2_sha256": sha256(lanelet),
                "opendrive_path": str(opendrive),
                "opendrive_sha256": sha256(opendrive),
                "opendrive_offset_delta_m": delta,
                "road_subtypes_used": list(self.profile["road_subtypes"]),
            },
            "source_files": self.recording_files,
            "map_semantics_limitations": (
                ["exiD emergency_lane lanelets are not emitted as drivable routes"]
                if self.dataset == "exid"
                else [
                    "round walkway and bicycle_lane lanelets are not represented as actor routes"
                ]
            ),
        }
