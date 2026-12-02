"""v2 cluster (recording-level) bootstrap statistics."""

from __future__ import annotations

from typing import Sequence

import numpy as np

_STATISTICS = {"mean": np.mean, "median": np.median}


def cluster_bootstrap(values: Sequence[float], clusters: Sequence, B: int = 2000,
                      seed: int = 20261202, statistic: str = "mean") -> dict:
    """Percentile cluster bootstrap of ``statistic`` over ``values``.

    ``clusters[i]`` is the cluster (recording) of ``values[i]``. Each of the ``B``
    replicates draws K cluster indices with replacement, K being the number of
    distinct clusters (``rng.integers(0, K, size=(B, K))`` from
    ``numpy.random.default_rng(seed)``, clusters taken in sorted order), pools all
    values of the drawn clusters (a cluster drawn twice counts twice), and
    computes the statistic. The interval is the 2.5th and 97.5th percentile of
    the B replicates with ``numpy.percentile`` (default linear interpolation).
    ``estimate`` is the statistic of the original sample; for 0/1 pass indicators
    with ``statistic="mean"`` it is the pass rate.
    """
    if statistic not in _STATISTICS:
        raise ValueError(f"statistic must be one of {sorted(_STATISTICS)}, got {statistic!r}")
    if len(values) != len(clusters):
        raise ValueError("values and clusters must have the same length")
    if len(values) == 0:
        raise ValueError("values is empty")
    x = np.asarray(values, dtype=float)
    if not np.all(np.isfinite(x)):
        raise ValueError("values must be finite")
    try:
        labels = sorted(set(clusters))
    except TypeError:
        labels = sorted(set(clusters), key=repr)
    position = {label: k for k, label in enumerate(labels)}
    index = np.array([position[c] for c in clusters])
    K = len(labels)
    draws = np.random.default_rng(seed).integers(0, K, size=(B, K))
    if statistic == "mean":
        sums = np.bincount(index, weights=x, minlength=K)
        counts = np.bincount(index, minlength=K).astype(float)
        replicates = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
        estimate = sums.sum() / counts.sum()
    else:
        estimate = np.median(x)
        groups = [x[index == k] for k in range(K)]
        fn = _STATISTICS[statistic]
        replicates = np.array([fn(np.concatenate([groups[k] for k in row])) for row in draws])
    low, high = np.percentile(replicates, [2.5, 97.5])
    return {
        "estimate": float(estimate),
        "ci_low": float(low), "ci_high": float(high),
        "B": int(B), "seed": int(seed), "n": int(len(x)), "n_clusters": int(K),
    }
