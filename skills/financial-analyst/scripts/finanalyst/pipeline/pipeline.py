"""Общее состояние конвейера отчёта: аргументы, таблицы и накопители результата."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

from ..config import PipelineConfig
from ..core import QualityReport


@dataclass
class _Pipeline:
    """Общее состояние конвейера отчёта: аргументы, таблицы и накопители результата."""

    args: argparse.Namespace
    data_dir: Path
    out_dir: Path
    charts_dir: Path
    formats: list[str]
    config: PipelineConfig
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    pii_mode: str = "strict"
    chunksize: int | None = None
    chart_formats: list[str] = field(default_factory=lambda: ["png", "svg"])
    notes: list[str] = field(default_factory=list)
    sections: list[tuple[str, pd.DataFrame, str]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    headline: list[dict] = field(default_factory=list)
    charts: dict[str, Path] = field(default_factory=dict)
    chart_specs: dict[str, dict] = field(default_factory=dict)
    metrics_payload: dict = field(default_factory=dict)
    quality: QualityReport | None = None
    ab_result: dict | None = None
    ab_source_name: str | None = None
    ab_group_col: str = "experiment_group"
    unit: dict = field(default_factory=dict)
    audit: Any = None
    currency_check: Any = None
    currency_blocked: bool = False
