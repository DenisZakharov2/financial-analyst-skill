"""CLI: загрузка → проверки → метрики → графики → отчёты.

Коды возврата: 0 — успех, 2 — ошибка данных или контроля качества,
1 — непредвиденная ошибка. Ошибки не проглатываются.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .pipeline.utils import json_ready, json_response

if TYPE_CHECKING:
    from .config import PipelineConfig
    from .registry import MetricResult

_METRIC_ALIASES: dict[str, str] = {
    "par30": "par_30",
    "par60": "par_60",
    "par90": "par_90",
    "ltvcac": "ltv_cac",
    "ltvgross": "ltv_gross",
    "loss_ratio": "written_loss_ratio",
    "pension_return": "holding_period_return",
}


def _normalize_metric_name(name: str) -> str:
    key = name.strip().lower().replace("-", "_")
    return _METRIC_ALIASES.get(key.replace("_", ""), _METRIC_ALIASES.get(key, key))


def _emit_error(message: str, code: int, error_code: str, as_json: bool, remediation: str | None = None) -> int:
    if as_json:
        payload = {
            "status": "error",
            "exit_code": code,
            "error_code": error_code,
            "message": message,
        }
        if remediation:
            payload["remediation"] = remediation
        print(json.dumps(json_response(payload), ensure_ascii=False), file=sys.stderr)
    else:
        print(message, file=sys.stderr)
    return code


# --------------------------------------------------------------------------
# Аргументы
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Финансовый анализ портфеля, воронки и макро-данных с генерацией отчётов.",
    )
    # ... (existing args)

    # ВАЖНО: все аргументы, которые должны перезаписывать YAML только при явном указании,
    # должны иметь default=argparse.SUPPRESS. Для остальных — нормальные дефолты.
    # Поскольку переводить все 80+ аргументов на SUPPRESS — огромная работа,
    # используем прагматический подход: запоминаем дефолты парсера и сравниваем в merge_configs.

    parser.add_argument("--json-errors", action="store_true",
                        help="Выводить ошибки в структурированном JSON-формате в stderr (для AI-агентов)")
    parser.add_argument("--config", type=Path, default=None,
                        help="Путь к YAML-конфигу (перезаписывается CLI-флагами)")
    parser.add_argument("--source", choices=["files", "postgres"], default="files",
                        help="Источник данных: files (CSV/Excel) или postgres (БД)")
    parser.add_argument("--data-dir", type=Path, default=None, help="Каталог с CSV/Excel (для source=files)")
    parser.add_argument("--out", type=Path, default=Path("./reports"), help="Каталог результатов")
    parser.add_argument("--format", default="docx,pdf,xlsx,pptx,rtf,html",
                        help="Форматы итогового отчёта через запятую: docx,pdf,xlsx,pptx,rtf,html")
    parser.add_argument("--chart-formats", default="png,svg",
                        help="Форматы графиков через запятую: png,svg (по умолчанию оба)")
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
    parser.add_argument("--fast-forecast", action="store_true", default=False,
                        help="Быстрый прогноз: только linear/ets, без перебора SARIMAX и ARX. "
                             "Для интерактивного режима и MCP-агентов.")
    parser.add_argument("--forecast-intervals", action="store_true", default=True,
                        help="Считать доверительные интервалы 80%%/95%% (по умолчанию включено)")
    parser.add_argument("--no-forecast-intervals", action="store_false", dest="forecast_intervals",
                        help="Отключить доверительные интервалы")
    parser.add_argument("--forecast-seasonality", choices=["auto", "none", "4", "12"],
                        default="auto",
                        help="Сезонность: auto — автоподбор, none — без сезонности, 4/12 — фиксированный период")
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
    parser.add_argument("--as-of-date", default=None, metavar="YYYY-MM",
                        help="Дата среза для правого цензурирования когорт (YYYY-MM). "
                             "По умолчанию — максимум из portfolio.open_date / close_date, "
                             "или период из finance.")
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
    parser.add_argument("--chunksize", type=int, default=None, metavar="N",
                        help="Размер чанка для стримингового чтения CSV (None = полная загрузка). Включает streaming-режим для больших выгрузок.")
    parser.add_argument("--drift-row-threshold", type=float, default=0.20, metavar="0.0-1.0",
                        help="Порог относительного изменения числа строк для Data Drift Gate (по умолчанию 0.20 = 20%%)")
    parser.add_argument("--drift-null-threshold", type=float, default=0.10, metavar="0.0-1.0",
                        help="Порог изменения доли пропусков по колонке для Data Drift Gate (по умолчанию 0.10 = 10 пп)")
    parser.add_argument("--plugins-dir", type=Path, action="append", default=None, metavar="PATH",
                        help="Каталог с пользовательскими плагинами метрик (можно указать несколько раз)")
    parser.add_argument("--plugins-v2-only", action="store_true", default=True,
                        help="Использовать только безопасный загрузчик v2 (по умолчанию)")
    parser.add_argument("--no-plugins-v2-only", action="store_false", dest="plugins_v2_only",
                        help="Разрешить загрузку плагинов v1 (в processus, небезопасно)")
    parser.add_argument("--allow-untrusted-plugins", action="store_true",
                        help="Разрешить in-process загрузку v1 (ОПАСНО)")
    parser.add_argument("--plugin-timeout", type=int, default=30, metavar="SEC",
                        help="Таймаут выполнения плагина в секундах (по умолчанию 30)")
    parser.add_argument("--plugin-memory-mb", type=int, default=512, metavar="MB",
                        help="Лимит памяти для плагина v2 в МБ (по умолчанию 512)")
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
    reg_group.add_argument("--org-name", default=None, help="Название организации для отчётов (обязателен с --regulatory)")
    reg_group.add_argument("--org-bik", default=None, help="БИК организации (обязателен с --regulatory)")
    reg_group.add_argument("--org-inn", default=None, help="ИНН организации (обязателен с --regulatory)")
    reg_group.add_argument("--org-okpo", default=None, help="ОКПО организации")
    reg_group.add_argument("--reporting-date", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), default=None,
                        help="Дата отчётности (YYYY-MM-DD), по умолчанию сегодня")
    reg_group.add_argument("--reg-formats", default="json,xlsx", help="Форматы регуляторных отчётов через запятую")

    # Профиль домена
    prof_group = parser.add_argument_group("Профиль домена")
    prof_group.add_argument(
        "--profile",
        choices=["generic", "ru-bank", "insurance", "pension"],
        default=None,
        help="Профиль домена: generic | ru-bank | insurance | pension (по умолчанию generic). Определяет набор метрик, язык и валюту отчёта.",
    )

    # Страхование и НПФ (P3, российский рынок)
    ins_group = parser.add_argument_group("Страхование и НПФ")
    ins_group.add_argument("--insurance", action="store_true",
                        help="Страховые метрики (Loss Ratio, Combined Ratio) из таблицы insurance_policies")
    ins_group.add_argument("--pension", action="store_true",
                        help="НПФ метрики: доходность, tracking error, drift аллокации")

    # BI-интеграция
    bi_group = parser.add_argument_group("BI-интеграция")
    bi_group.add_argument("--bi-export", action="store_true",
                        help="Экспорт метрик в Parquet/CSV для BI-систем")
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
    parser.add_argument("--pptx-template", type=Path, default=None,
                        help="Путь к пользовательскому шаблону .pptx")
    parser.add_argument("--presentation-mode", choices=["executive", "keynote", "balanced", "board"],
                        default="balanced",
                        help="Плотность PPTX: executive | keynote | balanced | board (по умолчанию balanced)")
    parser.add_argument("--include-kpi-slide", action="store_true", default=None,
                        help="Показать карточки KPI на первом содержательном слайде")
    parser.add_argument("--no-include-kpi-slide", action="store_false", dest="include_kpi_slide", default=None,
                        help="Не показывать карточки KPI")
    parser.add_argument("--max-slides", type=int, default=None,
                        help="Максимум слайдов в режиме board (по умолчанию 12)")
    parser.add_argument("--deck-plan", type=Path, default=None,
                        help="Путь к JSON-плану презентации: повествование и заголовки-выводы")
    # Визуализация (CLI overrides для YAML config.visuals)
    parser.add_argument("--chart-theme", default=None, choices=["banking_light", "banking_dark", "minimal"],
                        help="Тема графиков (перезаписывает YAML config.visuals.theme)")
    parser.add_argument("--chart-dpi", type=int, default=None,
                        help="DPI графиков (перезаписывает YAML config.visuals.dpi)")
    parser.add_argument("--chart-palette", default=None, choices=["banking", "risk", "sequential", "diverging"],
                        help="Цветовая палитра (перезаписывает YAML config.visuals.palette)")
    parser.add_argument("--chart-font", default=None,
                        help="Шрифт графиков (перезаписывает YAML config.visuals.font_family)")
    parser.add_argument("--chart-width", type=float, default=None,
                        help="Ширина графика в дюймах (перезаписывает YAML config.visuals.chart_width_inches)")
    parser.add_argument("--chart-height", type=float, default=None,
                        help="Высота графика в дюймах (перезаписывает YAML config.visuals.chart_height_inches)")
    parser.add_argument("--chart-legend-position", default=None, choices=["outside", "inside", "none"],
                        help="Расположение легенды (перезаписывает YAML config.visuals.legend_position)")
    parser.add_argument("--chart-data-labels", default=None, choices=["auto", "always", "never"],
                        help="Подписи значений на графиках (перезаписывает YAML config.visuals.data_labels)")
    parser.add_argument("--chart-safe-margins", action="store_true", default=None,
                        help="Резерв места под заголовок и футер на графиках")
    parser.add_argument("--chart-no-safe-margins", action="store_false", dest="chart_safe_margins", default=None,
                        help="Отключить резерв места под заголовок и футер на графиках")
    # Брендинг
    parser.add_argument("--branding-logo", type=Path, default=None,
                        help="Путь к логотипу (только левый верхний угол, высота ≤ 0.45 дюйма)")
    parser.add_argument("--branding-footer", default=None,
                        help="Текст футера отчёта")
    parser.add_argument("--branding-primary-color", default=None,
                        help="Первичный цвет бренда (#RRGGBB)")
    parser.add_argument("--quiet", action="store_true")

    # --- Auto-draft deck plan + quality score (улучшение 02) ---
    draft_group = parser.add_argument_group("Авточерновик колоды")
    draft_group.add_argument("--draft-deck", action="store_true",
                             help="Сгенерировать черновик deck-plan.json и выйти (код 0)")
    draft_group.add_argument("--score-deck", type=Path, metavar="PATH",
                             help="Оценить существующий deck-plan.json и вывести JSON со quality score")
    draft_group.add_argument("--draft-mode", choices=["executive", "keynote", "balanced", "board"],
                             default="balanced", help="Режим авточерновика колоды (по умолчанию balanced)")

    # Pipeline v2 flag (Sprint 5) — скрыт в 2.3.1 (G)
    parser.add_argument("--use-pipeline-v2", action="store_true",
                        help=argparse.SUPPRESS)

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
    query_p.add_argument("--metric", required=True, help="Имя метрики: par_30, par_60, par_90, nim, cac, arpu, ltv_gross, ltv_cac, written_loss_ratio, frequency, severity, holding_period_return, tracking_error, allocation_drift")
    query_p.add_argument("--data-dir", type=Path, required=True, help="Каталог с CSV/Excel")
    query_p.add_argument("--filter", action="append", default=[], metavar="KEY=VALUE",
                         help="Фильтр KEY=VALUE (можно указать несколько раз)")
    query_p.add_argument("--json", action="store_true", help="Вывод в формате JSON")
    query_p.add_argument("--pii-mode", choices=["strict", "redact", "off"], default="strict",
                         help="Режим контроля ПДн (по умолчанию strict). off требует явно переданного флага.")

    # --- explain: напечатать контракт метрики из реестра ---
    explain_p = sub.add_parser("explain", help="Печать контракта метрики из реестра")
    explain_p.add_argument("--metric", default=None, help="Имя метрики (par_30, cac, ...)")
    explain_p.add_argument("--json", action="store_true", help="Вывод в формате JSON")
    explain_p.add_argument("--data-dir", type=Path, help="Каталог с данными для подстановки текущих значений")
    explain_p.add_argument("--out", type=Path, help="Каталог с metrics.json для подстановки текущих значений")
    explain_p.add_argument("--list", action="store_true", help="Список всех метрик из каталога explain")

    # --- validate: проверить каталог метрик и напечатать quality JSON ---
    validate_p = sub.add_parser("validate", help="Проверить каталог метрик и напечатать quality JSON")
    validate_p.add_argument("--json", action="store_true", help="Вывод в формате JSON")

    # --- inspect: быстрое профилирование каталога данных (для AI-агентов) ---
    inspect_p = sub.add_parser("inspect", help="Быстрое профилирование таблиц, схем, валют и ПДн без полного пайплайна")
    inspect_p.add_argument("--data-dir", type=Path, required=True, help="Каталог с CSV/Excel/Parquet/ODS")
    inspect_p.add_argument("--json", action="store_true", help="Вывод в формате JSON")
    inspect_p.add_argument("--sample-rows", type=int, default=500, help="Сколько строк сканировать для профилирования и ПДн (по умолчанию 500)")

    # Запоминаем дефолты парсера для merge_configs (F: explicit CLI only)
    defaults = vars(parser.parse_args([]))
    parser._finanalyst_defaults = {k: v for k, v in defaults.items() if v is not None}  # type: ignore[attr-defined]

    return parser


# Границы chunksize: нижняя отсекает бессмысленные значения, верхняя — это
# защита от чанка, который съест память (оценка ~1 КБ на строку).
MIN_CHUNKSIZE = 100
MAX_CHUNKSIZE = 2_000_000


def _validate_chunksize(value: int | None, flag: str) -> None:
    """Проверить границы chunksize. Отказ с понятным текстом вместо OOM."""
    if value is None:
        return
    if value < MIN_CHUNKSIZE:
        raise ValueError(
            f"{flag}={value}: слишком мало, минимум {MIN_CHUNKSIZE} строк в чанке."
        )
    if value > MAX_CHUNKSIZE:
        est_mb = value * 1000 / 1024 / 1024
        raise ValueError(
            f"{flag}={value}: слишком много, максимум {MAX_CHUNKSIZE} строк "
            f"(оценка памяти на чанк ≈ {est_mb:.0f} МБ)."
        )


def _prepare_dirs(args: argparse.Namespace) -> tuple[Path, Path, Path, list[str], list[str], int | None, PipelineConfig]:
    """Готовит каталоги вывода: создаёт out и charts, удаляет устаревшие файлы.

    Возвращает: data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, merged_config
    """
    from .config import PipelineConfig, merge_configs  # noqa: E402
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

    # Мерджим конфиги (F: передаём дефолты парсера для explicit CLI only)
    parser = build_parser()
    parser_defaults = getattr(parser, "_finanalyst_defaults", None)
    config = merge_configs(yaml_config, cli_dict, parser_defaults)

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
    chart_formats = [item.strip().lower() for item in args.chart_formats.split(",") if item.strip()]
    out_dir.mkdir(parents=True, exist_ok=True)
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(exist_ok=True)
    for stale_chart in charts_dir.glob("*.png"):
        stale_chart.unlink()
    for stale in ("dashboard.html", "financial_analyst_report.html", "report.html"):
        (out_dir / stale).unlink(missing_ok=True)

    # chunksize: приоритет CLI > config > None
    chunksize = args.chunksize if args.chunksize is not None else config.chunksize
    _validate_chunksize(chunksize, "--chunksize")
    _validate_chunksize(getattr(args, "pg_chunksize", None), "--pg-chunksize")

    return data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, config


def run(args: argparse.Namespace) -> int:
    from .audit import get_audit
    from .builtin_metrics import registry  # noqa: F401
    from .pipeline import _Pipeline
    from .pipeline.stages import (
        _stage_ab_report,
        _stage_ab_test,
        _stage_bi_export,
        _stage_cohort,
        _stage_comparison,
        _stage_credit_risk,
        _stage_currency,
        _stage_finance,
        _stage_funnel,
        _stage_insurance,
        _stage_load,
        _stage_macro,
        _stage_macro_tables,
        _stage_memory_efficient,
        _stage_metrics,
        _stage_migration,
        _stage_pension,
        _stage_plugins,
        _stage_portfolio,
        _stage_quality,
        _stage_regulatory,
        _stage_reports,
        _stage_scenario,
        _stage_segmentation,
        _stage_vintage,
    )
    from .pipeline.utils import _init_metrics_payload
    from .visuals import apply_visuals_config
    """Конвейер отчёта: подготовка → загрузка → контроль качества → разделы → отчёты.

    Поддерживает два режима:
    - Старый (по умолчанию): последовательный вызов _stage_* функций через _Pipeline
    - Новый (--use-pipeline-v2): декларативный конвейер через StageContext/StageResult
    """
    data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, config = _prepare_dirs(args)

    # Профиль домена: импортируем пакет профиля, чтобы зарегистрировать его метрики.
    # "generic" — базовый (builtin_metrics уже импортирован выше), остальные — подключаются по требованию.
    profile_key = config.profile or "generic"
    if profile_key != "generic":
        pack_module = f"finanalyst.packs.{profile_key.replace('-', '_')}"
        try:
            importlib.import_module(pack_module)
        except ImportError as exc:
            print(f"Профиль {profile_key!r} не найден: {exc}", file=sys.stderr)
            return 2

    # P1-3: audit log
    audit = get_audit(out_dir)
    audit.log("run_start", source=args.source, pii_mode=args.pii_mode, out_dir=str(out_dir),
              pipeline_version="v2" if args.use_pipeline_v2 else "v1")

    if args.use_pipeline_v2:
        # --- Новый путь v2 ---
        from .pipeline import StageContext, run_pipeline

        ctx = StageContext(
            tables={},
            config=config,
            out_dir=out_dir,
            charts_dir=charts_dir,
            audit=audit,
        )
        # Сохраняем args в конфиге для доступа в адаптерах
        config.cli_args = vars(args)
        # Визуализация: применить тему/DPI/палитру из конфига
        # Для v2 применяем к контексту через общий механизм позже
        # Запускаем новый конвейер
        run_pipeline(ctx)

        # Финальный аудит
        audit.log("run_end", status="ok")
        audit.close()
        return 0

    # --- Старый путь v1 (полная обратная совместимость) ---
    p = _Pipeline(args=args, data_dir=data_dir, out_dir=out_dir,
                  charts_dir=charts_dir, formats=formats, config=config, chunksize=chunksize,
                  chart_formats=chart_formats)
    # Визуализация: применить тему/DPI/палитру из конфига
    apply_visuals_config(p)
    _stage_load(p)
    _stage_currency(p)
    # Валютный гейт: в strict-режиме blocked — exit 2
    if getattr(p, "currency_blocked", False) and bool(getattr(config, "strict", False)):
        audit.log("run_end", status="blocked", reason=getattr(p.currency_check, "reason", None) if p.currency_check else None)
        audit.close()
        return 2
    loaded = [name for name, df in p.tables.items() if df is not None]
    rows = sum(len(df) for df in p.tables.values() if df is not None)
    audit.log("tables_loaded", tables=loaded, rows=rows)
    _stage_ab_test(p)
    _stage_quality(p)
    if p.quality is None:
        raise ValueError("pipeline quality не инициализирован после _stage_quality")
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
    _stage_insurance(p)
    _stage_pension(p)
    _stage_metrics(p)
    _stage_regulatory(p)
    _stage_bi_export(p)
    _stage_reports(p)
    audit.log("run_end", status="ok")
    audit.close()
    return 0


def _compute_single_metric(metric: str, tables: dict) -> dict | None:
    """Рассчитать одну метрику по загруженным таблицам (для команды query).

    Ищет метрику в реестре и вызывает зарегистрированную функцию.
    Если метрика не зарегистрирована — возвращает None (код 2 в cmd_query).
    """
    from .builtin_metrics import registry
    metric = _normalize_metric_name(metric)
    entry = registry.get(metric)
    if entry is None:
        # Пробуем без учёта регистра и без нижнего подчёркивания
        normalized = metric.lower().replace("_", "").replace("-", "")
        for mid in registry.list():
            if mid.lower().replace("_", "").replace("-", "") == normalized:
                entry = registry.get(mid)
                break
    if entry is None:
        return None

    func, _contract = entry
    result: MetricResult = func(tables)
    return result.to_dict()


def _wrap(name: str, value, explanation: dict | None, unit: str = "ratio", warnings: list[str] | None = None, currency: str | None = None) -> dict:
    """Обернуть значение метрики в единый формат ответа query.

    value — канон. Для ratio это доля. formatted строится из value один раз.
    """
    from .units import assert_consistent, format_value
    if value is None or (isinstance(value, float) and value != value):  # NaN
        status = "insufficient_data"
        formatted: str | None = "—"
        numeric = None
    else:
        status = "ok"
        numeric = float(value)
        formatted = format_value(numeric, "ratio" if unit in ("percent", "%") else unit, currency)

    if status == "ok" and explanation and numeric is not None:
        assert_consistent(
            numeric,
            explanation.get("numerator"),
            explanation.get("denominator"),
            float(explanation.get("scale", 1.0)),
        )

    return {
        "metric": name,
        "value": numeric,
        "formatted": formatted,
        "unit": "ratio" if unit in ("percent", "%") else unit,
        "status": status,
        "explanation": explanation or {
            "formula": "",
            "scale": 1.0,
            "filters": [],
            "source_tables": [],
            "source_columns": [],
            "grain": "snapshot",
            "contract": "",
        },
        "warnings": warnings or [],
    }


def cmd_query(args: argparse.Namespace) -> int:
    """Точечный запрос одной метрики (для coding-агентов, P1-2)."""
    from .core import load_tables

    if not args.data_dir:
        print("--data-dir обязателен для команды query", file=sys.stderr)
        return 2

    try:
        tables = load_tables(args.data_dir)
    except FileNotFoundError as exc:
        print(f"Ошибка данных: {exc}", file=sys.stderr)
        return 2

    # --filter KEY=VALUE (можно несколько раз)
    if getattr(args, "filter", None):
        from .core import apply_filters
        tables = apply_filters(tables, args.filter)

    # PII: query по умолчанию strict, не принимает off без явно переданного флага
    pii_mode = getattr(args, "pii_mode", "strict")
    if pii_mode != "off":
        from .pii import _resolve_hmac_key, sanitize_tables
        hmac_key = _resolve_hmac_key(pii_mode, None)
        tables, _ = sanitize_tables(tables, mode=pii_mode, secret_key=hmac_key)
    elif pii_mode == "off":
        print("WARNING: pii checks disabled", file=sys.stderr)

    result = _compute_single_metric(args.metric, tables)
    if result is None:
        print(f"Неизвестная метрика или нет данных: {args.metric}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(json_response(json_ready(result)), ensure_ascii=False))
    else:
        # Текстовый вывод: metric: formatted (unit)
        unit = result.get("unit", "")
        suffix = f" ({unit})" if unit else ""
        print(f"{result['metric']}: {result['formatted']}{suffix}")
        if result.get("explanation", {}).get("formula"):
            print(f"  формула: {result['explanation']['formula']}")
        if result.get("warnings"):
            for w in result["warnings"]:
                print(f"  ⚠ {w}")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    """Напечатать контракт метрики из реестра (не считая по данным)."""
    from .explain import explain_metric, explain_metric_json, list_metrics

    if getattr(args, "list", False):
        metrics_list = list_metrics()
        if args.json:
            print(json.dumps(json_response({"metrics": metrics_list}), ensure_ascii=False, indent=2))
        else:
            print(f"Доступно метрик: {len(metrics_list)}")
            for m in metrics_list:
                print(f"  - {m}")
        return 0

    if not args.metric:
        print("--metric обязателен (или используйте --list для списка метрик)", file=sys.stderr)
        return 2

    metrics_data = None
    if getattr(args, "out", None):
        metrics_path = Path(args.out) / "metrics.json"
        if metrics_path.exists():
            metrics_data = json.loads(metrics_path.read_text(encoding="utf-8"))
    elif getattr(args, "data_dir", None):
        # Пробуем найти metrics.json в data_dir или родительском
        for candidate in [Path(args.data_dir) / "metrics.json", Path(args.data_dir).parent / "metrics.json"]:
            if candidate.exists():
                metrics_data = json.loads(candidate.read_text(encoding="utf-8"))
                break

    if args.json:
        result = explain_metric_json(args.metric, metrics_data)
        print(json.dumps(json_response(result), ensure_ascii=False, indent=2))
    else:
        print(explain_metric(args.metric, metrics_data))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Проверить каталог метрик и напечатать quality JSON."""
    from .builtin_metrics import registry  # noqa: E402
    metrics = registry.list()
    issues: list[str] = []

    for mid in metrics:
        entry = registry.get(mid)
        if entry is None:
            continue
        func, contract = entry

        # Проверяем обязательные поля контракта
        if not contract.formula:
            issues.append(f"{mid}: пустая formula")
        if not contract.source_tables:
            issues.append(f"{mid}: пустые source_tables")
        if contract.scale == 0:
            issues.append(f"{mid}: scale равен 0")
        if contract.unit not in ("ratio", "currency", "times", "bps", "months", "days", "count", "score"):
            issues.append(f"{mid}: неизвестная единица {contract.unit}")

    quality = {
        "registered_metrics": len(metrics),
        "metrics": metrics,
        "issues": issues,
        "valid": len(issues) == 0,
    }

    if args.json:
        print(json.dumps(json_response(quality), ensure_ascii=False, indent=2))
    else:
        print(f"Зарегистрировано метрик: {len(metrics)}")
        for mid in metrics:
            print(f"  - {mid}")
        if issues:
            print("Проблемы:")
            for issue in issues:
                print(f"  ⚠ {issue}")
        else:
            print("Все контракты корректны.")
    return 0 if quality["valid"] else 2


