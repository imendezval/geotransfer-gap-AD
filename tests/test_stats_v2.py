import numpy as np
import pytest

from geotransfer_gap.corpus.stats_v2 import cluster_bootstrap


def test_deterministic_for_seed_and_input_order_of_rows():
    values = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1]
    clusters = ["a", "a", "b", "b", "b", "c", "c", "d", "d", "d"]
    first = cluster_bootstrap(values, clusters)
    assert first == cluster_bootstrap(values, clusters)
    assert first["B"] == 2000 and first["seed"] == 20261202 and first["n"] == 10 and first["n_clusters"] == 4
    assert set(first) == {"estimate", "ci_low", "ci_high", "B", "seed", "n", "n_clusters"}
    assert first["estimate"] == pytest.approx(0.6)
    assert first["ci_low"] <= first["estimate"] <= first["ci_high"]
    # rows in another order give the same answer (clusters are taken in sorted order)
    order = [9, 3, 0, 7, 1, 8, 2, 6, 4, 5]
    assert cluster_bootstrap([values[i] for i in order], [clusters[i] for i in order]) == first
    assert cluster_bootstrap(values, clusters, seed=1) != first


def test_one_cluster_has_zero_width_interval():
    out = cluster_bootstrap([1, 0, 1, 1], ["only"] * 4)
    assert out["n_clusters"] == 1
    assert out["estimate"] == 0.75 and out["ci_low"] == 0.75 and out["ci_high"] == 0.75


def test_two_cluster_example_by_hand():
    # Cluster A = [1, 1] (mean 1), cluster B = [0, 0] (mean 0); the sample mean is 0.5.
    # A bootstrap draw takes two clusters with replacement: AA -> 1 (p 1/4), AB or BA -> 0.5
    # (p 1/2), BB -> 0 (p 1/4). With B = 2000 replicates both 0 and 1 are far more frequent
    # than 2.5%, so the percentile interval is exactly [0, 1].
    out = cluster_bootstrap([1, 1, 0, 0], ["A", "A", "B", "B"])
    assert (out["estimate"], out["ci_low"], out["ci_high"]) == (0.5, 0.0, 1.0)


def explicit_loop(values, clusters, B, seed):
    """Independent re-implementation: rebuild every replicate by concatenating whole clusters."""
    labels = sorted(set(clusters))
    members = {c: [v for v, k in zip(values, clusters) if k == c] for c in labels}
    draws = np.random.default_rng(seed).integers(0, len(labels), size=(B, len(labels)))
    stats = []
    for row in draws:
        pooled = []
        for k in row:
            pooled.extend(members[labels[k]])
        stats.append(sum(pooled) / len(pooled))
    return sorted(stats)


def test_matches_explicit_loop_with_unequal_clusters():
    # Unequal sizes: the replicate is a ratio of pooled sums, not a mean of cluster means.
    values = [1, 1, 1, 1, 0, 1, 0, 0, 0, 1, 1, 0]
    clusters = [5, 5, 5, 5, 5, 7, 7, 3, 3, 3, 9, 9]
    B, seed = 500, 7
    stats = explicit_loop(values, clusters, B, seed)
    # numpy.percentile default (linear) at 2.5/97.5, written out by hand: position = q/100 * (B - 1)
    def linear(q):
        pos = q / 100 * (B - 1)
        lo = int(np.floor(pos))
        return stats[lo] + (pos - lo) * (stats[min(lo + 1, B - 1)] - stats[lo])
    out = cluster_bootstrap(values, clusters, B=B, seed=seed)
    assert out["ci_low"] == pytest.approx(linear(2.5), abs=1e-12)
    assert out["ci_high"] == pytest.approx(linear(97.5), abs=1e-12)
    assert out["estimate"] == pytest.approx(sum(values) / len(values))
    assert (out["B"], out["seed"], out["n"], out["n_clusters"]) == (B, seed, 12, 4)


def test_median_statistic_and_bad_input():
    out = cluster_bootstrap([1.0, 2.0, 3.0, 10.0], [1, 1, 2, 2], B=50, statistic="median")
    assert out["estimate"] == 2.5
    with pytest.raises(ValueError):
        cluster_bootstrap([1, 2], [1], B=10)
    with pytest.raises(ValueError):
        cluster_bootstrap([], [], B=10)
    with pytest.raises(ValueError):
        cluster_bootstrap([1, 2], [1, 2], statistic="max")
    with pytest.raises(ValueError):
        cluster_bootstrap([1, float("nan")], [1, 2])
