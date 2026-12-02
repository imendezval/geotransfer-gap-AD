"""v2 scene independence (decision 2B): levels L1-L3, greedy selection, per-scene log.

A scene is a candidate row with ``scene_id``, ``dataset``, ``recording``,
``ego_track_id``, ``first_frame``, ``last_frame`` (inclusive),
``interaction_actor_ids`` (list, may be empty) and ``moving_track_ids`` (the
moving context tracks; they include the ego and actors only if the row lists
them). Scenes in different (dataset, recording) pairs never interact.

Levels, judged pairwise between two scenes of one recording (the level of a
scene is the weakest level over all its partners; ``L0`` means an L1 rule is
broken, which a greedy selection never produces):

* ``L1``: the two scenes have different ego tracks; they share no interaction
  actor; and, if their frame windows overlap, neither ego is the other's
  interaction actor (the check is symmetric).
* ``L2``: L1, and the frame windows do not overlap.
* ``L3``: L2, and the moving context tracks are disjoint (the v1 rule).

Time overlap means the inclusive frame intervals intersect.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

LEVELS = ("L0", "L1", "L2", "L3")
LOG_FIELDS = (
    "scene_id", "level", "dataset", "recording", "ego_track_id", "interaction_actor_ids",
    "overlapping_scene_ids", "shared_context_scene_ids", "shared_context_track_count",
)


@dataclass(frozen=True)
class _Scene:
    row: dict
    scene_id: str
    group: tuple
    ego: int
    first: int
    last: int
    actors: frozenset
    context: frozenset


def _prep(row: dict) -> _Scene:
    first, last = int(row["first_frame"]), int(row["last_frame"])
    if last < first:
        raise ValueError(f"scene {row['scene_id']!r}: last_frame < first_frame")
    return _Scene(
        row=row, scene_id=str(row["scene_id"]), group=(row["dataset"], row["recording"]),
        ego=int(row["ego_track_id"]), first=first, last=last,
        actors=frozenset(int(a) for a in row.get("interaction_actor_ids") or ()),
        context=frozenset(int(t) for t in row.get("moving_track_ids") or ()),
    )


def _prep_all(rows: Iterable[dict]) -> list[_Scene]:
    scenes = [_prep(r) for r in rows]
    ids = [s.scene_id for s in scenes]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate scene_id in input")
    return scenes


def _overlap(a: _Scene, b: _Scene) -> bool:
    return a.first <= b.last and b.first <= a.last


def _pair_level(a: _Scene, b: _Scene) -> str:
    """Strictest level at which the two same-recording scenes are compatible."""
    overlap = _overlap(a, b)
    if a.ego == b.ego or (a.actors & b.actors):
        return "L0"
    if overlap and (a.ego in b.actors or b.ego in a.actors):
        return "L0"
    if overlap:
        return "L1"
    if a.context & b.context:
        return "L2"
    return "L3"


def _level_among(scene: _Scene, others: Iterable[_Scene]) -> str:
    level = "L3"
    for other in others:
        if other.group == scene.group and other is not scene:
            pair = _pair_level(scene, other)
            if LEVELS.index(pair) < LEVELS.index(level):
                level = pair
    return level


def _check_level(min_level: str) -> None:
    if min_level not in LEVELS[1:]:
        raise ValueError(f"min_level must be one of L1, L2, L3, got {min_level!r}")


def select_independent(rows: Sequence[dict], min_level: str = "L1", reserved: Sequence[dict] = ()) -> list[dict]:
    """Greedy selection in the given row order.

    A row is selected when it meets ``min_level`` against every already selected
    row and every ``reserved`` row (rows that count as selected but are not
    returned, e.g. frozen earlier reservations; they are not checked among
    themselves). Returns the selected input dicts in input order.
    """
    _check_level(min_level)
    need = LEVELS.index(min_level)
    scenes = _prep_all(rows)
    by_group: dict[tuple, list[_Scene]] = defaultdict(list)
    for held in (_prep(r) for r in reserved):
        by_group[held.group].append(held)
    selected = []
    for scene in scenes:
        if all(LEVELS.index(_pair_level(scene, o)) >= need for o in by_group[scene.group]):
            by_group[scene.group].append(scene)
            selected.append(scene.row)
    return selected


def admissible(row: dict, others: Iterable[dict], min_level: str = "L1") -> bool:
    """True when ``row`` meets ``min_level`` against every row of ``others`` (other recordings are ignored)."""
    _check_level(min_level)
    scene = _prep(row)
    need = LEVELS.index(min_level)
    return all(LEVELS.index(_pair_level(scene, o)) >= need
               for o in map(_prep, others) if o.group == scene.group)


def scene_log(selected: Sequence[dict]) -> list[dict]:
    """One log dict per selected scene, in input order; ``level`` is judged against all other selected scenes."""
    scenes = _prep_all(selected)
    by_group: dict[tuple, list[_Scene]] = defaultdict(list)
    for s in scenes:
        by_group[s.group].append(s)
    log = []
    for s in scenes:
        peers = [o for o in by_group[s.group] if o is not s]
        shared_scenes = [o for o in peers if s.context & o.context]
        shared_tracks = set().union(*(s.context & o.context for o in shared_scenes)) if shared_scenes else set()
        log.append({
            "scene_id": s.scene_id,
            "level": _level_among(s, peers),
            "dataset": s.group[0],
            "recording": s.group[1],
            "ego_track_id": s.ego,
            "interaction_actor_ids": sorted(s.actors),
            "overlapping_scene_ids": sorted(o.scene_id for o in peers if _overlap(s, o)),
            "shared_context_scene_ids": sorted(o.scene_id for o in shared_scenes),
            "shared_context_track_count": len(shared_tracks),
        })
    return log


def write_scene_log(path: str | Path, log: Sequence[dict]) -> None:
    """Write the log as JSONL (sorted keys, one line per scene)."""
    with Path(path).open("w", encoding="utf-8") as stream:
        for entry in log:
            stream.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
