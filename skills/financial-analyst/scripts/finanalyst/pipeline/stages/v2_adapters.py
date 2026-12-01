"""Адаптеры v2: обёртки старых _stage_* функций под новый протокол StageContext/StageResult.

Этот модуль обеспечивает обратную совместимость: все стадии работают через
новый оркестратор, но внутренне делегируют к существующим _stage_* функциям,
которые оперируют _Pipeline. Постепенно стадии будут переписаны нативно.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from ..context import StageContext, StageResult
from ..pipeline import _Pipeline
from ..utils import _init_metrics_payload, headline_row, records
from .ab_report import _stage_ab_report
from .ab_test import _stage_ab_test
from .bi_export import _stage_bi_export
from .cohort import _stage_cohort
from .comparison import _stage_comparison
from .credit_risk import _stage_credit_risk
from .finance import _stage_finance
from .insurance import _stage_insurance
from .load import _stage_load
from .macro import _stage_macro
from .macro_tables import _stage_macro_tables
from .memory_efficient import _stage_memory_efficient
from .metrics import _stage_metrics
from .migration import _stage_migration
from .pension import _stage_pension
from .plugins import _stage_plugins
from .quality import _stage_quality
from .regulatory import _stage_regulatory
from .reports import _stage_reports
from .scenario import _stage_scenario
from .segmentation import _stage_segmentation
from .vintage import _stage_vintage


def _ctx_to_pipeline(ctx: StageContext, args: Any, data_dir: Path, charts_dir: Path, formats: list[str], chart_formats: list[str], chunksize: int | None) -> _Pipeline:
    """Строит _Pipeline из StageContext для обратной совместимости."""
    p = _Pipeline(
        args=args,
        data_dir=data_dir,
        out_dir=ctx.out_dir,
        charts_dir=charts_dir,
        formats=formats,
        config=ctx.config,
        tables=ctx.tables,
        chart_formats=chart_formats,
    )
    p.warnings = ctx.warnings
    p.assumptions = ctx.assumptions
    p.audit = ctx.audit
    p.headline = ctx.headline
    p.charts = ctx.charts
    p.sections = ctx.sections
    p.metrics_payload = ctx.metrics_payload
    p.quality = getattr(ctx, "quality", None)  # quality может быть None до стадии quality
    # НЕ вызываем _init_metrics_payload здесь — quality ещё не запущена
    # Она будет вызвана в run_quality после _stage_quality
    p.chunksize = chunksize
    return p


def _pipeline_to_result(p: _Pipeline, stage_name: str) -> StageResult:
    """Извлекает результат стадии из _Pipeline в StageResult."""
    # Данные секции
    section_data = p.metrics_payload.get("sections", {}).get(stage_name)
    data = None
    if section_data:
        data = section_data

    # Headline НЕ возвращаем — адаптеры обновляют ctx.headline напрямую
    # Графики
    charts = list(p.charts.values())

    # Предупреждения
    warnings = list(p.warnings)

    return StageResult(
        name=stage_name,
        data=data,
        headline=[],  # Пустой, так как ctx.headline обновляется адаптером напрямую
        charts=charts,
        warnings=warnings,
    )


# --- Адаптеры для каждой стадии ---

def run_load(ctx: StageContext) -> StageResult:
    # _stage_load требует args, data_dir, charts_dir, formats, chart_formats, chunksize
    # Достаём из контекста/конфига
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    if args is None:
        # Создаём минимальный Namespace из config
        from argparse import Namespace
        args = Namespace(**ctx.config.__dict__) if hasattr(ctx.config, "__dict__") else Namespace()

    # data_dir нужен — берём из конфига или из таблиц
    data_dir = getattr(ctx.config, "data_dir", None)
    if data_dir is None:
        # Попытка угадать из первой таблицы
        import tempfile
        data_dir = Path(tempfile.gettempdir())

    p = _ctx_to_pipeline(
        ctx, args, Path(data_dir), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    _stage_load(p)
    ctx.tables = p.tables
    return _pipeline_to_result(p, "load")


def run_pii(ctx: StageContext) -> StageResult:
    # PII уже обрабатывается в load, это заглушка для совместимости
    return StageResult(name="pii", warnings=[])


def run_quality(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_quality(p)
    # Инициализируем metrics_payload после quality (как в старом коде)
    _init_metrics_payload(p)
    # Копируем в контекст для использования последующими стадиями
    ctx.metrics_payload = p.metrics_payload
    ctx.quality = p.quality
    ctx.tables = p.tables
    return _pipeline_to_result(p, "quality")


def run_plugins(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_plugins(p)
    return _pipeline_to_result(p, "plugins")


def run_scenario(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_scenario(p)
    return _pipeline_to_result(p, "scenario")


def run_portfolio(ctx: StageContext) -> StageResult:
    """Нативная v2 реализация стадии portfolio (пилот)."""
    portfolio = ctx.tables.get("portfolio")
    if portfolio is None or "balance" not in portfolio.columns:
        return StageResult(name="portfolio", warnings=["Нет таблицы portfolio или колонки balance"])

    from ...metrics import portfolio_summary
    from ...visuals import chart_portfolio

    result = portfolio_summary(portfolio, ctx.tables.get("products"), ctx.tables.get("clients"))
    frame = result["rows"]

    data = {"totals": result["totals"], "rows": records(frame)}
    headline = [
        headline_row("Остаток по портфелю", result["totals"]["total_balance"] / 1e6, "млн руб.", "portfolio.balance", digits=1),
        headline_row("Счетов в портфеле", result["totals"]["accounts"], "шт.", "portfolio.account_id", digits=0),
    ]
    if result["totals"].get("par30_pct") is not None:
        headline.append(headline_row("PAR 30", result["totals"]["par30_pct"], "%", "portfolio.dpd"))

    # Обновляем ctx.headline напрямую
    ctx.headline.extend(headline)

    charts = []
    chart_path = ctx.charts_dir / "portfolio.png"
    try:
        chart = chart_portfolio(frame, chart_path, chart_formats=getattr(ctx.config, "chart_formats", ["png", "svg"]))
        if chart:
            charts.append(chart)
    except Exception as e:
        return StageResult(
            name="portfolio",
            data=data,
            headline=[],  # Пустой, ctx.headline уже обновлён
            warnings=[f"Ошибка построения графика портфеля: {e}"],
        )

    return StageResult(
        name="portfolio",
        data=data,
        headline=[],  # Пустой, ctx.headline уже обновлён
        charts=charts,
    )


def run_funnel(ctx: StageContext) -> StageResult:
    """Нативная v2 реализация стадии funnel (пилот)."""
    funnel_source = ctx.tables.get("funnel_events")
    funnel_column = "stage"
    funnel_table_name = "funnel_events"
    if funnel_source is None and ctx.tables.get("sales") is not None:
        funnel_source = ctx.tables["sales"]
        funnel_column = "funnel_stage"
        funnel_table_name = "sales"
    if funnel_source is None or funnel_column not in funnel_source.columns:
        return StageResult(name="funnel", warnings=["Нет таблицы funnel_events/sales или колонки stage/funnel_stage"])

    from ...core import period_ym
    from ...metrics import funnel_summary
    from ...seasonality_tat import funnel_tat, seasonality_summary
    from ...visuals import chart_funnel

    funnel = funnel_summary(funnel_source, funnel_column)

    data = {
        "rows": records(funnel["rows"]),
        "entities": funnel["entities"],
        "assumption": funnel["assumption"],
    }
    headline = [
        headline_row("Сквозная конверсия", funnel["rows"].iloc[-1]["from_start_pct"], "%", funnel_table_name),
        headline_row("Участников воронки", funnel["entities"], funnel["entity"], funnel_table_name, digits=0),
    ]

    charts = []
    chart_path = ctx.charts_dir / "funnel.png"
    try:
        chart = chart_funnel(funnel["rows"], chart_path, chart_formats=getattr(ctx.config, "chart_formats", ["png", "svg"]))
        if chart:
            charts.append(chart)
    except Exception as e:
        # Обновляем ctx.headline напрямую даже в случае ошибки
        ctx.headline.extend(headline)
        return StageResult(
            name="funnel",
            data=data,
            headline=[],  # Пустой, ctx.headline уже обновлён
            warnings=[f"Ошибка построения графика воронки: {e}"],
        )

    # --- Поэтапный TAT и SLA ---
    sales_for_tat = ctx.tables.get("sales") if funnel_table_name == "funnel_events" else None
    tat_result = funnel_tat(funnel_source, sales=sales_for_tat)
    if tat_result.get("available"):
        if not tat_result["by_transition"].empty:
            # Headline: медианный TAT по последнему переходу
            last_trans = tat_result["by_transition"].iloc[-1]
            headline.append(headline_row(
                f"TAT {last_trans['transition']} (медиана)", last_trans["median_p50_days"], "дней",
                "funnel_events"
            ))

    # --- Сезонность воронки (если есть даты и количества) ---
    date_col = next((c for c in ("event_date", "stage_date", "application_date")
                     if c in funnel_source.columns), None)

    # Добавляем отдельные секции в metrics_payload (как в старом коде) для битвой идентичности
    if tat_result.get("available"):
        if not tat_result["by_transition"].empty:
            ctx.metrics_payload["sections"]["funnel_tat"] = {
                "by_transition": records(tat_result["by_transition"]),
                "skipped_transitions": records(tat_result["skipped_transitions"]),
                "skipped_count": tat_result.get("skipped_count", 0),
                "backward_count": tat_result.get("backward_count", 0),
                "by_segment": records(tat_result["by_segment"]),
                "aging_backlog": records(tat_result["aging_backlog"]),
                "survival_curve": records(tat_result["survival_curve"]),
                "reference_date": tat_result["reference_date"],
                "assumption": tat_result["assumption"],
            }
        # funnel_skipped, funnel_aging_backlog, funnel_survival_curve добавляются в p.sections для отчёта,
        # но НЕ в metrics_payload["sections"] (как в старом коде)

    if date_col is not None:
        funnel_ts = funnel_source[[date_col]].copy()
        funnel_periods = []
        for value in funnel_ts[date_col]:
            ym = period_ym(value) if pd.notna(value) else ""
            funnel_periods.append(f"{ym}-01" if ym else "")
        funnel_ts["period"] = funnel_periods
        funnel_ts["events_count"] = 1.0
        season_result = seasonality_summary(funnel_ts, value_col="events_count", period_col="period")
        if season_result.get("available"):
            # funnel_seasonality добавляется в p.sections для отчёта, но НЕ в metrics_payload["sections"]
            pass

    # Добавляем допущение в контекст
    ctx.assumptions.append(funnel["assumption"])

    # Обновляем ctx.headline напрямую
    ctx.headline.extend(headline)

    return StageResult(
        name="funnel",
        data=data,
        headline=[],  # Пустой, ctx.headline уже обновлён
        charts=charts,
    )


def run_ab_test(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_ab_test(p)
    return _pipeline_to_result(p, "ab_test")


def run_ab_report(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_ab_report(p)
    return _pipeline_to_result(p, "ab_report")


def run_segmentation(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_segmentation(p)
    return _pipeline_to_result(p, "segmentation")


def run_cohort(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_cohort(p)
    return _pipeline_to_result(p, "cohort")


def run_finance(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_finance(p)
    return _pipeline_to_result(p, "finance")


def run_macro(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_macro(p)
    return _pipeline_to_result(p, "macro")


def run_macro_tables(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_macro_tables(p)
    return _pipeline_to_result(p, "macro_tables")


def run_comparison(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_comparison(p)
    return _pipeline_to_result(p, "comparison")


def run_migration(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_migration(p)
    return _pipeline_to_result(p, "migration")


def run_vintage(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_vintage(p)
    return _pipeline_to_result(p, "vintage")


def run_credit_risk(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_credit_risk(p)
    return _pipeline_to_result(p, "credit_risk")


def run_memory_efficient(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_memory_efficient(p)
    return _pipeline_to_result(p, "memory_efficient")


def run_insurance(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_insurance(p)
    return _pipeline_to_result(p, "insurance")


def run_pension(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_pension(p)
    return _pipeline_to_result(p, "pension")


def run_metrics(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_metrics(p)
    return _pipeline_to_result(p, "metrics")


def run_regulatory(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_regulatory(p)
    return _pipeline_to_result(p, "regulatory")


def run_bi_export(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_bi_export(p)
    return _pipeline_to_result(p, "bi_export")


def run_reports(ctx: StageContext) -> StageResult:
    args = ctx.config.cli_args if hasattr(ctx.config, "cli_args") else None
    from argparse import Namespace
    if args is None:
        args = Namespace()

    p = _ctx_to_pipeline(
        ctx, args, Path(getattr(ctx.config, "data_dir", ".")), ctx.charts_dir,
        getattr(ctx.config, "formats", ["docx"]),
        getattr(ctx.config, "chart_formats", ["png", "svg"]),
        getattr(ctx.config, "chunksize", None),
    )
    p.tables = ctx.tables
    _stage_reports(p)
    return _pipeline_to_result(p, "reports")
