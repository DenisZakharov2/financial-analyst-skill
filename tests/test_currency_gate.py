"""Тесты для валютного гейта (H2, 2.5): смешение валют — блокирующая ошибка."""

from __future__ import annotations

import pandas as pd
from finanalyst.core import validate_inputs


def test_single_currency_passes():
    """Одна валюта во всех таблицах — валидация проходит."""
    portfolio = pd.DataFrame({
        "account_id": ["A1", "A2"],
        "client_id": ["C1", "C2"],
        "balance": [100.0, 200.0],
        "dpd": [0, 15],
        "currency": ["RUB", "RUB"],
    })
    report = validate_inputs({"portfolio": portfolio})
    assert not report.failed, f"Блокирующие ошибки: {[c.check_id for c in report.failed]}"


def test_multiple_currencies_in_portfolio_blocks():
    """Разные валюты в одной таблице portfolio — блокирующая ошибка."""
    portfolio = pd.DataFrame({
        "account_id": ["A1", "A2"],
        "client_id": ["C1", "C2"],
        "balance": [100.0, 200.0],
        "dpd": [0, 15],
        "currency": ["RUB", "USD"],
    })
    report = validate_inputs({"portfolio": portfolio})
    assert any(c.check_id == "portfolio_currency_multiple" for c in report.failed), \
        f"Ожидалась блокирующая ошибка portfolio_currency_multiple, были: {[c.check_id for c in report.failed]}"


def test_multiple_currencies_across_tables_blocks():
    """Разные валюты в разных таблицах — блокирующая ошибка."""
    portfolio = pd.DataFrame({
        "account_id": ["A1"],
        "client_id": ["C1"],
        "balance": [100.0],
        "dpd": [0],
        "currency": ["RUB"],
    })
    finance = pd.DataFrame({
        "period": ["2024-01"],
        "product_code": ["LOAN"],
        "interest_income": [10.0],
        "currency": ["USD"],
    })
    report = validate_inputs({"portfolio": portfolio, "finance": finance})
    assert any(c.check_id == "currency_mismatch" for c in report.failed), \
        f"Ожидалась блокирующая ошибка currency_mismatch, были: {[c.check_id for c in report.failed]}"


def test_no_currency_column_passes():
    """Таблицы без колонки currency не блокируются."""
    portfolio = pd.DataFrame({
        "account_id": ["A1", "A2"],
        "client_id": ["C1", "C2"],
        "balance": [100.0, 200.0],
        "dpd": [0, 15],
    })
    report = validate_inputs({"portfolio": portfolio})
    assert not report.failed, f"Блокирующие ошибки: {[c.check_id for c in report.failed]}"
