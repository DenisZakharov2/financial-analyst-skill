"""Раздел «Портфель»: сводка по типам продуктов и график."""

from __future__ import annotations

from ...metrics import portfolio_summary
from ...visuals import chart_portfolio
from ..pipeline import _Pipeline
from ..utils import _safe_chart, headline_row, records


def _stage_portfolio(p: _Pipeline) -> None:
    """Раздел «Портфель»: сводка по типам продуктов и график."""
    portfolio = p.tables.get("portfolio")
    if portfolio is None or "balance" not in portfolio.columns:
        return
    result = portfolio_summary(portfolio, p.tables.get("products"), p.tables.get("clients"))
    frame = result["rows"]
    p.sections.append(("Портфель по типам продуктов", frame, ""))
    p.metrics_payload["sections"]["portfolio"] = {
        "totals": result["totals"], "rows": records(frame),
    }
    total_balance = result["totals"]["total_balance"]
    p.headline.append(headline_row("Остаток по портфелю", total_balance / 1e6, "млн руб.",
                                 "portfolio.balance", digits=1))
    p.headline.append(headline_row("Счетов в портфеле", result["totals"]["accounts"], "шт.",
                                 "portfolio.account_id", digits=0))
    if result["totals"].get("par30_pct") is not None:
        p.headline.append(headline_row("PAR 30", result["totals"]["par30_pct"], "%",
                                     "portfolio.dpd"))
    _safe_chart(p, "Портфель по типам продуктов", "Ошибка построения графика портфеля",
                lambda: chart_portfolio(frame, p.charts_dir / "portfolio.png", p.chart_formats))
