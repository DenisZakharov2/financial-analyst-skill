"""CLI: загрузка → проверки → метрики → графики → отчёты.

Коды возврата: 0 — успех, 2 — ошибка данных или контроля качества,
1 — непредвиденная ошибка. Ошибки не проглатываются.
"""

from __future__ import annotations

import argparse
import json
import logging
import secrets
import sys
import threading
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__
from .adapters import cbr_survey, client_csv, postgres
from .audit import get_audit
from .bi_integration import (
    BIExportConfig,
    BigQueryConfig,
    ClickHouseConfig,
    PostgreSQLConfig,
    run_bi_export,
)
from .cohorts import cohort_starts, retention_curves
from .comparison import compare_snapshots
from .config import PipelineConfig, merge_configs
from .core import (
    KNOWN_TABLES,
    WORKBOOK_SUFFIXES,
    DataLoadError,
    QualityReport,
    assert_no_blocking_failures,
    load_tables,
    load_tables_streaming,
    normalize_periods,
    period_labels,
    period_ym,
    validate_inputs,
)
from .credit_risk import CreditRiskConfig, calculate_credit_risk, credit_risk_summary_frame
from .drivers import macro_lead_lag, par_shift_decomposition, pvm_decomposition
from .experiments import run_ab_test
from .forecast import forecast_advanced
from .memory_efficient import (
    run_streaming_pipeline,
)
from .metrics import (
    MetricError,
    build_insights,
    finance_summary,
    forecast_trend,
    funnel_summary,
    macro_anomalies,
    macro_correlation,
    macro_dynamics,
    macro_structure,
    portfolio_summary,
    unit_economics,
)
from .migration import migration_matrix, vintage_analysis
from .pii import sanitize_tables
from .plugin_loader import (
    PluginTimeoutError,
    check_required_columns,
    check_required_tables,
    discover_plugins,
    load_plugin,
    run_plugin_with_timeout,
)
from .plugins import PluginContext, clear_registry
from .regulatory import RegulatoryConfig, generate_regulatory_reports, save_regulatory_reports
from .reporting import ReportData, column_title, fmt_num, quality_frame, write_html, write_reports
from .scenario import (
    Scenario,
    ScenarioEngine,
    create_standard_scenarios,
    extract_key_metrics_from_payload,
    scenario_results_summary,
    scenario_results_to_dataframe,
)
from .seasonality_tat import funnel_tat, seasonality_summary
from .segmentation import segment_clients
from .visuals import (
    build_dashboard,
    build_full_dashboard,
    chart_anomalies,
    chart_correlation,
    chart_forecast,
    chart_funnel,
    chart_portfolio,
    chart_series,
    setup_matplotlib,
)

# --------------------------------------------------------------------------
# Аргументы
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Финансовый анализ портфеля, воронки и макро-данных с генерацией отчётов.",
    )
    parser.add_argument("--config", type=Path, default=None,
                        help="Путь к YAML-конфигу (перезаписывается CLI-флагами)")
    parser.add_argument("--source", choices=["files", "postgres"], default="files",
                        help="Источник данных: files (CSV/Excel) или postgres (БД)")
    parser.add_argument("--data-dir", type=Path, default=None, help="Каталог с CSV/Excel (для source=files)")
    parser.add_argument("--out", type=Path, default=Path("./reports"), help="Каталог результатов")
    parser.add_argument("--format", default="docx,pdf,xlsx,pptx,rtf,html",
                        help="Форматы через запятую: docx,pdf,xlsx,pptx,rtf,html")
    parser.add_argument("--adapter", choices=["auto", "client", "cbr"], default="auto",
                        help="Как читать данные (по умолчанию auto)")
    parser.add_argument("--indicator", default=None, help="Показатель для макро-разреза")
    parser.add_argument("--lifetime-months", type=float, default=24.0,
                        help="Срок жизни клиента для LTV, месяцев")
    parser.add_argument("--forecast-h", type=int, default=4, help="Горизонт прогноза, периодов")
    parser.add_argument("--band", type=float, default=1.0,
                        help="Границы прогноза: ±band × MAE бэктеста")
    parser.add_argument("--forecast-model", choices=["legacy", "auto", "linear", "ets", "arx", "sarimax"],
                        default="legacy",
                        help="Модель прогноза: legacy — линейный тренд (по умолчанию), auto — выбор "
                             "модели на бэктесте, linear/ets/arx/sarimax — фиксированная модель")
    parser.add_argument("--ab-test", action="store_true",
                        help="Оценить A/B-тест: SRM, тест Уэлча, CUPED, линеаризация ratio-метрик")
    parser.add_argument("--ab-metric", default="value",
                        help="Колонка метрики для A/B-теста (по умолчанию value)")
    parser.add_argument("--ab-metric-type", choices=["continuous", "proportion", "ratio"],
                        default="continuous", help="Тип метрики A/B-теста")
    parser.add_argument("--ab-denominator", default=None,
                        help="Знаменатель ratio-метрики A/B-теста (например, deals)")
    parser.add_argument("--ab-pre-metric", default=None,
                        help="Доэкспериментальная ковариата для CUPED")
    parser.add_argument("--ab-group-col", default="experiment_group",
                        help="Колонка групп пилота (control / treatment)")
    parser.add_argument("--ab-lower-is-better", action="store_true",
                        help="Метрика A/B-теста, где меньшее значение лучше "
                             "(PAR, срок, расходы). По умолчанию большее — лучше")
    parser.add_argument("--segment", action="store_true",
                        help="Сегментация клиентов: матрица RFM + Risk и кластеризация")
    parser.add_argument("--no-cluster", action="store_true",
                        help="Без кластеризации в сегментации (только RFM + Risk)")
    parser.add_argument("--cohort", action="store_true",
                        help="Когортный анализ: старт когорты и retention-кривые "
                             "по возрасту в месяцах (соглашения — references/cohorts.md)")
    parser.add_argument("--migration", action="store_true",
                        help="Матрица переходов PAR-бакетов между двумя срезами портфеля "
                             "(требуется --compare-dirs)")
    parser.add_argument("--migration-mode", choices=["clients", "balance"], default="clients",
                        help="Режим матрицы: доля клиентов или доля баланса (по умолчанию clients)")
    parser.add_argument("--vintage", action="store_true",
                        help="Винтажный анализ: баланс и просрочка по месяцам открытия счёта "
                             "(соглашения — references/migration.md)")
    parser.add_argument("--credit-risk", action="store_true",
                        help="Кредитный риск: PD/LGD/EAD, Expected Loss, RWA (Basel IRB)")
    parser.add_argument("--drivers", action="store_true",
                        help="Факторный разбор: PVM и разложение сдвига PAR между срезами, "
                             "лаговые связи макропоказателей")
    parser.add_argument("--drivers-max-lag", type=int, default=3,
                        help="Максимальный лаг для теста Грейнджера (по умолчанию 3)")
    parser.add_argument("--strict", action="store_true",
                        help="Завершиться с кодом 2 при провале контроля качества")
    parser.add_argument("--pii-mode", choices=["strict", "redact", "off"], default="strict",
                        help="Режим обработки ПДн: strict (блокировать), redact (удалять колонки + HMAC), off (без проверки)")
    parser.add_argument("--pii-hmac-key", default=None, metavar="KEY",
                        help="HMAC-ключ для псевдонимизации ПДн (или ENV FINANALYST_PII_KEY). Обязателен при --pii-mode=redact. В отчёт попадает только fingerprint ключа.")
    parser.add_argument("--chunksize", type=int, default=None, metavar="N",
                        help="Размер чанка для стримингового чтения CSV (None = полная загрузка). Включает streaming-режим для больших выгрузок.")
    parser.add_argument("--plugins-dir", type=Path, action="append", default=None, metavar="PATH",
                        help="Каталог с пользовательскими плагинами метрик (можно указать несколько раз)")
    parser.add_argument("--allow-untrusted-plugins", action="store_true",
                        help="Разрешить загрузку плагинов без предупреждения о безопасности (небезопасно)")
    parser.add_argument("--scenario", type=Path, default=None, metavar="PATH",
                        help="YAML файл со сценариями для what-if анализа")
    parser.add_argument("--scenario-list", choices=["standard", "all"], default=None,
                        help="Использовать встроенный набор сценариев (standard/all)")
    parser.add_argument("--scenario-param", action="append", default=None, metavar="PARAM=VALUE",
                        help="Переопределить параметр сценария (например, finance.forecast_rate_shock=1.05)")

    # Регуляторная отчётность
    reg_group = parser.add_argument_group("Регуляторная отчётность")
    reg_group.add_argument("--regulatory", action="store_true",
                        help="Сгенерировать регуляторные отчёты (КоФ 101, 102, НБКИ, Базель III Пилар 3)")
    reg_group.add_argument("--reg-reports", nargs="*", default=None, metavar="REPORT",
                        help="Список отчётов: cof_101, cof_102, nbki, basel_pillar3 (по умолчанию все)")
    reg_group.add_argument("--org-name", default="ООО «Финансовая Компания»", help="Название организации для отчётов")
    reg_group.add_argument("--org-bik", default="044525225", help="БИК организации")
    reg_group.add_argument("--org-inn", default="7707083893", help="ИНН организации")
    reg_group.add_argument("--org-okpo", default="12345678", help="ОКПО организации")
    reg_group.add_argument("--reporting-date", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), default=None,
                        help="Дата отчётности (YYYY-MM-DD), по умолчанию сегодня")
    reg_group.add_argument("--reg-formats", default="json,xlsx", help="Форматы регуляторных отчётов через запятую")

    # BI-интеграция
    bi_group = parser.add_argument_group("BI-интеграция")
    bi_group.add_argument("--bi-export", action="store_true",
                        help="Экспорт метрик в форматы для BI (Parquet, CSV, XLSX, JSONL)")
    bi_group.add_argument("--bi-formats", default="parquet,csv", help="Форматы BI-экспорта через запятую")
    bi_group.add_argument("--bi-output-dir", type=Path, default=Path("./bi_export"),
                        help="Директория для BI-экспорта")
    bi_group.add_argument("--bi-compression", default="snappy", choices=["snappy", "gzip", "zstd", "none"],
                        help="Сжатие для Parquet/Feather")
    bi_group.add_argument("--bi-partition-by", nargs="*", default=None, metavar="COL",
                        help="Колонки для партиционирования (reporting_date, product_code и т.д.)")

    # Memory-efficient режим
    mem_group = parser.add_argument_group("Memory-efficient режим")
    mem_group.add_argument("--streaming", action="store_true",
                        help="Memory-efficient режим: инкрементальные метрики, партиционирование, параллельные чанки")
    mem_group.add_argument("--mem-workers", type=int, default=None, metavar="N",
                        help="Количество воркеров для параллельной обработки чанков (по умолчанию CPU count)")
    mem_group.add_argument("--mem-processes", action="store_true",
                        help="Использовать ProcessPool вместо ThreadPool (для CPU-bound задач)")
    mem_group.add_argument("--partition-by-time", action="store_true",
                        help="Партиционирование по времени (месяц/квартал/неделя)")
    mem_group.add_argument("--partition-by-product", action="store_true",
                        help="Партиционирование по коду продукта")
    mem_group.add_argument("--time-freq", default="M", choices=["M", "Q", "W"],
                        help="Частота временных партиций: M=месяц, Q=квартал, W=неделя")
    mem_group.add_argument("--skip-heavy-metrics", action="store_true",
                        help="Пропустить тяжёлые метрики (credit_risk, forecast, drivers) на больших данных")
    mem_group.add_argument("--max-rows-full", type=int, default=1_000_000, metavar="N",
                        help="Порог строк для полного расчёта метрик (выше — упрощённые формулы)")

    # DWH подключения
    dwh_group = parser.add_argument_group("DWH connections")
    dwh_group.add_argument("--dwh", choices=["clickhouse", "postgresql", "bigquery"], default=None,
                        help="Загрузить метрики в DWH")
    dwh_group.add_argument("--dwh-if-exists", default="append", choices=["fail", "replace", "append"],
                        help="Поведение при существовании таблицы")

    # ClickHouse
    ch_group = parser.add_argument_group("ClickHouse connection")
    ch_group.add_argument("--ch-host", default=None, help="Хост ClickHouse")
    ch_group.add_argument("--ch-port", type=int, default=None, help="Порт ClickHouse (HTTP: 8123, Native: 9000)")
    ch_group.add_argument("--ch-database", default=None, help="База данных ClickHouse")
    ch_group.add_argument("--ch-user", default=None, help="Пользователь ClickHouse")
    ch_group.add_argument("--ch-password", default=None, help="Пароль ClickHouse")

    # PostgreSQL (дополнительные к существующим)
    pg_group = parser.add_argument_group("PostgreSQL connection (for DWH)")
    pg_group.add_argument("--dwh-pg-host", default=None, help="Хост PostgreSQL для DWH")
    pg_group.add_argument("--dwh-pg-port", type=int, default=None, help="Порт PostgreSQL")
    pg_group.add_argument("--dwh-pg-database", default=None, help="База данных PostgreSQL")
    pg_group.add_argument("--dwh-pg-user", default=None, help="Пользователь PostgreSQL")
    pg_group.add_argument("--dwh-pg-password", default=None, help="Пароль PostgreSQL")
    pg_group.add_argument("--dwh-pg-schema", default="finanalyst", help="Схема PostgreSQL")

    # BigQuery
    bq_group = parser.add_argument_group("BigQuery connection")
    bq_group.add_argument("--bq-project", default=None, help="Google Cloud Project ID")
    bq_group.add_argument("--bq-dataset", default=None, help="BigQuery Dataset ID")
    bq_group.add_argument("--bq-location", default="US", help="BigQuery Location")
    bq_group.add_argument("--bq-credentials", default=None, help="Путь к Service Account JSON")

    parser.add_argument("--compare-dirs", nargs=2, metavar=("BASE_DIR", "TARGET_DIR"),
                        help="Сравнить две выгрузки: базовая и целевая директории")
    parser.add_argument("--labels", nargs=2, metavar=("BASE_LABEL", "TARGET_LABEL"), default=["base", "target"],
                        help="Подписи для сравниваемых срезов (по умолчанию base target)")
    parser.add_argument("--title", default="Финансовый аналитический отчёт")
    parser.add_argument("--quiet", action="store_true")

    # PostgreSQL параметры
    pg_group = parser.add_argument_group("PostgreSQL connection")
    pg_group.add_argument("--pg-host", default=None, help="Хост PostgreSQL")
    pg_group.add_argument("--pg-port", type=int, default=None, help="Порт PostgreSQL")
    pg_group.add_argument("--pg-database", default=None, help="База данных PostgreSQL")
    pg_group.add_argument("--pg-user", default=None, help="Пользователь PostgreSQL")
    pg_group.add_argument("--pg-password", default=None, help="Пароль PostgreSQL")
    pg_group.add_argument("--pg-schema", default=None, help="Схема PostgreSQL (по умолчанию public)")
    pg_group.add_argument("--pg-chunksize", type=int, default=None, metavar="N",
                          help="Размер чанка для чтения из PostgreSQL")

    # --- Subcommands для агентов (P1-2: команда query) ---
    sub = parser.add_subparsers(dest="command")
    query_p = sub.add_parser("query", help="Точечный запрос метрики (для агентов)")
    query_p.add_argument("--metric", required=True, help="Имя метрики: par_30, par_60, par_90, nim, cac, arpu, ltv_gross, ltv_cac")
    query_p.add_argument("--data-dir", type=Path, required=True, help="Каталог с CSV/Excel")
    query_p.add_argument("--filter", action="append", default=[], metavar="KEY=VALUE",
                         help="Фильтр KEY=VALUE (можно указать несколько раз)")
    query_p.add_argument("--json", action="store_true", help="Вывод в формате JSON")

    return parser


