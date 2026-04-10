from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time
from typing import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.spatial import KDTree

from .classify import classify_trees
from .config import PipelineConfig, load_config
from .detect import DetectedTree, deduplicate_detected_trees, detect_tree_centroids
from .export import export_csv
from .io_geo import align_to_reference, read_single_band, strict_valid_mask
from .masking import build_population_mask
from .preprocess import compute_ndsm, smooth_ndsm_median


def _coerce_value(raw: str, current: object) -> object:
    if isinstance(current, bool):
        lowered = raw.strip().lower()
        if lowered in {"1", "true", "yes", "y", "on"}:
            return True
        if lowered in {"0", "false", "no", "n", "off"}:
            return False
        raise ValueError(f"Cannot parse boolean value: {raw}")
    if isinstance(current, int) and not isinstance(current, bool):
        return int(raw)
    if isinstance(current, float):
        return float(raw)
    return raw


def apply_overrides(config: PipelineConfig, overrides: list[str]) -> PipelineConfig:
    if not overrides:
        return config

    allowed = set(config.to_dict().keys())
    for item in overrides:
        if "=" not in item:
            raise ValueError(f"Invalid override '{item}'. Use key=value format.")
        key, value = item.split("=", 1)
        key = key.strip()
        if key not in allowed:
            raise ValueError(f"Unknown config key '{key}'.")
        current = getattr(config, key)
        coerced = _coerce_value(value, current)
        setattr(config, key, coerced)
    return config


def _meters_to_pixels(transform, meters: float) -> int:
    px = max(abs(float(transform.a)), abs(float(transform.e)))
    if px <= 0:
        return 1
    return max(1, int(round(meters / px)))


def _iter_core_windows(height: int, width: int, tile_size_px: int):
    for row_off in range(0, height, tile_size_px):
        h = min(tile_size_px, height - row_off)
        for col_off in range(0, width, tile_size_px):
            w = min(tile_size_px, width - col_off)
            yield row_off, col_off, h, w


def _detect_centroids_tiled(
    ndsm: np.ndarray,
    population_mask: np.ndarray,
    transform,
    local_max_window_m: float,
    dedup_radius_m: float,
    tile_size_px: int,
    tile_overlap_m: float,
    num_workers: int,
) -> list[DetectedTree]:
    height, width = ndsm.shape
    overlap_px = _meters_to_pixels(transform, tile_overlap_m)
    tasks = list(_iter_core_windows(height, width, tile_size_px))

    def process_tile(task):
        core_row, core_col, core_h, core_w = task
        exp_row0 = max(0, core_row - overlap_px)
        exp_col0 = max(0, core_col - overlap_px)
        exp_row1 = min(height, core_row + core_h + overlap_px)
        exp_col1 = min(width, core_col + core_w + overlap_px)

        ndsm_tile = ndsm[exp_row0:exp_row1, exp_col0:exp_col1]
        mask_tile = population_mask[exp_row0:exp_row1, exp_col0:exp_col1]
        if not np.any(mask_tile):
            return []

        tile_transform = transform * transform.translation(exp_col0, exp_row0)
        local = detect_tree_centroids(
            ndsm=ndsm_tile,
            canopy_mask=mask_tile,
            transform=tile_transform,
            local_max_window_m=local_max_window_m,
            dedup_radius_m=dedup_radius_m,
        )

        kept: list[DetectedTree] = []
        core_row1 = core_row + core_h
        core_col1 = core_col + core_w
        for t in local:
            global_row = exp_row0 + int(t.row)
            global_col = exp_col0 + int(t.col)
            if core_row <= global_row < core_row1 and core_col <= global_col < core_col1:
                kept.append(
                    DetectedTree(
                        row=global_row,
                        col=global_col,
                        x=t.x,
                        y=t.y,
                        height_m=t.height_m,
                    )
                )
        return kept

    if num_workers <= 1:
        all_trees = []
        for task in tasks:
            all_trees.extend(process_tile(task))
    else:
        all_trees = []
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            for trees in executor.map(process_tile, tasks):
                all_trees.extend(trees)

    return deduplicate_detected_trees(all_trees, dedup_radius_m)


