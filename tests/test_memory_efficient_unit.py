"""Дedicated unit-тесты для finanalyst.memory_efficient (memory-efficient v2.2.0).

Дополняют smoke-тесты из test_v220_modules.py: проверяют крайние случаи
инкрементальных агрегаторов и слияния.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from finanalyst.memory_efficient import (
    ClientsAggregator,
    FinanceAggregator,
    FunnelAggregator,
    PortfolioAggregator,
    estimate_memory_usage,
    resolve_source_tables,
    update_aggregators,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"


def test_portfolio_aggregator_empty_dataframe():
    """Пустой DataFrame не ломает агрегатор портфеля."""
    aggregator = PortfolioAggregator()
    aggregator.update(pd.DataFrame())
    result = aggregator.finalize()
    assert result["total_rows"] == 0


def test_finance_aggregator_merge_empty():
    """Слияние с пустым агрегатором финансов не меняет данные."""
    left = FinanceAggregator()
    left.update(pd.DataFrame({
        "period": ["2024-01"],
        "interest_income": [100.0],
        "fee_income": [10.0],
    }))
    right = FinanceAggregator()
    right.update(pd.DataFrame())
    left.merge(right)
    result = left.finalize()
    assert result["total_revenue"] == 110.0


def test_funnel_aggregator_merge_disjoint_stages():
    """Слияние двух воронок с разными наборами этапов."""
    left = FunnelAggregator()
    left.update(pd.DataFrame({
        "stage": ["лид", "обращение"],
        "product_code": ["P1", "P1"],
    }))
    right = FunnelAggregator()
    right.update(pd.DataFrame({
        "stage": ["заявка", "активация"],
        "product_code": ["P1", "P1"],
    }))
    left.merge(right)
    result = left.finalize()
    stages = {row["stage"]: row["count"] for row in result["stages"]}
    assert stages["лид"] == 1
    assert stages["обращение"] == 1
    assert stages["заявка"] == 1
    assert stages["активация"] == 1


def test_clients_aggregator_empty():
    """Агрегатор клиентов с пустым входом."""
    aggregator = ClientsAggregator()
    aggregator.update(pd.DataFrame())
    result = aggregator.finalize()
    assert result["total_clients"] == 0
    assert result["segments"] == {}


def test_update_aggregators_unknown_table_ignored():
    """update_aggregators игнорирует таблицы, которых нет в sources."""
    portfolio = pd.DataFrame({"balance": [10.0]})
    aggregator = PortfolioAggregator()
    update_aggregators(
        {"portfolio": aggregator},
        {"portfolio": portfolio, "unknown_table": portfolio},
        {"portfolio": "portfolio"},
    )
    assert aggregator.finalize()["total_rows"] == 1


def test_resolve_source_tables_priority_portfolio_over_accounts(tmp_path):
    """Приоритет portfolio выше accounts при разрешении синонимов."""
    pd.DataFrame({"balance": [1.0]}).to_csv(tmp_path / "portfolio.csv", index=False)
    pd.DataFrame({"balance": [2.0]}).to_csv(tmp_path / "accounts.csv", index=False)
    sources = resolve_source_tables(tmp_path)
    assert sources == {"portfolio": "portfolio"}


def test_estimate_memory_usage_empty_dir(tmp_path):
    """estimate_memory_usage на пустой директории."""
    plan = estimate_memory_usage(tmp_path, chunksize=1000)
    assert plan["total_files"] == 0
    assert plan["estimated_rows"] == 0
