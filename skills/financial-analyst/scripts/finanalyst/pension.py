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


def tracking_error(returns: pd.Series, benchmark_returns: pd.Series,
                   periods_per_year: int = 12) -> dict:
    """Tracking error: волатильность превышения доходности над бенчмарком.

    ``returns`` и ``benchmark_returns`` выравниваются по индексу; сравниваются
    только периоды, где есть оба значения. Метрика аннуализируется так же, как
    Шарп, — по числу периодов в году.
    """
    unavailable = {"name": "tracking_error", "available": False, "value": None,
                   "formatted_value": "—"}
    port = pd.to_numeric(pd.Series(returns), errors="coerce")
    bench = pd.to_numeric(pd.Series(benchmark_returns), errors="coerce")
    active = (port - bench).dropna()
    if len(active) < 2:
        return {**unavailable,
                "assumption": "Нужно минимум два периода с доходностью портфеля и бенчмарка."}

    std = float(active.std())
    if np.isnan(std):
        return {**unavailable, "assumption": "Превышение над бенчмарком не определено."}

    value = float(std * np.sqrt(periods_per_year))
    return {
        "name": "tracking_error",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.2%}",
        "explanation": {
            "formula": "std(portfolio_return - benchmark_return) * sqrt(periods_per_year)",
            "periods": int(len(active)),
            "mean_active_return": float(active.mean()),
        },
    }


def volatility(returns: pd.Series, periods_per_year: int = 12) -> dict:
    """Волатильность доходности портфеля, аннуализированная по числу периодов."""
    unavailable = {"name": "volatility", "available": False, "value": None,
                   "formatted_value": "—"}
    series = pd.to_numeric(pd.Series(returns), errors="coerce").dropna()
    if len(series) < 2:
        return {**unavailable, "assumption": "Нужно минимум два периода доходности."}

    std = float(series.std())
    if np.isnan(std):
        return {**unavailable, "assumption": "Доходность не определена."}

    value = float(std * np.sqrt(periods_per_year))
    return {
        "name": "volatility",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.2%}",
        "explanation": {
            "formula": "std(period_return) * sqrt(periods_per_year)",
            "periods": int(len(series)),
        },
    }


def allocation_drift(pension: pd.DataFrame | None, period_col: str = "period",
                     class_col: str = "asset_class",
                     value_col: str = "market_value") -> dict:
    """Дрейф структуры портфеля: изменение долей классов активов от первого периода.

    Значение метрики — максимальное изменение доли (в процентных пунктах от
    портфеля). Дополнительно считается оборот: половина суммы модулей изменений
    всех классов, — он показывает, какую часть портфеля пришлось переложить.
    Целевых весов схема не содержит, поэтому эталон — фактическая структура
    первого периода.
    """
    unavailable = {"name": "allocation_drift", "available": False, "value": None,
                   "formatted_value": "—"}
    if pension is None or pension.empty:
        return {**unavailable, "assumption": "Нет таблицы pension_portfolio."}
    for column in (period_col, class_col, value_col):
        if column not in pension.columns:
            return {**unavailable,
                    "assumption": f"Нет колонки {column} — дрейф структуры не считается."}

    frame = pension[[period_col, class_col, value_col]].copy()
    frame[value_col] = pd.to_numeric(frame[value_col], errors="coerce")
    frame = frame.dropna(subset=[period_col, class_col, value_col])
    periods = sorted(frame[period_col].astype(str).unique())
    if len(periods) < 2:
        return {**unavailable, "assumption": "Нужно минимум два периода."}

    first, last = periods[0], periods[-1]
    shares = {}
    for label in (first, last):
        part = frame[frame[period_col].astype(str) == label]
        total = float(part[value_col].sum())
        if not total:
            return {**unavailable,
                    "assumption": f"Нулевая стоимость портфеля в периоде {label}."}
        grouped = part.groupby(class_col)[value_col].sum() / total
        shares[label] = grouped

    changes = (shares[last] - shares[first]).fillna(shares[last]).sort_values()
    if changes.empty:
        return {**unavailable, "assumption": "Классы активов не выделены."}

    biggest = changes.abs().idxmax()
    value = float(changes[biggest])
    turnover = float(changes.abs().sum() / 2)
    return {
        "name": "allocation_drift",
        "available": True,
        "value": abs(value),
        "formatted_value": f"{abs(value):.1%}",
        "explanation": {
            "formula": "max |share(period_last) - share(period_first)| по классам активов",
            "periods": [first, last],
            "biggest_change_class": str(biggest),
            "biggest_change": value,
            "turnover_share": turnover,
            "changes": {str(k): float(v) for k, v in changes.items()},
        },
    }
