from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import pandas as pd

from ...plugin_loader import (
    PluginTimeoutError,
    check_required_columns,
    check_required_tables,
    discover_plugins,
    load_plugin,
    run_plugin_with_timeout,
)
from ...plugin_loader_v2 import (
    discover_plugins_v2,
    load_plugin_v2,
)
from ...plugins import PluginContext, clear_registry
from ...policy.sql_write_guard import SqlWriteBlocked, SqlWriteGuard
from ..pipeline import _Pipeline
from ..utils import records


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

    # Режим загрузки плагинов
    plugins_v2_only = bool(getattr(p.args, "plugins_v2_only", True))
    allow_untrusted = bool(getattr(p.args, "allow_untrusted_plugins", False))
    plugin_timeout = int(getattr(p.args, "plugin_timeout", 30))
    plugin_memory_mb = int(getattr(p.args, "plugin_memory_mb", 512))

    if not plugins_v2_only and not allow_untrusted:
        # Явно запрошен v1 без v2-only — это запрещенная комбинация
        p.warnings.append(
            "Плагины: одновременное использование v1 и v2 без явного флага "
            "--allow-untrusted-plugins запрещено. Используется v2."
        )
        plugins_v2_only = True

    if plugins_v2_only:
        # Обнаруживаем плагины v2 (с манифестом plugin.json/yaml)
        plugin_dirs = [Path(d) for d in directories]
        plugin_dirs_found = discover_plugins_v2(plugin_dirs)

        if not plugin_dirs_found:
            p.notes.append(
                f"Плагины v2: манифесты не найдены в директориях "
                f"{[str(d) for d in plugin_dirs]}"
            )
            return

        p.notes.append(f"Плагины v2: обнаружено манифестов: {len(plugin_dirs_found)}")

        # Создаём контекст для плагинов
        plugin_logger = logging.getLogger("finanalyst.plugins")
        cancel_token = threading.Event()
        ctx = PluginContext(
            config=p.config,
            params=plugins_config.get("params", {}),
            logger=plugin_logger,
            cancel_token=cancel_token,
        )

        # Загружаем и выполняем каждый плагин v2
        for plugin_dir in plugin_dirs_found:
            meta = load_plugin_v2(
                plugin_dir, p.tables, ctx,
                timeout_sec=plugin_timeout,
                memory_mb=plugin_memory_mb,
            )
            if meta is None:
                p.warnings.append(f"Плагин {plugin_dir.name}: не загружен v2 (см. логи)")
                continue

            plugin_name = meta["name"]
            p.notes.append(
                f"Плагин v2: загружен {plugin_name} v{meta['version']} "
                f"(API {meta['api_version']})"
            )

            for metric in meta["metrics"]:
                metric_name = metric["name"]
                compute_fn = metric["compute"]

                # Проверка обязательных таблиц
                missing_tables = check_required_tables(p.tables, metric["required_tables"])
                if missing_tables:
                    p.warnings.append(
                        f"Плагин {plugin_name}, метрика {metric_name}: "
                        f"отсутствуют таблицы {missing_tables}"
                    )
                    continue

                # Проверка обязательных колонок
                missing_cols = check_required_columns(p.tables, metric["required_columns"])
                if missing_cols:
                    p.warnings.append(
                        f"Плагин {plugin_name}, метрика {metric_name}: "
                        f"{', '.join(missing_cols)}"
                    )
                    continue

                # Выполняем compute с таймаутом
                try:
                    result = run_plugin_with_timeout(compute_fn, p.tables, ctx, plugin_timeout)

                    if isinstance(result, dict):
                        result_df = pd.DataFrame(result)
                    elif isinstance(result, pd.DataFrame):
                        result_df = result
                    else:
                        p.warnings.append(
                            f"Плагин {plugin_name}, метрика {metric_name}: "
                            f"неожиданный тип результата {type(result)}"
                        )
                        continue

                    section_name = f"Плагины v2: {metric['display_name']}"
                    assumption = metric.get("description", "")
                    p.sections.append((section_name, result_df, assumption))

                    if "plugins" not in p.metrics_payload["sections"]:
                        p.metrics_payload["sections"]["plugins"] = {}
                    p.metrics_payload["sections"]["plugins"][metric_name] = {
                        "display_name": metric["display_name"],
                        "description": metric["description"],
                        "rows": records(result_df),
                        "output_schema": metric["output_schema"],
                    }

                    p.notes.append(
                        f"Плагин v2 {plugin_name}.{metric_name}: выполнен успешно, "
                        f"строк: {len(result_df)}"
                    )

                except PluginTimeoutError:
                    p.warnings.append(
                        f"Плагин {plugin_name}, метрика {metric_name}: "
                        f"превышен таймаут {plugin_timeout}с"
                    )
                except Exception as e:
                    p.warnings.append(
                        f"Плагин {plugin_name}, метрика {metric_name}: "
                        f"ошибка выполнения: {e}"
                    )
                    plugin_logger.exception("Plugin v2 %s metric %s failed", plugin_name, metric_name)

        return

    # --- V1 путь (только при --allow-untrusted-plugins) ---
    plugin_dirs = [Path(d) for d in directories]
    plugin_files = discover_plugins(plugin_dirs)

    if not plugin_files:
        p.notes.append(f"Плагины: файлы не найдены в директориях {[str(d) for d in plugin_dirs]}")
        return

    p.notes.append(f"Плагины v1: обнаружено файлов: {len(plugin_files)}")

    # Таймаут выполнения плагина
    timeout_sec = plugins_config.get("timeout_sec", 30)

    # SQL write guard — проверяем параметры плагина на наличие write-запросов
    sql_guard = SqlWriteGuard(enabled=True)
    sql_guard_params = plugins_config.get("sql_write_guard", {})
    if not sql_guard_params.get("enabled", True):
        sql_guard.enabled = False

    # Создаём контекст для плагинов
    plugin_logger = logging.getLogger("finanalyst.plugins")
    cancel_token = threading.Event()
    ctx = PluginContext(
        config=p.config,
        params=plugins_config.get("params", {}),
        logger=plugin_logger,
        cancel_token=cancel_token,
    )

    # Проверяем параметры плагина на SQL write-операции
    params = plugins_config.get("params", {})
    _check_params_for_sql(sql_guard, params, p.notes, p.warnings)
    if sql_guard.get_blocked() and bool(getattr(p.config, "strict", False)):
        p.warnings.append(
            "SQL write guard: параметры плагина содержат запрещённые write-операции, "
            "плагины не будут выполнены в strict-режиме"
        )
        return

    # Загружаем и выполняем каждый плагин v1
    for plugin_file in plugin_files:
        meta = load_plugin(plugin_file, allow_untrusted=allow_untrusted)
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


