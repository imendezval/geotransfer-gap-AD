"""Dataset-aware access to a converted scene and its source recording.

Converted scene folders hold ``testing/<dataset>_<rec>_track_<ego>_frame_<first>.json``,
with ``<dataset>`` ``ind`` (``conversion.pipeline``) or ``round`` / ``exid``
(``conversion.levelx_pipeline_v1``). LevelX scenes name their dataset in
``validation.json`` (``source_adapter.dataset_identity.dataset``); inD scenes carry no
adapter block. Validation tools use this module instead of assuming inD, so an inD scene
resolves to exactly the paths it always used (``settings().source`` and
``maps.lanelet.map_paths``).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterator

SCENE_PREFIXES = ("ind", "round", "exid")


def scene_glob(testing: Path) -> Iterator[Path]:
    """Converted scene JSON files in ``testing`` (any supported dataset), sorted."""
    testing = Path(testing)
    files = sorted(p for prefix in SCENE_PREFIXES for p in testing.glob(f"{prefix}_*.json"))
    return iter(files)


def scene_path(testing: Path) -> Path:
    files = list(scene_glob(testing))
    if len(files) != 1:
        raise FileNotFoundError(f"expected one converted scene JSON in {testing}, found {len(files)}")
    return files[0]


def dataset_of(validation: dict) -> str:
    adapter = validation.get("source_adapter") or {}
    return str((adapter.get("dataset_identity") or {}).get("dataset", "ind"))


def levelx_source(validation: dict):
    """The ``LevelXSource`` that converted this scene, or None for inD."""
    dataset = dataset_of(validation)
    if dataset == "ind":
        return None
    from geotransfer_gap.config import settings
    from geotransfer_gap.sources.levelx import LevelXSource

    root = Path(settings().source).parent  # .../levelxdata/<inD folder> -> .../levelxdata
    return LevelXSource(dataset, root)


def source_data_dir(validation: dict) -> Path:
    """Folder with ``NN_tracks.csv``, ``NN_tracksMeta.csv``, ``NN_recordingMeta.csv``, ``NN_background.png``."""
    source = levelx_source(validation)
    if source is None:
        from geotransfer_gap.config import settings

        return Path(settings().source) / "data"
    return source.root / "data"


def recording_meta(validation: dict) -> dict:
    path = source_data_dir(validation) / f"{int(validation['recording']):02d}_recordingMeta.csv"
    with path.open(newline="") as stream:
        return next(csv.DictReader(stream))


def map_paths(validation: dict, meta: dict | None = None) -> tuple[Path, Path]:
    """(Lanelet2, OpenDRIVE) map of the scene's recording."""
    meta = meta or recording_meta(validation)
    recording = int(validation["recording"])
    source = levelx_source(validation)
    if source is None:
        from geotransfer_gap.maps import lanelet as map_geometry

        lanelet, opendrive = map_geometry.map_paths(meta, recording)
        return Path(lanelet), Path(opendrive)
    return source.map_paths(meta, recording)


def read_validation(root: Path) -> dict:
    return json.loads((Path(root) / "testing" / "validation.json").read_text())


IND_ROAD_SUBTYPES = ("road", "bus_lane")


def road_subtypes(validation: dict) -> tuple[str, ...]:
    """Lanelet subtypes that are drivable lanes in the scene's map (inD: road and bus_lane)."""
    source = levelx_source(validation)
    return IND_ROAD_SUBTYPES if source is None else tuple(source.profile["road_subtypes"])


def make_roads(validation: dict, meta: dict | None = None, edge_mode: str = "all", emit_crosswalks: bool = False):
    """(road features, lanes) of the scene's map, with the same defaults as ``maps.lanelet.make_roads``."""
    meta = meta or recording_meta(validation)
    recording = int(validation["recording"])
    source = levelx_source(validation)
    if source is None:
        from geotransfer_gap.maps import lanelet as map_geometry

        return map_geometry.make_roads(meta, recording, edge_mode=edge_mode, emit_crosswalks=emit_crosswalks)
    return source.make_roads(meta, recording, edge_mode, emit_crosswalks)


def reference(path) -> dict:
    """Portable reference for a scene dependency (``artifacts.reference`` plus LevelX source files).

    ``artifacts.py`` is part of the inD converter fingerprint, so LevelX release paths are
    handled here: a path under the LevelX data folder (next to the inD source folder) gets
    ``{"root": "levelx_source", ...}``; everything else is exactly ``artifacts.reference``.
    """
    from geotransfer_gap.artifacts import reference as base_reference
    from geotransfer_gap.config import settings

    try:
        return base_reference(path)
    except ValueError:
        path = Path(path).resolve()
        base = Path(settings().source).parent.resolve()
        if path.is_relative_to(base):
            return {"root": "levelx_source", "path": path.relative_to(base).as_posix()}
        raise


LANE_CHANGE_SUBTYPES = {"ind": ("road",), "round": ("road",), "exid": ("highway",)}


def lane_change_subtypes(validation: dict) -> tuple[str, ...]:
    """Lanelet subtypes eligible for conservative dashed-boundary lane changes."""
    return LANE_CHANGE_SUBTYPES[dataset_of(validation)]


# Provider visualizers draw the recording background downscaled by these factors
# (inD 12 as in maps.lanelet.background_pixel_scale; rounD 10; exiD backgrounds are full resolution).
BACKGROUND_DOWNSCALE = {"round": 10.0, "exid": 1.0}


def background_pixel_scale(validation: dict, meta: dict) -> float:
    """Metres per background-image pixel for the scene's recording."""
    dataset = dataset_of(validation)
    if dataset == "ind":
        from geotransfer_gap.maps import lanelet as map_geometry

        return map_geometry.background_pixel_scale(meta)
    return float(meta["orthoPxToMeter"]) * BACKGROUND_DOWNSCALE[dataset]
