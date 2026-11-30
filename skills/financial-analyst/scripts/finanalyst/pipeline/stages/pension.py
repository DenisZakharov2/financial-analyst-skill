from __future__ import annotations

import pandas as pd

from ...pension import portfolio_return, sharpe_ratio
from ..pipeline import _Pipeline
from ..utils import headline_row


def _totals_by_period(pension: pd.DataFrame) -> pd.Series:
    """Суммарная рыночная стоимость по периодам, отсортированная по дате."""
    frame = pension.copy()
    frame["market_value"] = pd.to_numeric(frame["market_value"], errors="coerce")
    grouped = frame.groupby("period", as_index=True)["market_value"].sum()
    return grouped.sort_index()


def _stage_pension(p: _Pipeline) -> None:
    """Метрики НПФ (--pension): доходность портфеля и коэффициент Шарпа."""
    if not getattr(p.args, "pension", False):
        return

    pension = p.tables.get("pension_portfolio")
    if pension is None or pension.empty:
        p.warnings.append("Метрики НПФ пропущены: нет таблицы pension_portfolio.")
        return
    if "market_value" not in pension.columns or "period" not in pension.columns:
        p.warnings.append("Метрики НПФ: нужны колонки market_value и period.")
        return

    totals = _totals_by_period(pension)
    ret = portfolio_return(totals)
    if not ret.get("available"):
        p.warnings.append(f"Метрики НПФ: {ret.get('assumption')}")
        return

    period_returns = totals.pct_change().dropna()
    sharpe = sharpe_ratio(period_returns)

    metrics = {"period_return": ret["value"]}
    explanation = {"period_return": ret["explanation"]}
    if sharpe.get("available"):
        metrics["sharpe_ratio"] = sharpe["value"]
        explanation["sharpe_ratio"] = sharpe["explanation"]

    frame = pd.DataFrame({
        "Метрика": ["Доходность за период, %", "Коэффициент Шарпа"],
        "Значение": [round(ret["value"] * 100, 2),
                     round(sharpe["value"], 2) if sharpe.get("available") else None],
    })
    p.sections.append((
        "Метрики НПФ: доходность портфеля и Шарп",
        frame,
        "Доходность = (конец / начало) − 1; Шарп аннуализирован по месячным доходностям.",
    ))

    p.metrics_payload["sections"]["pension"] = {
        "metrics": metrics,
        "explanations": explanation,
    }

    p.headline.append(headline_row("Доходность портфеля", ret["value"] * 100, "%", "pension", digits=1))
    if sharpe.get("available"):
        p.headline.append(headline_row("Шарп (аннуализ.)", sharpe["value"], "", "pension", digits=2))
