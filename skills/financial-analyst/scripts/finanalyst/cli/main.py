"""Точка входа CLI, парсер аргументов и нормализация имён метрик.

Бывшая верхняя часть монолитного finanalyst/cli.py.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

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
                        help="Модель прогноза: legacy — линейный тренд (по умолчанию), auto — выбор \"\n                             \"модели на бэктесте, linear/ets/arx/sarimax — фиксированная модель")
    parser.add_argument("--fast-forecast", action="store_true", default=False,
                        help="Быстрый прогноз: только linear/ets, без перебора SARIMAX и ARX. \"\n                             \"Для интерактивного режима и MCP-агентов.")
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
                        help="Метрика A/B-теста, где меньшее значение лучше \"\n                             \"(PAR, срок, расходы). По умолчанию большее — лучше")
    parser.add_argument("--segment", action="store_true",
                        help="Сегментация клиентов: матрица RFM + Risk и кластеризация")
    parser.add_argument("--no-cluster", action="store_true",
                        help="Без кластеризации в сегментации (только RFM + Risk)")
    parser.add_argument("--cohort", action="store_true",
                        help="Когортный анализ: старт когорты и retention-кривые \"\n                             \"по возрасту в месяцах (соглашения — references/cohorts.md)")
    parser.add_argument("--as-of-date", default=None, metavar="YYYY-MM",
                        help="Дата среза для правого цензурирования когорт (YYYY-MM). \"\n                             \"По умолчанию — максимум из portfolio.open_date / close_date, \"\n                             \"или период из finance.")
    parser.add_argument("--migration", action="store_true",
                        help="Матрица переходов PAR-бакетов между двумя срезами портфеля \"\n                             \"(требуется --compare-dirs)")
    parser.add_argument("--migration-mode", choices=["clients", "balance"], default="clients",
                        help="Режим матрицы: доля клиентов или доля баланса (по умолчанию clients)")
    parser.add_argument("--vintage", action="store_true",
                        help="Винтажный анализ: баланс и просрочка по месяцам открытия счёта \"\n                             \"(соглашения — references/migration.md)")
    parser.add_argument("--credit-risk", action="store_true",
                        help="Кредитный риск: PD/LGD/EAD, Expected Loss, RWA (Basel IRB)")
    parser.add_argument("--drivers", action="store_true",
                        help="Факторный разбор: PVM и разложение сдвига PAR между срезами, \"\n                             \"лаговые связи макропоказателей")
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


def main(argv: list[str] | None = None) -> int:
    from .cmd_deck import cmd_draft_deck, cmd_score_deck
    from .cmd_explain import cmd_explain
    from .cmd_inspect import cmd_inspect
    from .cmd_query import cmd_query
    from .cmd_run import _emit_error, run
    from .cmd_validate import cmd_validate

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

    import traceback

    from ..core import DataLoadError
    from ..metrics import MetricError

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
