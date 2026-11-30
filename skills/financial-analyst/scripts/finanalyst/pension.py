"""Метрики НПФ и инвестиционных портфелей: доходность и Sharpe.

Данные — опциональная таблица ``pension_portfolio`` (см.
``references/data-dictionary.md``). Модуль подключается флагом ``--pension``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def portfolio_return(values: pd.Series) -> dict:
    """Простая доходность за период: (значение в конце / значение в начале) − 1."""
    unavailable = {"name": "period_return", "available": False, "value": None,
                   "formatted_value": "—"}
    clean = pd.to_numeric(pd.Series(values), errors="coerce").dropna()
    if len(clean) < 2:
        return {**unavailable, "assumption": "Нужно минимум два периода."}

    start, end = float(clean.iloc[0]), float(clean.iloc[-1])
    if start == 0:
        return {**unavailable, "assumption": "Начальное значение равно нулю."}

    ret = end / start - 1
    return {
        "name": "period_return",
        "available": True,
        "value": ret,
        "formatted_value": f"{ret:.2%}",
        "explanation": {
            "formula": "(end_value / start_value) - 1",
            "start": start,
            "end": end,
        },
    }


def sharpe_ratio(returns: pd.Series, risk_free: float = 0.0,
                 periods_per_year: int = 12) -> dict:
    """Коэффициент Шарпа по периодическим доходностям, аннуализированный.

    ``risk_free`` — годовая безрисковая ставка, приводится к периоду.
    """
    unavailable = {"name": "sharpe_ratio", "available": False, "value": None,
                   "formatted_value": "—"}
    clean = pd.to_numeric(pd.Series(returns), errors="coerce").dropna()
    if len(clean) < 2:
        return {**unavailable, "assumption": "Нужно минимум две доходности."}

    excess = clean - risk_free / periods_per_year
    std = float(excess.std())
    if not std or np.isnan(std):
        return {**unavailable, "assumption": "Нулевая волатильность избыточной доходности."}

    sharpe = float(excess.mean() / std * np.sqrt(periods_per_year))
    return {
        "name": "sharpe_ratio",
        "available": True,
        "value": sharpe,
        "formatted_value": f"{sharpe:.2f}",
        "explanation": {
            "formula": "mean(excess_return) / std(excess_return) * sqrt(periods_per_year)",
            "risk_free_annual": risk_free,
        },
    }
