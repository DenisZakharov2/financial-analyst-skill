"""Пакет конвейера: разделение cli.py на pipeline/stages/.

Все подмодули загружаются лениво через __getattr__, чтобы импорт
finanalyst.pipeline не тащил pandas/numpy в минимальном окружении
(smoke-тест minimal install без зависимостей).
"""

from __future__ import annotations

import importlib

_lazy_names: dict[str, str] = {
    "StageContext": "finanalyst.pipeline.context",
    "StageResult": "finanalyst.pipeline.context",
    "STAGES": "finanalyst.pipeline.orchestrator",
    "run_pipeline": "finanalyst.pipeline.orchestrator",
    "_Pipeline": "finanalyst.pipeline.pipeline",
    "_safe_chart": "finanalyst.pipeline.utils",
    "flat_values": "finanalyst.pipeline.utils",
    "flatten_metrics": "finanalyst.pipeline.utils",
    "headline_row": "finanalyst.pipeline.utils",
    "headline_rows": "finanalyst.pipeline.utils",
    "json_ready": "finanalyst.pipeline.utils",
    "log": "finanalyst.pipeline.utils",
    "records": "finanalyst.pipeline.utils",
    "short": "finanalyst.pipeline.utils",
}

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
    "headline_row",
    "short",
    "_safe_chart",
]


def __getattr__(name: str):
    if name in _lazy_names:
        module = importlib.import_module(_lazy_names[name])
        value = getattr(module, name)
        globals()[name] = value  # кэшируем для следующих обращений
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
