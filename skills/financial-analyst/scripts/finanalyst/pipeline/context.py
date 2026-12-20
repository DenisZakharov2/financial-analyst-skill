"""Типизированные контекст и результат стадий конвейера.

Заменяют loose dicts в `_Pipeline` на строгие dataclasses для лучшей
типизации, IDE-поддержки и документации контракта между стадиями.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

@dataclass
class StageContext:
    """Контекст, передаваемый в каждую стадию конвейера.

    Attributes:
        tables: Загруженные таблицы (portfolio, funnel_events, finance, clients, products, ...).
        config: Объединённый конфиг (YAML + CLI), см. `PipelineConfig`.
        out_dir: Корневой каталог выходных артефактов (reports/).
        charts_dir: Каталог для графиков (reports/charts/).
        warnings: Накопленные предупреждения (добавляются стадиями через StageResult.warnings).
        assumptions: Накопленные допущения/предпосылки.
        audit: Опциональный аудит-логгер (если включён), для логирования stage_start/stage_end.
        metrics_payload: Накопитель для итогового metrics.json (инициализируется после quality).
        quality: Отчёт контроля качества (заполняется после стадии quality).
        headline: Ключевые показатели для отчёта.
        charts: Словарь графиков {name: Path}.
        sections: Список секций для отчёта (name, DataFrame, assumption).
    """

    tables: dict[str, pd.DataFrame]
    config: Any  # PipelineConfig — избегаем циклического импорта
    out_dir: Path
    charts_dir: Path
    warnings: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    audit: Any = None
    metrics_payload: dict = field(default_factory=dict)
    quality: Any = None
    headline: list[dict] = field(default_factory=list)
    charts: dict[str, Path] = field(default_factory=dict)
    sections: list[tuple[str, pd.DataFrame, str]] = field(default_factory=list)


@dataclass
class StageResult:
    """Результат выполнения одной стадии.

    Все стадии нового протокола должны возвращать этот объект.
    Оркестратор собирает результаты и мержит warnings/headline/charts в контекст.

    Attributes:
        name: Имя стадии (должно совпадать с ключом в STAGES).
        data: Произвольные данные стадии (будут положены в metrics_payload["sections"][name]).
        headline: Список ключевых показателей для секции "Ключевые показатели".
        charts: Пути к созданным графикам (будут добавлены в p.charts).
        warnings: Предупреждения данной стадии (добавляются в контекст).
    """

    name: str
    data: dict | pd.DataFrame | None = None
    headline: list[dict] = field(default_factory=list)
    charts: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
