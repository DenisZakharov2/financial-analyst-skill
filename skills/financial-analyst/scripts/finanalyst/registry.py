"""Реестр метрик: единое место, откуда query и полный отчёт знают формулу.

Метрика регистрируется декоратором:

    @registry.register("par_30", unit="ratio",
        formula="sum(balance where dpd >= 30) / sum(balance)",
        source_tables=["portfolio"], source_columns=["balance", "dpd"],
        grain="snapshot", contract="references/metric-contracts.md#par-30")
    def compute_par_30(portfolio, products=None, clients=None) -> MetricResult

Query и полный отчёт вызывают реестр по metric_id, а не ветвят if/elif.
Профили (packs/ru_bank, packs/insurance, ...) регистрируют свои метрики
при импорте, не правив cli.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class MetricContract:
    """Контракт метрики: как считается, из чего, какая единица."""

    metric_id: str
    formula: str
    unit: str = "ratio"
    scale: float = 1.0
    source_tables: list[str] = field(default_factory=list)
    source_columns: list[str] = field(default_factory=list)
    grain: str = "snapshot"
    contract_link: str = ""
    description: str = ""
    currency: str | None = None


@dataclass
class MetricResult:
    """Единый результат расчёта метрики (в query и в полном отчёте)."""

    metric_id: str
    value: float | None
    formatted: str | None
    unit: str
    status: str  # "ok" | "insufficient_data" | "error"
    explanation: dict[str, Any]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric_id,
            "value": self.value,
            "formatted": self.formatted,
            "unit": self.unit,
            "status": self.status,
            "explanation": self.explanation,
            "warnings": self.warnings,
        }


class MetricRegistry:
    """Каталог метрик: metric_id -> (callable, MetricContract)."""

    def __init__(self) -> None:
        self._metrics: dict[str, tuple[Callable[..., MetricResult], MetricContract]] = {}

    def register(
        self,
        metric_id: str,
        *,
        unit: str = "ratio",
        formula: str = "",
        scale: float = 1.0,
        source_tables: list[str] | None = None,
        source_columns: list[str] | None = None,
        grain: str = "snapshot",
        contract_link: str = "",
        description: str = "",
        currency: str | None = None,
    ) -> Callable[[Callable[..., MetricResult]], Callable[..., MetricResult]]:
        """Декоратор регистрации функции вычисления метрики."""

        def decorator(
            func: Callable[..., MetricResult],
        ) -> Callable[..., MetricResult]:
            contract = MetricContract(
                metric_id=metric_id,
                formula=formula,
                unit=unit,
                scale=scale,
                source_tables=source_tables or [],
                source_columns=source_columns or [],
                grain=grain,
                contract_link=contract_link,
                description=description,
                currency=currency,
            )
            self._metrics[metric_id] = (func, contract)
            return func

        return decorator

    def get(
        self, metric_id: str
    ) -> Optional[tuple[Callable[..., MetricResult], MetricContract]]:
        return self._metrics.get(metric_id)

    def list(self) -> list[str]:
        """Отсортированный список зарегистрированных metric_id."""
        return sorted(self._metrics.keys())

    def has(self, metric_id: str) -> bool:
        return metric_id in self._metrics


# Единый экземпляр реестра на весь пакет.
registry = MetricRegistry()
