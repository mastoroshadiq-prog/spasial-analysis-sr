from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import warnings

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.warp import reproject


@dataclass
class RasterLayer:
    name: str
    path: Path
    array: np.ndarray
    transform: Affine
    crs: rasterio.crs.CRS
    nodata: float | None
    width: int
    height: int
    dtype: str
    band_index: int

    @property
    def shape(self) -> tuple[int, int]:
        return self.array.shape

    @property
    def resolution(self) -> tuple[float, float]:
        return (abs(self.transform.a), abs(self.transform.e))


def read_single_band(path: str | Path, name: str, band_index: int = 1) -> RasterLayer:
    tif_path = Path(path)
    with rasterio.open(tif_path) as src:
        if band_index < 1 or band_index > src.count:
            raise ValueError(
                f"Invalid band index {band_index} for {tif_path}. Available bands: 1..{src.count}."
            )

        if src.count > 1:
            warnings.warn(
                (
                    f"{tif_path} has {src.count} bands. Using band {band_index}. "
                    "For RDS compliance, provide single-band Float32 analysis rasters."
                ),
                RuntimeWarning,
            )

        arr = src.read(band_index).astype(np.float32, copy=False)
        mask = src.read_masks(band_index) == 0
        nodata = src.nodata
        if nodata is not None:
            arr = np.where(np.isclose(arr, float(nodata)), np.nan, arr)

        arr = np.where(mask, np.nan, arr)

        dtype_name = str(src.dtypes[band_index - 1])
        if dtype_name not in {"float32", "float64"}:
            warnings.warn(
                (
                    f"{tif_path} band {band_index} dtype is {dtype_name}, expected Float32 per RDS. "
                    "Results may be invalid if this is a rendered RGB product."
                ),
                RuntimeWarning,
            )

        return RasterLayer(
            name=name,
            path=tif_path,
            array=arr,
            transform=src.transform,
            crs=src.crs,
            nodata=nodata,
            width=src.width,
            height=src.height,
            dtype=dtype_name,
            band_index=band_index,
        )


def ensure_compatible_crs(reference: RasterLayer, other: RasterLayer) -> None:
    if reference.crs != other.crs:
        raise ValueError(
            f"CRS mismatch: {reference.name}={reference.crs}, {other.name}={other.crs}. "
            "Use reprojected inputs or alignment routine first."
        )


def _to_resampling(method: str) -> Resampling:
    lookup = {
        "nearest": Resampling.nearest,
        "bilinear": Resampling.bilinear,
        "cubic": Resampling.cubic,
    }
    if method not in lookup:
        raise ValueError(f"Unsupported resampling method: {method}")
    return lookup[method]


def align_to_reference(
    reference: RasterLayer,
    source: RasterLayer,
    resampling: str = "bilinear",
) -> RasterLayer:
    """Resample source raster onto reference grid and CRS."""
    destination = np.full(reference.shape, np.nan, dtype=np.float32)
    reproject(
        source=source.array,
        destination=destination,
        src_transform=source.transform,
        src_crs=source.crs,
        src_nodata=np.nan,
        dst_transform=reference.transform,
        dst_crs=reference.crs,
        dst_nodata=np.nan,
        resampling=_to_resampling(resampling),
    )

    return RasterLayer(
        name=source.name,
        path=source.path,
        array=destination,
        transform=reference.transform,
        crs=reference.crs,
        nodata=np.nan,
        width=reference.width,
        height=reference.height,
        dtype="float32",
        band_index=source.band_index,
    )


def strict_valid_mask(*layers: RasterLayer) -> np.ndarray:
    if not layers:
        raise ValueError("At least one layer is required to build valid mask.")
    valid = np.ones(layers[0].shape, dtype=bool)
    for layer in layers:
        valid &= np.isfinite(layer.array)
    return valid
