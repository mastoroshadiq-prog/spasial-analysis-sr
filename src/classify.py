from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import KDTree

from .detect import DetectedTree


@dataclass
class ClassifiedTree:
    tree_id: int
    x: float
    y: float
    height_m: float
    ndre_value: float
    classification: str
    health_status: str
    action: str
    block_name: str


def sample_ndre(ndre: np.ndarray, row: int, col: int) -> float:
    if row < 0 or col < 0 or row >= ndre.shape[0] or col >= ndre.shape[1]:
        return np.nan
    return float(ndre[row, col])


def classify_trees(
    trees: list[DetectedTree],
    ndre: np.ndarray,
    class_a_tm_min_h_gt: float,
    tbm_min_h_gte: float,
    tbm_max_h_lte: float,
    kenthosan_min_h_gte: float,
    kenthosan_max_h_lte: float,
    ndre_tm_suspect_lte: float,
    ndre_tbm_healthy_gt: float,
    action_tm_suspect: str,
    action_tm_healthy: str,
    action_tbm_abnormal: str,
    action_tbm_healthy: str,
    tbm_context_radius_m: float,
    tbm_context_tm_ratio_for_kenthosan: float,
    block_name: str,
) -> list[ClassifiedTree]:
    output: list[ClassifiedTree] = []

    if trees:
        coords = np.array([[t.x, t.y] for t in trees], dtype=float)
        heights = np.array([t.height_m for t in trees], dtype=float)
        kd = KDTree(coords)
    else:
        coords = np.empty((0, 2), dtype=float)
        heights = np.empty((0,), dtype=float)
        kd = None

    def classify_tbm_candidate(index: int, ndre_value: float) -> tuple[str, str, str]:
        if not np.isfinite(ndre_value):
            return "Kenthosan", "Abnormal", action_tbm_abnormal

        if ndre_value <= ndre_tbm_healthy_gt:
            return "Kenthosan", "Abnormal", action_tbm_abnormal

        if kd is None:
            return "TBM", "Healthy", action_tbm_healthy

        neighbors = kd.query_ball_point(coords[index], r=tbm_context_radius_m)
        neighbors = [n for n in neighbors if n != index]
        if not neighbors:
            return "TBM", "Healthy", action_tbm_healthy

        tm_count = int(np.sum(heights[neighbors] > class_a_tm_min_h_gt))
        tm_ratio = tm_count / len(neighbors)
        if tm_ratio >= tbm_context_tm_ratio_for_kenthosan:
            return "Kenthosan", "Abnormal", action_tbm_abnormal

        return "TBM", "Healthy", action_tbm_healthy

    for index, tree in enumerate(trees, start=1):
        ndre_value = sample_ndre(ndre, tree.row, tree.col)
        i0 = index - 1

        if tree.height_m > class_a_tm_min_h_gt:
            classification = "TM"
            if np.isfinite(ndre_value) and ndre_value <= ndre_tm_suspect_lte:
                health_status = "Suspect"
                action = action_tm_suspect
            else:
                health_status = "Healthy"
                action = action_tm_healthy
        elif tbm_min_h_gte <= tree.height_m <= tbm_max_h_lte:
            classification, health_status, action = classify_tbm_candidate(i0, ndre_value)
        elif kenthosan_min_h_gte <= tree.height_m < kenthosan_max_h_lte:
            classification = "Kenthosan"
            health_status = "Abnormal"
            action = action_tbm_abnormal
        else:
            classification = "Noise"
            health_status = "Abnormal"
            action = action_tbm_abnormal

        output.append(
            ClassifiedTree(
                tree_id=index,
                x=tree.x,
                y=tree.y,
                height_m=tree.height_m,
                ndre_value=ndre_value,
                classification=classification,
                health_status=health_status,
                action=action,
                block_name=block_name,
            )
        )

    return output
