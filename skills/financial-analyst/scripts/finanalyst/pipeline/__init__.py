"""Пакет конвейера: разделение cli.py на pipeline/stages/."""

from .context import StageContext, StageResult
from .orchestrator import STAGES, run_pipeline
from .pipeline import _Pipeline
from .utils import (
    _safe_chart,
    flat_values,
    flatten_metrics,
    headline_row,
    headline_rows,
    json_ready,
    log,
    records,
    short,
)

__all__ = [
    "StageContext",
    "StageResult",
    "STAGES",
    "run_pipeline",
    "_Pipeline",
    "log",
    "json_ready",
    "flatten_metrics",
    "headline_rows",
    "flat_values",
    "records",
    "headline_row",
    "short",
    "_safe_chart",
]
