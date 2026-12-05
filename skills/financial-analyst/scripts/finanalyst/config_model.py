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

    mode: Literal["executive", "keynote", "balanced"] = "balanced"
    template: Optional[str] = None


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
    presentation: PresentationConfig = Field(default_factory=PresentationConfig)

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
