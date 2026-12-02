from __future__ import annotations

from ...core import QualityReport
from ...scenario import (
    Scenario,
    ScenarioEngine,
    create_standard_scenarios,
    extract_key_metrics_from_payload,
    scenario_results_summary,
    scenario_results_to_dataframe,
)
from ..pipeline import _Pipeline
from ..utils import _init_metrics_payload
from .ab_report import _stage_ab_report
from .cohort import _stage_cohort
from .comparison import _stage_comparison
from .credit_risk import _stage_credit_risk
from .finance import _stage_finance
from .funnel import _stage_funnel
from .macro import _stage_macro
from .macro_tables import _stage_macro_tables
from .metrics import _stage_metrics
from .migration import _stage_migration
from .plugins import _stage_plugins
from .portfolio import _stage_portfolio
from .segmentation import _stage_segmentation
from .vintage import _stage_vintage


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
        from pathlib import Path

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
            format="docx,xlsx,pptx,rtf,html",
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
        if not standard:
            # Пресеты отключены в 2.3.1 — код 2, агент не примет отчёт за успешный
            raise ValueError(
                "scenario presets are disabled because they did not alter inputs. "
                "Запустите сценарий формата 2.0, когда он будет доступен."
            )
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
