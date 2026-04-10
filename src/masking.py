from __future__ import annotations

import numpy as np


def build_population_mask(ndsm: np.ndarray, valid_mask: np.ndarray, min_height_gte: float) -> np.ndarray:
    if ndsm.shape != valid_mask.shape:
        raise ValueError("nDSM and valid_mask must have identical shapes.")
    return valid_mask & (ndsm >= min_height_gte)
