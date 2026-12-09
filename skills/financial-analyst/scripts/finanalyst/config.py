"""YAML-конфигурация пайплайна: декларативная настройка всех параметров.

Обратная совместимость: ``PipelineConfig`` (dataclass), ``from_dict``,
``from_file``, ``to_dict`` и ``merge_configs`` работают как прежде.
При ``strict=True`` в ``from_dict``/``from_file`` включается жёсткая
Pydantic-валидация: неизвестные поля в YAML вызывают ``ValueError``
(ранее они молча игнорировались).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .config_model import PipelineConfigModel


@dataclass
class PipelineConfig:
    """Полная конфигурация пайплайна из YAML."""

    # Источник данных
    source: str = "files"  # files | postgres
    data_dir: str | None = None  # для файлов
    profile: str = "generic"  # generic | ru-bank | insurance | pension

    # PostgreSQL
    postgres: dict[str, Any] = field(default_factory=dict)

    # Параметры прогноза
    forecast_horizon: int = 4
    forecast_band: float = 1.0
    forecast_model: str = "legacy"  # legacy | auto | linear | ets | arx | sarimax

    # Параметры качества
    strict: bool = False
    pii_mode: str = "strict"  # strict | redact | off

    # Пороги качества
    quality_thresholds: dict[str, float] = field(default_factory=dict)

    # Форматы вывода
    output_formats: list[str] = field(default_factory=lambda: ["docx", "pdf", "xlsx", "pptx", "rtf", "html"])

    # Стриминг
    chunksize: int | None = None

    # A/B тест
    ab_test: dict[str, Any] = field(default_factory=dict)

    # Сегментация
    segmentation: dict[str, Any] = field(default_factory=dict)

    # Когорты
    cohort: dict[str, Any] = field(default_factory=dict)

    # Миграция
    migration: dict[str, Any] = field(default_factory=dict)

    # Винтаж
    vintage: dict[str, Any] = field(default_factory=dict)

    # Кредитный риск
    credit_risk: dict[str, Any] = field(default_factory=dict)

    # Драйверы
    drivers: dict[str, Any] = field(default_factory=dict)

    # Сравнение
    comparison: dict[str, Any] = field(default_factory=dict)

    # Плагины
    plugins: dict[str, Any] = field(default_factory=dict)

    # Сценарный анализ
    scenario: dict[str, Any] = field(default_factory=dict)

    # CLI arguments (set dynamically at runtime)
    cli_args: dict[str, Any] = field(default_factory=dict)

    # Метаданные отчёта
    title: str = "Финансовый аналитический отчёт"

    # Презентация: режим плотности, пользовательский шаблон и брендинг
    presentation: dict[str, Any] = field(
        default_factory=lambda: {
            "mode": "balanced",
            "template": None,
            "deck_plan": None,
            "include_kpi_slide": True,
            "max_slides": 12,
            "native_charts": True,
            "native_charts_max_categories": 8,
        }
    )

    # Брендинг отчёта (PPTX и прочие форматы)
    branding: dict[str, Any] = field(default_factory=lambda: {
        "logo_path": None,
        "logo_height_inches": 0.4,
        "primary_color": None,
        "footer_text": "Financial Analyst Skill",
        "show_page_numbers": True,
    })

    # Визуализация (темы, DPI, палитры, безопасная вёрстка графиков)
    visuals: dict[str, Any] = field(default_factory=lambda: {
        "theme": "banking_light",      # banking_light | banking_dark | minimal
        "dpi": 300,                    # 72..600
        "font_family": "DejaVu Sans",  # или Inter, Manrope если установлены
        "palette": "banking",          # banking | risk | sequential | diverging
        "language": "ru",              # ru | en
        "show_source": True,           # подпись источника и даты
        "show_watermark": False,       # водяной знак
        "chart_width_inches": 10,
        "chart_height_inches": 6,
        "legend_position": "outside",  # outside | inside | none
        "data_labels": "auto",         # auto | always | never
        "safe_margins": True,          # reserved place under title/footer
    })

    @classmethod
    def from_file(cls, path: Path, strict: bool = False) -> "PipelineConfig":
        """Загрузить конфиг из YAML файла.

        Args:
            path: путь к YAML файлу.
            strict: если True — жёсткая Pydantic-валидация, неизвестные
                поля вызывают ValueError. Иначе — старое поведение
                (фильтрация известных полей).
        """
        if not path.exists():
            raise FileNotFoundError(f"Файл конфига не найден: {path}")
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return cls.from_dict(data, strict=strict)

    @classmethod
    def from_dict(cls, data: dict[str, Any], strict: bool = False) -> "PipelineConfig":
        """Создать конфиг из словаря.

        Args:
            data: сырые данные из YAML.
            strict: если True — жёсткая Pydantic-валидация, неизвестные
                поля вызывают ValueError. Иначе — старое поведение
                (фильтрация известных полей).
        """
        if strict:
            return cls._from_pydantic(data)
        # Извлекаем известные поля, остальное игнорируем
        known_fields = {
            "source", "data_dir", "profile", "postgres",
            "forecast_horizon", "forecast_band", "forecast_model",
            "strict", "pii_mode", "quality_thresholds", "output_formats",
            "chunksize", "ab_test", "segmentation", "cohort",
            "migration", "vintage", "credit_risk", "drivers", "comparison", "plugins", "scenario", "title",
            "visuals", "presentation", "branding",
        }
        filtered = {k: v for k, v in data.items() if k in known_fields}
        return cls(**filtered)

    @classmethod
    def _from_pydantic(cls, data: dict[str, Any]) -> "PipelineConfig":
        """Создать PipelineConfig через Pydantic-валидацию (жёсткий режим)."""
        try:
            model = PipelineConfigModel(**data)
        except Exception as exc:  # pydantic.ValidationError или ValueError
            raise ValueError(f"Некорректный конфиг: {exc}") from exc
        raw = model.to_pipeline_config()
        allowed = set(cls.__dataclass_fields__.keys())
        filtered = {k: v for k, v in raw.items() if k in allowed}
        return cls(**filtered)

    def to_pydantic(self) -> PipelineConfigModel:
        """Вернуть конфиг в виде Pydantic-модели."""
        return PipelineConfigModel(**self.to_dict())

    @classmethod
    def from_pydantic(cls, model: PipelineConfigModel) -> "PipelineConfig":
        """Создать PipelineConfig из Pydantic-модели."""
        raw = model.to_pipeline_config()
        allowed = set(cls.__dataclass_fields__.keys())
        filtered = {k: v for k, v in raw.items() if k in allowed}
        return cls(**filtered)

    def to_dict(self) -> dict[str, Any]:
        """Представить конфиг как словарь."""
        return {
            "source": self.source,
            "data_dir": self.data_dir,
            "postgres": self.postgres,
            "forecast_horizon": self.forecast_horizon,
            "forecast_band": self.forecast_band,
            "forecast_model": self.forecast_model,
            "strict": self.strict,
            "pii_mode": self.pii_mode,
            "quality_thresholds": self.quality_thresholds,
            "output_formats": self.output_formats,
            "chunksize": self.chunksize,
            "ab_test": self.ab_test,
            "segmentation": self.segmentation,
            "cohort": self.cohort,
            "migration": self.migration,
            "vintage": self.vintage,
            "credit_risk": self.credit_risk,
            "drivers": self.drivers,
            "comparison": self.comparison,
            "plugins": self.plugins,
            "scenario": self.scenario,
            "title": self.title,
            "visuals": self.visuals,
            "presentation": self.presentation,
        }


def merge_configs(
    yaml_config: PipelineConfig | None,
    cli_args: dict[str, Any],
    parser_defaults: dict[str, Any] | None = None,
) -> PipelineConfig:
    """Объединить YAML-конфиг и CLI-аргументы.

    Приоритет: CLI (явно переданные) > YAML > defaults.
    Если переданы parser_defaults, CLI перезаписывает только если значение != дефолт.
    """
    # Начинаем с дефолтов или YAML
    if yaml_config:
        result = PipelineConfig(**yaml_config.to_dict())
    else:
        result = PipelineConfig()

    # CLI перезаписывает (только переданные явно, не дефолтные)
    cli_mapping = {
        "source": "source",
        "data_dir": "data_dir",
        "profile": "profile",
        "forecast_horizon": "forecast_horizon",
        "forecast_band": "forecast_band",
        "forecast_model": "forecast_model",
        "strict": "strict",
        "pii_mode": "pii_mode",
        "output_formats": "format",
        "chunksize": "chunksize",
        "title": "title",
    }

    for cli_key, config_key in cli_mapping.items():
        value = cli_args.get(cli_key)
        # F: перезаписываем только если явно передано (не дефолт)
        if parser_defaults is not None:
            default_val = parser_defaults.get(cli_key)
            if value == default_val:
                continue
        if value is None:
            continue
        if cli_key == "output_formats":
            # format приходит как строка "docx,pdf,html"
            result.output_formats = [f.strip().lower() for f in value.split(",") if f.strip()]
        else:
            setattr(result, config_key, value)

    # PostgreSQL параметры из CLI
    pg_keys = {
        "pg_host": "host",
        "pg_port": "port",
        "pg_database": "database",
        "pg_user": "user",
        "pg_password": "password",
        "pg_schema": "schema",
        "pg_chunksize": "chunksize",
    }
    if any(cli_args.get(k) for k in pg_keys):
        if "postgres" not in result.postgres:
            result.postgres = {}
        for cli_key, pg_key in pg_keys.items():
            value = cli_args.get(cli_key)
            if parser_defaults is not None:
                default_val = parser_defaults.get(cli_key)
                if value == default_val:
                    continue
            elif value is None:
                continue
            result.postgres[pg_key] = value

    # A/B тест параметры
    ab_keys = {
        "ab_test": "enabled",
        "ab_metric": "metric",
        "ab_metric_type": "metric_type",
        "ab_denominator": "denominator",
        "ab_pre_metric": "pre_metric",
        "ab_group_col": "group_col",
        "ab_lower_is_better": "lower_is_better",
    }
    if any(cli_args.get(k) for k in ab_keys):
        if not result.ab_test:
            result.ab_test = {}
        for cli_key, ab_key in ab_keys.items():
            value = cli_args.get(cli_key)
            if parser_defaults is not None:
                default_val = parser_defaults.get(cli_key)
                if value == default_val:
                    continue
            elif value is None:
                continue
            result.ab_test[ab_key] = value

    # Сегментация
    if cli_args.get("segment"):
        result.segmentation["enabled"] = True
    if cli_args.get("no_cluster"):
        result.segmentation["no_cluster"] = True

    # Когорты
    if cli_args.get("cohort"):
        result.cohort["enabled"] = True

    # Миграция
    if cli_args.get("migration"):
        result.migration["enabled"] = True
    if cli_args.get("migration_mode"):
        result.migration["mode"] = cli_args["migration_mode"]

    # Винтаж
    if cli_args.get("vintage"):
        result.vintage["enabled"] = True

    # Драйверы
    if cli_args.get("drivers"):
        result.drivers["enabled"] = True
    if cli_args.get("drivers_max_lag"):
        result.drivers["max_lag"] = cli_args["drivers_max_lag"]

    # Сравнение
    if cli_args.get("compare_dirs"):
        result.comparison["enabled"] = True
        result.comparison["base_dir"] = cli_args["compare_dirs"][0]
        result.comparison["target_dir"] = cli_args["compare_dirs"][1]
    if cli_args.get("labels"):
        result.comparison["labels"] = cli_args["labels"]

    # Индикатор для макро
    if cli_args.get("indicator"):
        if not result.postgres:  # используем как общий параметр
            result.postgres = {}
        result.postgres["indicator"] = cli_args["indicator"]

    # Lifetime months
    if cli_args.get("lifetime_months"):
        # lifetime_months используется в unit_economics
        # передаем через общий словарь
        if "unit_economics" not in result.__dict__:
            result.__dict__["unit_economics"] = {}
        result.__dict__["unit_economics"]["lifetime_months"] = cli_args["lifetime_months"]

    # Плагины: директории для загрузки (multiple)
    if cli_args.get("plugins_dir"):
        if not result.plugins:
            result.plugins = {}
        # plugins_dir приходит как список Path объектов
        dirs = cli_args["plugins_dir"]
        if not isinstance(dirs, list):
            dirs = [dirs]
        result.plugins["directories"] = [str(d) for d in dirs]

    # Сценарный анализ
    if cli_args.get("scenario"):
        if not result.scenario:
            result.scenario = {}
        result.scenario["enabled"] = True
        result.scenario["config_file"] = cli_args["scenario"]

    if cli_args.get("scenario_list"):
        if not result.scenario:
            result.scenario = {}
        result.scenario["enabled"] = True
        result.scenario["preset"] = cli_args["scenario_list"]

    if cli_args.get("scenario_param"):
        if not result.scenario:
            result.scenario = {}
        result.scenario["enabled"] = True
        if "params" not in result.scenario:
            result.scenario["params"] = {}
        # scenario_param приходит как "param=value" или список
        params = cli_args["scenario_param"]
        if not isinstance(params, list):
            params = [params]
        for p in params:
            if "=" in p:
                key, val = p.split("=", 1)
                try:
                    result.scenario["params"][key] = float(val)
                except ValueError:
                    result.scenario["params"][key] = val

    # Презентация: CLI перекрывает YAML только при явном указании флага
    presentation_mode = cli_args.get("presentation_mode")
    if presentation_mode and (parser_defaults is None
                              or presentation_mode != parser_defaults.get("presentation_mode")):
        result.presentation = {**(result.presentation or {}), "mode": presentation_mode}
    if cli_args.get("include_kpi_slide") is not None:
        result.presentation = {**(result.presentation or {}), "include_kpi_slide": cli_args["include_kpi_slide"]}
    if cli_args.get("max_slides") is not None:
        result.presentation = {**(result.presentation or {}), "max_slides": cli_args["max_slides"]}
    if cli_args.get("pptx_template"):
        result.presentation = {**(result.presentation or {}), "template": str(cli_args["pptx_template"])}
    if cli_args.get("deck_plan"):
        result.presentation = {**(result.presentation or {}), "deck_plan": str(cli_args["deck_plan"])}

    # Визуализация: CLI overrides для config.visuals
    visuals_keys = {
        "chart_theme": "theme",
        "chart_dpi": "dpi",
        "chart_palette": "palette",
        "chart_font": "font_family",
        "chart_width": "chart_width_inches",
        "chart_height": "chart_height_inches",
        "chart_legend_position": "legend_position",
        "chart_data_labels": "data_labels",
        "chart_safe_margins": "safe_margins",
        "chart_formats": "formats",  # будет обработано отдельно в _prepare_dirs
    }
    if any(cli_args.get(k) is not None for k in visuals_keys if k != "chart_formats"):
        if not result.visuals:
            result.visuals = {}
        for cli_key, visuals_key in visuals_keys.items():
            if cli_key == "chart_formats":
                continue  # обрабатывается в _prepare_dirs
            value = cli_args.get(cli_key)
            if value is not None:
                result.visuals[visuals_key] = value

    # Брендинг: CLI перекрывает YAML только при явном указании флага
    branding_keys = {
        "branding_logo": "logo_path",
        "branding_footer": "footer_text",
        "branding_primary_color": "primary_color",
    }
    if any(cli_args.get(k) is not None for k in branding_keys):
        if not result.branding:
            result.branding = {}
        for cli_key, branding_key in branding_keys.items():
            value = cli_args.get(cli_key)
            if value is not None:
                if cli_key == "branding_logo":
                    result.branding[branding_key] = str(value)
                else:
                    result.branding[branding_key] = value

    return result
