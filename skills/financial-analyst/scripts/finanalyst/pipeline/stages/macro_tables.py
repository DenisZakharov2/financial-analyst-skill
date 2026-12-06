from __future__ import annotations

from ...core import normalize_periods, period_labels
from ...metrics import macro_anomalies, macro_dynamics, macro_structure
from ...visuals import chart_series
from ..pipeline import _Pipeline
from ..utils import _safe_chart, headline_row, records


def _stage_macro_tables(p: _Pipeline) -> None:
    """Раздел «Рыночные таблицы» (macro_*): структура, динамика, аномалии, графики."""
    macro_specs = {
        "macro_deposits": ("value_mln_rub", "category", "Вклады и депозиты"),
        "macro_loans": ("value_mln_rub", "category", "Кредитный портфель"),
        "macro_profit": ("profit_total_mln_rub", None, "Прибыль организаций"),
        "macro_securities": ("value_mln_rub", "instrument_type", "Ценные бумаги"),
    }
    for key, (value_col, group_col, title) in macro_specs.items():
        table = p.tables.get(key)
        if table is None or value_col not in table.columns:
            continue
        table = normalize_periods(table).dropna(subset=["period_start"])
        if table.empty:
            continue
        if group_col and group_col in table.columns:
            structure = macro_structure(table, value_col, group_col)
            p.sections.append((f"{title}: структура", structure, f"Источник: {key}"))
        totals = table.groupby("period_start", as_index=False)[value_col].sum()
        dynamics = macro_dynamics(totals, value_col=value_col)
        view = dynamics.tail(36).assign(
            period_start=lambda d: period_labels(d["period_start"]))
        cols = [c for c in ("period_start", value_col, "change_pct", "yoy_pct") if c in view.columns]
        p.sections.append((f"{title}: динамика", view[cols], ""))
        anomalies = macro_anomalies(table, value_col=value_col,
                                    group_cols=(group_col,) if group_col else ())
        if not anomalies.empty:
            view_a = anomalies.assign(
                period_start=lambda d: period_labels(d["period_start"]))
            columns = [c for c in ("period_start", group_col, value_col, "_z") if c and c in view_a.columns]
            p.sections.append((f"{title}: аномалии", view_a[columns], ""))
        _safe_chart(
            p,
            f"{title}: динамика",
            f"Ошибка построения графика {title}",
            lambda key=key, totals=totals, value_col=value_col, title=title:
            chart_series(totals, value_col, "period_start",
                         p.charts_dir / f"{key}.png", title=f"{title}: динамика", chart_formats=p.chart_formats),
            spec={
                "type": "line",
                "categories": totals["period_start"].astype(str).tolist()[:8],
                "series": {title: totals[value_col].astype(float).tolist()[:8]},
                "source": "macro_survey",
                "show_data_labels": False,
            },
        )
        p.headline.append(headline_row(f"{title} (последнее)", totals[value_col].iloc[-1],
                                     "млн руб.", key))
        p.metrics_payload["sections"][key] = {
            "rows": records(view), "anomalies": records(anomalies),
        }

