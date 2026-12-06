"""Раздел «Портфель»: сводка по типам продуктов и график."""

from __future__ import annotations

from ...metrics import portfolio_summary
from ...registry import MetricResult
from ...units import format_value
from ...visuals import chart_portfolio
from ..pipeline import _Pipeline
from ..utils import _safe_chart, headline_row, records


def _wrap_metric(
    metric_id: str,
    value: float | None,
    explanation: dict | None,
    unit: str = "ratio",
    currency: str | None = None,
    warnings: list[str] | None = None,
) -> dict:
    if value is None or (isinstance(value, float) and value != value):
        status = "insufficient_data"
        formatted = None
    else:
        status = "ok"
        formatted = format_value(float(value), unit, currency)
    return MetricResult(
        metric_id=metric_id,
        value=float(value) if value is not None else None,
        formatted=formatted,
        unit=unit,
        status=status,
        explanation=explanation or {"formula": "", "scale": 1.0},
        warnings=warnings or [],
    ).to_dict()


def _stage_portfolio(p: _Pipeline) -> None:
    """Раздел «Портфель»: сводка по типам продуктов и график."""
    portfolio = p.tables.get("portfolio")
    if portfolio is None or "balance" not in portfolio.columns:
        return
    result = portfolio_summary(portfolio, p.tables.get("products"), p.tables.get("clients"))
    frame = result["rows"]
    p.sections.append(("Портфель по типам продуктов", frame, ""))
    totals = result["totals"]
    explanations = totals.get("explanations", {})

    metrics: list[dict] = []
    for metric_id in ("par_30", "par_60", "par_90"):
        key = f"par{metric_id.split('_')[1]}_pct"
        val = totals.get(key)
        expl = explanations.get(metric_id.split("_")[1])
        metrics.append(
            _wrap_metric(metric_id, val, expl, unit="ratio")
        )

    p.metrics_payload["sections"]["portfolio"] = {
        "totals": totals,
        "metrics": metrics,
        "rows": records(frame),
    }
    total_balance = totals.get("total_balance")
    p.headline.append(headline_row("Остаток по портфелю", total_balance / 1e6 if total_balance else None, "млн руб.",
                                 "portfolio.balance", digits=1))
    p.headline.append(headline_row("Счетов в портфеле", totals.get("accounts"), "шт.",
                                 "portfolio.account_id", digits=0))
    if totals.get("par30_pct") is not None:
        p.headline.append(headline_row("PAR 30", totals["par30_pct"], "%",
                                     "portfolio.dpd"))
    frame_for_chart = frame.dropna(subset=["product_type", "total_balance"]).sort_values("total_balance", ascending=False)
    categories = frame_for_chart["product_type"].astype(str).tolist()[:8]
    values = (frame_for_chart["total_balance"].astype(float) / 1e6).tolist()
    _safe_chart(
        p,
        "Портфель по типам продуктов",
        "Ошибка построения графика портфеля",
        lambda: chart_portfolio(frame, p.charts_dir / "portfolio.png", p.chart_formats),
        spec={
            "type": "bar",
            "categories": categories,
            "series": {"Остаток, млн руб.": values},
            "source": "portfolio",
            "show_data_labels": len(categories) <= 8,
            "number_format": "0.0",
        },
    )