def run_pipeline(
    dsm_path: str | Path,
    dtm_path: str | Path,
    ndre_path: str | Path,
    output_csv: str | Path,
    config: PipelineConfig,
    dsm_band: int | None = None,
    dtm_band: int | None = None,
    ndre_band: int | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
) -> dict[str, float | int | str]:
    def emit(progress: float, message: str) -> None:
        if progress_callback is not None:
            progress_callback(progress, message)

    qa_artifact_count = 0

    start_time = time.perf_counter()
    emit(0.02, "Reading input rasters")

    dsm_band_index = int(dsm_band if dsm_band is not None else config.dsm_band)
    dtm_band_index = int(dtm_band if dtm_band is not None else config.dtm_band)
    ndre_band_index = int(ndre_band if ndre_band is not None else config.ndre_band)

    dsm = read_single_band(dsm_path, "DSM", band_index=dsm_band_index)
    dtm = read_single_band(dtm_path, "DTM", band_index=dtm_band_index)
    ndre = read_single_band(ndre_path, "NDRE", band_index=ndre_band_index)

    emit(0.15, "Aligning DTM and NDRE to DSM grid")
    dtm_aligned = align_to_reference(dsm, dtm, resampling="bilinear")
    ndre_aligned = align_to_reference(dsm, ndre, resampling="bilinear")

    emit(0.30, "Computing nDSM and population mask")
    valid_mask = strict_valid_mask(dsm, dtm_aligned, ndre_aligned)
    ndsm = compute_ndsm(dsm.array, dtm_aligned.array, valid_mask)

    if config.apply_ndsm_median_filter:
        emit(0.38, "Applying median filter for height consistency")
        ndsm = smooth_ndsm_median(ndsm, valid_mask, config.ndsm_median_size_px)

    plausible_mask = valid_mask & (ndsm <= config.max_height_plausible_m)
    qa_artifact_count = int(np.sum(valid_mask & (ndsm > config.max_height_plausible_m)))

    population_mask = build_population_mask(ndsm, plausible_mask, config.kenthosan_min_h_gte)

    emit(0.55, "Detecting tree centroids")
    workers = int(config.num_workers)
    if workers <= 0:
        cpu_total = os.cpu_count() or 8
        workers = max(1, cpu_total - 2)

    if config.enable_tiled_detection:
        centroids = _detect_centroids_tiled(
            ndsm=ndsm,
            population_mask=population_mask,
            transform=dsm.transform,
            local_max_window_m=config.local_max_window_m,
            dedup_radius_m=config.dedup_radius_m,
            tile_size_px=int(config.tile_size_px),
            tile_overlap_m=float(config.tile_overlap_m),
            num_workers=workers,
        )
        detection_mode = "tiled"
    else:
        centroids = detect_tree_centroids(
            ndsm=ndsm,
            canopy_mask=population_mask,
            transform=dsm.transform,
            local_max_window_m=config.local_max_window_m,
            dedup_radius_m=config.dedup_radius_m,
        )
        detection_mode = "full"

    emit(0.72, "Classifying TM/TBM/Kenthosan and health status")
    classified = classify_trees(
        trees=centroids,
        ndre=ndre_aligned.array,
        class_a_tm_min_h_gt=config.class_a_tm_min_h_gt,
        tbm_min_h_gte=config.tbm_min_h_gte,
        tbm_max_h_lte=config.tbm_max_h_lte,
        kenthosan_min_h_gte=config.kenthosan_min_h_gte,
        kenthosan_max_h_lte=config.kenthosan_max_h_lte,
        ndre_tm_suspect_lte=config.ndre_tm_suspect_lte,
        ndre_tbm_healthy_gt=config.ndre_tbm_healthy_gt,
        action_tm_suspect=config.action_tm_suspect,
        action_tm_healthy=config.action_tm_healthy,
        action_tbm_abnormal=config.action_tbm_abnormal,
        action_tbm_healthy=config.action_tbm_healthy,
        tbm_context_radius_m=config.tbm_context_radius_m,
        tbm_context_tm_ratio_for_kenthosan=config.tbm_context_tm_ratio_for_kenthosan,
        block_name=config.block_name,
    )

    classified = [tree for tree in classified if tree.classification != "Noise"]

    emit(0.88, "Exporting CSV results")
    df = export_csv(
        trees=classified,
        source_crs=dsm.crs,
        output_path=output_csv,
        output_epsg=config.output_crs_epsg,
    )

    elapsed = time.perf_counter() - start_time
    tm_count = int((df["Classification"] == "TM").sum()) if not df.empty else 0
    tbm_count = int((df["Classification"] == "TBM").sum()) if not df.empty else 0
    kenthosan_count = int((df["Classification"] == "Kenthosan").sum()) if not df.empty else 0
    healthy_count = int((df["Health_Status"] == "Healthy").sum()) if not df.empty else 0
    suspect_count = int((df["Health_Status"] == "Suspect").sum()) if not df.empty else 0
    abnormal_count = int((df["Health_Status"] == "Abnormal").sum()) if not df.empty else 0
    sph_tm_tbm = tm_count + tbm_count

    min_tree_distance_m = 0.0
    if len(classified) >= 2:
        arr = np.array([[t.x, t.y] for t in classified], dtype=float)
        tree = KDTree(arr)
        distances, _ = tree.query(arr, k=2)
        min_tree_distance_m = float(np.min(distances[:, 1]))

    emit(1.00, "Completed")

    return {
        "output_csv": str(output_csv),
        "dsm_band": dsm_band_index,
        "dtm_band": dtm_band_index,
        "ndre_band": ndre_band_index,
        "detection_mode": detection_mode,
        "workers": workers,
        "total_trees": int(len(df)),
        "tm_trees": tm_count,
        "tbm_trees": tbm_count,
        "kenthosan_trees": kenthosan_count,
        "healthy_trees": healthy_count,
        "suspect_trees": suspect_count,
        "abnormal_trees": abnormal_count,
        "sph_tm_tbm": sph_tm_tbm,
        "min_tree_distance_m": round(min_tree_distance_m, 3),
        "height_artifact_pixels_filtered": qa_artifact_count,
        "runtime_seconds": round(elapsed, 3),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="RDS Spatial Analysis: nDSM + NDRE tree detection and classification"
    )
    parser.add_argument("--dsm", required=True, help="Path to DSM GeoTIFF")
    parser.add_argument("--dtm", required=True, help="Path to DTM GeoTIFF")
    parser.add_argument("--ndre", required=True, help="Path to NDRE GeoTIFF")
    parser.add_argument("--out", required=True, help="Output CSV path")
    parser.add_argument("--dsm-band", type=int, default=None, help="DSM band index (1-based)")
    parser.add_argument("--dtm-band", type=int, default=None, help="DTM band index (1-based)")
    parser.add_argument("--ndre-band", type=int, default=None, help="NDRE band index (1-based)")
    parser.add_argument(
        "--config",
        required=False,
        default=None,
        help="Optional config file (.json/.yaml). If omitted, defaults from RDS are used.",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override config dynamically (can be used multiple times). Example: --set dedup_radius_m=7 --set ndre_tm_suspect_lte=0.4",
    )
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    config = load_config(args.config)
    config = apply_overrides(config, args.set)
    summary = run_pipeline(
        dsm_path=args.dsm,
        dtm_path=args.dtm,
        ndre_path=args.ndre,
        output_csv=args.out,
        config=config,
        dsm_band=args.dsm_band,
        dtm_band=args.dtm_band,
        ndre_band=args.ndre_band,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
