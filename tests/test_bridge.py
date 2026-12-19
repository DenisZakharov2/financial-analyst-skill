"""Тесты для metrics/bridge.py — декомпозиция отклонений (Bridge / Waterfall).

Запуск:
    pytest -q tests/test_bridge.py
"""

from __future__ import annotations

import pandas as pd
import pytest

from finanalyst.metrics.bridge import bridge_plan_fact, period_vs_period


def test_bridge_plan_fact_default_value_col():
    """При value_col='value' всё работает как раньше (обратная совместимость)."""
    plan = pd.DataFrame(
        {
            "value": [100.0, 200.0],
            "volume": [10.0, 20.0],
            "price": [10.0, 10.0],
            "product": ["A", "B"],
        }
    )
    fact = pd.DataFrame(
        {
            "value": [120.0, 180.0],
            "volume": [12.0, 18.0],
            "price": [10.0, 10.0],
            "product": ["A", "B"],
        }
    )
    result = bridge_plan_fact(plan, fact, value_col="value", group_cols=["product"])
    assert result["available"] is True
    assert result["plan_total"] == 300.0
    assert result["fact_total"] == 300.0
    assert len(result["rows"]) == 2


def test_bridge_plan_fact_custom_value_col():
    """При value_col != 'value' (например, 'revenue') не должно быть KeyError."""
    plan = pd.DataFrame(
        {
            "revenue": [100.0, 200.0],
            "volume": [10.0, 20.0],
            "price": [10.0, 10.0],
            "product": ["A", "B"],
        }
    )
    fact = pd.DataFrame(
        {
            "revenue": [120.0, 180.0],
            "volume": [12.0, 18.0],
            "price": [10.0, 10.0],
            "product": ["A", "B"],
        }
    )
    result = bridge_plan_fact(plan, fact, value_col="revenue", group_cols=["product"])
    assert result["available"] is True
    assert result["plan_total"] == 300.0
    assert result["fact_total"] == 300.0
    assert result["delta_abs"] == 0.0
    assert len(result["rows"]) == 2
    # Проверяем детализацию по группам
    for row in result["rows"]:
        assert row["volume_effect"] != 0 or row["price_effect"] != 0  # есть эффекты


def test_period_vs_period_custom_value_col():
    """period_vs_period с value_col != 'value' тоже не падает."""
    current = pd.DataFrame(
        {
            "period": ["2024-02", "2024-02"],
            "revenue": [120.0, 180.0],
            "product": ["A", "B"],
        }
    )
    prior = pd.DataFrame(
        {
            "period": ["2024-01", "2024-01"],
            "revenue": [100.0, 200.0],
            "product": ["A", "B"],
        }
    )
    result = period_vs_period(
        current, prior, value_col="revenue", period_col="period"
    )
    assert result["available"] is True
    assert result["plan_total"] == 300.0
    assert result["fact_total"] == 300.0


def test_bridge_plan_fact_empty_input():
    """Пустой план или факт — возвращает available=False."""
    result = bridge_plan_fact(
        pd.DataFrame(), pd.DataFrame({"value": [1.0]}), value_col="value"
    )
    assert result["available"] is False
    assert "assumption" in result