def log(args: argparse.Namespace, message: str) -> None:
    if not args.quiet:
        print(message)


def short(text: str, limit: int = 70) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def headline_row(label: str, value, unit: str, source: str, digits: int = 2) -> dict:
    """Ключевой показатель: форматированная строка для отчёта и число для XLSX/JSON."""
    raw = value
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        raw = None
    return {"label": label, "value": fmt_num(value, digits), "raw": raw,
            "digits": digits, "unit": unit, "source": source}


# --------------------------------------------------------------------------
# Сериализация
# --------------------------------------------------------------------------

def records(frame: pd.DataFrame | None) -> list[dict]:
    if frame is None or frame.empty:
        return []
    clean = frame.copy()
    for column in clean.columns:
        clean[column] = [
            None if (isinstance(v, float) and np.isnan(v)) else v
            for v in clean[column]
        ]
    clean = clean.astype(object).where(pd.notna(clean), None)
    for column in clean.columns:
        # Check if original column was datetime64 without using .dt accessor
        col_dtype = frame[column].dtype
        if hasattr(col_dtype, 'kind') and col_dtype.kind == 'M':  # datetime64
            # Convert to YYYY-MM-DD strings using list comprehension
            clean[column] = [
                v.strftime("%Y-%m-%d") if hasattr(v, 'strftime') else str(v)[:10]
                for v in frame[column]
            ]
    return clean.to_dict(orient="records")


