"""Оркестратор конвейера v2: декларативный запуск стадий.

Новый протокол: каждая стадия — функция `run_<name>(ctx: StageContext) -> StageResult`.
Оркестратор прогоняет их последовательно, мержит результаты в контекст.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pandas as pd

from .context import StageContext, StageResult
from .stages.v2_adapters import (
    run_load,
    run_pii,
    run_quality,
    run_portfolio,
    run_funnel,
    run_ab_test,
    run_ab_report,
    run_segmentation,
    run_cohort,
    run_finance,
    run_macro,
    run_macro_tables,
    run_comparison,
    run_migration,
    run_vintage,
    run_credit_risk,
    run_memory_efficient,
    run_insurance,
    run_pension,
    run_metrics,
    run_regulatory,
    run_bi_export,
    run_reports,
    run_plugins,
    run_scenario,
)

# Порядок стадий важен — повторяет cli.py run()
STAGES: list[tuple[str, Callable[[StageContext], StageResult]]] = [
    ("load", run_load),
    ("pii", run_pii),
    ("quality", run_quality),
    ("plugins", run_plugins),
    ("scenario", run_scenario),
    ("portfolio", run_portfolio),
    ("funnel", run_funnel),
    ("ab_test", run_ab_test),
    ("ab_report", run_ab_report),
    ("segmentation", run_segmentation),
    ("cohort", run_cohort),
    ("finance", run_finance),
    ("macro", run_macro),
    ("macro_tables", run_macro_tables),
    ("comparison", run_comparison),
    ("migration", run_migration),
    ("vintage", run_vintage),
    ("credit_risk", run_credit_risk),
    ("memory_efficient", run_memory_efficient),
    ("insurance", run_insurance),
    ("pension", run_pension),
    ("metrics", run_metrics),
    ("regulatory", run_regulatory),
    ("bi_export", run_bi_export),
    ("reports", run_reports),
]


def run_pipeline(ctx: StageContext) -> dict[str, StageResult]:
    """Запускает все стадии последовательно, возвращает словарь результатов.

    Побочные эффекты (через ctx):
    - ctx.warnings расширяется warnings каждой стадии
    - ctx.assumptions расширяется assumptions каждой стадии (если стадия вернула их в data)
    - ctx.audit логирует stage_start / stage_end для каждой стадии
    - ctx.tables, ctx.metrics_payload, ctx.headline, ctx.charts, ctx.sections обновляются
    """
    results: dict[str, StageResult] = {}

    for name, func in STAGES:
        if ctx.audit:
            ctx.audit.log("stage_start", stage=name)

        result = func(ctx)

        # Мержим результат в контекст
        ctx.warnings.extend(result.warnings)
        if result.data is not None:
            # data может быть dict или DataFrame — нормализуем к dict для metrics_payload
            if isinstance(result.data, pd.DataFrame):
                # DataFrame кладём как records
                from .utils import records
                ctx.metrics_payload["sections"][name] = {"rows": records(result.data)}
            else:
                ctx.metrics_payload["sections"][name] = result.data

        if result.headline:
            ctx.headline.extend(result.headline)

        if result.charts:
            for chart_path in result.charts:
                ctx.charts[chart_path.stem] = chart_path

        # Синхронизируем состояние из временного _Pipeline (если адаптер его обновил)
        # Адаптеры обновляют ctx.tables и ctx.metrics_payload напрямую

        results[name] = result

        if ctx.audit:
            ctx.audit.log("stage_end", stage=name)

    return results