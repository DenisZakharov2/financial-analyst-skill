"""Pydantic-модель конфигурации пайплайна с жёсткой валидацией YAML.

Все поля обязательны только там, где есть смысл; остальные имеют дефолты
как у старого ``PipelineConfig`` (dataclass). Неизвестные поля в YAML
вызывают ``ValidationError`` (extra='forbid') — это защита от опечаток
в именах ключей, которые раньше молча игнорировались.

Помимо этой модели оставлен старый ``PipelineConfig`` (dataclass) в
``config.py`` без изменений — для обратной совместимости со старыми
конфигами, тестами и вызовами ``from_dict``/``to_dict``.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PostgresConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "localhost"
    port: int = 5432
    database: str = "finanalyst"
    user: str = "analyst"
    password: str = ""
    pg_schema: str = Field(default="public", alias="schema")
    chunksize: int = 10000


class ABTestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    metric: str = "value"
    metric_type: Literal["continuous", "proportion", "ratio"] = "continuous"
    denominator: Optional[str] = None
    pre_metric: Optional[str] = None
    group_col: str = "experiment_group"
    lower_is_better: bool = False


class SegmentationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    no_cluster: bool = False


class CohortConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False


class MigrationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    mode: Literal["clients", "balance"] = "clients"


class VintageConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False


class CreditRiskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    pd_calibration_a: float = 3.0
    pd_calibration_b: float = -0.01
    default_pd: float = 0.02
    default_lgd: float = 0.45
    ccf: float = 0.5
    asset_correlation: float = 0.24
    maturity: float = 2.5


class DriversConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    max_lag: int = 3


class ComparisonConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    base_dir: str = ""
    target_dir: str = ""
    labels: list[str] = Field(default_factory=lambda: ["base", "target"])


class UnitEconomicsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lifetime_months: float = 24.0


class PluginsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    allow_untrusted: bool = False
    directories: list[str] = Field(default_factory=list)


class ScenarioConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    config_file: Optional[str] = None
    preset: Optional[str] = None
    params: dict[str, Any] = Field(default_factory=dict)


class PresentationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["executive", "keynote", "balanced", "board"] = "balanced"
    template: Optional[str] = None
    deck_plan: Optional[str] = None
    include_kpi_slide: bool = True
    max_slides: int = Field(default=12, ge=1, le=50)
    native_charts: bool = True
    native_charts_max_categories: int = Field(default=8, ge=1, le=12)


class VisualsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: Literal["banking_light", "banking_dark", "minimal"] = "banking_light"
    dpi: int = Field(default=300, ge=72, le=600)
    font_family: str = "DejaVu Sans"
    palette: Literal["banking", "risk", "sequential", "diverging"] = "banking"
    language: Literal["ru", "en"] = "ru"
    show_source: bool = True
    show_watermark: bool = False
    chart_width_inches: float = Field(default=10, gt=0)
    chart_height_inches: float = Field(default=6, gt=0)
    legend_position: Literal["outside", "inside", "none"] = "outside"
    data_labels: Literal["auto", "always", "never"] = "auto"
    safe_margins: bool = True


class BrandingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logo_path: Optional[str] = None
    logo_height_inches: float = Field(default=0.4, ge=0.1, le=0.45)
    primary_color: Optional[str] = Field(
        default=None, pattern=r"^#[0-9A-Fa-f]{6}$"
    )
    footer_text: str = "Financial Analyst Skill"
    show_page_numbers: bool = True


class PipelineConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Источник данных
    source: Literal["files", "postgres"] = "files"
    data_dir: Optional[str] = None
    profile: Literal["generic", "ru-bank", "insurance", "pension"] = "generic"

    # PostgreSQL
    postgres: PostgresConfig = Field(default_factory=PostgresConfig)

    # Прогноз
    forecast_horizon: int = Field(default=4, ge=1, le=36)
    forecast_band: float = Field(default=1.0, gt=0)
    forecast_model: Literal["legacy", "auto", "linear", "ets", "arx", "sarimax"] = "legacy"

    # Качество
    strict: bool = False
    pii_mode: Literal["strict", "redact", "off"] = "strict"
    quality_thresholds: dict[str, float] = Field(default_factory=dict)

    # Вывод
    output_formats: list[str] = Field(
        default_factory=lambda: ["docx", "pdf", "xlsx", "pptx", "rtf", "html"]
    )

    # Стриминг
    chunksize: Optional[int] = None

    # Модули
    ab_test: ABTestConfig = Field(default_factory=ABTestConfig)
    segmentation: SegmentationConfig = Field(default_factory=SegmentationConfig)
    cohort: CohortConfig = Field(default_factory=CohortConfig)
    migration: MigrationConfig = Field(default_factory=MigrationConfig)
    vintage: VintageConfig = Field(default_factory=VintageConfig)
    credit_risk: CreditRiskConfig = Field(default_factory=CreditRiskConfig)
    drivers: DriversConfig = Field(default_factory=DriversConfig)
    comparison: ComparisonConfig = Field(default_factory=ComparisonConfig)
    unit_economics: UnitEconomicsConfig = Field(default_factory=UnitEconomicsConfig)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    scenario: ScenarioConfig = Field(default_factory=ScenarioConfig)

    # Метаданные
    title: str = "Финансовый аналитический отчёт"
    presentation: PresentationConfig = Field(default_factory=lambda: PresentationConfig())
    visuals: VisualsConfig = Field(default_factory=lambda: VisualsConfig())
    branding: BrandingConfig = Field(default_factory=lambda: BrandingConfig())

    @model_validator(mode="after")
    def _check_source_consistency(self) -> "PipelineConfigModel":
        if self.source == "postgres" and not self.data_dir:
            # data_dir опционален для postgres — не валидируем жёстко
            pass
        return self

    def to_pipeline_config(self) -> "dict[str, Any]":
        """Вернуть плоский словарь в формате старого ``PipelineConfig``.

        Вложенные модели flatten'ятся в словаря, как ожидает старый
        ``merge_configs`` и ``PipelineConfig(**kwargs)``.
        """
        data = self.model_dump(exclude_none=False)
        # Pydantic уже выдаёт плоские вложенные словари — достаточно вернуть дамп.
        return data
