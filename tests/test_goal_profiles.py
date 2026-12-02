"""Versioned native goal profiles: defaults, explicit selection, and propagation."""

import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from geotransfer_gap import execution
from geotransfer_gap.runtime import episode_worker, goal_profiles, late_spawn_runtime, matrix_inputs
from geotransfer_gap.runtime import run_trace, session


URBAN = {"goal_radius": 2.0, "goal_speed": 20.0}
HIGHWAY = {"goal_radius": 2.0, "goal_speed": 100.0}
MATRIX = ["--ego", "expert", "--traffic", "expert"]


class FakeDrive:
    """Stands in for the native Drive and records the constructor options."""

    instances = []

    def __init__(self, **options):
        self.options = options
        self.ini_file = options["ini_file"]
        self.dynamics_model = "classic"
        self._action_type_flag = 1
        self.episode_length = options["episode_length"]
        self.single_observation_space = SimpleNamespace(shape=(7,))
        self.goal_behavior = options["goal_behavior"]
        self.goal_radius = options["goal_radius"]
        self.goal_speed = options["goal_speed"]
        FakeDrive.instances.append(self)

    def reset(self, *args, **kwargs):
        pass

    def close(self):
        pass


@pytest.fixture
def fake_drive(monkeypatch, tmp_path):
    FakeDrive.instances = []
    modules = {}
    for name in ("pufferlib", "pufferlib.ocean", "pufferlib.ocean.drive",
                 "pufferlib.ocean.drive.drive", "pufferlib.ocean.drive.binding"):
        modules[name] = ModuleType(name)
    modules["pufferlib.ocean.drive.drive"].Drive = FakeDrive
    modules["pufferlib.ocean.drive.binding"].__file__ = str(tmp_path / "binding.so")
    modules["pufferlib.ocean.drive"].binding = modules["pufferlib.ocean.drive.binding"]
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(session, "ensure_bench", lambda: None)
    monkeypatch.setattr(session, "short_alias", lambda root: root)
    monkeypatch.setattr(session, "settings", lambda: SimpleNamespace(bench=tmp_path))
    monkeypatch.setattr(late_spawn_runtime, "load",
                        lambda: {"runtime_binary": str(tmp_path / "binding.so")})
    return FakeDrive


def test_default_profile_is_urban_v1_and_matches_history():
    assert goal_profiles.DEFAULT_PROFILE == "urban_v1"
    assert goal_profiles.PROFILES == {"urban_v1": URBAN, "highway_v1": HIGHWAY}
    assert goal_profiles.resolve_goal_profile(None, None) == "urban_v1"


def test_evaluation_env_defaults_to_urban_and_accepts_a_profile(fake_drive, tmp_path):
    session.evaluation_env(tmp_path)
    session.evaluation_env(tmp_path, goal_profile="highway_v1")
    default, highway = fake_drive.instances
    assert {k: default.options[k] for k in URBAN} == URBAN
    assert {k: highway.options[k] for k in HIGHWAY} == HIGHWAY


def test_unknown_profile_fails_loudly(fake_drive, tmp_path):
    with pytest.raises(ValueError, match="unknown goal profile 'urban_v2'"):
        goal_profiles.get_profile("urban_v2")
    with pytest.raises(ValueError, match="unknown goal profile"):
        session.evaluation_env(tmp_path, goal_profile="urban_v2")
    assert not fake_drive.instances
    with pytest.raises(SystemExit):
        execution.build_parser().parse_args(["--scene", "s", *MATRIX, "--goal-profile", "urban_v2"])
    with pytest.raises(SystemExit):
        episode_worker.build_parser().parse_args(
            ["--root", "r", *MATRIX, "--output", "o", "--goal-profile", "urban_v2"])


def test_goal_profile_flag_is_matrix_only():
    args = execution.build_parser().parse_args(
        ["--scene", "s", "--planner", "expert", "--goal-profile", "highway_v1"])
    with pytest.raises(ValueError, match="requires an --ego/--traffic"):
        execution.normalize_protocol(args)


@pytest.fixture
def matrix(monkeypatch, tmp_path):
    scene = tmp_path / "scene"
    scene.mkdir()
    destination = tmp_path / "matrix-run"
    calls = []

    def create_run(_label):
        destination.mkdir()
        return destination

    monkeypatch.setattr(execution, "scene_root", lambda _: scene)
    monkeypatch.setattr(execution, "new_run", create_run)
    monkeypatch.setattr(execution, "reference", lambda _: {"root": "project", "path": "scene"})
    monkeypatch.setattr(matrix_inputs, "preflight_inputs", lambda *a, **k: ({}, None))
    monkeypatch.setattr(execution, "resolve_reference", lambda _: scene)
    monkeypatch.setattr(execution, "_matrix_evidence", lambda *_: {"verified_fixture": True})
    monkeypatch.setattr(execution.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(returncode=0))

    def run(*options, row_profile=None):
        if row_profile is None and "--manifest" not in options:
            options = ("--scene", str(scene), *options)
        else:
            row = {"name": "scene", "root": str(scene), "binary_sha256": "hash"}
            if row_profile is not None:
                row["goal_profile"] = row_profile
            monkeypatch.setattr(execution, "read_manifest", lambda _: [row])
            options = ("--manifest", str(tmp_path / "manifest.json"), *options)
        execution.main(list(options))
        record = json.loads((destination / "run.json").read_text())
        return calls[-1], record

    run.calls = calls
    run.destination = destination
    return run


