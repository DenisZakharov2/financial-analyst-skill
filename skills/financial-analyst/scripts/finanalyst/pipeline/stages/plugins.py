from __future__ import annotations

import logging
import threading
from pathlib import Path

import pandas as pd

from ...plugin_loader import (
    PluginTimeoutError,
    check_required_columns,
    check_required_tables,
    discover_plugins,
    load_plugin,
    run_plugin_with_timeout,
)
from ...plugins import PluginContext, clear_registry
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