def cmd_draft_deck(args: argparse.Namespace) -> int:
    """Сгенерировать черновик deck-plan.json и выйти (код 0).

    Запускает пайплайн до metrics.json, затем строит ReportData из секций
    и insights, вызывает draft_deck_plan и сохраняет deck-plan-draft.json
    в out_dir. Выводит quality score.
    """
    import json

    from .presentation.draft import draft_deck_plan
    from .reporting import ReportData

    data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, config = _prepare_dirs(args)

    # Профиль домена
    profile_key = config.profile or "generic"
    if profile_key != "generic":
        pack_module = f"finanalyst.packs.{profile_key.replace('-', '_')}"
        try:
            importlib.import_module(pack_module)
        except ImportError as exc:
            print(f"Профиль {profile_key!r} не найден: {exc}", file=sys.stderr)
            return 2

    from .audit import get_audit  # noqa: E402
    from .pipeline import _Pipeline  # noqa: E402
    from .pipeline.stages import (  # noqa: E402
        _stage_ab_report,
        _stage_ab_test,
        _stage_bi_export,
        _stage_cohort,
        _stage_comparison,
        _stage_credit_risk,
        _stage_currency,
        _stage_finance,
        _stage_funnel,
        _stage_insurance,
        _stage_load,
        _stage_macro,
        _stage_macro_tables,
        _stage_memory_efficient,
        _stage_metrics,
        _stage_migration,
        _stage_pension,
        _stage_plugins,
        _stage_portfolio,
        _stage_quality,
        _stage_regulatory,
        _stage_scenario,
        _stage_segmentation,
        _stage_vintage,
    )
    from .pipeline.utils import _init_metrics_payload  # noqa: E402

    audit = get_audit(out_dir)
    audit.log("run_start", source=args.source, pii_mode=args.pii_mode, out_dir=str(out_dir),
              pipeline_version="v1")

    p = _Pipeline(args=args, data_dir=data_dir, out_dir=out_dir,
                  charts_dir=charts_dir, formats=formats, config=config, chunksize=chunksize,
                  chart_formats=chart_formats)
    from .visuals import apply_visuals_config
    apply_visuals_config(p)
    _stage_load(p)
    _stage_currency(p)
    if getattr(p, "currency_blocked", False) and bool(getattr(config, "strict", False)):
        audit.log("run_end", status="blocked")
        audit.close()
        return 2
    _stage_ab_test(p)
    _stage_quality(p)
    if p.quality is None:
        raise ValueError("pipeline quality не инициализирован после _stage_quality")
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
    _stage_insurance(p)
    _stage_pension(p)
    _stage_metrics(p)
    _stage_regulatory(p)
    _stage_bi_export(p)

    audit.log("run_end", status="ok")
    audit.close()

    # Читаем metrics.json и строим ReportData для черновика колоды
    metrics_path = out_dir / "metrics.json"
    if not metrics_path.exists():
        print("metrics.json не создан — нечего черновить", file=sys.stderr)
        return 2
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))

    sections = []
    for name, section in (metrics.get("sections") or {}).items():
        if isinstance(section, dict) and "rows" in section:
            import pandas as pd
            df = pd.DataFrame(section["rows"])
            sections.append((name, df, section.get("description", "")))
        elif isinstance(section, list):
            import pandas as pd
            df = pd.DataFrame(section)
            sections.append((name, df, ""))

    report = ReportData(
        title=metrics.get("meta", {}).get("title") or args.title or "Финансовый аналитический отчёт",
        subtitle=metrics.get("meta", {}).get("subtitle", ""),
        headline=metrics.get("headline", []),
        assumptions=metrics.get("meta", {}).get("assumptions", []),
        notes=metrics.get("meta", {}).get("notes", []),
        warnings=metrics.get("warnings", []),
        sections=sections,
        quality=None,
        charts={},
        meta=metrics.get("meta", {}),
        insights=metrics.get("insights", []),
    )

    plan = draft_deck_plan(report, mode=args.draft_mode, max_slides=None)
    draft_path = out_dir / "deck-plan-draft.json"
    draft_path.write_text(json.dumps(json_response(plan), ensure_ascii=False, indent=2), encoding="utf-8")

    score = plan["quality_score"]
    print(f"Черновик колоды сохранён: {draft_path}")
    print(f"Quality score: {score}/100 (оценка: {_grade(score)})")
    return 0


