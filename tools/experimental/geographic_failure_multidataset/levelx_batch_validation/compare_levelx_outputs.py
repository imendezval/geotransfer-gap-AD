#!/usr/bin/env python3
"""Compare one LevelX v1 replay with a preserved reference output packet."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any


PROJECT = Path(__file__).resolve().parents[4]
common = subprocess.check_output(
    ["git", "-C", str(PROJECT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
    text=True,
).strip()
common_path = Path(common).resolve()
MAIN_PROJECT = common_path.parent if common_path.name == ".git" else PROJECT
os.environ.setdefault("GEOTRANSFER_PROJECT", str(MAIN_PROJECT))
os.environ.setdefault("GEOTRANSFER_BENCH", str(MAIN_PROJECT.parent / "behavior-bench"))
sys.path.insert(0, str(PROJECT / "src"))

from geotransfer_gap.conversion.binary import read_binary  # noqa: E402
from geotransfer_gap.sources.levelx_task_selection import source_mask_sha256  # noqa: E402


PROVENANCE_FIELDS_NORMALIZED = [
    "levelx_entrypoint_version",
    "levelx_entrypoint_module",
    "producer_fingerprints",
]


class ComparisonError(ValueError):
    """The replay and reference output packets disagree."""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ComparisonError(f"expected JSON object: {path}")
    return value


def output_files(root: Path) -> tuple[Path, Path, Path, Path]:
    testing = root / "testing"
    scenes = [path for path in testing.glob("*.json") if path.name != "validation.json"]
    if len(scenes) != 1:
        raise ComparisonError(f"{root} must contain exactly one scene JSON, found {len(scenes)}")
    files = (scenes[0], testing / "map_000000.bin", testing / "manifest.csv", testing / "validation.json")
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        raise ComparisonError(f"output packet is incomplete: {missing}")
    return files


def normalized_validation(value: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in value.items() if key not in PROVENANCE_FIELDS_NORMALIZED}


def identity_and_masks(scene: dict[str, Any], binary_path: Path,
                       validation: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    identity = validation.get("source_adapter", {}).get("dataset_identity")
    expected_identity = {"dataset": expected["dataset"], "version": expected["version"]}
    if identity != expected_identity:
        raise ComparisonError(f"dataset release identity mismatch: {identity!r} != {expected_identity!r}")
    if not scene.get("objects"):
        raise ComparisonError("scene has no actors")
    scene_ids = [int(actor["id"]) for actor in scene["objects"]]
    binary = read_binary(binary_path)
    binary_ids = [int(actor["id"]) for actor in binary["objects"]]
    if scene_ids != binary_ids:
        raise ComparisonError("scene and binary actor order differs")
    if int(binary["sdc_track_index"]) != 0 or scene_ids[0] != expected["ego"]:
        raise ComparisonError("ego identity/index differs from the requested source task")
    actor_masks = []
    for index, (scene_actor, binary_actor) in enumerate(zip(scene["objects"], binary["objects"])):
        mask = [int(bool(value)) for value in scene_actor["valid"]]
        encoded_mask = [int(bool(value)) for value in binary_actor["traj_valid"]]
        if mask != encoded_mask:
            raise ComparisonError(f"JSON/BIN validity mask differs for actor {scene_ids[index]}")
        actor_masks.append({
            "source_id": scene_ids[index],
            "binary_index": index,
            "valid_samples": sum(mask),
            "mask_sha256": source_mask_sha256(mask),
        })
    source_adapter = validation["source_adapter"]
    registration = source_adapter["map_registration"]
    source_files = source_adapter["source_files"]
    return {
        "dataset_identity": identity,
        "scene_actor_ids_in_binary_order": scene_ids,
        "actor_masks": actor_masks,
        "map_identity": {
            "lanelet2_sha256": registration["lanelet2_sha256"],
            "opendrive_sha256": registration["opendrive_sha256"],
            "opendrive_offset_delta_m": registration["opendrive_offset_delta_m"],
        },
        "source_identity": {
            "tracks_csv_sha256": source_files["tracks_csv_sha256"],
            "tracks_meta_csv_sha256": source_files["tracks_meta_csv_sha256"],
            "recording_meta_csv_sha256": source_files["recording_meta_csv_sha256"],
        },
    }


def compare(new_root: Path, reference_root: Path, expected: dict[str, Any],
            reference_label: str) -> dict[str, Any]:
    new_files = output_files(new_root.resolve())
    reference_files = output_files(reference_root.resolve())
    file_names = ("scene_json", "binary", "manifest_csv")
    comparisons = {}
    for name, new_path, reference_path in zip(file_names, new_files[:3], reference_files[:3]):
        new_sha, reference_sha = sha256(new_path), sha256(reference_path)
        if new_sha != reference_sha or new_path.read_bytes() != reference_path.read_bytes():
            raise ComparisonError(f"{name} bytes differ: {new_sha} != {reference_sha}")
        comparisons[name] = {
            "sha256": new_sha,
            "byte_equal": True,
            "reference_path": str(reference_path.resolve()),
            "new_path": str(new_path.resolve()),
        }

    new_validation, reference_validation = read_json(new_files[3]), read_json(reference_files[3])
    if normalized_validation(new_validation) != normalized_validation(reference_validation):
        raise ComparisonError("validation fields differ after documented provenance normalization")
    new_scene, reference_scene = read_json(new_files[0]), read_json(reference_files[0])
    new_identity = identity_and_masks(new_scene, new_files[1], new_validation, expected)
    reference_identity = identity_and_masks(reference_scene, reference_files[1], reference_validation, expected)
    if new_identity != reference_identity:
        raise ComparisonError("source/map identity, actor order, or validity masks differ")
    if new_validation.get("levelx_entrypoint_version") != "v1" or new_validation.get("levelx_entrypoint_module") != "geotransfer_gap.conversion.levelx_pipeline_v1":
        raise ComparisonError("new output does not report the versioned LevelX v1 entrypoint")
    if len(new_validation.get("producer_fingerprints", {})) != 7:
        raise ComparisonError("new validation does not retain the seven-key LevelX producer contract")
    return {
        "schema": "geotransfer-gap-levelx-output-equivalence-v1",
        "reference_label": reference_label,
        "identity": expected,
        "comparison": "passed",
        "files": comparisons,
        "validation_json": {
            "semantic_fields_equal": True,
            "sha256_new": sha256(new_files[3]),
            "sha256_reference": sha256(reference_files[3]),
            "normalized_fields": PROVENANCE_FIELDS_NORMALIZED,
        },
        "identity_and_masks": new_identity,
        "new_levelx_entrypoint": {
            "version": new_validation["levelx_entrypoint_version"],
            "module": new_validation["levelx_entrypoint_module"],
            "producer_fingerprints": new_validation["producer_fingerprints"],
        },
        "reference_levelx_entrypoint": {
            "version": reference_validation.get("levelx_entrypoint_version"),
            "module": reference_validation.get("levelx_entrypoint_module"),
            "producer_fingerprints": reference_validation.get("producer_fingerprints"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-root", type=Path, required=True)
    parser.add_argument("--reference-root", type=Path, required=True)
    parser.add_argument("--reference-label", required=True)
    parser.add_argument("--dataset", choices=("exid", "round"), required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--recording", type=int, required=True)
    parser.add_argument("--site", type=int, required=True)
    parser.add_argument("--ego", type=int, required=True)
    parser.add_argument("--first-frame", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    expected = {
        "dataset": args.dataset, "version": args.version,
        "recording": args.recording, "site": args.site,
        "ego": args.ego, "first_frame": args.first_frame,
    }
    report = compare(args.new_root, args.reference_root, expected, args.reference_label)
    if args.output.exists():
        raise ComparisonError(f"refusing to overwrite an existing comparison receipt: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(args.output.resolve()), "sha256": sha256(args.output),
                      "comparison": report["comparison"], "reference_label": args.reference_label}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
