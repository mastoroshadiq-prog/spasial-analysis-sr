from __future__ import annotations

import numpy as np
from scipy.ndimage import median_filter


def compute_ndsm(dsm: np.ndarray, dtm: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    if dsm.shape != dtm.shape or dsm.shape != valid_mask.shape:
        raise ValueError("DSM, DTM, and valid_mask must have identical shapes.")

    ndsm = np.full(dsm.shape, np.nan, dtype=np.float32)
    ndsm[valid_mask] = dsm[valid_mask] - dtm[valid_mask]
    return ndsm


def smooth_ndsm_median(ndsm: np.ndarray, valid_mask: np.ndarray, size_px: int) -> np.ndarray:
    if size_px <= 1:
        return ndsm

    filtered = median_filter(np.nan_to_num(ndsm, nan=0.0), size=size_px, mode="nearest")
    out = np.full(ndsm.shape, np.nan, dtype=np.float32)
    out[valid_mask] = filtered[valid_mask].astype(np.float32, copy=False)
    return out