def run_worker(command, tmp_path):
    """Run the worker in-process on a command built by `geotransfer run`."""
    args = command[3:]
    output = tmp_path / "out" / "trace.json"
    output.parent.mkdir(exist_ok=True)
    args[args.index("--output") + 1] = str(output)
    args[args.index("--root") + 1] = str(tmp_path)
    episode_worker.main(args)
    return output.parent


@pytest.fixture
def worker(monkeypatch, tmp_path, fake_drive):
    (tmp_path / "scene.bin").write_bytes(b"binary")
    monkeypatch.setattr(episode_worker, "ensure_bench", lambda: None)
    monkeypatch.setattr(episode_worker, "binary_path", lambda root: tmp_path / "scene.bin")
    monkeypatch.setattr(episode_worker, "load_binary", lambda root: {"sdc_track_index": 0})
    monkeypatch.setattr(episode_worker, "reference", lambda root: {"root": "project", "path": "scene"})
    monkeypatch.setattr(episode_worker, "run_episode", lambda *a, **k: {"scene": None})
    monkeypatch.setattr(run_trace, "run_provenance", lambda *a, **k: {})


def test_default_run_is_unchanged_and_writes_urban_sidecar(matrix, worker, tmp_path, fake_drive):
    command, record = matrix(*MATRIX)
    assert "--goal-profile" not in command
    assert "goal_profile" not in json.dumps(record)
    folder = run_worker(command, tmp_path)
    assert {k: fake_drive.instances[-1].options[k] for k in URBAN} == URBAN
    assert json.loads((folder / "goal_profile.json").read_text()) == {
        "goal_profile": "urban_v1", **URBAN}
    assert not (folder / "evaluation_capture.json").exists()


def test_cli_flag_reaches_drive_and_sidecar(matrix, worker, tmp_path, fake_drive):
    command, record = matrix(*MATRIX, "--goal-profile", "highway_v1")
    assert command[command.index("--goal-profile") + 1] == "highway_v1"
    assert record["results"][0]["goal_profile"] == "highway_v1"
    folder = run_worker(command, tmp_path)
    assert {k: fake_drive.instances[-1].options[k] for k in HIGHWAY} == HIGHWAY
    assert json.loads((folder / "goal_profile.json").read_text()) == {
        "goal_profile": "highway_v1", **HIGHWAY}


def test_manifest_row_field_reaches_drive_and_sidecar(matrix, worker, tmp_path, fake_drive):
    command, record = matrix(*MATRIX, row_profile="highway_v1")
    assert record["results"][0]["goal_profile"] == "highway_v1"
    folder = run_worker(command, tmp_path)
    assert fake_drive.instances[-1].options["goal_speed"] == 100.0
    assert json.loads((folder / "goal_profile.json").read_text())["goal_profile"] == "highway_v1"


def test_flag_and_row_that_agree_are_accepted(matrix):
    command, _ = matrix(*MATRIX, "--goal-profile", "highway_v1", row_profile="highway_v1")
    assert command[command.index("--goal-profile") + 1] == "highway_v1"


@pytest.mark.parametrize("flag,row", [("highway_v1", "urban_v1"), ("urban_v1", "highway_v1")])
def test_disagreeing_flag_and_row_fail_before_any_run(matrix, flag, row):
    with pytest.raises(SystemExit):
        matrix(*MATRIX, "--goal-profile", flag, row_profile=row)
    assert not matrix.calls
    assert not matrix.destination.exists()


def test_unknown_manifest_profile_fails_before_any_run(matrix):
    with pytest.raises(SystemExit):
        matrix(*MATRIX, row_profile="urban_v9")
    assert not matrix.calls
    assert not matrix.destination.exists()


def test_manifest_profile_is_rejected_for_legacy_selection(monkeypatch, tmp_path):
    row = {"name": "scene", "root": str(tmp_path), "goal_profile": "highway_v1"}
    monkeypatch.setattr(execution, "read_manifest", lambda _: [row])
    with pytest.raises(SystemExit):
        execution.main(["--manifest", str(tmp_path / "m.json"), "--planner", "expert"])
