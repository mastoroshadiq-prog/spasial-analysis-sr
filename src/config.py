from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any


@dataclass
class PipelineConfig:
    class_a_tm_min_h_gt: float = 4.5
    tbm_min_h_gte: float = 2.5
    tbm_max_h_lte: float = 4.5
    kenthosan_min_h_gte: float = 1.5
    kenthosan_max_h_lte: float = 2.5
    class_c_noise_h_lt: float = 1.5
    ndre_tm_suspect_lte: float = 0.38
    ndre_tbm_healthy_gt: float = 0.30
    local_max_window_m: float = 5.0
    dedup_radius_m: float = 6.0
    tbm_context_radius_m: float = 12.0
    tbm_context_tm_ratio_for_kenthosan: float = 0.60
    apply_ndsm_median_filter: bool = True
    ndsm_median_size_px: int = 3
    max_height_plausible_m: float = 20.0
    enable_tiled_detection: bool = True
    tile_size_px: int = 4096
    tile_overlap_m: float = 8.0
    num_workers: int = 0
    block_name: str = "AME II"
    dsm_band: int = 1
    dtm_band: int = 1
    ndre_band: int = 1
    action_tm_suspect: str = "Circle_5m"
    action_tm_healthy: str = "None"
    action_tbm_abnormal: str = "Field_Verification"
    action_tbm_healthy: str = "None"
    output_crs_epsg: int = 4326

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PipelineConfig":
        allowed = {field.name for field in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in data.items() if k in allowed}
        return cls(**filtered)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: str | Path | None) -> PipelineConfig:
    if path is None:
        return PipelineConfig()

    cfg_path = Path(path)
    raw = cfg_path.read_text(encoding="utf-8")

    if cfg_path.suffix.lower() in {".json"}:
        data = json.loads(raw)
    elif cfg_path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("PyYAML is required to load YAML config files.") from exc
        data = yaml.safe_load(raw)
    else:
        raise ValueError(f"Unsupported config format: {cfg_path.suffix}")

    if not isinstance(data, dict):
        raise ValueError("Config file must contain a JSON/YAML object.")

    return PipelineConfig.from_dict(data)