def cmd_score_deck(args: argparse.Namespace) -> int:
    """Оценить существующий deck-plan.json и вывести JSON со quality score."""
    import json

    from .presentation.draft import score_deck_plan

    plan_path = Path(args.score_deck)
    if not plan_path.exists():
        print(f"Файл плана не найден: {plan_path}", file=sys.stderr)
        return 2
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    result = score_deck_plan(plan)
    print(json.dumps(json_response(result), ensure_ascii=False, indent=2))
    return 0


def _grade(score: int) -> str:
    return "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D"


def cmd_inspect(args: argparse.Namespace) -> int:
    """Быстрое профилирование каталога данных без запуска полного пайплайна."""
    from .inspect_cmd import format_inspect_text, inspect_dataset

    data_dir = Path(args.data_dir)
    if not data_dir.exists() or not data_dir.is_dir():
        return _emit_error(
            f"Каталог не найден: {data_dir}",
            code=2,
            error_code="DATA_DIR_NOT_FOUND",
            as_json=bool(getattr(args, "json", False) or getattr(args, "json_errors", False)),
            remediation="Укажите существующий каталог в --data-dir",
        )
    profile = inspect_dataset(data_dir, sample_rows=args.sample_rows)
    if getattr(args, "json", False):
        print(json.dumps(profile, ensure_ascii=False, indent=2))
    else:
        print(format_inspect_text(profile))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    json_errors = bool(getattr(args, "json_errors", False))
    if getattr(args, "command", None) == "query":
        return cmd_query(args)
    if getattr(args, "command", None) == "explain":
        return cmd_explain(args)
    if getattr(args, "command", None) == "validate":
        return cmd_validate(args)
    if getattr(args, "command", None) == "inspect":
        return cmd_inspect(args)
    if getattr(args, "draft_deck", False):
        return cmd_draft_deck(args)
    if getattr(args, "score_deck", None):
        return cmd_score_deck(args)

    from .core import DataLoadError
    from .metrics import MetricError

    try:
        return run(args)
    except (DataLoadError, MetricError, ValueError) as exc:
        err_code = "PII_DETECTED" if "ПДн" in str(exc) else "DATA_VALIDATION_ERROR"
        remediation = (
            "Перезапустите с --pii-mode=redact и задайте FINANALYST_PII_KEY"
            if err_code == "PII_DETECTED"
            else "Проверьте входные таблицы и схему данных (financial-analyst inspect --data-dir ... --json)"
        )
        return _emit_error(f"Ошибка данных: {exc}", 2, err_code, json_errors, remediation)
    except FileNotFoundError as exc:
        return _emit_error(f"Ошибка: {exc}", 2, "FILE_NOT_FOUND", json_errors)
    except Exception as exc:  # noqa: BLE001 - показываем трассировку, но с понятным кодом
        if json_errors:
            return _emit_error(f"{type(exc).__name__}: {exc}", 1, "UNEXPECTED_ERROR", True)
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


