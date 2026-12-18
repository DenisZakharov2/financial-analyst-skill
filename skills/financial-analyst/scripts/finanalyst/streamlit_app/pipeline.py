"""Запуск пайплайна с обновлением прогресса."""
from __future__ import annotations

import argparse
import traceback
from pathlib import Path
from typing import Any, Callable

from finanalyst.cli import _prepare_dirs
from finanalyst.pipeline import _Pipeline
from finanalyst.pipeline.stages import (  # noqa: E501
    _stage_ab_report,
    _stage_ab_test,
    _stage_cohort,
    _stage_comparison,
    _stage_credit_risk,
    _stage_finance,
    _stage_funnel,
    _stage_load,
    _stage_macro,
    _stage_macro_tables,
    _stage_metrics,
    _stage_migration,
    _stage_plugins,
    _stage_portfolio,
    _stage_quality,
    _stage_reports,
    _stage_scenario,
    _stage_segmentation,
    _stage_vintage,
)
from finanalyst.pipeline.utils import _init_metrics_payload

from .state import AppState


def run_pipeline_with_progress(state: AppState, config: dict) -> int:
    """Запустить пайплайн с обновлением прогресса."""
    try:
        state.running = True
        state.progress = 0.0
        state.status_message = "Подготовка директорий..."
        state.error = None

        # Создаём Namespace из конфига для совместимости с CLI
        args_dict = {
            "config": None,
            "source": config["source"],
            "data_dir": Path(config["data_dir"]),
            "out": Path(config["out_dir"]),
            "format": ",".join(config["output_formats"]),
            "adapter": "auto",
            "indicator": None,
            "lifetime_months": config["lifetime_months"],
            "forecast_h": config["forecast_horizon"],
            "band": config["forecast_band"],
            "forecast_model": config["forecast_model"],
            "ab_test": config["ab_test"].get("enabled", False),
            "ab_metric": config["ab_test"].get("metric", "value"),
            "ab_metric_type": config["ab_test"].get("metric_type", "continuous"),
            "ab_denominator": config["ab_test"].get("denominator"),
            "ab_pre_metric": config["ab_test"].get("pre_metric"),
            "ab_group_col": config["ab_test"].get("group_col", "experiment_group"),
            "ab_lower_is_better": config["ab_test"].get("lower_is_better", False),
            "segment": config["segmentation"].get("enabled", False),
            "no_cluster": config["segmentation"].get("no_cluster", False),
            "cohort": config["cohort"].get("enabled", False),
            "migration": config["migration"].get("enabled", False),
            "migration_mode": config["migration"].get("mode", "clients"),
            "vintage": config["vintage"].get("enabled", False),
            "credit_risk": config["credit_risk"].get("enabled", False),
            "drivers": config["drivers"].get("enabled", False),
            "drivers_max_lag": config["drivers"].get("max_lag", 3),
            "strict": config["strict"],
            "pii_mode": config["pii_mode"],
            "chunksize": config["chunksize"],
            "plugins_dir": None,
            "scenario": config["scenario"].get("config_file"),
            "scenario_list": config["scenario"].get("preset"),
            "scenario_param": config["scenario"].get("params"),
            "compare_dirs": None,
            "labels": ["base", "target"],
            "title": config["title"],
            "quiet": True,
            "pg_host": None,
            "pg_port": None,
            "pg_database": None,
            "pg_user": None,
            "pg_password": None,
            "pg_schema": None,
            "pg_chunksize": None,
        }
        args = argparse.Namespace(**args_dict)

        # Запускаем этапы с обновлением прогресса
        stages: list[tuple[str, Callable[..., Any]]] = [
            ("Подготовка директорий", _prepare_dirs),
            ("Загрузка данных", _stage_load),
            ("A/B тест (подготовка)", _stage_ab_test),
            ("Контроль качества", _stage_quality),
            ("Инициализация метрик", _init_metrics_payload),
            ("Плагины", _stage_plugins),
            ("Сценарийный анализ", _stage_scenario),
            ("Портфель", _stage_portfolio),
            ("Воронка", _stage_funnel),
            ("A/B отчёт", _stage_ab_report),
            ("Сегментация", _stage_segmentation),
            ("Когорты", _stage_cohort),
            ("Финансы", _stage_finance),
            ("Макро", _stage_macro),
            ("Макро таблицы", _stage_macro_tables),
            ("Сравнение", _stage_comparison),
            ("Миграция", _stage_migration),
            ("Винтажный анализ", _stage_vintage),
            ("Кредитный риск", _stage_credit_risk),
            ("Метрики", _stage_metrics),
            ("Отчёты", _stage_reports),
        ]

        # Создаём pipeline object
        data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, pipe_config = _prepare_dirs(args)
        state.charts_dir = charts_dir
        state.out_dir = out_dir

        p = _Pipeline(
            args=args,
            data_dir=data_dir,
            out_dir=out_dir,
            charts_dir=charts_dir,
            formats=formats,
            config=pipe_config,
            chunksize=chunksize,
        )

        for i, (name, stage_fn) in enumerate(stages):
            if not state.running:
                return 1
            state.status_message = name
            state.progress = (i + 1) / len(stages)
            stage_fn(p)

        state.results = p.metrics_payload
        state.metrics_payload = p.metrics_payload
        state.tables = p.tables

        # Извлекаем результаты сценариев
        if "scenarios" in p.metrics_payload.get("sections", {}):
            scenario_data = p.metrics_payload["sections"]["scenarios"]
            state.scenario_results = scenario_data.get("details", [])
            state.scenario_summary = scenario_data.get("summary", {})

        return 0

    except Exception as e:
        state.error = f"{type(e).__name__}: {e}"
        traceback.print_exc()
        return 1
    finally:
        state.running = False
        state.progress = 1.0
        state.status_message = "Завершено" if not state.error else "Ошибка"
