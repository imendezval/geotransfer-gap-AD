from geotransfer_gap.sources.levelx_task_selection import (
    full_source_context_ids,
    independence_conflicts,
    select_batched_cohort,
    source_mask_sha256,
    source_window_identity_sha256,
    source_window_rows_sha256,
    stable_candidate_sort_key,
)


def window(*, site=1, recording=10, ego=1, family="control", start=0,
           end=225, context=(), score=(1, 1, 1, 1)):
    row = {
        "dataset": "exid",
        "version": "2.1",
        "site": site,
        "recording": recording,
        "ego_track_id": ego,
        "family": family,
        "first_frame": start,
        "last_frame": end,
        "full_source_context_track_ids": list(context),
        "selection_score": {
            "phase_valid_fraction": score[0],
            "map_support_fraction": score[1],
            "evidence_fraction": score[2],
            "event_strength": score[3],
        },
    }
    row["identity_sha256"] = source_window_identity_sha256(row)
    return row


def test_window_provenance_is_canonical_and_binds_raw_rows():
    left = window()
    right = dict(reversed(list(left.items())))
    assert source_window_identity_sha256(left) == source_window_identity_sha256(right)
    raw = [{"frame": "10", "trackId": "4", "xCenter": "1.20"}]
    assert source_window_rows_sha256(left, raw) == source_window_rows_sha256(right, raw)
    assert source_window_rows_sha256(left, raw) != source_window_rows_sha256(
        left, [{"frame": "10", "trackId": "4", "xCenter": "1.21"}]
    )
    assert source_mask_sha256([0, 1, False, True]) == source_mask_sha256([False, True, 0, 1])


def test_full_source_context_unions_moving_designated_and_stricter_ids():
    rows = [
        {"track_id": 8, "moving": True},
        {"track_id": 9, "moving": False},
    ]
    assert full_source_context_ids(rows, designated_track_ids=[9], stricter_track_ids=[10]) == [8, 9, 10]


def test_independence_checks_time_gap_and_shared_full_context_tracks():
    earlier = window(start=0, end=225, context=[10, 11])
    exact_gap = window(start=475, end=700, ego=2, family="following", context=[12])
    one_frame_too_close = window(start=474, end=699, ego=3, family="following", context=[13])
    overlap = window(start=225, end=450, ego=5, family="following", context=[13])
    shared_context = window(start=900, end=1125, ego=4, family="following", context=[11])
    assert independence_conflicts(exact_gap, [earlier], 250) == []
    assert independence_conflicts(one_frame_too_close, [earlier], 250)[0]["time_gap_conflict"]
    assert independence_conflicts(overlap, [earlier], 0)[0]["inclusive_window_overlap"]
    conflicts = independence_conflicts(shared_context, [earlier], 250)
    assert conflicts[0]["shared_full_source_context_track_ids"] == [11]
    other_recording = window(recording=11, start=0, end=225, ego=5)
    assert independence_conflicts(other_recording, [earlier], 250) == []


def test_batch_selection_is_deterministic_balanced_and_never_reuses_conflicts():
    candidates = []
    for family in ("control", "following"):
        for recording in (10, 11, 12, 13):
            candidates.append(window(site=recording % 2, recording=recording,
                                     ego=recording, family=family,
                                     start=recording * 1000,
                                     end=recording * 1000 + 225,
                                     context=[recording + 100],
                                     score=(1, 1, 1, recording / 10)))
    kwargs = dict(batch_quotas={"control": 1, "following": 1},
                  quota_order=("control", "following"),
                  fallback_order=("control", "following"),
                  max_per_site=4, max_per_recording=2,
                  minimum_gap_frames=250)
    first = select_batched_cohort(candidates, **kwargs)
    second = select_batched_cohort(list(reversed(candidates)), **kwargs)
    assert [(row["batch"], row["identity_sha256"]) for row in first["primaries"]] == [
        (row["batch"], row["identity_sha256"]) for row in second["primaries"]
    ]
    assert first["batch_counts"] == {"B1": 2, "B2": 2}
    assert first["independence_pass"]
    assert len(first["independence_pairs"]) == 6
    assert all(row["replacement_authorized"] is False for row in first["reserves"])
    assert stable_candidate_sort_key(candidates[0]) == stable_candidate_sort_key(candidates[0])
