from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from rasterio.transform import Affine, xy
from scipy.ndimage import maximum_filter
from scipy import ndimage
from scipy.spatial import KDTree


@dataclass
class DetectedTree:
    row: int
    col: int
    x: float
    y: float
    height_m: float


def _window_pixels(window_m: float, transform: Affine) -> tuple[int, int]:
    px_w = max(1, int(round(window_m / abs(transform.a))))
    px_h = max(1, int(round(window_m / abs(transform.e))))

    if px_w % 2 == 0:
        px_w += 1
    if px_h % 2 == 0:
        px_h += 1

    return px_h, px_w


def _extract_peak_pixels(ndsm: np.ndarray, canopy_mask: np.ndarray, window_size: tuple[int, int]) -> list[tuple[int, int, float]]:
    local_max = maximum_filter(ndsm, size=window_size, mode="nearest")
    peaks = canopy_mask & np.isfinite(ndsm) & (ndsm == local_max)

    labeled, total_raw = ndimage.label(peaks)
    total = int(total_raw)
    candidates: list[tuple[int, int, float]] = []

    for idx in range(1, total + 1):
        rows, cols = np.where(labeled == idx)
        if rows.size == 0:
            continue

        values = ndsm[rows, cols]
        best = int(np.argmax(values))
        r = int(rows[best])
        c = int(cols[best])
        candidates.append((r, c, float(ndsm[r, c])))

    return candidates


def _deduplicate_by_radius(
    candidates: list[tuple[int, int, float]],
    transform: Affine,
    dedup_radius_m: float,
) -> list[DetectedTree]:
    if not candidates:
        return []

    sorted_candidates = sorted(candidates, key=lambda item: item[2], reverse=True)
    rows = [r for r, _, _ in sorted_candidates]
    cols = [c for _, c, _ in sorted_candidates]
    xs, ys = xy(transform, rows, cols, offset="center")
    coords = np.column_stack([xs, ys])

    tree = KDTree(coords)
    removed = np.zeros(len(sorted_candidates), dtype=bool)
    kept: list[DetectedTree] = []

    for i, (row, col, height_m) in enumerate(sorted_candidates):
        if removed[i]:
            continue
        kept.append(
            DetectedTree(
                row=row,
                col=col,
                x=float(xs[i]),
                y=float(ys[i]),
                height_m=float(height_m),
            )
        )
        neighbors = tree.query_ball_point(coords[i], r=dedup_radius_m)
        removed[neighbors] = True
        removed[i] = True

    return kept


def detect_tree_centroids(
    ndsm: np.ndarray,
    canopy_mask: np.ndarray,
    transform: Affine,
    local_max_window_m: float,
    dedup_radius_m: float,
) -> list[DetectedTree]:
    window = _window_pixels(local_max_window_m, transform)
    candidates = _extract_peak_pixels(ndsm, canopy_mask, window)
    return _deduplicate_by_radius(candidates, transform, dedup_radius_m)


def deduplicate_detected_trees(trees: list[DetectedTree], dedup_radius_m: float) -> list[DetectedTree]:
    if not trees:
        return []

    sorted_trees = sorted(trees, key=lambda t: t.height_m, reverse=True)
    coords = np.array([[t.x, t.y] for t in sorted_trees], dtype=float)
    kd = KDTree(coords)
    removed = np.zeros(len(sorted_trees), dtype=bool)
    kept: list[DetectedTree] = []

    for i, tree in enumerate(sorted_trees):
        if removed[i]:
            continue
        kept.append(tree)
        neighbors = kd.query_ball_point(coords[i], r=dedup_radius_m)
        removed[neighbors] = True
        removed[i] = True

    return kept
