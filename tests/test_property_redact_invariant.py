"""Property-based тест: PII-редакция не должна искажать финансовые суммы.

Инvariant: сумма balance после --pii-mode=redact должна равняться сумме до redact.
"""
from __future__ import annotations

import pandas as pd
from finanalyst.pii import sanitize_tables
from hypothesis import given, settings
from hypothesis import strategies as st


@st.composite
def portfolio_with_pii(draw):
    """Портфель с балансом и смешанными ПДн-колонками."""
    n = draw(st.integers(min_value=1, max_value=100))
    rows = []
    for _ in range(n):
        rows.append({
            "account_id": draw(st.text(min_size=1, max_size=10,
                                       alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd")))),
            "client_id": draw(st.text(min_size=1, max_size=10,
                                      alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd")))),
            "balance": draw(st.floats(min_value=0.0, max_value=1_000_000.0,
                                      allow_nan=False, allow_infinity=False)),
            "fio": draw(st.text(min_size=5, max_size=30)),
            "email": draw(st.emails()),
        })
    return pd.DataFrame(rows)


@given(portfolio_with_pii())
@settings(max_examples=50, deadline=None)
def test_redact_preserves_balance_sum(portfolio: pd.DataFrame) -> None:
    """Сумма balance не меняется после redact: ПДн-колонки удаляются, числа нет."""
    tables = {"portfolio": portfolio}
    before = float(portfolio["balance"].sum())
    sanitized, info = sanitize_tables(tables, mode="redact", secret_key="test-key-12345678")
    after = float(sanitized["portfolio"]["balance"].sum())
    assert after == before
    # ПДн-колонки удалены, идентификаторы псевдонимизированы
    assert "fio" not in sanitized["portfolio"].columns
    assert "email" not in sanitized["portfolio"].columns
    assert info["mode"] == "redact"
