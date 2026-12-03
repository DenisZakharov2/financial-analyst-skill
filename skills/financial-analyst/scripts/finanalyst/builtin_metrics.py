"""Встроенные метрики, зарегистрированные в ``registry``.

Каждая метрика — это адаптер над существующей функцией из ``metrics/__init__.py``,
``insurance.py`` или ``pension.py``, возвращающий :class:`MetricResult`.
Адаптеры извлекают таблицы из словаря ``tables`` (ключи: portfolio, finance,
clients, products, insurance_policies, insurance_claims, pension_portfolio)
и вызывают соответствующую функцию расчёта.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .insurance import (
    frequency_severity as insurance_frequency_severity,
)
from .insurance import (
    written_loss_ratio as insurance_written_loss_ratio,
)
from .metrics import (
    finance_summary,
    portfolio_summary,
    unit_economics,
)
from .pension import (
    allocation_drift as pension_allocation_drift,
)
from .pension import (
    portfolio_return as pension_holding_period_return,
)
from .pension import (
    tracking_error as pension_tracking_error,
)
from .registry import MetricResult, registry
from .units import assert_consistent, format_value


def _wrap_result(
    metric_id: str,
    value: float | None,
    explanation: dict[str, Any] | None,
    unit: str = "ratio",
    currency: str | None = None,
    warnings: list[str] | None = None,
) -> MetricResult:
    """Построить MetricResult из значения и объяснения (аналог _wrap в cli.py)."""
    if value is None or (isinstance(value, float) and value != value):
        status = "insufficient_data"
        formatted = None
        numeric = None
    else:
        status = "ok"
        numeric = float(value)
        formatted = format_value(numeric, unit, currency)

    expl: dict[str, Any] = explanation or {
        "formula": "",
        "scale": 1.0,
        "filters": [],
        "source_tables": [],
        "source_columns": [],
        "grain": "snapshot",
        "contract": "",
    }

    if status == "ok" and expl and numeric is not None:
        assert_consistent(
            numeric,
            expl.get("numerator"),
            expl.get("denominator"),
            float(expl.get("scale", 1.0)),
        )

    return MetricResult(
        metric_id=metric_id,
        value=numeric,
        formatted=formatted,
        unit=unit,
        status=status,
        explanation=expl,
        warnings=warnings or [],
    )


# ---------------------------------------------------------------------------
# PAR — портфель
# ---------------------------------------------------------------------------

@registry.register(
    "par_30",
    unit="ratio",
    formula="sum(balance where dpd >= 30) / sum(balance)",
    source_tables=["portfolio"],
    source_columns=["balance", "dpd"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#par-30",
    description="Доля баланса с просрочкой dpd >= 30 дней.",
)
def _par_30(tables: dict) -> MetricResult:
    portfolio = tables.get("portfolio")
    products = tables.get("products")
    clients = tables.get("clients")
    if portfolio is None:
        return _wrap_result("par_30", None, None, unit="ratio")
    result = portfolio_summary(portfolio, products, clients)
    val = result["totals"]["par30_pct"]
    expl = result["totals"]["explanations"]["par30"]
    return _wrap_result("par_30", val, expl, unit="ratio")


@registry.register(
    "par_60",
    unit="ratio",
    formula="sum(balance where dpd >= 60) / sum(balance)",
    source_tables=["portfolio"],
    source_columns=["balance", "dpd"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#par-60",
    description="Доля баланса с просрочкой dpd >= 60 дней.",
)
def _par_60(tables: dict) -> MetricResult:
    portfolio = tables.get("portfolio")
    products = tables.get("products")
    clients = tables.get("clients")
    if portfolio is None:
        return _wrap_result("par_60", None, None, unit="ratio")
    result = portfolio_summary(portfolio, products, clients)
    val = result["totals"]["par60_pct"]
    expl = result["totals"]["explanations"]["par60"]
    return _wrap_result("par_60", val, expl, unit="ratio")


@registry.register(
    "par_90",
    unit="ratio",
    formula="sum(balance where dpd >= 90) / sum(balance)",
    source_tables=["portfolio"],
    source_columns=["balance", "dpd"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#par-90",
    description="Доля баланса с просрочкой dpd >= 90 дней.",
)
def _par_90(tables: dict) -> MetricResult:
    portfolio = tables.get("portfolio")
    products = tables.get("products")
    clients = tables.get("clients")
    if portfolio is None:
        return _wrap_result("par_90", None, None, unit="ratio")
    result = portfolio_summary(portfolio, products, clients)
    val = result["totals"]["par90_pct"]
    expl = result["totals"]["explanations"]["par90"]
    return _wrap_result("par_90", val, expl, unit="ratio")


# ---------------------------------------------------------------------------
# NIM — маржа
# ---------------------------------------------------------------------------

@registry.register(
    "nim",
    unit="ratio",
    formula="(interest_income - funding_cost) / snapshot_assets * (12 / months)",
    source_tables=["finance", "portfolio"],
    source_columns=["interest_income", "funding_cost", "balance"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#nim",
    description="Чистая процентная маржа (годовая, аннуализированная снимка). Важно: знаменатель — снимок баланса (snapshot_assets), не средние активы за период. True average assets требуют ежедневных балансов.",
)
def _nim(tables: dict) -> MetricResult:
    finance = tables.get("finance")
    portfolio = tables.get("portfolio")
    if finance is None:
        return _wrap_result("nim", None, None, unit="ratio")
    result = finance_summary(finance, portfolio)
    val = result["totals"].get("nim")
    expl = result["totals"].get("explanations", {}).get("nim")
    return _wrap_result("nim", val, expl, unit="ratio")


# ---------------------------------------------------------------------------
# Юнит-экономика
# ---------------------------------------------------------------------------

@registry.register(
    "cac",
    unit="currency",
    formula="marketing_cost / new_clients",
    source_tables=["finance", "clients", "portfolio"],
    source_columns=["marketing_cost", "client_id"],
    grain="period",
    contract_link="references/metric-contracts.md#cac",
    description="Стоимость привлечения клиента.",
    currency="RUB",
)
def _cac(tables: dict) -> MetricResult:
    finance = tables.get("finance")
    clients = tables.get("clients")
    portfolio = tables.get("portfolio")
    if finance is None:
        return _wrap_result("cac", None, None, unit="currency", currency="RUB")
    result = unit_economics(finance, clients=clients, portfolio=portfolio)
    val = result.get("cac")
    expl = result.get("explanations", {}).get("cac")
    return _wrap_result("cac", val, expl, unit="currency", currency="RUB")


@registry.register(
    "arpu",
    unit="currency",
    formula="revenue / active_clients / months",
    source_tables=["finance", "portfolio"],
    source_columns=["interest_income", "fee_income", "premium", "balance"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#arpu",
    description="Выручка на активного клиента в месяц.",
    currency="RUB",
)
def _arpu(tables: dict) -> MetricResult:
    finance = tables.get("finance")
    clients = tables.get("clients")
    portfolio = tables.get("portfolio")
    if finance is None:
        return _wrap_result("arpu", None, None, unit="currency", currency="RUB")
    result = unit_economics(finance, clients=clients, portfolio=portfolio)
    val = result.get("arpu")
    expl = result.get("explanations", {}).get("arpu")
    return _wrap_result("arpu", val, expl, unit="currency", currency="RUB")


@registry.register(
    "ltv_gross",
    unit="currency",
    formula="arpu * margin_ratio * lifetime_months",
    source_tables=["finance"],
    source_columns=["interest_income", "fee_income", "premium"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#ltv",
    description="Валовая пожизненная ценность клиента (до вычета CAC).",
    currency="RUB",
)
def _ltv_gross(tables: dict) -> MetricResult:
    finance = tables.get("finance")
    clients = tables.get("clients")
    portfolio = tables.get("portfolio")
    if finance is None:
        return _wrap_result("ltv_gross", None, None, unit="currency", currency="RUB")
    result = unit_economics(finance, clients=clients, portfolio=portfolio)
    val = result.get("ltv_gross")
    expl = result.get("explanations", {}).get("ltv_gross")
    return _wrap_result("ltv_gross", val, expl, unit="currency", currency="RUB")


@registry.register(
    "ltv_cac",
    unit="times",
    formula="ltv_gross / cac",
    source_tables=["finance"],
    source_columns=["interest_income", "fee_income", "premium", "marketing_cost"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#ltv-cac",
    description="Отношение LTV к CAC.",
)
def _ltv_cac(tables: dict) -> MetricResult:
    finance = tables.get("finance")
    clients = tables.get("clients")
    portfolio = tables.get("portfolio")
    if finance is None:
        return _wrap_result("ltv_cac", None, None, unit="times")
    result = unit_economics(finance, clients=clients, portfolio=portfolio)
    val = result.get("ltv_cac")
    expl = result.get("explanations", {}).get("ltv_cac")
    return _wrap_result("ltv_cac", val, expl, unit="times")


# ---------------------------------------------------------------------------
# Страхование (российский рынок)
# ---------------------------------------------------------------------------

@registry.register(
    "written_loss_ratio",
    unit="ratio",
    formula="sum(claim_amount) / sum(premium)",
    source_tables=["insurance_policies", "insurance_claims"],
    source_columns=["premium", "claim_amount"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#written-loss-ratio",
    description="Убыточность по застрахованной премии (сумма убытков к сумме застрахованной премии). True loss ratio использует заработанную премию.",
)
def _written_loss_ratio(tables: dict) -> MetricResult:
    policies = tables.get("insurance_policies")
    claims = tables.get("insurance_claims")
    if policies is None:
        return _wrap_result("written_loss_ratio", None, None, unit="ratio")
    result = insurance_written_loss_ratio(policies, claims)
    if not result.get("available"):
        return _wrap_result("written_loss_ratio", None, None, unit="ratio")
    return _wrap_result(
        "written_loss_ratio", result["value"], result["explanation"], unit="ratio"
    )


@registry.register(
    "frequency",
    unit="ratio",
    formula="claim_count / policy_count",
    source_tables=["insurance_policies", "insurance_claims"],
    source_columns=["claim_count", "policy_id"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#frequency",
    description="Частота страховых случаев на полис.",
)
def _frequency(tables: dict) -> MetricResult:
    policies = tables.get("insurance_policies")
    claims = tables.get("insurance_claims")
    if policies is None:
        return _wrap_result("frequency", None, None, unit="ratio")
    result = insurance_frequency_severity(policies, claims)
    if not result.get("available"):
        return _wrap_result("frequency", None, None, unit="ratio")
    return _wrap_result(
        "frequency", result["value"], result["explanation"], unit="ratio"
    )


@registry.register(
    "severity",
    unit="currency",
    formula="sum(claim_amount) / claim_count",
    source_tables=["insurance_claims"],
    source_columns=["claim_amount"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#severity",
    description="Средний размер выплаты по страховому случаю.",
    currency="RUB",
)
def _severity(tables: dict) -> MetricResult:
    policies = tables.get("insurance_policies")
    claims = tables.get("insurance_claims")
    if policies is None:
        return _wrap_result("severity", None, None, unit="currency", currency="RUB")
    result = insurance_frequency_severity(policies, claims)
    if not result.get("available"):
        return _wrap_result("severity", None, None, unit="currency", currency="RUB")
    return _wrap_result(
        "severity",
        result["explanation"]["severity"],
        result["explanation"],
        unit="currency",
        currency="RUB",
    )


# ---------------------------------------------------------------------------
# НПФ (пенсионные фонды)
# ---------------------------------------------------------------------------

@registry.register(
    "holding_period_return",
    unit="ratio",
    formula="(market_value_end / market_value_start) - 1",
    source_tables=["pension_portfolio"],
    source_columns=["market_value", "period"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#holding-period-return",
    description="Простая держательная доходность (end/start - 1). Не учитывает потоки пополнения/снятия. True pension return требует cash flows.",
)
def _holding_period_return(tables: dict) -> MetricResult:
    pension = tables.get("pension_portfolio")
    if pension is None or "market_value" not in pension.columns:
        return _wrap_result("holding_period_return", None, None, unit="ratio")
    totals = pension.copy()
    totals["market_value"] = pd.to_numeric(totals["market_value"], errors="coerce")
    series = totals.groupby("period")["market_value"].sum().sort_index()
    result = pension_holding_period_return(series)
    if not result.get("available"):
        return _wrap_result("holding_period_return", None, None, unit="ratio")
    return _wrap_result(
        "holding_period_return", result["value"], result["explanation"], unit="ratio"
    )


@registry.register(
    "tracking_error",
    unit="ratio",
    formula="std(portfolio_return - benchmark_return) annualized",
    source_tables=["pension_portfolio"],
    source_columns=["market_value", "benchmark_return", "period"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#tracking-error",
    description="Трекинг-эррор портфеля НПФ относительно бенчмарка.",
)
def _tracking_error(tables: dict) -> MetricResult:
    pension = tables.get("pension_portfolio")
    if pension is None or "benchmark_return" not in pension.columns:
        return _wrap_result("tracking_error", None, None, unit="ratio")
    if "market_value" not in pension.columns:
        return _wrap_result("tracking_error", None, None, unit="ratio")
    totals = pension.copy()
    totals["market_value"] = pd.to_numeric(totals["market_value"], errors="coerce")
    series = totals.groupby("period")["market_value"].sum().sort_index()
    returns = series.pct_change().dropna()
    bench = (
        pension.assign(
            benchmark_return=pd.to_numeric(
                pension["benchmark_return"], errors="coerce"
            )
        )
        .groupby("period")["benchmark_return"]
        .mean()
        .sort_index()
    )
    result = pension_tracking_error(returns, bench.reindex(returns.index))
    if not result.get("available"):
        return _wrap_result("tracking_error", None, None, unit="ratio")
    return _wrap_result(
        "tracking_error", result["value"], result["explanation"], unit="ratio"
    )


@registry.register(
    "allocation_drift",
    unit="ratio",
    formula="max(|dоля класса_active_t - доля класса_active_0|)",
    source_tables=["pension_portfolio"],
    source_columns=["market_value", "period", "asset_class"],
    grain="snapshot",
    contract_link="references/metric-contracts.md#allocation-drift",
    description="Дрейф структуры аллокации портфеля НПФ.",
)
def _allocation_drift(tables: dict) -> MetricResult:
    pension = tables.get("pension_portfolio")
    if pension is None:
        return _wrap_result("allocation_drift", None, None, unit="ratio")
    result = pension_allocation_drift(pension)
    if not result.get("available"):
        return _wrap_result("allocation_drift", None, None, unit="ratio")
    return _wrap_result(
        "allocation_drift", result["value"], result["explanation"], unit="ratio"
    )


# ---------------------------------------------------------------------------
# Экспорт реестра: список всех metric_id для команды explain/validate
# ---------------------------------------------------------------------------

__all__ = ["registry"]