# PEP 562: ленивое разрешение имён, импортируемых внутри функций,
# чтобы тесты могли делать `from finanalyst.cli import _stage_plugins` и т.п.
def __getattr__(name: str):
    _lazy_names = {
        "_Pipeline": "finanalyst.pipeline",
        "_stage_ab_report": "finanalyst.pipeline.stages",
        "_stage_ab_test": "finanalyst.pipeline.stages",
        "_stage_cohort": "finanalyst.pipeline.stages",
        "_stage_comparison": "finanalyst.pipeline.stages",
        "_stage_credit_risk": "finanalyst.pipeline.stages",
        "_stage_currency": "finanalyst.pipeline.stages",
        "_stage_finance": "finanalyst.pipeline.stages",
        "_stage_funnel": "finanalyst.pipeline.stages",
        "_stage_load": "finanalyst.pipeline.stages",
        "_stage_macro": "finanalyst.pipeline.stages",
        "_stage_macro_tables": "finanalyst.pipeline.stages",
        "_stage_metrics": "finanalyst.pipeline.stages",
        "_stage_migration": "finanalyst.pipeline.stages",
        "_stage_plugins": "finanalyst.pipeline.stages",
        "_stage_portfolio": "finanalyst.pipeline.stages",
        "_stage_quality": "finanalyst.pipeline.stages",
        "_stage_regulatory": "finanalyst.pipeline.stages",
        "_stage_scenario": "finanalyst.pipeline.stages",
        "_stage_segmentation": "finanalyst.pipeline.stages",
        "_stage_vintage": "finanalyst.pipeline.stages",
        "_stage_bi_export": "finanalyst.pipeline.stages",
        "_stage_memory_efficient": "finanalyst.pipeline.stages",
        "_stage_insurance": "finanalyst.pipeline.stages",
        "_stage_pension": "finanalyst.pipeline.stages",
        "_init_metrics_payload": "finanalyst.pipeline.utils",
        "get_audit": "finanalyst.audit",
        "registry": "finanalyst.builtin_metrics",
        "PipelineConfig": "finanalyst.config",
        "merge_configs": "finanalyst.config",
    }
    if name in _lazy_names:
        module = importlib.import_module(_lazy_names[name])
        value = getattr(module, name)
        globals()[name] = value  # кэшируем для следующих обращений
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
