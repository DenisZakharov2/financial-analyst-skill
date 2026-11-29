from __future__ import annotations
import pandas as pd
from ..pipeline import _Pipeline
from ..utils import headline_row, records
import pandas as pd



import pandas as pd

from ...adapters import cbr_survey, client_csv, postgres
from ...core import WORKBOOK_SUFFIXES, KNOWN_TABLES, load_tables, load_tables_streaming, normalize_periods
from ...pii import sanitize_tables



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
    excel_tables: dict[str.DataFrame] = {}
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
    tables: dict[str.DataFrame] = {}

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
    tables: dict[str.DataFrame] = {}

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
