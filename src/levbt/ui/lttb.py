"""Downsample an equity series, keeping each bucket's min and max."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def downsample_envelope(
    ts: NDArray[np.float64],
    values: NDArray[np.float64],
    max_points: int = 2000,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Return ≤ max_points, always including first/last and per-bucket min/max."""
    n = int(ts.shape[0])
    if n <= max_points:
        return ts.copy(), values.copy()
    # Two points (min, max) per interior bucket plus endpoints.
    n_buckets = max((max_points - 2) // 2, 1)
    interior = n - 2
    bucket = max(interior // n_buckets, 1)
    keep: list[int] = [0]
    start = 1
    for _ in range(n_buckets):
        end = min(start + bucket, n - 1)
        if start >= end:
            break
        sl = values[start:end]
        keep.append(start + int(sl.argmin()))
        keep.append(start + int(sl.argmax()))
        start = end
    keep.append(n - 1)
    idx = np.unique(np.asarray(keep, dtype=np.int64))
    if idx.shape[0] > max_points:
        idx = idx[:max_points]
        idx[-1] = n - 1
        idx = np.unique(idx)
    return ts[idx], values[idx]