def json_ready(value):
    """Привести значение к строгому JSON: NaN и NaT → ``null``, numpy → Python.

    ``json.dumps`` по умолчанию пишет ``NaN``, а это невалидный JSON и нарушает
    правило «в metrics.json только null с причиной».
    """
    if isinstance(value, dict):
        return {key: json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if np.isnan(number) or np.isinf(number) else number
    if hasattr(value, 'strftime') and hasattr(value, 'year') and hasattr(value, 'month') and hasattr(value, 'day'):
        try:
            return f"{int(value.year):04d}-{int(value.month):02d}-{int(value.day):02d}"
        except (AttributeError, ValueError):
            pass
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def flatten_metrics(sections: list[tuple[str, pd.DataFrame, str]]) -> list[dict]:
    rows: list[dict] = []
    for name, frame, _ in sections:
        if frame is None or frame.empty:
            continue
        numeric = frame.select_dtypes(include=[np.number]).columns
        dimension = frame.columns[0] if len(frame.columns) else None
        dimension_idx = 0 if dimension else None
        for row in frame.itertuples(index=False):
            for col_idx, column in enumerate(frame.columns):
                if column not in numeric:
                    continue
                value = row[col_idx]
                if pd.isna(value):
                    continue
                dim_value = str(row[dimension_idx]) if dimension_idx is not None else ""
                rows.append({
                    "section": name,
                    "metric": column,
                    "dimension": dim_value,
                    "value": float(value) if isinstance(value, (float, np.floating)) else value,
                })
    return rows


def headline_rows(headline: list[dict]) -> list[dict]:
    """Ключевые показатели в плоском виде.

    Без них шаг «сверьте headline с metrics.csv» невыполним: в отчёте число есть,
    а в CSV его нет. Значение берётся из ``raw`` (число), а не из ``value``
    (форматированная строка).
    """
    rows: list[dict] = []
    for item in headline:
        raw = item.get("raw")
        if raw is None or (isinstance(raw, float) and np.isnan(raw)):
            continue
        rows.append({
            "section": "Ключевые показатели",
            "metric": str(item.get("label", "")),
            "dimension": str(item.get("unit", "")),
            "value": float(raw) if isinstance(raw, (float, np.floating)) else raw,
        })
    return rows


def flat_values(section: str, values: dict) -> list[dict]:
    """Числовые поля словаря метрик (юнит-экономика) в плоском виде."""
    rows: list[dict] = []
    for key, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
            continue
        number = float(value)
        if not np.isfinite(number):
            continue
        rows.append({"section": section, "metric": str(key), "dimension": "", "value": number})
    return rows


# --------------------------------------------------------------------------
# Макро-раздел
# --------------------------------------------------------------------------

def _series(survey: pd.DataFrame, indicator: str, industry: str) -> pd.DataFrame:
    subset = survey[(survey["indicator"] == indicator) & (survey["industry"] == industry)]
    return (subset.groupby("period_start", as_index=False)["value"].mean()
              .sort_values("period_start"))


def _pick_industry(survey: pd.DataFrame, indicator: str) -> str:
    subset = survey[survey["indicator"] == indicator]
    for preferred in ("Экономика всего", "Экономика", "Всего"):
        if preferred in set(subset["industry"]):
            return preferred
    counts = subset.groupby("industry")["value"].count().sort_values(ascending=False)
    return str(counts.index[0])


def _correlations(survey: pd.DataFrame, industry: str, max_indicators: int = 8,
                  top_n: int = 10) -> dict:
    """Попарные корреляции показателей одной отрасли и матрица для графика.

    Ограничение ``max_indicators`` держит перестановочный тест (2000 итераций
    на пару) в разумном времени: восемь показателей — это 28 пар.
    """
    subset = survey[survey["industry"] == industry]
    wide = (subset.pivot_table(index="period_start", columns="indicator", values="value",
                               aggfunc="first").sort_index())
    if wide.shape[1] < 2:
        return {"pairs": pd.DataFrame(), "matrix": pd.DataFrame(), "tested": 0}
    coverage = wide.notna().sum().sort_values(ascending=False)
    names = list(coverage.index[:max_indicators])
    pairs = []
    for position, left_name in enumerate(names):
        for right_name in names[position + 1:]:
            left = wide[[left_name]].rename(columns={left_name: "_left"}).reset_index()
            right = wide[[right_name]].rename(columns={right_name: "_right"}).reset_index()
            result = macro_correlation(left, right, "_left", "_right")
            if result["pearson"] is None:
                continue
            pairs.append({"indicator_1": str(left_name), "indicator_2": str(right_name),
                          "n": result["n"], "pearson": result["pearson"],
                          "spearman": result["spearman"], "p_value": result["p_value"]})
    if not pairs:
        return {"pairs": pd.DataFrame(), "matrix": pd.DataFrame(), "tested": 0}
    frame = pd.DataFrame(pairs)
    frame = (frame.reindex(frame["pearson"].abs().sort_values(ascending=False).index)
              .head(top_n).reset_index(drop=True))
    matrix = wide[names].corr(method="pearson").round(3)
    return {"pairs": frame, "matrix": matrix, "tested": len(pairs)}


# --------------------------------------------------------------------------
# Расширенные расчёты: A/B-тест, сегментация, факторный разбор
# --------------------------------------------------------------------------

def _ab_source(tables: dict[str, pd.DataFrame], group_col: str) -> tuple[str | None, pd.DataFrame | None]:
    """Найти таблицу с колонкой групп пилота.

    Порядок предпочтения: ``sales`` (есть сумма и факт сделки), ``clients``,
    ``portfolio``.
    """
    for name in ("sales", "clients", "portfolio"):
        frame = tables.get(name)
        if frame is not None and not frame.empty and group_col in frame.columns:
            return name, frame
    return None, None


def _ab_metric_column(frame: pd.DataFrame, requested: str) -> str | None:
    """Определить колонку метрики: запрошенная либо первая подходящая из типовых."""
    if requested in frame.columns:
        return requested
    for candidate in ("value", "amount", "balance", "revenue"):
        if candidate in frame.columns:
            return candidate
    return None


def _ab_report_frame(result: dict) -> pd.DataFrame:
    """Плоская таблица результатов A/B-теста для отчёта."""
    srm = result.get("srm_check", {})
    ci_low, ci_high = (result.get("ci_95") or (None, None))
    rows = [
        {"Показатель": "Метод", "Значение": result.get("test_used", ""), "Ед.": ""},
        {"Показатель": "Клиентов в контроле", "Значение": fmt_num(result.get("n_control"), 0), "Ед.": "чел."},
        {"Показатель": "Клиентов в тесте", "Значение": fmt_num(result.get("n_treatment"), 0), "Ед.": "чел."},
        {"Показатель": "Среднее в контроле", "Значение": fmt_num(result.get("control_mean"), 2), "Ед.": ""},
        {"Показатель": "Среднее в тесте", "Значение": fmt_num(result.get("treatment_mean"), 2), "Ед.": ""},
        {"Показатель": "Абсолютный эффект", "Значение": fmt_num(result.get("absolute_effect"), 2), "Ед.": ""},
        {"Показатель": "Относительный эффект", "Значение": fmt_num(result.get("relative_uplift_pct"), 2), "Ед.": "%"},
        {"Показатель": "Доверительный интервал 95 %",
         "Значение": f"{fmt_num(ci_low, 2)} … {fmt_num(ci_high, 2)}", "Ед.": ""},
        {"Показатель": "p-value", "Значение": fmt_num(result.get("p_value"), 4), "Ед.": ""},
        {"Показатель": "p-value Манна — Уитни",
         "Значение": fmt_num(result.get("mann_whitney_p_value"), 4), "Ед.": ""},
        {"Показатель": "MDE (минимальный значимый эффект)",
         "Значение": fmt_num(result.get("mde_absolute"), 2), "Ед.": ""},
        {"Показатель": "SRM p-value", "Значение": fmt_num(srm.get("p_value"), 6), "Ед.": ""},
        {"Показатель": "SRM пройден", "Значение": "да" if srm.get("srm_ok") else "нет", "Ед.": ""},
        {"Показатель": "Вывод", "Значение": result.get("recommendation_text", ""), "Ед.": ""},
    ]
    return pd.DataFrame(rows)


def _segment_report_frame(profiles: pd.DataFrame) -> pd.DataFrame:
    """Профили сегментов в виде таблицы отчёта."""
    view = profiles.copy()
    view.columns = [column_title(str(column)) for column in view.columns]
    return view


def _pvm_input(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame | None, str]:
    """Собрать вход для PVM: объём (число сделок) и выручка по продукту."""
    sales = tables.get("sales")
    if sales is not None and not sales.empty and "amount" in sales.columns:
        segment_col = "product_code" if "product_code" in sales.columns else None
        frame = sales.copy()
        frame["_volume"] = 1.0
        frame["_value"] = pd.to_numeric(frame["amount"], errors="coerce").fillna(0.0)
        if segment_col is None:
            frame["_segment"] = "все продукты"
            segment_col = "_segment"
        grouped = frame.groupby(segment_col, as_index=False).agg(
            volume=("_volume", "sum"), revenue=("_value", "sum"))
        return grouped, segment_col
    return None, ""


def _run_forecast(series: pd.DataFrame, args: argparse.Namespace) -> dict:
    """Прогноз по ряду: legacy (линейный тренд) или каскад моделей с бэктестом."""
    model = getattr(args, "forecast_model", "legacy")
    if model == "legacy":
        return forecast_trend(series, horizon=args.forecast_h, band=args.band)
    return forecast_advanced(series, horizon=args.forecast_h, band=args.band, method=model)


# --------------------------------------------------------------------------
# Основной сценарий
# --------------------------------------------------------------------------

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
    notes: list[str] = field(default_factory=list)
    sections: list[tuple[str, pd.DataFrame, str]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    headline: list[dict] = field(default_factory=list)
    charts: dict[str, Path] = field(default_factory=dict)
    metrics_payload: dict = field(default_factory=dict)
    quality: QualityReport | None = None
    ab_result: dict | None = None
    ab_source_name: str | None = None
    ab_group_col: str = "experiment_group"
    unit: dict = field(default_factory=dict)


def _safe_chart(p: _Pipeline, key: str, warning: str, build) -> None:
    """Строит график и кладёт его в p.charts.

    Обход бага tight_layout в matplotlib: RecursionError на новых версиях Python
    ожидаем и молча пропускается, прочий сбой превращается в предупреждение,
    чтобы ошибка одного графика не ломала весь отчёт.
    """
    try:
        chart = build()
        if chart:
            p.charts[key] = chart
    except RecursionError:
        pass
    except Exception as e:
        p.warnings.append(f"{warning}: {e}")


def _prepare_dirs(args: argparse.Namespace) -> tuple[Path, Path, Path, list[str], int | None, PipelineConfig]:
    """Готовит каталоги вывода: создаёт out и charts, удаляет устаревшие файлы.

    Возвращает: data_dir, out_dir, charts_dir, formats, chunksize, merged_config
    """
    # Загружаем YAML-конфиг если указан
    yaml_config = None
    if args.config:
        yaml_config = PipelineConfig.from_file(args.config)

    # Подготавливаем словарь CLI-аргументов для мерджа
    cli_dict = vars(args).copy()
    # Path объекты приводим к строкам для сериализации
    for key, value in cli_dict.items():
        if isinstance(value, Path):
            cli_dict[key] = str(value)

    # Мерджим конфиги
    config = merge_configs(yaml_config, cli_dict)

    # Определяем data_dir
    if config.source == "files":
        if not config.data_dir:
            raise ValueError("--data-dir обязателен для source=files")
        data_dir = Path(config.data_dir)
    else:
        # Для postgres data_dir не нужен, но может использоваться для macro_survey из файлов
        data_dir = Path(config.data_dir) if config.data_dir else Path(".")

    out_dir: Path = args.out
    formats = [item.strip().lower() for item in args.format.split(",") if item.strip()]
    out_dir.mkdir(parents=True, exist_ok=True)
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(exist_ok=True)
    for stale_chart in charts_dir.glob("*.png"):
        stale_chart.unlink()
    for stale in ("dashboard.html", "financial_analyst_report.html", "report.html"):
        (out_dir / stale).unlink(missing_ok=True)
    setup_matplotlib()

    # chunksize: приоритет CLI > config > None
    chunksize = args.chunksize if args.chunksize is not None else config.chunksize

    return data_dir, out_dir, charts_dir, formats, chunksize, config


def _stage_load(p: _Pipeline) -> None:
    """Загрузка таблиц: адаптеры, нормализация, защита ПДн, отбрасывание лишнего.

    Поддерживает источники:
    - files: CSV/Excel из каталога (обычный или streaming)
    - postgres: таблицы из PostgreSQL (обычный или streaming)
    """
    config = p.config

    # Streaming-режим: если задан chunksize, используем итеративную загрузку
    if p.chunksize is not None:
        if config.source == "postgres":
            _stage_load_postgres_streaming(p)
        else:
            _stage_load_streaming(p)
        return

    # Обычный режим (полная загрузка)
    if config.source == "postgres":
        _stage_load_postgres(p)
    else:
        _stage_load_files(p)


def _stage_load_streaming(p: _Pipeline) -> None:
    """Загрузка таблиц в streaming-режиме: CSV читаются чанками, агрегация на лету.

    В этом режиме таблицы не загружаются полностью в память. Вместо этого
    мы собираем агрегаты, нужные для расчёта метрик, итеративно.
    """
    args = p.args
    p.notes.append(f"Streaming-режим: chunksize={p.chunksize}")

    # В streaming-режиме Excel файлы (stat_*.xlsx) читаются целиком,
    # так как они обычно небольшие. CSV читаются чанками.
    skip_patterns = ("stat_",) if args.adapter in {"auto", "cbr"} else ()

    # Сначала читаем Excel файлы (macro_survey из stat_*.xlsx)
    workbook_paths = sorted(path for path in p.data_dir.iterdir()
                            if path.suffix.lower() in WORKBOOK_SUFFIXES)
    survey_paths = ([path for path in workbook_paths if path.name.lower().startswith("stat_")]
                    if args.adapter == "auto" else workbook_paths)
    excel_tables: dict[str, pd.DataFrame] = {}
    if args.adapter in {"auto", "cbr"}:
        for path in survey_paths:
            survey = cbr_survey.parse_workbook(path)
            if survey.empty:
                continue
            survey = normalize_periods(survey)
            excel_tables["macro_survey"] = survey
            count = f"{len(survey):,}".replace(",", " ")
            p.notes.append(f"Выгрузка {path.name}: {count} строк, "
                         f"{survey['industry'].nunique()} отраслей, "
                         f"{survey['indicator'].nunique()} показателей.")
            break
        else:
            if args.adapter == "auto" and survey_paths:
                p.notes.append("Книга stat_*.xlsx найдена, но выгрузка опросов не распознана: "
                             "проверьте строку заголовков и листы.")
            elif args.adapter == "auto" and any(wb.name.lower().startswith("stat_") for wb in workbook_paths):
                p.notes.append("Книга с опросами не найдена: адаптер ищет файл stat_*.xlsx. "
                             "Для файла с другим именем запустите с --adapter cbr.")
    if args.adapter == "client":
        excel_tables.pop("macro_survey", None)

    # Теперь итеративно читаем CSV чанками и агрегируем
    # normalize_periods уже импортирован на уровне модуля

    # Агрегаторы: собираем данные для финального расчёта
    agg_portfolio: list[pd.DataFrame] = []
    agg_funnel: list[pd.DataFrame] = []
    agg_finance: list[pd.DataFrame] = []
    agg_clients: list[pd.DataFrame] = []
    agg_products: list[pd.DataFrame] = []
    agg_sales: list[pd.DataFrame] = []

    total_chunks = 0
    # p.chunksize гарантированно не None здесь (проверка в _stage_load)
    chunksize = p.chunksize
    assert chunksize is not None
    for chunk_tables in load_tables_streaming(p.data_dir, chunksize, skip_patterns=skip_patterns):
        # Excel-таблицы core отдаёт один раз — в первом чанке.
        # Нормализация и клиентский адаптер
        chunk_tables, alias_notes = client_csv.normalize(chunk_tables)
        if total_chunks == 0:
            p.notes.extend(alias_notes)

        # PII sanitization на первом чанке (проверяем только структуру)
        if total_chunks == 0:
            pii_mode = getattr(args, "pii_mode", "strict")
            p.pii_mode = pii_mode
            if pii_mode != "off":
                chunk_tables, pii_report = sanitize_tables(chunk_tables, mode=pii_mode, secret_key=args.pii_hmac_key)
                if pii_report.get("pii_found"):
                    if pii_mode == "strict":
                        pass
                    p.notes.append(
                        f"PII: режим={pii_mode}, удалены колонки={pii_report['findings']}, "
                        f"псевдонимизированы ключи={pii_report['pseudonymized_columns']}"
                    )
                    if pii_report.get("key_ephemeral"):
                        p.notes.append(
                            "PII: ключ HMAC сгенерирован на один запуск. Задайте FINANALYST_PII_KEY, "
                            "чтобы псевдонимы совпадали между запусками."
                        )
                else:
                    p.notes.append("PII: прямых ПДн не обнаружено")

        # Накапливаем таблицы для агрегации
        for key, df in chunk_tables.items():
            if key == "portfolio" or key == "accounts":
                if "balance" in df.columns:
                    agg_portfolio.append(df)
            elif key == "funnel_events" or key == "funnel":
                if "stage" in df.columns or "funnel_stage" in df.columns:
                    agg_funnel.append(df)
            elif key == "finance":
                if "period" in df.columns:
                    agg_finance.append(df)
            elif key == "clients":
                agg_clients.append(df)
            elif key == "products":
                agg_products.append(df)
            elif key == "sales" or key == "applications":
                agg_sales.append(df)
            elif key == "macro_survey":
                # macro_survey из Excel уже в excel_tables, но может быть и в CSV
                pass

        total_chunks += 1

    p.notes.append(f"Обработано чанков: {total_chunks}")

    # Теперь объединяем накопленные таблицы и считаем метрики
    # Для streaming-режима собираем полные таблицы (они уже в памяти после конкатенации)
    # но только те, что нужны для метрик
    tables: dict[str, pd.DataFrame] = {}

    if agg_portfolio:
        tables["portfolio"] = pd.concat(agg_portfolio, ignore_index=True)
    if agg_funnel:
        tables["funnel_events"] = pd.concat(agg_funnel, ignore_index=True)
    if agg_finance:
        tables["finance"] = pd.concat(agg_finance, ignore_index=True)
    if agg_clients:
        tables["clients"] = pd.concat(agg_clients, ignore_index=True)
    if agg_products:
        tables["products"] = pd.concat(agg_products, ignore_index=True)
    if agg_sales:
        tables["sales"] = pd.concat(agg_sales, ignore_index=True)

    # Добавляем Excel-таблицы, которых не было в CSV-чанках (например, macro_survey).
    # Уже накопленные из первого чанка версии не перезаписываем: они прошли
    # нормализацию и защиту ПДн. Синонимы приводим к каноническим именам,
    # чтобы accounts/applications не дублировали portfolio/sales.
    excel_normalized, excel_notes = client_csv.normalize(excel_tables)
    p.notes.extend(excel_notes)
    for key, df in excel_normalized.items():
        tables.setdefault(key, df)

    # Нормализация периодов для finance
    if "finance" in tables and "period" in tables["finance"].columns:
        tables["finance"] = normalize_periods(tables["finance"])

    survey_table = tables.get("macro_survey")
    if survey_table is not None and "period_start" not in survey_table.columns:
        if "period" in survey_table.columns:
            tables["macro_survey"] = normalize_periods(survey_table)
        else:
            p.notes.append("macro_survey: нет колонки period — раздел пропущен.")
            tables.pop("macro_survey")

    # Удаляем служебные таблицы
    for key in list(tables):
        if key.lower().startswith("отчет"):
            tables.pop(key)
            continue
        if key not in KNOWN_TABLES:
            p.notes.append(f"Пропущена таблица {key!r}: её нет в словаре данных.")
            tables.pop(key)

    p.tables = tables


def _stage_load_files(p: _Pipeline) -> None:
    """Загрузка таблиц из файлов (CSV/Excel) — обычный режим (полная загрузка)."""
    args = p.args
    skip_patterns = ("stat_",) if args.adapter in {"auto", "cbr"} else ()
    tables = load_tables(p.data_dir, skip_patterns=skip_patterns)

    workbook_paths = sorted(path for path in p.data_dir.iterdir()
                            if path.suffix.lower() in WORKBOOK_SUFFIXES)
    survey_paths = ([path for path in workbook_paths if path.name.lower().startswith("stat_")]
                    if args.adapter == "auto" else workbook_paths)
    if args.adapter in {"auto", "cbr"}:
        for path in survey_paths:
            survey = cbr_survey.parse_workbook(path)
            if survey.empty:
                continue
            survey = normalize_periods(survey)
            tables["macro_survey"] = survey
            count = f"{len(survey):,}".replace(",", " ")
            p.notes.append(f"Выгрузка {path.name}: {count} строк, "
                         f"{survey['industry'].nunique()} отраслей, "
                         f"{survey['indicator'].nunique()} показателей.")
            break
        else:
            if args.adapter == "auto" and survey_paths:
                p.notes.append("Книга stat_*.xlsx найдена, но выгрузка опросов не распознана: "
                             "проверьте строку заголовков и листы.")
            elif args.adapter == "auto" and any(wb.name.lower().startswith("stat_") for wb in workbook_paths):
                p.notes.append("Книга с опросами не найдена: адаптер ищет файл stat_*.xlsx. "
                             "Для файла с другим именем запустите с --adapter cbr.")
    if args.adapter == "client":
        tables.pop("macro_survey", None)

    tables, alias_notes = client_csv.normalize(tables)
    p.notes.extend(alias_notes)

    # --- PII sanitization (before quality gates) ---
    pii_mode = getattr(args, "pii_mode", "strict")
    p.pii_mode = pii_mode
    if pii_mode != "off":
        tables, pii_report = sanitize_tables(tables, mode=pii_mode, secret_key=args.pii_hmac_key)
        if pii_report.get("pii_found"):
            if pii_mode == "strict":
                # В строгом режиме sanitize_tables бросает ValueError,
                # поэтому сюда попадаем только в режиме redact.
                pass
            p.notes.append(
                f"PII: режим={pii_mode}, удалены колонки={pii_report['findings']}, "
                f"псевдонимизированы ключи={pii_report['pseudonymized_columns']}, "
                f"ключ={pii_report.get('key_fingerprint', '-')}"
            )
            if pii_report.get("key_ephemeral"):
                p.notes.append(
                    "PII: ключ HMAC сгенерирован на один запуск. Задайте FINANALYST_PII_KEY, "
                    "чтобы псевдонимы совпадали между запусками."
                )
        else:
            p.notes.append("PII: прямых ПДн не обнаружено")

    survey_table = tables.get("macro_survey")
    if survey_table is not None and "period_start" not in survey_table.columns:
        if "period" in survey_table.columns:
            tables["macro_survey"] = normalize_periods(survey_table)
        else:
            p.notes.append("macro_survey: нет колонки period — раздел пропущен.")
            tables.pop("macro_survey")

    # Удаляем служебные таблицы (отчёты, загруженные по ошибке)
    for key in list(tables):
        if key.lower().startswith("отчет"):
            tables.pop(key)
            continue
        if key not in KNOWN_TABLES:
            p.notes.append(f"Пропущена таблица {key!r}: её нет в словаре данных.")
            tables.pop(key)

    p.tables = tables


def _stage_load_postgres(p: _Pipeline) -> None:
    """Загрузка таблиц из PostgreSQL — обычный режим (полная загрузка)."""
    args = p.args
    config = p.config

    # Собираем конфиг PostgreSQL
    pg_config = postgres.get_postgres_config(
        cli_args={
            "pg_host": args.pg_host,
            "pg_port": args.pg_port,
            "pg_database": args.pg_database,
            "pg_user": args.pg_user,
            "pg_password": args.pg_password,
            "pg_schema": args.pg_schema,
            "pg_chunksize": args.pg_chunksize,
        },
        yaml_config=config.postgres,
    )

    # Валидация обязательных параметров
    if not pg_config.database:
        raise ValueError("PostgreSQL: не указана база данных (--pg-database или PGDATABASE)")
    if not pg_config.user:
        raise ValueError("PostgreSQL: не указан пользователь (--pg-user или PGUSER)")
    if not pg_config.password:
        raise ValueError("PostgreSQL: не указан пароль (--pg-password или PGPASSWORD)")

    skip_patterns = ("stat_",) if args.adapter in {"auto", "cbr"} else ()
    tables = postgres.load_tables_postgres(pg_config, skip_patterns=skip_patterns)

    # Для PostgreSQL macro_survey не загружается (нет Excel) —
    # если нужен макро-раздел, подавайте macro_survey.csv отдельно
    if args.adapter in {"auto", "cbr"}:
        p.notes.append("Источник PostgreSQL: macro_survey не загружается из БД. "
                       "Для макро-раздела положите macro_survey.csv в data-dir или используйте --adapter client.")

    tables, alias_notes = client_csv.normalize(tables)
    p.notes.extend(alias_notes)

    # --- PII sanitization ---
    pii_mode = getattr(args, "pii_mode", "strict")
    p.pii_mode = pii_mode
    if pii_mode != "off":
        tables, pii_report = sanitize_tables(tables, mode=pii_mode, secret_key=args.pii_hmac_key)
        if pii_report.get("pii_found"):
            if pii_mode == "strict":
                pass
            p.notes.append(
                f"PII: режим={pii_mode}, удалены колонки={pii_report['findings']}, "
                f"псевдонимизированы ключи={pii_report['pseudonymized_columns']}, "
                f"ключ={pii_report.get('key_fingerprint', '-')}"
            )
            if pii_report.get("key_ephemeral"):
                p.notes.append(
                    "PII: ключ HMAC сгенерирован на один запуск. Задайте FINANALYST_PII_KEY, "
                    "чтобы псевдонимы совпадали между запусками."
                )
        else:
            p.notes.append("PII: прямых ПДн не обнаружено")

    # Удаляем служебные таблицы
    for key in list(tables):
        if key.lower().startswith("отчет"):
            tables.pop(key)
            continue
        if key not in KNOWN_TABLES:
            p.notes.append(f"Пропущена таблица {key!r}: её нет в словаре данных.")
            tables.pop(key)

    p.tables = tables


def _stage_load_postgres_streaming(p: _Pipeline) -> None:
    """Загрузка таблиц из PostgreSQL — streaming-режим (чанки)."""
    args = p.args
    config = p.config

    pg_config = postgres.get_postgres_config(
        cli_args={
            "pg_host": args.pg_host,
            "pg_port": args.pg_port,
            "pg_database": args.pg_database,
            "pg_user": args.pg_user,
            "pg_password": args.pg_password,
            "pg_schema": args.pg_schema,
            "pg_chunksize": args.pg_chunksize,
        },
        yaml_config=config.postgres,
    )

    # Для streaming chunksize обязателен
    if not pg_config.chunksize:
        pg_config.chunksize = p.chunksize

    if not pg_config.database:
        raise ValueError("PostgreSQL: не указана база данных (--pg-database или PGDATABASE)")
    if not pg_config.user:
        raise ValueError("PostgreSQL: не указан пользователь (--pg-user или PGUSER)")
    if not pg_config.password:
        raise ValueError("PostgreSQL: не указан пароль (--pg-password или PGPASSWORD)")

    p.notes.append(f"PostgreSQL streaming: chunksize={pg_config.chunksize}")

    skip_patterns = ("stat_",) if args.adapter in {"auto", "cbr"} else ()

    # Агрегаторы
    agg_portfolio: list[pd.DataFrame] = []
    agg_funnel: list[pd.DataFrame] = []
    agg_finance: list[pd.DataFrame] = []
    agg_clients: list[pd.DataFrame] = []
    agg_products: list[pd.DataFrame] = []
    agg_sales: list[pd.DataFrame] = []

    total_chunks = 0
    for chunk_tables in postgres.load_tables_postgres_streaming(pg_config, skip_patterns=skip_patterns):
        # Нормализация и клиентский адаптер
        chunk_tables, alias_notes = client_csv.normalize(chunk_tables)
        if total_chunks == 0:
            p.notes.extend(alias_notes)

        # PII sanitization на первом чанке
        if total_chunks == 0:
            pii_mode = getattr(args, "pii_mode", "strict")
            p.pii_mode = pii_mode
            if pii_mode != "off":
                chunk_tables, pii_report = sanitize_tables(chunk_tables, mode=pii_mode, secret_key=args.pii_hmac_key)
                if pii_report.get("pii_found"):
                    if pii_mode == "strict":
                        pass
                    p.notes.append(
                        f"PII: режим={pii_mode}, удалены колонки={pii_report['findings']}, "
                        f"псевдонимизированы ключи={pii_report['pseudonymized_columns']}"
                    )
                    if pii_report.get("key_ephemeral"):
                        p.notes.append(
                            "PII: ключ HMAC сгенерирован на один запуск. Задайте FINANALYST_PII_KEY, "
                            "чтобы псевдонимы совпадали между запусками."
                        )
                else:
                    p.notes.append("PII: прямых ПДн не обнаружено")

        # Накапливаем таблицы для агрегации
        for key, df in chunk_tables.items():
            if key == "portfolio" or key == "accounts":
                if "balance" in df.columns:
                    agg_portfolio.append(df)
            elif key == "funnel_events" or key == "funnel":
                if "stage" in df.columns or "funnel_stage" in df.columns:
                    agg_funnel.append(df)
            elif key == "finance":
                if "period" in df.columns:
                    agg_finance.append(df)
            elif key == "clients":
                agg_clients.append(df)
            elif key == "products":
                agg_products.append(df)
            elif key == "sales" or key == "applications":
                agg_sales.append(df)

        total_chunks += 1

    p.notes.append(f"PostgreSQL streaming: обработано чанков: {total_chunks}")

    # Объединяем накопленные таблицы
    tables: dict[str, pd.DataFrame] = {}

    if agg_portfolio:
        tables["portfolio"] = pd.concat(agg_portfolio, ignore_index=True)
    if agg_funnel:
        tables["funnel_events"] = pd.concat(agg_funnel, ignore_index=True)
    if agg_finance:
        tables["finance"] = pd.concat(agg_finance, ignore_index=True)
    if agg_clients:
        tables["clients"] = pd.concat(agg_clients, ignore_index=True)
    if agg_products:
        tables["products"] = pd.concat(agg_products, ignore_index=True)
    if agg_sales:
        tables["sales"] = pd.concat(agg_sales, ignore_index=True)

    # Нормализация периодов для finance
    if "finance" in tables and "period" in tables["finance"].columns:
        tables["finance"] = normalize_periods(tables["finance"])

    # Удаляем служебные таблицы
    for key in list(tables):
        if key.lower().startswith("отчет"):
            tables.pop(key)
            continue
        if key not in KNOWN_TABLES:
            p.notes.append(f"Пропущена таблица {key!r}: её нет в словаре данных.")
            tables.pop(key)

    p.tables = tables


def _stage_ab_test(p: _Pipeline) -> None:
    """A/B-тест (--ab-test): считается до контроля качества, потому что
    нарушение SRM делает результат теста недействительным, а не предупреждением."""
    if not getattr(p.args, "ab_test", False):
        return
    group_col = getattr(p.args, "ab_group_col", "experiment_group")
    p.ab_group_col = group_col
    ab_source_name, ab_frame = _ab_source(p.tables, group_col)
    if ab_frame is None:
        p.notes.append(
            f"A/B-тест пропущен: в таблицах нет колонки групп «{group_col}»."
        )
        return
    metric_col = _ab_metric_column(ab_frame, getattr(p.args, "ab_metric", "value"))
    if metric_col is None:
        p.notes.append(
            "A/B-тест пропущен: в таблице "
            f"«{ab_source_name}» нет колонки метрики "
            f"(искали «{getattr(p.args, 'ab_metric', 'value')}\", amount, balance, revenue)."
        )
        return
    p.ab_source_name = ab_source_name
    p.ab_result = run_ab_test(
        ab_frame,
        group_col=group_col,
        metric_col=metric_col,
        denominator_col=getattr(p.args, "ab_denominator", None),
        pre_metric_col=getattr(p.args, "ab_pre_metric", None),
        metric_type=getattr(p.args, "ab_metric_type", "continuous"),
        higher_is_better=not getattr(p.args, "ab_lower_is_better", False),
    )


def _stage_quality(p: _Pipeline) -> None:
    """Контроль качества входных данных и проверки A/B-теста (SRM, пересечение групп)."""
    quality = validate_inputs(p.tables)
    if p.ab_result is not None and p.ab_result.get("available"):
        srm = p.ab_result.get("srm_check", {})
        srm_ok = bool(srm.get("srm_ok"))
        overlap = int(p.ab_result.get("assignment_overlap_clients", 0))
        if srm_ok:
            srm_detail = f"SRM пройден: p={srm.get('p_value')}"
        elif srm.get("status") == "unavailable":
            srm_detail = f"SRM не проверен: {srm.get('assumption', '')}"
        else:
            srm_detail = f"Нарушен SRM: p={srm.get('p_value')} < 0.001 — результат теста недействителен"
        quality.add("ab_srm_check", srm_ok, srm_detail)
        quality.add(
            "ab_assignment_overlap",
            overlap == 0,
            (f"Клиентов в обеих группах: {overlap} — такие единицы исключены, "
             "результат теста помечен недействительным"
             if overlap else "Каждый клиент принадлежит одной группе"),
        )
    p.quality = quality
    log(p.args, f"Контроль качества: {len(quality.checks)} проверок, "
              f"{len(quality.failed)} fail, {len(quality.warned)} warn")
    for check in quality.failed + quality.warned:
        log(p.args, f"  [{check.status}] {check.check_id}: {check.detail}")

    if p.args.strict:
        assert_no_blocking_failures(quality)


def _init_metrics_payload(p: _Pipeline) -> None:
    """Инициализирует metrics_payload: метаданные, качество и накопители разделов."""
    assert p.quality is not None
    p.metrics_payload = {
        "meta": {
            "version": __version__,
            "data_dir": p.data_dir.name,
            "adapter": p.args.adapter,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
        "quality": p.quality.to_dict(),
        "assumptions": p.assumptions,
        "warnings": p.warnings,
        "sections": {},
    }


def _stage_portfolio(p: _Pipeline) -> None:
    """Раздел «Портфель»: сводка по типам продуктов и график."""
    portfolio = p.tables.get("portfolio")
    if portfolio is None or "balance" not in portfolio.columns:
        return
    result = portfolio_summary(portfolio, p.tables.get("products"), p.tables.get("clients"))
    frame = result["rows"]
    p.sections.append(("Портфель по типам продуктов", frame, ""))
    p.metrics_payload["sections"]["portfolio"] = {
        "totals": result["totals"], "rows": records(frame),
    }
    total_balance = result["totals"]["total_balance"]
    p.headline.append(headline_row("Остаток по портфелю", total_balance / 1e6, "млн руб.",
                                 "portfolio.balance", digits=1))
    p.headline.append(headline_row("Счетов в портфеле", result["totals"]["accounts"], "шт.",
                                 "portfolio.account_id", digits=0))
    if result["totals"].get("par30_pct") is not None:
        p.headline.append(headline_row("PAR 30", result["totals"]["par30_pct"], "%",
                                     "portfolio.dpd"))
    _safe_chart(p, "Портфель по типам продуктов", "Ошибка построения графика портфеля",
                lambda: chart_portfolio(frame, p.charts_dir / "portfolio.png"))


def _stage_funnel(p: _Pipeline) -> None:
    """Раздел «Воронка»: сводка, поэтапный TAT и SLA, сезонность событий."""
    funnel_source = p.tables.get("funnel_events")
    funnel_column = "stage"
    funnel_table_name = "funnel_events"
    if funnel_source is None and p.tables.get("sales") is not None:
        funnel_source = p.tables["sales"]
        funnel_column = "funnel_stage"
        funnel_table_name = "sales"
    if funnel_source is None or funnel_column not in funnel_source.columns:
        return
    funnel = funnel_summary(funnel_source, funnel_column)
    p.sections.append(("Воронка продаж", funnel["rows"], funnel["assumption"]))
    p.assumptions.append(funnel["assumption"])
    p.metrics_payload["sections"]["funnel"] = {
        "rows": records(funnel["rows"]),
        "entities": funnel["entities"],
        "assumption": funnel["assumption"],
    }
    last = funnel["rows"].iloc[-1]
    p.headline.append(headline_row("Сквозная конверсия", last["from_start_pct"], "%",
                                 funnel_table_name))
    p.headline.append(headline_row("Участников воронки", funnel["entities"], funnel["entity"],
                                 funnel_table_name, digits=0))
    _safe_chart(p, "Воронка продаж", "Ошибка построения графика воронки",
                lambda: chart_funnel(funnel["rows"], p.charts_dir / "funnel.png"))

    # --- Поэтапный TAT и SLA ---
    sales_for_tat = p.tables.get("sales") if funnel_table_name == "funnel_events" else None
    tat_result = funnel_tat(funnel_source, sales=sales_for_tat)
    if tat_result.get("available"):
        if not tat_result["by_transition"].empty:
            p.sections.append(("Воронка: поэтапный TAT (дни)", tat_result["by_transition"],
                             tat_result["assumption"]))
            p.metrics_payload["sections"]["funnel_tat"] = {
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
            # Headline: медианный TAT по последнему переходу
            last_trans = tat_result["by_transition"].iloc[-1]
            p.headline.append(headline_row(
                f"TAT {last_trans['transition']} (медиана)", last_trans["median_p50_days"], "дней",
                "funnel_events"
            ))
        if not tat_result.get("skipped_transitions", pd.DataFrame()).empty:
            p.sections.append((
                "Воронка: переходы с пропущенным этапом",
                tat_result["skipped_transitions"],
                "Эти переходы охватывают несколько этапов сразу, поэтому в SLA и TAT "
                "по этапам не входят.",
            ))
        if not tat_result["aging_backlog"].empty:
            p.sections.append(("Воронка: зависший бэклог", tat_result["aging_backlog"], ""))
        if not tat_result["survival_curve"].empty:
            p.sections.append(("Воронка: удержание Каплана-Мейера", tat_result["survival_curve"], ""))

    # --- Сезонность воронки (если есть даты и количества) ---
    date_col = next((c for c in ("event_date", "stage_date", "application_date")
                     if c in funnel_source.columns), None)
    if date_col is not None:
        funnel_ts = funnel_source[[date_col]].copy()
        # Приводим даты событий к началу месяца (YYYY-MM-01) и считаем поток событий
        funnel_periods = []
        for value in funnel_ts[date_col]:
            ym = period_ym(value) if pd.notna(value) else ""
            funnel_periods.append(f"{ym}-01" if ym else "")
        funnel_ts["period"] = funnel_periods
        funnel_ts["events_count"] = 1.0
        season_result = seasonality_summary(funnel_ts, value_col="events_count", period_col="period")
        if season_result.get("available"):
            p.sections.append(("Воронка: сезонные индексы", season_result["seasonal_indices"],
                             season_result["assumption"]))
            p.metrics_payload["sections"]["funnel_seasonality"] = {
                "seasonal_indices": records(season_result["seasonal_indices"]),
                "components": records(season_result["components"]),
                "strength_seasonal": season_result["strength_seasonal"],
                "strength_trend": season_result["strength_trend"],
                "mode_used": season_result["mode_used"],
                "assumption": season_result["assumption"],
            }


def _stage_ab_report(p: _Pipeline) -> None:
    """Раздел «Эксперимент»: отчёт по A/B-тесту."""
    ab_result = p.ab_result
    if ab_result is None:
        return
    if ab_result.get("available"):
        p.sections.append(("Эксперимент: A/B-тест", _ab_report_frame(ab_result),
                         ab_result["assumption"]))
        p.assumptions.append(ab_result["assumption"])
        p.metrics_payload["sections"]["ab_test"] = ab_result
        p.headline.append(headline_row(
            "A/B: абсолютный эффект", ab_result.get("absolute_effect"), "",
            f"{p.ab_source_name}.{p.ab_group_col}"))
        p.headline.append(headline_row(
            "A/B: относительный эффект", ab_result.get("relative_uplift_pct"), "%",
            f"{p.ab_source_name}.{p.ab_group_col}"))
    else:
        p.warnings.append(f"A/B-тест не рассчитан: {ab_result.get('assumption', '')}")


def _stage_segmentation(p: _Pipeline) -> None:
    """Раздел «Сегментация клиентов» (--segment): RFM + Risk, опционально кластеризация."""
    if not getattr(p.args, "segment", False):
        return
    clients_table = p.tables.get("clients")
    portfolio_table = p.tables.get("portfolio")
    if clients_table is None or portfolio_table is None:
        p.warnings.append("Сегментация пропущена: нужны таблицы clients и portfolio.")
        return
    segmentation_result = segment_clients(
        clients_table,
        portfolio_table,
        sales=p.tables.get("sales"),
        enable_clustering=not getattr(p.args, "no_cluster", False),
    )
    if segmentation_result.get("available"):
        p.sections.append(("Клиенты: сегменты RFM + Risk",
                         _segment_report_frame(segmentation_result["profiles"]),
                         segmentation_result["assumption"]))
        p.assumptions.append(segmentation_result["assumption"])
        p.metrics_payload["sections"]["segmentation"] = {
            "profiles": records(segmentation_result["profiles"]),
            "client_assignments": records(segmentation_result["client_assignments"]),
            "optimal_k": segmentation_result["optimal_k"],
            "silhouette_score": segmentation_result["silhouette_score"],
            "assumption": segmentation_result["assumption"],
        }
        top = segmentation_result["profiles"].iloc[0]
        p.headline.append(headline_row(
            f"Крупнейший сегмент: {top['rfm_segment']}",
            top["portfolio_share_pct"], "%", "clients, portfolio"))
    else:
        p.warnings.append(f"Сегментация не рассчитана: {segmentation_result.get('assumption', '')}")


def _stage_cohort(p: _Pipeline) -> None:
    """Когорты (--cohort): старт когорты и retention-кривые по возрасту в месяцах.

    Соглашения — references/cohorts.md: старт когорты — месяц первого продукта
    из portfolio.open_date, иначе registration_date из clients. Клиент активен
    в месяце, если у него есть счёт с ненулевым остатком, не закрытый к концу
    месяца. Результат — доля активных когорты по возрасту (возраст 0 = месяц
    старта).
    """
    if not getattr(p.args, "cohort", False):
        return
    starts = cohort_starts(p.tables.get("clients"), p.tables.get("portfolio"))
    if starts.empty:
        p.warnings.append(
            "Когорты пропущены: нет разбираемых дат старта "
            "(portfolio.open_date или clients.registration_date)."
        )
        return
    curves = retention_curves(starts, p.tables.get("portfolio"))
    if curves.empty:
        p.warnings.append(
            "Когорты пропущены: портфель не даёт активных месяцев клиентов."
        )
        return
    frame = curves.reset_index()
    p.sections.append((
        "Когорты: удержание по возрасту (мес.)",
        frame,
        "Возраст 0 — месяц старта когорты. Клиент активен в месяце, если у "
        "него есть счёт с ненулевым остатком, не закрытый к концу месяца.",
    ))
    p.metrics_payload["sections"]["cohorts"] = {
        "starts": {str(client): ym for client, ym in starts.items()},
        "retention": records(frame),
        "cohorts": list(curves.columns),
    }
    p.headline.append(headline_row(
        "Клиентов в когортах", int(starts.size), "чел.", "clients, portfolio",
        digits=0,
    ))


def _stage_finance(p: _Pipeline) -> None:
    """Раздел «Финансы»: показатели, юнит-экономика, сезонность и прогноз выручки."""
    finance = p.tables.get("finance")
    if finance is None or finance.empty:
        return
    portfolio = p.tables.get("portfolio")
    clients = p.tables.get("clients")
    fin = finance_summary(finance, portfolio, p.tables.get("products"))
    p.sections.append(("Финансовые показатели", fin["rows"], "Выручка = проценты + комиссии + премии; "
                                                    "прямые расходы = фондирование + резервы."))
    totals = fin["totals"]
    p.metrics_payload["sections"]["finance"] = {"totals": totals, "rows": records(fin["rows"])}
    p.headline.append(headline_row("Выручка", totals["revenue"] / 1e6, "млн руб.", "finance",
                                 digits=1))
    if totals.get("margin_pct") is not None:
        p.headline.append(headline_row("Валовая маржа", totals["margin_pct"], "%", "finance"))
    unit = unit_economics(finance, clients, portfolio, p.tables.get("sales"),
                          lifetime_months=p.args.lifetime_months)
    p.unit = unit
    p.assumptions.extend(unit["assumptions"])
    unit_frame = pd.DataFrame([
        {"Показатель": "Выручка", "Значение": fmt_num(unit["revenue"] / 1e6, 2), "Ед.": "млн руб."},
        {"Показатель": "Активные клиенты", "Значение": fmt_num(unit["active_clients"], 0), "Ед.": "чел."},
        {"Показатель": "Новые клиенты за период", "Значение": fmt_num(unit["new_clients"], 0),
         "Ед.": "чел."},
        {"Показатель": "ARPU (в месяц)", "Значение": fmt_num(unit["arpu"], 2), "Ед.": "руб./клиент"},
        {"Показатель": "CAC", "Значение": fmt_num(unit["cac"], 2), "Ед.": "руб./клиент"},
        {"Показатель": "LTV (gross)", "Значение": fmt_num(unit["ltv_gross"], 2), "Ед.": "руб."},
        {"Показатель": "LTV / CAC", "Значение": fmt_num(unit["ltv_cac"], 2), "Ед.": "x"},
        {"Показатель": "Окупаемость CAC", "Значение": fmt_num(unit["payback_months"], 1), "Ед.": "мес."},
    ])
    p.sections.append(("Юнит-экономика", unit_frame,
                     f"Срок жизни клиента: {unit['lifetime_months']:.0f} мес."))
    p.metrics_payload["sections"]["unit_economics"] = unit
    if unit["ltv_cac"] is not None:
        client_src = unit.get("client_source", "нет данных")
        ltv_source = f"finance, {client_src.split('.')[0]}" if "." in client_src else "finance, portfolio"
        p.headline.append(headline_row("LTV / CAC", unit["ltv_cac"], "x", ltv_source))

    # --- Сезонность финансов ---
    if "period" in fin["rows"].columns:
        fin_periods = fin["rows"][["period", "revenue"]].copy()
        fin_periods = fin_periods.dropna(subset=["period"])
        if not fin_periods.empty:
            season_result = seasonality_summary(fin_periods, value_col="revenue", period_col="period")
            if season_result.get("available"):
                p.sections.append(("Финансы: сезонные индексы", season_result["seasonal_indices"],
                                 season_result["assumption"]))
                p.metrics_payload["sections"]["finance_seasonality"] = {
                    "seasonal_indices": records(season_result["seasonal_indices"]),
                    "components": records(season_result["components"]),
                    "strength_seasonal": season_result["strength_seasonal"],
                    "strength_trend": season_result["strength_trend"],
                    "mode_used": season_result["mode_used"],
                    "assumption": season_result["assumption"],
                }

    # --- Прогноз выручки: только при явно выбранной модели (legacy-режим
    # оставляет отчёт без изменений) ---
    if getattr(p.args, "forecast_model", "legacy") != "legacy" and "period" in fin["rows"].columns:
        revenue_series = (fin["rows"].groupby("period", as_index=False)["revenue"].sum()
                          .rename(columns={"period": "period_start", "revenue": "value"})
                          .sort_values("period_start"))
        revenue_forecast = _run_forecast(revenue_series, p.args)
        if revenue_forecast.get("available"):
            frame = pd.DataFrame({
                "Период": [period[:7] if period.endswith("-01") else period
                           for period in revenue_forecast["periods"]],
                **{name: values for name, values in revenue_forecast["scenarios"].items()},
            })
            p.sections.append(("Финансы: прогноз выручки", frame,
                             f"Модель: {revenue_forecast.get('method_used')}; "
                             f"MAE: {revenue_forecast['mae']}; "
                             f"sMAPE: {revenue_forecast.get('smape_pct')} %"))
            p.metrics_payload["sections"]["finance_forecast"] = revenue_forecast
            p.headline.append(headline_row(
                "Прогноз выручки (базовый сценарий)",
                revenue_forecast["scenarios"]["базовый"][0] / 1e6, "млн руб.", "finance", digits=1))


def _stage_macro(p: _Pipeline) -> None:
    """Раздел «Макро»: динамика показателя, аномалии, прогноз, корреляции, драйверы."""
    survey = p.tables.get("macro_survey")
    if survey is not None and not survey.empty:
        missing = sorted({"period_start", "industry", "indicator", "value"} - set(survey.columns))
        if missing:
            p.warnings.append(f"macro_survey: нет колонок {', '.join(missing)} — рыночный раздел пропущен.")
            survey = None
    if survey is None or survey.empty:
        return
    indicator = p.args.indicator or cbr_survey.choose_indicator(survey)
    available = sorted(str(value) for value in survey["indicator"].dropna().unique())
    if indicator not in available:
        raise MetricError(
            "Показатель %r не найден в macro_survey. Доступны: %s"
            % (indicator, ", ".join(available[:10]) or "нет")
        )
    industry = _pick_industry(survey, indicator)
    series = _series(survey, indicator, industry)
    # period_start может быть датой или текстом: .dt на тексте падает.
    # Применяем macro_dynamics для расчёта change_pct и yoy_pct
    series = macro_dynamics(series, value_col="value")
    dynamics_view = series.tail(36).assign(
        period_start=lambda d: period_labels(d["period_start"]))
    cols = [c for c in ("period_start", "value", "change_pct", "yoy_pct") if c in dynamics_view.columns]
    p.sections.append(("Макро: динамика показателя", dynamics_view[cols],
                     f"Показатель: {indicator}. Отрасль: {industry}."))
    anomalies = macro_anomalies(series, value_col="value", group_cols=())
    if not anomalies.empty:
        view = anomalies.assign(period_start=lambda d: period_labels(d["period_start"]))
        p.sections.append(("Макро: аномалии", view[["period_start", "value", "_z"]].rename(
            columns={"period_start": "Период", "value": "Значение", "_z": "Z-score"}), ""))
    p.metrics_payload["sections"]["macro"] = {
        "indicator": indicator,
        "industry": industry,
        "points": int(len(series)),
        "anomalies": records(anomalies),
    }
    p.headline.append(headline_row(f"{short(indicator)} (последнее)", series["value"].iloc[-1],
                                 "п.", f"macro_survey, {industry}"))
    _safe_chart(p, "Динамика по отрасли", "Ошибка построения графика макро-динамики",
                lambda: chart_series(series, "value", "period_start", p.charts_dir / "macro.png",
                                     label=industry))
    if not anomalies.empty:
        _safe_chart(p, "Аномалии по отрасли", "Ошибка построения графика аномалий",
                    lambda: chart_anomalies(anomalies, p.charts_dir / "anomalies.png", label=industry))

    forecast = _run_forecast(series, p.args)
    p.metrics_payload["sections"]["forecast"] = forecast
    if forecast.get("available"):
        p.assumptions.append(forecast["assumption"])
        frame = pd.DataFrame({
            "Период": [period[:7] if period.endswith("-01") else period
                       for period in forecast["periods"]],
            **{name: values for name, values in forecast["scenarios"].items()},
        })
        model_note = ""
        if forecast.get("method_used"):
            model_note = (f"Модель: {forecast['method_used']}; "
                          f"MAE: {forecast['mae']}; "
                          f"sMAPE: {forecast.get('smape_pct')} %; "
                          f"MASE: {forecast.get('mase')}")
        else:
            model_note = (f"MAE: {forecast['mae']}; "
                          f"MAPE: {forecast['mape_pct'] if forecast['mape_pct'] is not None else '— (все факты в бэктесте = 0)'} %")
        p.sections.append(("Прогноз: значения", frame, model_note))
        _safe_chart(p, "Прогноз по сценариям", "Ошибка построения графика прогноза",
                    lambda: chart_forecast(forecast, p.charts_dir / "forecast.png"))

    # Корреляции показателей внутри отрасли: перестановочный p-value не даёт
    # принять случайную связь за вывод, число проверенных пар фиксируется.
    correlation = _correlations(survey, industry)
    if not correlation["pairs"].empty:
        note = "Корреляция не означает причинность: это связь, а не механизм."
        p.sections.append(("Макро: корреляции показателей", correlation["pairs"], note))
        p.assumptions.append(
            f"{note} Проверено пар: {correlation['tested']}; "
            f"показаны {len(correlation['pairs'])} с наибольшим |r|; "
            "в матрицу вошло не более 8 показателей по покрытию."
        )
        p.metrics_payload["sections"]["correlations"] = {
            "industry": industry,
            "tested": int(correlation["tested"]),
            "pairs": records(correlation["pairs"]),
        }
        _safe_chart(p, "Корреляционная матрица", "Ошибка построения графика корреляций",
                    lambda: chart_correlation(correlation["matrix"], p.charts_dir / "correlation.png"))

    if "html" in p.formats:
        build_dashboard(survey, indicator, p.out_dir / "dashboard.html",
                        title=f"Дашборд: {indicator}")

    # --- Лаговые связи макропоказателей (--drivers) ---
    if getattr(p.args, "drivers", False):
        industry_frame = survey[survey["industry"] == industry]
        lead_lag = macro_lead_lag(
            industry_frame,
            period_col="period" if "period" in industry_frame.columns else "period_start",
            max_lag=getattr(p.args, "drivers_max_lag", 3),
        )
        if lead_lag.get("available"):
            p.sections.append(("Макро: опережающие связи (Грейнджер)", lead_lag["links"],
                             lead_lag["assumption"]))
            p.assumptions.append(lead_lag["assumption"])
            p.metrics_payload["sections"]["macro_lead_lag"] = {
                "links": records(lead_lag["links"]),
                "max_lag_used": lead_lag["max_lag_used"],
                "periods_analyzed": lead_lag["periods_analyzed"],
                "significant_count": lead_lag["significant_count"],
                "assumption": lead_lag["assumption"],
            }
            p.headline.append(headline_row(
                "Значимых лаговых связей (FDR < 0.05)", lead_lag["significant_count"], "шт.",
                "macro_survey"))
        else:
            p.warnings.append(f"Лаговая причинность не рассчитана: {lead_lag.get('assumption', '')}")


def _stage_macro_tables(p: _Pipeline) -> None:
    """Раздел «Рыночные таблицы» (macro_*): структура, динамика, аномалии, графики."""
    macro_specs = {
        "macro_deposits": ("value_mln_rub", "category", "Вклады и депозиты"),
        "macro_loans": ("value_mln_rub", "category", "Кредитный портфель"),
        "macro_profit": ("profit_total_mln_rub", None, "Прибыль организаций"),
        "macro_securities": ("value_mln_rub", "instrument_type", "Ценные бумаги"),
    }
    for key, (value_col, group_col, title) in macro_specs.items():
        table = p.tables.get(key)
        if table is None or value_col not in table.columns:
            continue
        table = normalize_periods(table).dropna(subset=["period_start"])
        if table.empty:
            continue
        if group_col and group_col in table.columns:
            structure = macro_structure(table, value_col, group_col)
            p.sections.append((f"{title}: структура", structure, f"Источник: {key}"))
        totals = table.groupby("period_start", as_index=False)[value_col].sum()
        dynamics = macro_dynamics(totals, value_col=value_col)
        view = dynamics.tail(36).assign(
            period_start=lambda d: period_labels(d["period_start"]))
        cols = [c for c in ("period_start", value_col, "change_pct", "yoy_pct") if c in view.columns]
        p.sections.append((f"{title}: динамика", view[cols], ""))
        anomalies = macro_anomalies(table, value_col=value_col,
                                    group_cols=(group_col,) if group_col else ())
        if not anomalies.empty:
            view_a = anomalies.assign(
                period_start=lambda d: period_labels(d["period_start"]))
            columns = [c for c in ("period_start", group_col, value_col, "_z") if c and c in view_a.columns]
            p.sections.append((f"{title}: аномалии", view_a[columns], ""))
        _safe_chart(p, f"{title}: динамика", f"Ошибка построения графика {title}",
                    lambda key=key, totals=totals, value_col=value_col, title=title:
                    chart_series(totals, value_col, "period_start",
                                 p.charts_dir / f"{key}.png", title=f"{title}: динамика"))
        p.headline.append(headline_row(f"{title} (последнее)", totals[value_col].iloc[-1],
                                     "млн руб.", key))
        p.metrics_payload["sections"][key] = {
            "rows": records(view), "anomalies": records(anomalies),
        }


def _stage_comparison(p: _Pipeline) -> None:
    """Раздел «Сравнение двух выгрузок» (--compare-dirs): схема, Bridge, P&L, PVM, PAR."""
    if not getattr(p.args, "compare_dirs", None):
        return
    base_dir = Path(p.args.compare_dirs[0])
    target_dir = Path(p.args.compare_dirs[1])
    label_base, label_target = p.args.labels
    tables_base = load_tables(base_dir)
    tables_target = load_tables(target_dir)
    tables_base, _ = client_csv.normalize(tables_base)
    tables_target, _ = client_csv.normalize(tables_target)
    if p.pii_mode != "off":
        shared_secret = secrets.token_hex(32)
        tables_base, _ = sanitize_tables(tables_base, mode=p.pii_mode, secret_key=shared_secret)
        tables_target, _ = sanitize_tables(tables_target, mode=p.pii_mode, secret_key=shared_secret)
    comparison = compare_snapshots(tables_base, tables_target, label_base, label_target)
    if not comparison.get("available"):
        return
    p.sections.append((f"Сравнение срезов: {label_base} → {label_target}: схема",
                     comparison["schema"]["table_summary"],
                     comparison["assumption"]))
    bridge = comparison["portfolio_bridge"]
    if bridge.get("available"):
        def _pct(value: float | None) -> str:
            return "—" if value is None else f"{float(value):.2f}%"

        p.sections.append(("Сравнение: портфельный Bridge", bridge["bridge_table"],
                         f"Δ портфель: {bridge['balance_delta']:,.2f} ({_pct(bridge['balance_growth_pct'])}), "
                         f"Retention: {_pct(bridge['client_retention_pct'])}, "
                         f"NRR: {_pct(bridge['net_dollar_retention_pct'])}"))
        p.headline.append(headline_row(
            f"Δ Портфель ({label_base}→{label_target})", bridge["balance_delta"], "руб.",
            "portfolio", digits=0
        ))
        p.headline.append(headline_row(
            "Client Retention", bridge["client_retention_pct"], "%",
            "portfolio"
        ))
        p.headline.append(headline_row(
            "Net Dollar Retention", bridge["net_dollar_retention_pct"], "%",
            "portfolio"
        ))
    if not comparison["finance_comparison"].empty:
        p.sections.append(("Сравнение: P&L", comparison["finance_comparison"], ""))

    # --- Факторный разбор отклонений (--drivers) ---
    if getattr(p.args, "drivers", False):
        pvm_base, pvm_segment = _pvm_input(tables_base)
        pvm_target, _ = _pvm_input(tables_target)
        if pvm_base is not None and pvm_target is not None:
            pvm = pvm_decomposition(
                pvm_base, pvm_target,
                segment_col=pvm_segment, volume_col="volume", value_col="revenue",
            )
            if pvm.get("available"):
                effects = pvm["effects"]
                frame = pd.DataFrame([
                    {"Эффект": "Объём", "Вклад": effects["volume_effect"]},
                    {"Эффект": "Продуктовый микс", "Вклад": effects["mix_effect"]},
                    {"Эффект": "Ставка (цена)", "Вклад": effects["rate_effect"]},
                    {"Эффект": "Взаимодействие", "Вклад": effects["interaction_effect"]},
                    {"Эффект": "Итого изменение", "Вклад": pvm["total_delta"]},
                ])
                p.sections.append((f"Факторный разбор PVM ({label_base} → {label_target})",
                                 frame, pvm["assumption"]))
                p.metrics_payload["sections"]["pvm"] = {
                    "effects": pvm["effects"],
                    "total_delta": pvm["total_delta"],
                    "by_segment": records(pvm["by_segment"]),
                    "assumption": pvm["assumption"],
                }
                p.headline.append(headline_row("PVM: вклад объёма", effects["volume_effect"],
                                            "руб.", "sales"))
                p.headline.append(headline_row("PVM: вклад ставки", effects["rate_effect"],
                                            "руб.", "sales"))
        else:
            p.warnings.append("PVM-разбор пропущен: в выгрузках нет таблицы sales с суммой сделки.")

        port_base = tables_base.get("portfolio")
        if port_base is None:
            port_base = tables_base.get("accounts")
        port_target = tables_target.get("portfolio")
        if port_target is None:
            port_target = tables_target.get("accounts")
        if port_base is not None and port_target is not None:
            par_shift = par_shift_decomposition(port_base, port_target)
            if par_shift.get("available"):
                frame = pd.DataFrame([
                    {"Эффект": "Риск внутри продуктов", "Вклад, п.п.": par_shift["within_risk_effect_pp"]},
                    {"Эффект": "Сдвиг структуры портфеля", "Вклад, п.п.": par_shift["structural_mix_effect_pp"]},
                    {"Эффект": "Итого изменение PAR", "Вклад, п.п.": par_shift["delta_par_pp"]},
                ])
                p.sections.append((f"Разложение сдвига PAR ({label_base} → {label_target})",
                                 frame, par_shift["assumption"]))
                p.metrics_payload["sections"]["par_shift"] = {
                    "par_base_pct": par_shift["par_base_pct"],
                    "par_target_pct": par_shift["par_target_pct"],
                    "delta_par_pp": par_shift["delta_par_pp"],
                    "within_risk_effect_pp": par_shift["within_risk_effect_pp"],
                    "structural_mix_effect_pp": par_shift["structural_mix_effect_pp"],
                    "by_segment": records(par_shift["by_segment"]),
                    "assumption": par_shift["assumption"],
                }
                p.headline.append(headline_row("PAR: вклад риска внутри продуктов",
                                            par_shift["within_risk_effect_pp"], "п.п.",
                                            "portfolio.dpd"))

    p.metrics_payload["sections"]["comparison"] = {
        "labels": comparison["labels"],
        "schema": {k: records(v) if hasattr(v, "to_dict") else v
                   for k, v in comparison["schema"].items()},
        "portfolio_bridge": {k: records(v) if hasattr(v, "to_dict") else v
                              for k, v in bridge.items()},
        "finance_comparison": records(comparison["finance_comparison"]),
        "assumption": comparison["assumption"],
    }


def _stage_migration(p: _Pipeline) -> None:
    """Раздел «Матрица миграции PAR-бакетов» (--migration + --compare-dirs)."""
    if not getattr(p.args, "migration", False):
        return
    if not getattr(p.args, "compare_dirs", None):
        p.warnings.append("Миграция пропущена: нужен флаг --compare-dirs для двух срезов.")
        return
    base_dir = Path(p.args.compare_dirs[0])
    target_dir = Path(p.args.compare_dirs[1])
    tables_base = load_tables(base_dir)
    tables_target = load_tables(target_dir)
    tables_base, _ = client_csv.normalize(tables_base)
    tables_target, _ = client_csv.normalize(tables_target)
    if p.pii_mode != "off":
        shared_secret = secrets.token_hex(32)
        tables_base, _ = sanitize_tables(tables_base, mode=p.pii_mode, secret_key=shared_secret)
        tables_target, _ = sanitize_tables(tables_target, mode=p.pii_mode, secret_key=shared_secret)

    port_base = tables_base.get("portfolio")
    if port_base is None:
        port_base = tables_base.get("accounts")
    port_target = tables_target.get("portfolio")
    if port_target is None:
        port_target = tables_target.get("accounts")

    if port_base is None or port_target is None:
        p.warnings.append("Миграция пропущена: нет таблицы portfolio в одной из выгрузок.")
        return

    matrix = migration_matrix(port_base, port_target, mode=p.args.migration_mode)

    if matrix.empty:
        p.warnings.append("Матрица миграции пуста.")
        return

    # Format for report
    frame = matrix.reset_index().rename(columns={"index": "base_bucket"})
    p.sections.append((
        f"Миграция PAR-бакетов ({p.args.labels[0]} → {p.args.labels[1]})",
        frame,
        f"Режим: {p.args.migration_mode}. Строки = базовый срез, столбцы = целевой срез. Сумма по строке = 100%.",
    ))
    p.metrics_payload["sections"]["migration"] = {
        "matrix": records(frame),
        "mode": p.args.migration_mode,
        "labels": p.args.labels,
        "assumption": "Клиент назначается в худший бакет по его счетам. Сумма по строке = 100%.",
    }


def _stage_vintage(p: _Pipeline) -> None:
    """Раздел «Винтажный анализ» (--vintage)."""
    if not getattr(p.args, "vintage", False):
        return

    portfolio = p.tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        p.warnings.append("Винтажный анализ пропущен: нет таблицы portfolio.")
        return

    clients = p.tables.get("clients")
    vintage_df = vintage_analysis(portfolio, clients)

    if vintage_df.empty:
        p.warnings.append("Винтажный анализ: нет данных для расчёта.")
        return

    frame = vintage_df.reset_index()
    p.sections.append((
        "Винтажный анализ: баланс и просрочка по месяцам открытия",
        frame,
        "Баланс и PAR считаются на дату среза портфеля. Активные = баланс > 0 и не закрыты.",
    ))
    p.metrics_payload["sections"]["vintage"] = {
        "rows": records(frame),
        "assumption": "Винтаж = месяц open_date. PAR по dpd на дату среза. Активные счета = balance > 0.",
    }


def _stage_credit_risk(p: _Pipeline) -> None:
    """Кредитный риск (--credit-risk): PD/LGD/EAD, Expected Loss, RWA (Basel IRB)."""
    if not getattr(p.args, "credit_risk", False):
        return

    portfolio = p.tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        p.warnings.append("Кредитный риск пропущен: нет таблицы portfolio.")
        return

    config = CreditRiskConfig()
    result = calculate_credit_risk(portfolio, config)

    if not result.get("available"):
        p.warnings.append(f"Кредитный риск: {result.get('assumption', 'недоступно')}")
        return

    # Summary frame for report
    frame = credit_risk_summary_frame(result)
    p.sections.append((
        "Кредитный риск: PD, LGD, EAD, Expected Loss, RWA",
        frame,
        result["assumption"],
    ))

    # Detailed breakdowns
    if result.get("summary_by_product"):
        prod_frame = pd.DataFrame(result["summary_by_product"])
        p.sections.append((
            "Кредитный риск: разбивка по продуктам",
            prod_frame,
            "EAD-weighted averages per product.",
        ))

    if result.get("summary_by_bucket"):
        bucket_frame = pd.DataFrame(result["summary_by_bucket"])
        p.sections.append((
            "Кредитный риск: разбивка по PAR-бакетам",
            bucket_frame,
            "EAD-weighted averages per PAR bucket.",
        ))

    # Store in metrics payload
    p.metrics_payload["sections"]["credit_risk"] = {
        "portfolio": result["portfolio"],
        "summary_by_product": result.get("summary_by_product"),
        "summary_by_bucket": result.get("summary_by_bucket"),
        "assumption": result["assumption"],
    }

    # Headline
    port = result["portfolio"]
    p.headline.append(headline_row(
        "Ожидаемые потери (EL)", port["total_expected_loss"] / 1e6, "млн руб.", "credit_risk", digits=1
    ))
    p.headline.append(headline_row(
        "RWA", port["total_rwa"] / 1e6, "млн руб.", "credit_risk", digits=1
    ))
    p.headline.append(headline_row(
        "Капитал (8% RWA)", port["capital_requirement"] / 1e6, "млн руб.", "credit_risk", digits=1
    ))


def _stage_plugins(p: _Pipeline) -> None:
    """Загрузка и выполнение пользовательских плагинов метрик.

    Выполняется после загрузки данных и контроля качества, но до расчёта основных метрик.
    Плагины могут добавлять свои разделы в отчёт и метрики в payload.
    """
    plugins_config = p.config.plugins
    if not plugins_config:
        return

    enabled = plugins_config.get("enabled", True)
    if not enabled:
        return

    directories = plugins_config.get("directories", [])
    if not directories:
        return

    # Очищаем реестр перед загрузкой (на случай повторных запусков в тестах)
    clear_registry()

    # Обнаруживаем файлы плагинов
    plugin_dirs = [Path(d) for d in directories]
    plugin_files = discover_plugins(plugin_dirs)

    if not plugin_files:
        p.notes.append(f"Плагины: файлы не найдены в директориях {[str(d) for d in plugin_dirs]}")
        return

    p.notes.append(f"Плагины: обнаружено файлов: {len(plugin_files)}")

    # Таймаут выполнения плагина
    timeout_sec = plugins_config.get("timeout_sec", 30)

    # Создаём контекст для плагинов
    plugin_logger = logging.getLogger("finanalyst.plugins")
    cancel_token = threading.Event()
    ctx = PluginContext(
        config=p.config,
        params=plugins_config.get("params", {}),
        logger=plugin_logger,
        cancel_token=cancel_token,
    )

    # Загружаем и выполняем каждый плагин
    for plugin_file in plugin_files:
        meta = load_plugin(plugin_file, allow_untrusted=getattr(p.args, "allow_untrusted_plugins", False))
        if meta is None:
            p.warnings.append(f"Плагин {plugin_file.name}: не загружен (см. логи)")
            continue

        plugin_name = meta["name"]
        p.notes.append(f"Плагин: загружен {plugin_name} v{meta['version']} (API {meta['api_version']})")

        for metric in meta["metrics"]:
            metric_name = metric["name"]
            compute_fn = metric["compute"]

            # Проверка обязательных таблиц
            missing_tables = check_required_tables(p.tables, metric["required_tables"])
            if missing_tables:
                p.warnings.append(
                    f"Плагин {plugin_name}, метрика {metric_name}: отсутствуют таблицы {missing_tables}"
                )
                continue

            # Проверка обязательных колонок
            missing_cols = check_required_columns(p.tables, metric["required_columns"])
            if missing_cols:
                p.warnings.append(
                    f"Плагин {plugin_name}, метрика {metric_name}: {', '.join(missing_cols)}"
                )
                continue

            # Выполняем compute с таймаутом
            try:
                result = run_plugin_with_timeout(compute_fn, p.tables, ctx, timeout_sec)

                # Нормализуем результат в DataFrame
                if isinstance(result, dict):
                    # Если вернули dict, пробуем сделать DataFrame
                    result_df = pd.DataFrame(result)
                elif isinstance(result, pd.DataFrame):
                    result_df = result
                else:
                    p.warnings.append(
                        f"Плагин {plugin_name}, метрика {metric_name}: неожиданный тип результата {type(result)}"
                    )
                    continue

                # Добавляем в разделы отчёта
                section_name = f"Плагины: {metric['display_name']}"
                assumption = metric.get("description", "")
                p.sections.append((section_name, result_df, assumption))

                # Сохраняем в metrics_payload
                if "plugins" not in p.metrics_payload["sections"]:
                    p.metrics_payload["sections"]["plugins"] = {}
                p.metrics_payload["sections"]["plugins"][metric_name] = {
                    "display_name": metric["display_name"],
                    "description": metric["description"],
                    "rows": records(result_df),
                    "output_schema": metric["output_schema"],
                }

                p.notes.append(f"Плагин {plugin_name}.{metric_name}: выполнен успешно, строк: {len(result_df)}")

            except PluginTimeoutError:
                p.warnings.append(
                    f"Плагин {plugin_name}, метрика {metric_name}: превышен таймаут {timeout_sec}с"
                )
            except Exception as e:
                p.warnings.append(
                    f"Плагин {plugin_name}, метрика {metric_name}: ошибка выполнения: {e}"
                )
                plugin_logger.exception("Plugin %s metric %s failed", plugin_name, metric_name)


def _stage_scenario(p: _Pipeline) -> None:
    """Сценарный анализ: what-if моделирование ключевых параметров.

    Запускает пайплайн несколько раз с разными параметрами и собирает результаты
    в таблицу сравнения сценариев.
    """
    scenario_config = p.config.scenario
    if not scenario_config:
        return

    enabled = scenario_config.get("enabled", False)
    if not enabled:
        return

    # Базовый конфиг для ScenarioEngine — используем текущий конфиг пайплайна
    base_config = p.config.to_dict()

    # Функция запуска пайплайна для ScenarioEngine
    def run_pipeline_fn(config_dict: dict) -> dict:
        # Создаём временный PipelineConfig
        from .config import PipelineConfig
        temp_config = PipelineConfig.from_dict(config_dict)

        # Создаём упрощённый pipeline object только для расчёта метрик
        from argparse import Namespace
        from dataclasses import dataclass, field

        @dataclass
        class TempPipeline:
            args: Namespace
            config: PipelineConfig
            tables: dict
            data_dir: Path
            chunksize: int | None = None
            out_dir: Path = field(default_factory=lambda: Path("/tmp"))
            notes: list = field(default_factory=list)
            warnings: list = field(default_factory=list)
            sections: list = field(default_factory=list)
            metrics_payload: dict = field(default_factory=lambda: {"sections": {}})
            assumptions: list = field(default_factory=list)
            headline: list = field(default_factory=list)
            charts: dict = field(default_factory=dict)
            unit: dict = field(default_factory=dict)
            ab_result: dict | None = None
            ab_group_col: str = "experiment_group"
            quality: QualityReport | None = None

        # Запускаем этапы до метрик (без отчётов)
        temp_args = Namespace(
            quiet=True,
            adapter=None,
            credit_risk=False,
            drivers=False,
            segment=False,
            cohort=False,
            migration=False,
            vintage=False,
            compare_dirs=None,
            source="files",
            pii_mode="strict",
            format="docx,pdf,xlsx,pptx,rtf,html",
            lifetime_months=12,
        )
        temp_p = TempPipeline(args=temp_args, config=temp_config, tables=p.tables, data_dir=p.data_dir, chunksize=p.chunksize, out_dir=p.out_dir)

        # Копируем данные, если они уже загружены
        if p.tables:
            temp_p.tables = p.tables
        else:
            from .core import load_tables
            temp_p.tables = load_tables(p.data_dir, p.chunksize)  # type: ignore[arg-type]

        # Запускаем этапы (без отчётов)
        from .core import validate_inputs
        temp_p.quality = validate_inputs(temp_p.tables)
        temp_p.warnings = list(temp_p.quality.warnings)
        _init_metrics_payload(temp_p)  # type: ignore[arg-type]
        _stage_plugins(temp_p)  # type: ignore[arg-type]
        _stage_portfolio(temp_p)  # type: ignore[arg-type]
        _stage_funnel(temp_p)  # type: ignore[arg-type]
        _stage_ab_report(temp_p)  # type: ignore[arg-type]
        _stage_segmentation(temp_p)  # type: ignore[arg-type]
        _stage_cohort(temp_p)  # type: ignore[arg-type]
        _stage_finance(temp_p)  # type: ignore[arg-type]
        _stage_macro(temp_p)  # type: ignore[arg-type]
        _stage_macro_tables(temp_p)  # type: ignore[arg-type]
        _stage_comparison(temp_p)  # type: ignore[arg-type]
        _stage_migration(temp_p)  # type: ignore[arg-type]
        _stage_vintage(temp_p)  # type: ignore[arg-type]
        _stage_credit_risk(temp_p)  # type: ignore[arg-type]
        _stage_metrics(temp_p)  # type: ignore[arg-type]

        return temp_p.metrics_payload

    engine = ScenarioEngine(
        base_config=base_config,
        run_pipeline_fn=run_pipeline_fn,
        key_metrics_extractor=extract_key_metrics_from_payload,
    )

    scenarios_to_run: list[Scenario] = []

    # 1. Загрузить из YAML файла
    config_file = scenario_config.get("config_file")
    if config_file:
        from pathlib import Path

        import yaml
        with open(config_file, encoding="utf-8") as f:
            scenario_data = yaml.safe_load(f) or {}
        if "scenarios" in scenario_data:
            for s in scenario_data["scenarios"]:
                scenarios_to_run.append(Scenario(
                    name=s.get("name", "unnamed"),
                    params=s.get("params", {}),
                    description=s.get("description", ""),
                ))

    # 2. Встроенные пресеты
    preset = scenario_config.get("preset")
    if preset:
        standard = create_standard_scenarios()
        if preset == "standard":
            scenarios_to_run.extend(standard)
        elif preset == "all":
            scenarios_to_run.extend(standard)

    # 3. Переопределения параметров через CLI
    cli_params = scenario_config.get("params", {})
    if cli_params:
        # Если есть базовый сценарий, применяем к нему
        if scenarios_to_run:
            base_scenario = scenarios_to_run[0]
            for key, value in cli_params.items():
                base_scenario.params[key] = value
        else:
            # Создаём один сценарий с этими параметрами
            scenarios_to_run.append(Scenario(
                name="custom",
                params=cli_params,
                description="Custom scenario from CLI params",
            ))

    if not scenarios_to_run:
        p.notes.append("Сценарный анализ: нет сценариев для запуска")
        return

    p.notes.append(f"Сценарный анализ: запуск {len(scenarios_to_run)} сценариев...")

    # Запускаем все сценарии
    results = engine.run_all(scenarios=scenarios_to_run)

    # Сохраняем результаты
    df = scenario_results_to_dataframe(results)
    summary = scenario_results_summary(results)

    # Добавляем в разделы отчёта
    if not df.empty:
        p.sections.append(("Сценарии: сравнение", df, "Сравнение ключевых метрик по сценариям"))

        # В metrics_payload
        p.metrics_payload["sections"]["scenarios"] = {
            "comparison": df.to_dict(orient="records"),
            "summary": summary,
            "scenarios_count": len(results),
        }

        p.notes.append(f"Сценарии: выполнено {len(results)} сценариев")
    else:
        p.warnings.append("Сценарии: не получены результаты")


def _stage_metrics(p: _Pipeline) -> None:
    """Плоские метрики: metrics.json и metrics.csv для сверки значений."""
    # metrics.csv — плоский список чисел для сверки: разделы, ключевые
    # показатели (raw, а не отформатированная строка) и юнит-экономика.
    metric_rows = flatten_metrics(p.sections)
    metric_rows += headline_rows(p.headline)
    metric_rows += flat_values("Юнит-экономика", p.unit)
    p.metrics_payload["metrics"] = metric_rows
    p.metrics_payload["headline"] = p.headline
    p.metrics_payload["notes"] = p.notes
    p.metrics_payload["insights"] = build_insights(p.metrics_payload["sections"])
    (p.out_dir / "metrics.json").write_text(
        json.dumps(json_ready(p.metrics_payload), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8")
    pd.DataFrame(metric_rows, columns=["section", "metric", "dimension", "value"]).to_csv(
        p.out_dir / "metrics.csv", index=False, encoding="utf-8-sig")


def _stage_reports(p: _Pipeline) -> None:
    """Финальные отчёты: DOCX/PDF/XLSX/PPTX/RTF, HTML-версия и итоговый лог."""
    assert p.quality is not None
    report = ReportData(
        title=p.args.title,
        subtitle=f"Источник: {p.data_dir.name}",
        headline=p.headline,
        assumptions=p.assumptions,
        notes=p.notes,
        warnings=p.warnings,
        sections=p.sections,
        quality=quality_frame(p.quality),
        charts=p.charts,
        meta=dict(p.metrics_payload["meta"]),
    )
    created = write_reports(report, p.out_dir, [f for f in p.formats if f != "html"])

    if "html" in p.formats:
        dashboard_path = p.out_dir / "dashboard.html"
        html_path = p.out_dir / "report.html"
        full_dashboard_path = p.out_dir / "report.html"
        has_client_sections = any(
            k in p.metrics_payload["sections"] for k in ("portfolio", "funnel", "finance", "comparison")
        )
        if dashboard_path.exists() and not has_client_sections:
            dashboard_path.replace(html_path)
        else:
            write_html(report, html_path)
        # Build comprehensive interactive dashboard
        build_full_dashboard(p.metrics_payload, p.charts, full_dashboard_path, title=p.args.title)
        created["html"] = full_dashboard_path
        if dashboard_path != html_path and dashboard_path.exists():
            created["dashboard"] = dashboard_path

    log(p.args, "")
    log(p.args, "Готово:")
    for name, path in created.items():
        log(p.args, f"  {name:5s} {path}")
    log(p.args, f"  json  {p.out_dir / 'metrics.json'}")
    log(p.args, f"  csv   {p.out_dir / 'metrics.csv'}")
    if p.warnings:
        log(p.args, f"Предупреждений: {len(p.warnings)} (см. metrics.json → warnings)")


def _stage_regulatory(p: _Pipeline) -> None:
    """Регуляторные отчёты: КоФ 101, 102, НБКИ, Базель III Пилар 3."""
    if not getattr(p.args, "regulatory", False):
        return

    log(p.args, "Регуляторная отчётность: генерация...")

    # Формируем конфиг
    reporting_date = getattr(p.args, "reporting_date", None)
    if reporting_date is None:
        from datetime import date
        reporting_date = date.today()

    reg_config = RegulatoryConfig(
        org_name=getattr(p.args, "org_name", "ООО «Финансовая Компания»"),
        org_bik=getattr(p.args, "org_bik", "044525225"),
        org_inn=getattr(p.args, "org_inn", "7707083893"),
        org_okpo=getattr(p.args, "org_okpo", "12345678"),
        reporting_date=reporting_date,
    )

    # Определяем список отчётов
    reg_reports = getattr(p.args, "reg_reports", None)
    if reg_reports is None:
        reg_reports = ["cof_101", "cof_102", "nbki", "basel_pillar3"]

    # Генерируем отчёты
    reports = generate_regulatory_reports(
        tables=p.tables,
        config=reg_config,
        include=reg_reports,
    )

    # Сохраняем
    reg_formats = getattr(p.args, "reg_formats", "json,xlsx").split(",")
    reg_out_dir = p.out_dir / "regulatory"
    saved = save_regulatory_reports(reports, reg_out_dir, formats=reg_formats)

    # Добавляем в metrics_payload
    if "regulatory" not in p.metrics_payload.get("sections", {}):
        p.metrics_payload["sections"]["regulatory"] = {}
    p.metrics_payload["sections"]["regulatory"]["generated"] = list(saved.keys())
    p.metrics_payload["sections"]["regulatory"]["output_dir"] = str(reg_out_dir)

    log(p.args, f"Регуляторные отчёты сохранены в {reg_out_dir}")
    for name, path in saved.items():
        log(p.args, f"  {name}: {path.name}")


def _stage_memory_efficient(p: _Pipeline) -> None:
    """Memory-efficient режим: streaming-пайплайн с инкрементальными метриками."""
    if not getattr(p.args, "streaming", False):
        return

    log(p.args, "Memory-efficient режим: запуск streaming-пайплайна...")

    # Определяем chunksize
    chunksize = getattr(p.args, "chunksize", None)
    if chunksize is None:
        chunksize = 50_000

    # Запускаем streaming-пайплайн
    result = run_streaming_pipeline(
        p.data_dir,
        chunksize=chunksize,
        n_workers=getattr(p.args, "mem_workers", None),
        use_processes=getattr(p.args, "mem_processes", False),
        partition_by_time=getattr(p.args, "partition_by_time", True),
        partition_by_product=getattr(p.args, "partition_by_product", False),
        enable_credit_risk=getattr(p.args, "credit_risk", False) and not getattr(p.args, "skip_heavy_metrics", False),
        enable_forecast=getattr(p.args, "forecast_h", 0) > 0 and not getattr(p.args, "skip_heavy_metrics", False),
        enable_drivers=getattr(p.args, "drivers", False) and not getattr(p.args, "skip_heavy_metrics", False),
        enable_scenario=getattr(p.args, "scenario_list", None) is not None and not getattr(p.args, "skip_heavy_metrics", False),
    )

    # Добавляем результаты в pipeline
    p.notes.extend(result.get("notes", []))
    p.warnings.extend(result.get("warnings", []))

    # Метрики из streaming-пайплайна заменяют/дополняют обычные
    streaming_metrics = result.get("metrics", {})

    # Добавляем в metrics_payload
    if "streaming" not in p.metrics_payload.get("sections", {}):
        p.metrics_payload["sections"]["streaming"] = {}
    p.metrics_payload["sections"]["streaming"]["enabled"] = True
    p.metrics_payload["sections"]["streaming"]["stats"] = result.get("stats", {})
    p.metrics_payload["sections"]["streaming"]["base_aggregations"] = result.get("base_aggregations", {})

    # Если есть streaming метрики, используем их для разделов, которых нет в обычном пайплайне
    for section_name, section_data in streaming_metrics.items():
        if section_name not in p.metrics_payload.get("sections", {}):
            p.metrics_payload["sections"][section_name] = section_data

    log(p.args, f"Memory-efficient режим: обработано {result['stats']['total_rows']:,} строк в {result['stats'].get('partitions_processed', 0)} партициях")
    for note in result.get("notes", []):
        log(p.args, f"  {note}")
    for warn in result.get("warnings", []):
        p.warnings.append(warn)
        log(p.args, f"  ВНИМАНИЕ: {warn}")


def _stage_bi_export(p: _Pipeline) -> None:
    """Экспорт метрик в форматы для BI-систем и загрузка в DWH."""
    # Файловый экспорт
    if not getattr(p.args, "bi_export", False):
        bi_export = False
    else:
        bi_export = True

    # DWH загрузка
    dwh_target = getattr(p.args, "dwh", None)

    if not bi_export and not dwh_target:
        return

    log(p.args, "BI-интеграция: экспорт метрик...")

    # Подготавливаем конфиг BI экспорта
    bi_config = BIExportConfig(
        output_dir=getattr(p.args, "bi_output_dir", Path("./bi_export")),
        file_formats=getattr(p.args, "bi_formats", "parquet,csv").split(","),
        compression=getattr(p.args, "bi_compression", "snappy"),
        partition_cols=getattr(p.args, "bi_partition_by", None),
        partition_date=getattr(p.args, "reporting_date", None),
        clean_output_dir=True,
        file_prefix="finanalyst",
    )

    # Подготавливаем DWH конфиг если нужно
    dwh_config = None
    if dwh_target:
        if dwh_target == "clickhouse":
            ch_config = ClickHouseConfig(
                host=getattr(p.args, "ch_host", "localhost"),
                port=getattr(p.args, "ch_port", 8123),
                database=getattr(p.args, "ch_database", "default"),
                user=getattr(p.args, "ch_user", "default"),
                password=getattr(p.args, "ch_password", ""),
            )
            dwh_config = {
                "connector": "clickhouse",
                "config": ch_config,
                "if_exists": getattr(p.args, "dwh_if_exists", "append"),
            }
        elif dwh_target == "postgresql":
            pg_config = PostgreSQLConfig(
                host=getattr(p.args, "dwh_pg_host", "localhost"),
                port=getattr(p.args, "dwh_pg_port", 5432),
                database=getattr(p.args, "dwh_pg_database", "finanalyst"),
                user=getattr(p.args, "dwh_pg_user", "analyst"),
                password=getattr(p.args, "dwh_pg_password", ""),
                schema=getattr(p.args, "dwh_pg_schema", "finanalyst"),
            )
            dwh_config = {
                "connector": "postgresql",
                "config": pg_config,
                "if_exists": getattr(p.args, "dwh_if_exists", "append"),
            }
        elif dwh_target == "bigquery":
            bq_project = getattr(p.args, "bq_project", None)
            bq_dataset = getattr(p.args, "bq_dataset", None)
            if not bq_project or not bq_dataset:
                raise ValueError("Для BigQuery обязательны --bq-project и --bq-dataset")
            bq_config = BigQueryConfig(
                project_id=bq_project,
                dataset_id=bq_dataset,
                location=getattr(p.args, "bq_location", "US"),
                credentials_path=getattr(p.args, "bq_credentials", None),
            )
            dwh_config = {
                "connector": "bigquery",
                "config": bq_config,
                "if_exists": getattr(p.args, "dwh_if_exists", "append"),
            }

    # Запускаем экспорт
    result = run_bi_export(
        metrics_payload=p.metrics_payload,
        output_dir=bi_config.output_dir,
        formats=bi_config.file_formats if bi_export else None,
        dwh=dwh_config,
    )

    # Логируем результаты
    if bi_export:
        log(p.args, f"BI-экспорт в {bi_config.output_dir}:")
        for name, path in result.get("files", {}).items():
            log(p.args, f"  {name}: {path}")

    if dwh_config:
        log(p.args, f"DWH загрузка ({dwh_target}):")
        for table, rows in result.get("dwh", {}).items():
            log(p.args, f"  {table}: {rows} строк")


def run(args: argparse.Namespace) -> int:
    """Конвейер отчёта: подготовка → загрузка → контроль качества → разделы → отчёты."""
    data_dir, out_dir, charts_dir, formats, chunksize, config = _prepare_dirs(args)
    p = _Pipeline(args=args, data_dir=data_dir, out_dir=out_dir,
                  charts_dir=charts_dir, formats=formats, config=config, chunksize=chunksize)
    # P1-3: audit log
    audit = get_audit(out_dir)
    audit.log("run_start", source=args.source, pii_mode=args.pii_mode, out_dir=str(out_dir))
    _stage_load(p)
    loaded = [name for name, df in p.tables.items() if df is not None]
    rows = sum(len(df) for df in p.tables.values() if df is not None)
    audit.log("tables_loaded", tables=loaded, rows=rows)
    _stage_ab_test(p)
    _stage_quality(p)
    assert p.quality is not None
    p.warnings = list(p.quality.warnings)
    _init_metrics_payload(p)
    _stage_plugins(p)
    _stage_scenario(p)
    _stage_portfolio(p)
    _stage_funnel(p)
    _stage_ab_report(p)
    _stage_segmentation(p)
    _stage_cohort(p)
    _stage_finance(p)
    _stage_macro(p)
    _stage_macro_tables(p)
    _stage_comparison(p)
    _stage_migration(p)
    _stage_vintage(p)
    _stage_credit_risk(p)
    _stage_memory_efficient(p)
    _stage_metrics(p)
    _stage_regulatory(p)
    _stage_bi_export(p)
    _stage_reports(p)
    audit.log("run_end", status="ok")
    audit.close()
    return 0


def _compute_single_metric(metric: str, tables: dict) -> dict | None:
    """Рассчитать одну метрику по загруженным таблицам (для команды query)."""
    from .metrics import finance_summary, portfolio_summary, unit_economics

    portfolio = tables.get("portfolio")
    finance = tables.get("finance")
    clients = tables.get("clients")
    products = tables.get("products")
    m = metric.lower()

    if m in ("par_30", "par30"):
        if portfolio is None:
            return None
        result = portfolio_summary(portfolio, products, clients)
        val = result["totals"]["par30_pct"]
        return _wrap("par_30", val, result["totals"]["explanations"]["par30"])
    if m in ("par_60", "par60"):
        if portfolio is None:
            return None
        result = portfolio_summary(portfolio, products, clients)
        val = result["totals"]["par60_pct"]
        return _wrap("par_60", val, result["totals"]["explanations"]["par60"])
    if m in ("par_90", "par90"):
        if portfolio is None:
            return None
        result = portfolio_summary(portfolio, products, clients)
        val = result["totals"]["par90_pct"]
        return _wrap("par_90", val, result["totals"]["explanations"]["par90"])
    if m == "nim":
        if finance is None:
            return None
        result = finance_summary(finance, portfolio)
        val = result["totals"].get("nim_pct")
        expl = result["totals"].get("explanations", {}).get("nim")
        return _wrap("nim", val, expl)
    if m in ("cac", "arpu", "ltv_gross", "ltv_cac"):
        if finance is None:
            return None
        result = unit_economics(finance, clients=clients, portfolio=portfolio)
        val = result.get(m)
        expl = result.get("explanations", {}).get(m)
        return _wrap(m, val, expl)
    return None


def _wrap(name: str, value, explanation: dict | None) -> dict:
    """Обернуть значение метрики в единый формат ответа query."""
    if value is None or (isinstance(value, float) and value != value):  # NaN
        status = "null"
        formatted = "null"
    else:
        status = "ok"
        formatted = f"{value:.2f}%"
    return {
        "name": name,
        "value": value,
        "formatted_value": formatted,
        "unit": "ratio",
        "status": status,
        "explanation": explanation,
    }


def cmd_query(args: argparse.Namespace) -> int:
    """Точечный запрос одной метрики (для coding-агентов, P1-2)."""
    from .core import load_tables

    if not args.data_dir:
        print("--data-dir обязателен для команды query", file=sys.stderr)
        return 2

    tables = load_tables(args.data_dir)
    result = _compute_single_metric(args.metric, tables)
    if result is None:
        print(f"Неизвестная метрика или нет данных: {args.metric}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(json_ready(result), ensure_ascii=False))
    else:
        print(f"{result['name']}: {result['formatted_value']}")
        if result.get("explanation"):
            print(f"  формула: {result['explanation']['formula']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "command", None) == "query":
        return cmd_query(args)
    try:
        return run(args)
    except (DataLoadError, MetricError, ValueError) as exc:
        print(f"Ошибка данных: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except Exception:  # noqa: BLE001 - показываем трассировку, но с понятным кодом
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
