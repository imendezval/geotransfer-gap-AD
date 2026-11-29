from pathlib import Path
from types import SimpleNamespace

import pytest

from geotransfer_gap.conversion import pipeline
from geotransfer_gap.conversion.pipeline import (
    ConversionConfig,
    Converter,
    levelx_producer_fingerprints,
)
from geotransfer_gap.sources import levelx
from geotransfer_gap.sources.levelx import LevelXSource


def create_map_pair(root: Path, dataset: str, site: int):
    profile = levelx.PROFILES[dataset]
    site_dir = profile["map_sites"][site]
    lanelet_dir = root / profile["folder"] / "maps" / profile["lanelet_folder"] / site_dir
    odr_dir = root / profile["folder"] / "maps" / "opendrive" / site_dir
    lanelet_dir.mkdir(parents=True)
    odr_dir.mkdir(parents=True)
    (lanelet_dir / f"location{site}.osm").write_text("<osm/>")
    odr_stem = site_dir.split("_", 1)[1]
    (odr_dir / f"{odr_stem}.xodr").write_text("<OpenDRIVE/>")


def test_map_paths_are_release_and_site_specific(tmp_path):
    source = LevelXSource("exid", tmp_path)
    create_map_pair(tmp_path, "exid", 2)
    lanelet, opendrive = source.map_paths({"locationId": "2"}, 50)
    assert lanelet == (
        tmp_path
        / "exiD-dataset-v2.1/maps/lanelet2/2_aachen_brand/location2.osm"
    )
    assert opendrive == (
        tmp_path
        / "exiD-dataset-v2.1/maps/opendrive/2_aachen_brand/aachen_brand.xodr"
    )


def test_unknown_site_or_missing_map_fails_clearly(tmp_path):
    source = LevelXSource("round", tmp_path)
    with pytest.raises(ValueError, match="Unknown round map site 8"):
        source.map_paths({"locationId": "8"}, 0)
    with pytest.raises(FileNotFoundError, match="No round v1.1 map pair for site 1"):
        source.map_paths({"locationId": "1"}, 0)


def test_source_class_mapping_and_raw_dimensions_are_preserved(monkeypatch, tmp_path):
    source = LevelXSource("exid", tmp_path)
    seen = {}

    def fake_interpolator(config, frames, track_id, rows, mapped_meta):
        seen["mapped_class"] = mapped_meta["class"]
        return {"id": track_id, "type": "vehicle"}

    monkeypatch.setattr(levelx, "interpolate_actor", fake_interpolator)
    actor = source.interpolate_actor(
        None,
        [],
        21,
        [],
        {
            "class": "motorcycle",
            "width": "0",
            "length": "0",
            "initialFrame": "2",
            "finalFrame": "10",
        },
    )
    assert seen["mapped_class"] == "truck_bus"
    assert actor["source_class"] == "motorcycle"
    assert actor["source_dimensions_m"] == {"length": 0.0, "width": 0.0}
    assert actor["source_dimensions_supported"] is False
    assert actor["source_track_metadata"]["class"] == "motorcycle"


def test_unknown_source_class_is_not_silently_dropped(tmp_path):
    source = LevelXSource("round", tmp_path)
    with pytest.raises(ValueError, match="Unsupported round actor class 'scooter'"):
        source.interpolate_actor(None, [], 1, [], {"class": "scooter"})


def test_source_frame_gaps_are_not_interpolated_over(tmp_path):
    source = LevelXSource("exid", tmp_path)
    meta = {"class": "car", "width": "1.8", "length": "4.5"}
    rows = [{"frame": "10"}, {"frame": "12"}]
    with pytest.raises(ValueError, match="Source frame gap for exid track 4"):
        source.interpolate_actor(None, [], 4, rows, meta)


def test_exid_map_boundary_uses_highway_subtype_and_round_uses_crosswalks(
    monkeypatch, tmp_path
):
    calls = []

    def fake_roads(path, meta, **kwargs):
        calls.append((Path(path), kwargs))
        return [], {}

    monkeypatch.setattr(levelx, "make_roads_from_path", fake_roads)
    create_map_pair(tmp_path, "exid", 0)
    create_map_pair(tmp_path, "round", 1)
    LevelXSource("exid", tmp_path).make_roads(
        {"locationId": "0"}, 0, "all", True
    )
    LevelXSource("round", tmp_path).make_roads(
        {"locationId": "1"}, 0, "all", True
    )
    assert calls[0][1]["road_subtypes"] == ("highway",)
    assert calls[0][1]["utm_zone"] == 32
    assert calls[0][1]["emit_crosswalks"] is True
    assert calls[1][1]["road_subtypes"] == ("road", "bus_lane")
    assert calls[1][1]["emit_crosswalks"] is True


def test_inD_converter_defaults_remain_unadapted(tmp_path):
    converter = Converter(ConversionConfig(recording=0, ego=0, first_frame=0), tmp_path)
    assert converter.source_adapter is None
    assert converter.scene_name == "ind_00_track_0_frame_0"


def test_levelx_producer_fingerprints_pin_converter_map_and_writer(monkeypatch, tmp_path):
    bench = tmp_path / "behavior-bench"
    writer = bench / "pufferlib/ocean/drive/drive.py"
    reader = bench / "pufferlib/prediction/binary_reader.py"
    writer.parent.mkdir(parents=True)
    reader.parent.mkdir(parents=True)
    writer.write_text("writer source")
    reader.write_text("reader source")
    monkeypatch.setattr(pipeline, "settings", lambda: SimpleNamespace(bench=bench))

    fingerprints = levelx_producer_fingerprints()

    assert set(fingerprints) == {
        "converter",
        "source_adapter",
        "source_interpolator",
        "lanelet_map_producer",
        "binary_wrapper",
        "behaviorbench_writer",
        "behaviorbench_reader",
    }
    assert fingerprints["behaviorbench_writer"]["path"] == str(writer.resolve())
    assert len(fingerprints["lanelet_map_producer"]["sha256"]) == 64
