from __future__ import annotations

import pandas as pd

from ...pension import allocation_drift, portfolio_return, sharpe_ratio, tracking_error, volatility
from ..pipeline import _Pipeline
from ..utils import headline_row


def _totals_by_period(pension: pd.DataFrame) -> pd.Series:
    """Суммарная рыночная стоимость по периодам, отсортированная по дате."""
    frame = pension.copy()
    frame["market_value"] = pd.to_numeric(frame["market_value"], errors="coerce")
    grouped = frame.groupby("period", as_index=True)["market_value"].sum()
    return grouped.sort_index()


def _benchmark_by_period(pension: pd.DataFrame) -> pd.Series:
    """Доходность бенчмарка по периодам (средняя, если строк несколько)."""
    frame = pension[["period", "benchmark_return"]].copy()
    frame["benchmark_return"] = pd.to_numeric(frame["benchmark_return"], errors="coerce")
    grouped = frame.groupby("period", as_index=True)["benchmark_return"].mean()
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

    # Tracking error и дрейф структуры — метрики НПФ из плана 3.1 (P1, дельта к плану)
    vol = volatility(period_returns)
    tracking = None
    if "benchmark_return" in pension.columns:
        bench = _benchmark_by_period(pension)
        tracking = tracking_error(period_returns, bench.reindex(period_returns.index))
    else:
        p.warnings.append("Tracking error пропущен: нет колонки benchmark_return.")

    drift = allocation_drift(pension)

    metrics = {"holding_period_return": ret["value"]}
    explanation = {"holding_period_return": ret["explanation"]}
    if sharpe.get("available"):
        metrics["sharpe_ratio"] = sharpe["value"]
        explanation["sharpe_ratio"] = sharpe["explanation"]
    if vol.get("available"):
        metrics["volatility"] = vol["value"]
        explanation["volatility"] = vol["explanation"]
    if tracking is not None and tracking.get("available"):
        metrics["tracking_error"] = tracking["value"]
        explanation["tracking_error"] = tracking["explanation"]
    else:
        p.warnings.append(
            "Tracking error не посчитан: "
            f"{(tracking or {}).get('assumption', 'нет доходности бенчмарка по периодам.')}"
        )
    if drift.get("available"):
        metrics["allocation_drift"] = drift["value"]
        explanation["allocation_drift"] = drift["explanation"]
    else:
        p.warnings.append(f"Дрейф структуры пропущен: {drift.get('assumption')}")

    frame = pd.DataFrame({
        "Метрика": ["Доходность за период, %", "Коэффициент Шарпа", "Tracking error, %",
                    "Дрейф структуры, п.п."],
        "Значение": [round(ret["value"] * 100, 2),
                     round(sharpe["value"], 2) if sharpe.get("available") else None,
                     round(tracking["value"] * 100, 2) if tracking and tracking.get("available") else None,
                     round(drift["value"] * 100, 2) if drift.get("available") else None],
    })
    p.sections.append((
        "Метрики НПФ: доходность портфеля, Шарп, tracking error и дрейф структуры",
        frame,
        "Доходность = (конец / начало) − 1; Шарп и tracking error аннуализированы по "
        "месячным доходностям; дрейф структуры = максимальное изменение доли класса "
        "активов относительно первого периода.",
    ))

    p.metrics_payload["sections"]["pension"] = {
        "metrics": metrics,
        "explanations": explanation,
    }

    p.headline.append(headline_row("Держательная доходность", ret["value"] * 100, "%", "pension", digits=1))
    if sharpe.get("available"):
        p.headline.append(headline_row("Шарп (аннуализ.)", sharpe["value"], "", "pension", digits=2))
    if tracking is not None and tracking.get("available"):
        p.headline.append(headline_row("Tracking error", tracking["value"] * 100, "%", "pension", digits=2))
    if drift.get("available"):
        p.headline.append(headline_row("Дрейф структуры", drift["value"] * 100, "п.п.", "pension", digits=2))
