from __future__ import annotations

from pathlib import Path
import pandas as pd
from rasterio.crs import CRS
from rasterio.warp import transform

from .classify import ClassifiedTree


def _to_lon_lat(trees: list[ClassifiedTree], source_crs: CRS, output_epsg: int) -> tuple[list[float], list[float]]:
    xs = [tree.x for tree in trees]
    ys = [tree.y for tree in trees]
    transformed = transform(source_crs, CRS.from_epsg(output_epsg), xs, ys)
    longitudes = list(transformed[0])  # type: ignore[index]
    latitudes = list(transformed[1])  # type: ignore[index]
    return longitudes, latitudes


def export_csv(
    trees: list[ClassifiedTree],
    source_crs: CRS,
    output_path: str | Path,
    output_epsg: int = 4326,
) -> pd.DataFrame:
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not trees:
        df = pd.DataFrame.from_records(
            [],
            columns=[
                "Tree_ID",
                "Longitude",
                "Latitude",
                "Height_m",
                "NDRE_Value",
                "Classification",
                "Health_Status",
                "Action",
                "Block_Name",
            ],
        )
        df.to_csv(out_path, index=False)
        return df

    longitudes, latitudes = _to_lon_lat(trees, source_crs, output_epsg)

    records = []
    for tree, lon, lat in zip(trees, longitudes, latitudes):
        records.append(
            {
                "Tree_ID": tree.tree_id,
                "Longitude": round(float(lon), 8),
                "Latitude": round(float(lat), 8),
                "Height_m": round(float(tree.height_m), 2),
                "NDRE_Value": round(float(tree.ndre_value), 3),
                "Classification": tree.classification,
                "Health_Status": tree.health_status,
                "Action": tree.action,
                "Block_Name": tree.block_name,
            }
        )

    df = pd.DataFrame.from_records(records)
    df.to_csv(out_path, index=False)
    return df
