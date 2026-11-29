"""Pure, source-only provenance and independence helpers for LevelX tasks.

Dataset-specific discovery should supply measured phases and full source
context. These functions do not inspect planner outcomes or source geometry.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence


def _canonical_bytes(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def canonical_sha256(value) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def source_window_identity_sha256(identity: Mapping) -> str:
    """Hash stable identity fields without depending on mapping insertion order."""
    required = (
        "dataset", "version", "site", "recording", "ego_track_id", "family",
        "first_frame", "last_frame",
    )
    missing = [key for key in required if key not in identity]
    if missing:
        raise ValueError(f"source window identity missing fields: {missing}")
    canonical = {
        "dataset": str(identity["dataset"]),
        "version": str(identity["version"]),
        "site": int(identity["site"]),
        "recording": int(identity["recording"]),
        "ego_track_id": int(identity["ego_track_id"]),
        "family": str(identity["family"]),
        "first_frame": int(identity["first_frame"]),
        "last_frame": int(identity["last_frame"]),
    }
    if canonical["first_frame"] > canonical["last_frame"]:
        raise ValueError("source window start must not exceed end")
    return canonical_sha256(canonical)


def source_window_rows_sha256(identity: Mapping, raw_rows: Sequence[Mapping]) -> str:
    """Bind identity and exact raw source-row text in stable field order."""
    identity_fields = {
        "dataset": str(identity["dataset"]), "version": str(identity["version"]),
        "site": int(identity["site"]), "recording": int(identity["recording"]),
        "ego_track_id": int(identity["ego_track_id"]), "family": str(identity["family"]),
        "first_frame": int(identity["first_frame"]), "last_frame": int(identity["last_frame"]),
    }
    normalized_rows = [
        {str(key): str(value) for key, value in sorted(row.items(), key=lambda item: str(item[0]))}
        for row in raw_rows
    ]
    return canonical_sha256({"identity": identity_fields, "raw_rows": normalized_rows})


def source_mask_sha256(mask: Iterable[object]) -> str:
    """Hash a binary temporal mask as one byte per sample."""
    values = list(mask)
    if any(value not in (0, 1, False, True) for value in values):
        raise ValueError("source mask must contain only boolean or binary values")
    return hashlib.sha256(bytes(int(bool(value)) for value in values)).hexdigest()


def full_source_context_ids(context_rows: Iterable[Mapping], *,
                            designated_track_ids: Iterable[int] = (),
                            stricter_track_ids: Iterable[int] = ()) -> list[int]:
    """Union every source-helper moving track with named actors, without caps."""
    ids = {int(row["track_id"]) for row in context_rows if bool(row.get("moving"))}
    ids.update(map(int, designated_track_ids))
    ids.update(map(int, stricter_track_ids))
    return sorted(ids)


def independence_conflicts(candidate: Mapping, retained: Iterable[Mapping],
                           minimum_gap_frames: int = 250) -> list[dict]:
    """Report inclusive-window gap and full moving-track conflicts per recording."""
    if minimum_gap_frames < 0:
        raise ValueError("minimum_gap_frames must be nonnegative")
    c_first, c_last = int(candidate["first_frame"]), int(candidate["last_frame"])
    if c_first > c_last:
        raise ValueError("source window start must not exceed end")
    c_identity = source_window_identity_sha256(candidate)
    c_tracks = set(map(int, candidate.get("full_source_context_track_ids", ())))
    c_tracks.add(int(candidate["ego_track_id"]))
    conflicts = []
    for prior in retained:
        if (str(prior["dataset"]) != str(candidate["dataset"])
                or str(prior["version"]) != str(candidate["version"])
                or int(prior["recording"]) != int(candidate["recording"])):
            continue
        p_first, p_last = int(prior["first_frame"]), int(prior["last_frame"])
        if p_first > p_last:
            raise ValueError("retained source window start must not exceed end")
        overlap = c_first <= p_last and p_first <= c_last
        if overlap:
            gap = 0
        elif c_first > p_last:
            gap = c_first - p_last
        else:
            gap = p_first - c_last
        p_tracks = set(map(int, prior.get("full_source_context_track_ids", ())))
        p_tracks.add(int(prior["ego_track_id"]))
        shared = sorted(c_tracks & p_tracks)
        if overlap or gap < minimum_gap_frames or shared:
            conflicts.append({
                "prior_identity_sha256": source_window_identity_sha256(prior),
                "gap_frames": gap,
                "inclusive_window_overlap": overlap,
                "time_gap_conflict": overlap or gap < minimum_gap_frames,
                "shared_full_source_context_track_ids": shared,
            })
    return sorted(conflicts, key=lambda row: row["prior_identity_sha256"])


def candidate_score_tuple(candidate: Mapping) -> tuple[float, ...]:
    """Return the preregistered descending family-quality score tuple."""
    score = candidate.get("selection_score", {})
    fields = ("phase_valid_fraction", "map_support_fraction", "evidence_fraction",
              "event_strength")
    values = tuple(float(score.get(field, 0.0)) for field in fields)
    if any(not math.isfinite(value) for value in values):
        raise ValueError("candidate score values must be finite")
    return values


def stable_candidate_sort_key(candidate: Mapping) -> tuple:
    """Best evidence first, then canonical source identity and row hash."""
    score = candidate_score_tuple(candidate)
    identity_sha = str(candidate.get("identity_sha256") or source_window_identity_sha256(candidate))
    raw_sha = str(candidate.get("raw_window_sha256", ""))
    return (
        *(-value for value in score),
        int(candidate["site"]), int(candidate["recording"]),
        int(candidate["ego_track_id"]), int(candidate["first_frame"]),
        identity_sha, raw_sha,
    )


def _selectable(candidate, selected, counts, *, max_per_site, max_per_recording,
                minimum_gap_frames):
    if counts["site"][int(candidate["site"])] >= max_per_site:
        return False
    if counts["recording"][int(candidate["recording"])] >= max_per_recording:
        return False
    return not independence_conflicts(candidate, selected, minimum_gap_frames)


def select_batched_cohort(candidates: Sequence[Mapping], *, batch_quotas: Mapping[str, int],
                          quota_order: Sequence[str], fallback_order: Sequence[str],
                          max_per_site: int = 4, max_per_recording: int = 2,
                          minimum_gap_frames: int = 250, batch_names: Sequence[str] = ("B1", "B2")) -> dict:
    """Select deterministic batches without outcome-dependent replacement.

    `batch_quotas` is a per-batch target. Remaining slots in each batch are
    filled only from the explicit `fallback_order`; unsupported source supply
    remains an exact shortfall. The caller owns family-specific scores.
    """
    if max_per_site < 1 or max_per_recording < 1:
        raise ValueError("site and recording caps must be positive")
    if not batch_names or len(set(batch_names)) != len(batch_names):
        raise ValueError("batch names must be a nonempty unique sequence")
    if set(batch_quotas) - set(quota_order) or set(batch_quotas) - set(fallback_order):
        raise ValueError("all quota families must occur in quota and fallback order")
    if any(int(quota) < 0 for quota in batch_quotas.values()):
        raise ValueError("batch quotas must be nonnegative")
    families = set(batch_quotas)
    pools = {family: [] for family in families}
    seen_ids = set()
    for row in candidates:
        family = str(row["family"])
        if family not in families:
            raise ValueError(f"candidate family lacks a preregistered quota: {family}")
        identity = str(row.get("identity_sha256") or source_window_identity_sha256(row))
        if identity in seen_ids:
            raise ValueError(f"duplicate source candidate identity: {identity}")
        seen_ids.add(identity)
        copied = dict(row)
        copied["identity_sha256"] = identity
        copied["full_source_context_track_ids"] = sorted(set(
            map(int, row.get("full_source_context_track_ids", ()))
        ))
        pools[family].append(copied)
    for family in pools:
        pools[family].sort(key=stable_candidate_sort_key)

    selected = []
    batch_rows = []
    shortfalls = []
    counts = {"site": Counter(), "recording": Counter()}
    selected_ids = set()
    target_per_batch = sum(map(int, batch_quotas.values()))

    def eligible(family):
        return [row for row in pools[family]
                if row["identity_sha256"] not in selected_ids
                and _selectable(row, selected, counts,
                                max_per_site=max_per_site,
                                max_per_recording=max_per_recording,
                                minimum_gap_frames=minimum_gap_frames)]

    def diversity_key(row):
        return (counts["site"][int(row["site"])],
                counts["recording"][int(row["recording"])],
                *stable_candidate_sort_key(row))

    def take(row, batch, family, reason):
        item = dict(row)
        item["batch"] = batch
        item["selection_reason"] = reason
        selected.append(item)
        batch_rows.append(item)
        selected_ids.add(row["identity_sha256"])
        counts["site"][int(row["site"])] += 1
        counts["recording"][int(row["recording"])] += 1

    for batch_index, batch in enumerate(batch_names):
        batch_rows = []
        for family in quota_order:
            need = int(batch_quotas.get(family, 0))
            for slot in range(need):
                options = eligible(family)
                if not options:
                    break
                take(min(options, key=diversity_key), batch, family, "family_quota")

        # Fill only the declared batch target; preserve next-batch family quota
        # candidates when the current batch has another source-supported family.
        while len(batch_rows) < target_per_batch:
            replacement = None
            for family in fallback_order:
                options = eligible(family)
                if not options:
                    continue
                if batch_index + 1 < len(batch_names):
                    future_need = int(batch_quotas.get(family, 0))
                    if len(options) <= future_need:
                        continue
                replacement = min(options, key=diversity_key)
                take(replacement, batch, family, "source_shortfall_fallback")
                break
            if replacement is None:
                shortfalls.append({"batch": batch, "family": None,
                                   "remaining_quota": target_per_batch - len(batch_rows),
                                   "reason": "source candidate supply exhausted under frozen constraints"})
                break

        batch_family_counts = Counter(row["family"] for row in batch_rows)
        for family in quota_order:
            remaining_quota = int(batch_quotas.get(family, 0)) - batch_family_counts[family]
            if remaining_quota > 0:
                shortfalls.append({"batch": batch, "family": family,
                                   "remaining_quota": remaining_quota,
                                   "reason": "family quota not met after the declared fallback pass"})

    all_primaries = selected
    reserve_candidates = [row for family in fallback_order for row in pools[family]
                          if row["identity_sha256"] not in selected_ids]
    reserve_candidates.sort(key=lambda row: (
        list(fallback_order).index(row["family"]), *stable_candidate_sort_key(row)
    ))
    reserves = []
    for index, row in enumerate(reserve_candidates, 1):
        reserves.append({
            **row,
            "reserve_order": index,
            "independence_conflicts_with_primary": independence_conflicts(
                row, all_primaries, minimum_gap_frames
            ),
            "replacement_authorized": False,
        })

    independence_rows = []
    for left_index, left in enumerate(all_primaries):
        for right in all_primaries[left_index + 1:]:
            conflicts = independence_conflicts(right, [left], minimum_gap_frames)
            independence_rows.append({
                "left_identity_sha256": left["identity_sha256"],
                "right_identity_sha256": right["identity_sha256"],
                "same_recording": (left["dataset"] == right["dataset"]
                                   and left["version"] == right["version"]
                                   and int(left["recording"]) == int(right["recording"])),
                "conflicts": conflicts,
            })
    return {
        "primaries": all_primaries,
        "reserves": reserves,
        "batch_shortfalls": shortfalls,
        "batch_counts": {batch: sum(row["batch"] == batch for row in all_primaries)
                         for batch in batch_names},
        "site_counts": dict(sorted((int(key), value) for key, value in counts["site"].items())),
        "recording_counts": dict(sorted((int(key), value) for key, value in counts["recording"].items())),
        "independence_pairs": independence_rows,
        "independence_pass": all(not row["conflicts"] for row in independence_rows),
        "primary_target": target_per_batch * len(batch_names),
    }
