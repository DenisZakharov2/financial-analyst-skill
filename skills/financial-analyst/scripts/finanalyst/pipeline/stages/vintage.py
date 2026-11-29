from __future__ import annotations

from ...migration import vintage_analysis
from ..pipeline import _Pipeline
from ..utils import headline_row, records


def _stage_vintage(p: _Pipeline) -> None:
    """Раздел «Винтажный анализ» (--vintage)."""
    if not getattr(p.args, "vintage", False):
        return

    portfolio = p.tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        p.warnings.append("Винтажный анализ пропущен: нет таблицы portfolio.")
        return

    clients = p.tables.get("clients")
    vintage_df = vintage_analysis(portfolio, clients)

    if vintage_df.empty:
        p.warnings.append("Винтажный анализ: нет данных для расчёта.")
        return

    frame = vintage_df.reset_index()
    p.sections.append((
        "Винтажный анализ: баланс и просрочка по месяцам открытия",
        frame,
        "Баланс и PAR считаются на дату среза портфеля. Активные = баланс > 0 и не закрыты.",
    ))
    p.metrics_payload["sections"]["vintage"] = {
        "rows": records(frame),
        "assumption": "Винтаж = месяц open_date. PAR по dpd на дату среза. Активные счета = balance > 0.",
    }
