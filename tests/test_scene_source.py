"""Dataset-aware scene/source resolution: inD resolves exactly as before, LevelX by its adapter."""

import json
from pathlib import Path

import pytest

from geotransfer_gap import scene_source
from geotransfer_gap.config import settings
from geotransfer_gap.maps import lanelet as map_geometry

LEVELX = Path(settings().source).parent


def ind_validation(recording=0):
    return {"recording": recording}


def levelx_validation(dataset, recording):
    return {"recording": recording, "source_adapter": {"dataset_identity": {"dataset": dataset, "version": "x"}}}


def test_scene_glob_finds_any_dataset_and_keeps_ind_pattern(tmp_path):
    for name in ("ind_fixture.json", "round_02_track_70_frame_2500.json", "validation.json", "map_audit.json"):
        (tmp_path / name).write_text("{}")
    assert [p.name for p in scene_source.scene_glob(tmp_path)] == ["ind_fixture.json", "round_02_track_70_frame_2500.json"]
    with pytest.raises(FileNotFoundError):
        scene_source.scene_path(tmp_path)


def test_dataset_detection():
    assert scene_source.dataset_of(ind_validation()) == "ind"
    assert scene_source.dataset_of(levelx_validation("round", 2)) == "round"
    assert scene_source.levelx_source(ind_validation()) is None


@pytest.mark.skipif(not (Path(settings().source) / "data/00_recordingMeta.csv").is_file(), reason="inD data absent")
def test_ind_paths_are_unchanged():
    v = ind_validation(0)
    meta = scene_source.recording_meta(v)
    assert scene_source.source_data_dir(v) == Path(settings().source) / "data"
    assert scene_source.map_paths(v, meta) == tuple(Path(p) for p in map_geometry.map_paths(meta, 0))
    assert scene_source.road_subtypes(v) == ("road", "bus_lane")
    assert scene_source.lane_change_subtypes(v) == ("road",)
    assert scene_source.background_pixel_scale(v, meta) == map_geometry.background_pixel_scale(meta)


@pytest.mark.skipif(not (LEVELX / "round-dataset-v1.1/data/02_recordingMeta.csv").is_file(), reason="rounD data absent")
def test_round_paths_come_from_the_levelx_adapter():
    v = levelx_validation("round", 2)
    meta = scene_source.recording_meta(v)
    assert scene_source.source_data_dir(v) == LEVELX / "round-dataset-v1.1/data"
    lanelet, opendrive = scene_source.map_paths(v, meta)
    assert lanelet.name == "location0.osm" and "round-dataset-v1.1" in str(lanelet)
    assert scene_source.road_subtypes(v) == ("road", "bus_lane")
    assert scene_source.background_pixel_scale(v, meta) == pytest.approx(float(meta["orthoPxToMeter"]) * 10)
    assert scene_source.reference(lanelet) == {"root": "levelx_source", "path": str(lanelet.relative_to(LEVELX))}


def test_exid_lane_changes_use_highway_lanelets():
    assert scene_source.lane_change_subtypes(levelx_validation("exid", 0)) == ("highway",)