def _check_params_for_sql(
    sql_guard: SqlWriteGuard,
    params: dict,
    notes: list[str],
    warnings: list[str],
) -> None:
    """Рекурсивно проверить параметры плагина на SQL write-операции."""

    def _check_value(value: Any, path: str = "") -> None:
        if isinstance(value, str):
            try:
                sql_guard.check(value)
            except SqlWriteBlocked as e:
                warnings.append(f"SQL write guard: параметр {path or 'value'} blocked: {e.reason}")
        elif isinstance(value, dict):
            for k, v in value.items():
                _check_value(v, f"{path}.{k}" if path else k)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                _check_value(v, f"{path}[{i}]")

    _check_value(params)


def _check_result_for_sql(
    result: Any,
    notes: list[str],
    warnings: list[str],
) -> None:
    """Проверить результат плагина на встроенные SQL-строки."""

    def _check_value(value: Any) -> None:
        if isinstance(value, str):
            # Проверяем только строки, которые выглядят как SQL (начинаются с ключевого слова)
            stripped = value.strip()
            if stripped and stripped.split()[0].upper() in (
                "SELECT", "INSERT", "UPDATE", "DELETE", "DROP", "ALTER",
                "CREATE", "TRUNCATE", "WITH", "MERGE", "UPSERT",
            ):
                try:
                    SqlWriteGuard().check(value)
                except SqlWriteBlocked as e:
                    warnings.append(f"SQL write guard: результат плагина blocked: {e.reason}")
        elif isinstance(value, dict):
            for v in value.values():
                _check_value(v)
        elif isinstance(value, list):
            for v in value:
                _check_value(v)

    _check_value(result)

