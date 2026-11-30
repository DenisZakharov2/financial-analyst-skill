"""Метрики для страховщиков: Loss Ratio и Combined Ratio.

Данные — опциональная таблица ``insurance_policies`` (см.
``references/data-dictionary.md``). Модуль подключается флагом ``--insurance``
и не влияет на остальной конвейер: без таблицы стадия молча пропускается.
"""

from __future__ import annotations

import pandas as pd


def loss_ratio(policies: pd.DataFrame | None, claims: pd.DataFrame | None = None) -> dict:
    """Loss Ratio = сумма убытков / сумма заработанной премии.

    Убытки берутся из отдельной таблицы ``insurance_claims``, если она есть,
    иначе — из колонки ``claim_amount`` самой таблицы полисов.
    """
    unavailable = {"name": "loss_ratio", "available": False, "value": None,
                   "formatted_value": "—"}
    if policies is None or policies.empty or "premium" not in policies.columns:
        return {**unavailable,
                "assumption": "Нет таблицы insurance_policies или колонки premium."}

    earned = float(pd.to_numeric(policies["premium"], errors="coerce").sum())

    if claims is not None and not claims.empty and "claim_amount" in claims.columns:
        claims_sum = float(pd.to_numeric(claims["claim_amount"], errors="coerce").sum())
        source_tables = ["insurance_policies", "insurance_claims"]
    elif "claim_amount" in policies.columns:
        claims_sum = float(pd.to_numeric(policies["claim_amount"], errors="coerce").sum())
        source_tables = ["insurance_policies"]
    else:
        return {**unavailable,
                "assumption": "Нет колонки claim_amount — сумма убытков неизвестна."}

    if not earned:
        return {**unavailable, "assumption": "Нулевая премия — Loss Ratio не определён."}

    value = claims_sum / earned
    return {
        "name": "loss_ratio",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.1%}",
        "explanation": {
            "formula": "sum(claim_amount) / sum(premium)",
            "numerator": claims_sum,
            "denominator": earned,
            "source_tables": source_tables,
        },
    }


def combined_ratio(loss_ratio_value: float | None, expense_ratio: float | None) -> dict:
    """Combined Ratio = Loss Ratio + Expense Ratio. Меньше 100 % — прибыль."""
    unavailable = {"name": "combined_ratio", "available": False, "value": None,
                   "formatted_value": "—",
                   "explanation": {"formula": "loss_ratio + expense_ratio"}}
    if loss_ratio_value is None or expense_ratio is None:
        return {**unavailable, "assumption": "Нет Loss Ratio или Expense Ratio."}

    value = float(loss_ratio_value + expense_ratio)
    return {
        "name": "combined_ratio",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.1%}",
        "explanation": {
            "formula": "loss_ratio + expense_ratio",
            "components": {"loss_ratio": float(loss_ratio_value),
                           "expense_ratio": float(expense_ratio)},
        },
    }
