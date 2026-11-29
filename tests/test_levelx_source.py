from pathlib import Path
from types import SimpleNamespace
import hashlib
import inspect
import xml.etree.ElementTree as ET

import pytest

from geotransfer_gap.conversion import levelx_pipeline_v1 as pipeline
from geotransfer_gap.conversion.pipeline import ConversionConfig, Converter as InDConverter
from geotransfer_gap.conversion.levelx_pipeline_v1 import (
    LevelXConverter,
    levelx_producer_fingerprints,
)
from geotransfer_gap.maps import lanelet as ind_lanelet
from geotransfer_gap.maps import levelx_lanelet_v1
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
    converter = InDConverter(ConversionConfig(recording=0, ego=0, first_frame=0), tmp_path)
    assert not hasattr(converter, "source_adapter")
    assert converter.scene_name == "ind_00_track_0_frame_0"
    source = LevelXSource("round", tmp_path)
    levelx_converter = LevelXConverter(
        ConversionConfig(recording=0, ego=0, first_frame=0), tmp_path, source
    )
    assert levelx_converter.scene_name == "round_00_track_0_frame_0"
    assert levelx_converter.source_adapter is source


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
    assert fingerprints["converter"]["path"].endswith("levelx_pipeline_v1.py")
    assert fingerprints["lanelet_map_producer"]["path"].endswith(
        "levelx_lanelet_v1.py"
    )
    assert len(fingerprints["lanelet_map_producer"]["sha256"]) == 64
    assert fingerprints["converter"]["sha256"] == hashlib.sha256(
        Path(fingerprints["converter"]["path"]).read_bytes()
    ).hexdigest()


def test_historical_ind_producer_files_keep_the_archived_contract_hashes():
    project = Path(__file__).resolve().parents[1]
    assert hashlib.sha256(
        (project / "src/geotransfer_gap/conversion/pipeline.py").read_bytes()
    ).hexdigest() == "68d659335b16475d10997ee830138a44a95c12af8353a4d556986f2d3f264b87"
    assert hashlib.sha256(
        (project / "src/geotransfer_gap/maps/lanelet.py").read_bytes()
    ).hexdigest() == "5e28d329d81a29e6355a194c204eca0e4f8d16f5f40de48c5b8c8b9da1729352"


def test_levelx_map_projection_keeps_explicit_utm_zone(monkeypatch):
    captured = {}

    class Result:
        stdout = "100.0 200.0\n101.0 201.0\n"

    def fake_run(command, **kwargs):
        captured["command"] = command
        return Result()

    monkeypatch.setattr(levelx_lanelet_v1.subprocess, "run", fake_run)
    osm = ET.fromstring(
        '<osm><node id="1" lon="7.0" lat="50.0" />'
        '<node id="2" lon="7.1" lat="50.1" /></osm>'
    )
    nodes = levelx_lanelet_v1.project_nodes(osm, 90.0, 190.0, utm_zone=32)
    assert "+zone=32" in captured["command"]
    assert nodes == {1: (10.0, 10.0), 2: (11.0, 11.0)}
    assert len(inspect.signature(ind_lanelet.project_nodes).parameters) == 3
