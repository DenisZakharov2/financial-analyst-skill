"""Тесты наличия блока ``explanation`` во всех ключевых метриках.

Каждая ключевая метрика (par_30/60/90, nim, revenue, margin, contribution,
cac, arpu, ltv_gross/net, ltv_cac, payback, воронка) должна возвращать
``explanations`` с формулой, числителем/знаменателем, исходными таблицами
и колонками, ссылкой на контракт.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from finanalyst.metrics import (
    finance_summary,
    funnel_summary,
    portfolio_summary,
    unit_economics,
)

SAMPLE_DIR = Path(
    "/home/anony/Documents/Личное/Проект приложения для аналитика/"
    "financial-analyst-skill/skills/financial-analyst/assets/sample"
)


def _load(name: str) -> pd.DataFrame:
    return pd.read_csv(SAMPLE_DIR / f"{name}.csv", encoding="utf-8-sig")


class TestPortfolioExplanations:
    def test_par_explanations_present(self):
        portfolio = _load("portfolio")
        clients = _load("clients")
        products = _load("products")
        result = portfolio_summary(portfolio, products, clients)
        totals = result["totals"]
        expl = totals["explanations"]
        for key in ("par30", "par60", "par90"):
            assert key in expl, f"нет explanation для {key}"
            e = expl[key]
            assert e["formula"], f"пустая формула у {key}"
            assert e["numerator"] is not None, f"нет числителя у {key}"
            assert e["denominator"] is not None, f"нет знаменателя у {key}"
            assert "portfolio" in e["source_tables"], f"нет таблицы portfolio у {key}"
            assert "balance" in e["source_columns"], f"нет колонки balance у {key}"
            assert "contract" in e and e["contract"], f"нет контракта у {key}"


class TestFinanceExplanations:
    def test_finance_explanations_present(self):
        finance = _load("finance")
        portfolio = _load("portfolio")
        products = _load("products")
        result = finance_summary(finance, portfolio, products)
        totals = result["totals"]
        expl = totals["explanations"]
        for key in ("revenue", "margin_pct", "contribution", "nim"):
            assert key in expl, f"нет explanation для {key}"
            e = expl[key]
            assert e["formula"], f"пустая формула у {key}"
            assert e["source_tables"], f"нет source_tables у {key}"
            assert e["source_columns"], f"нет source_columns у {key}"
            assert "finance" in e["source_tables"], f"нет таблицы finance у {key}"
            assert e["contract"], f"нет контракта у {key}"


class TestUnitEconomicsExplanations:
    def test_unit_economics_explanations_present(self):
        finance = _load("finance")
        clients = _load("clients")
        portfolio = _load("portfolio")
        result = unit_economics(finance, clients, portfolio)
        expl = result["explanations"]
        for key in ("cac", "arpu", "ltv_gross", "ltv_net", "ltv_cac", "payback_months"):
            assert key in expl, f"нет explanation для {key}"
            e = expl[key]
            assert e["formula"], f"пустая формула у {key}"
            assert e["source_tables"], f"нет source_tables у {key}"
            assert e["source_columns"], f"нет source_columns у {key}"
            assert e["contract"], f"нет контракта у {key}"

    def test_ltv_cac_explanation_has_numerator_denominator(self):
        finance = _load("finance")
        clients = _load("clients")
        portfolio = _load("portfolio")
        result = unit_economics(finance, clients, portfolio)
        e = result["explanations"]["ltv_cac"]
        assert e["numerator"] is not None, "ltv_cac: нет числителя"
        assert e["denominator"] is not None, "ltv_cac: нет знаменателя"


class TestFunnelExplanations:
    def test_funnel_explanations_present(self):
        events = _load("funnel_events")
        result = funnel_summary(events)
        expl = result["explanations"]
        assert "funnel_conversion" in expl, "нет explanation для воронки"
        e = expl["funnel_conversion"]
        assert e["formula"], "пустая формула воронки"
        assert e["numerator"] is not None, "воронка: нет числителя"
        assert e["denominator"] is not None, "воронка: нет знаменателя"
        assert "funnel_events" in e["source_tables"], "воронка: нет таблицы funnel_events"
        assert e["contract"], "воронка: нет контракта"

    def test_funnel_biggest_loss_explanation(self):
        events = _load("funnel_events")
        result = funnel_summary(events)
        expl = result["explanations"]
        assert "biggest_loss" in expl, "нет explanation для biggest_loss"
        e = expl["biggest_loss"]
        assert e["formula"], "пустая формула biggest_loss"
