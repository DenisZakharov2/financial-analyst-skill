from __future__ import annotations

import pandas as pd

from ...core import period_ym
from ...metrics import funnel_summary
from ...seasonality_tat import funnel_tat, seasonality_summary
from ...visuals import chart_funnel
from ..pipeline import _Pipeline
from ..utils import _safe_chart, headline_row, records


def _stage_funnel(p: _Pipeline) -> None:
    """Раздел «Воронка»: сводка, поэтапный TAT и SLA, сезонность событий."""
    funnel_source = p.tables.get("funnel_events")
    funnel_column = "stage"
    funnel_table_name = "funnel_events"
    if funnel_source is None and p.tables.get("sales") is not None:
        funnel_source = p.tables["sales"]
        funnel_column = "funnel_stage"
        funnel_table_name = "sales"
    if funnel_source is None or funnel_column not in funnel_source.columns:
        return
    funnel = funnel_summary(funnel_source, funnel_column)
    p.sections.append(("Воронка продаж", funnel["rows"], funnel["assumption"]))
    p.assumptions.append(funnel["assumption"])
    p.metrics_payload["sections"]["funnel"] = {
        "rows": records(funnel["rows"]),
        "entities": funnel["entities"],
        "assumption": funnel["assumption"],
    }
    last = funnel["rows"].iloc[-1]
    p.headline.append(headline_row("Сквозная конверсия", last["from_start_pct"], "%",
                                 funnel_table_name))
    p.headline.append(headline_row("Участников воронки", funnel["entities"], funnel["entity"],
                                 funnel_table_name, digits=0))
    funnel_frame = funnel["rows"]
    if "from_start_pct" in funnel_frame.columns and "stage" in funnel_frame.columns:
        funnel_categories = funnel_frame["stage"].astype(str).tolist()[:8]
        funnel_values = funnel_frame["from_start_pct"].astype(float).tolist()[:8]
    else:
        funnel_categories, funnel_values = [], []
    _safe_chart(
        p,
        "Воронка продаж",
        "Ошибка построения графика воронки",
        lambda: chart_funnel(funnel_frame, p.charts_dir / "funnel.png", p.chart_formats),
        spec={
            "type": "column",
            "categories": funnel_categories,
            "series": {"Доля от числа лидов": funnel_values},
            "source": funnel_table_name,
            "show_data_labels": len(funnel_categories) <= 8,
            "number_format": "0.0",
        },
    )

    # --- Поэтапный TAT и SLA ---
    sales_for_tat = p.tables.get("sales") if funnel_table_name == "funnel_events" else None
    tat_result = funnel_tat(funnel_source, sales=sales_for_tat)
    if tat_result.get("available"):
        if not tat_result["by_transition"].empty:
            p.sections.append(("Воронка: поэтапный TAT (дни)", tat_result["by_transition"],
                             tat_result["assumption"]))
            p.metrics_payload["sections"]["funnel_tat"] = {
                "by_transition": records(tat_result["by_transition"]),
                "skipped_transitions": records(tat_result["skipped_transitions"]),
                "skipped_count": tat_result.get("skipped_count", 0),
                "backward_count": tat_result.get("backward_count", 0),
                "by_segment": records(tat_result["by_segment"]),
                "aging_backlog": records(tat_result["aging_backlog"]),
                "survival_curve": records(tat_result["survival_curve"]),
                "reference_date": tat_result["reference_date"],
                "assumption": tat_result["assumption"],
            }
            # Headline: медианный TAT по последнему переходу
            last_trans = tat_result["by_transition"].iloc[-1]
            p.headline.append(headline_row(
                f"TAT {last_trans['transition']} (медиана)", last_trans["median_p50_days"], "дней",
                "funnel_events"
            ))
        if not tat_result.get("skipped_transitions", pd.DataFrame()).empty:
            p.sections.append((
                "Воронка: переходы с пропущенным этапом",
                tat_result["skipped_transitions"],
                "Эти переходы охватывают несколько этапов сразу, поэтому в SLA и TAT "
                "по этапам не входят.",
            ))
        if not tat_result["aging_backlog"].empty:
            p.sections.append(("Воронка: зависший бэклог", tat_result["aging_backlog"], ""))
        if not tat_result["survival_curve"].empty:
            p.sections.append(("Воронка: удержание Каплана-Мейера", tat_result["survival_curve"], ""))

    # --- Сезонность воронки (если есть даты и количества) ---
    date_col = next((c for c in ("event_date", "stage_date", "application_date")
                     if c in funnel_source.columns), None)
    if date_col is not None:
        funnel_ts = funnel_source[[date_col]].copy()
        funnel_periods = []
        for value in funnel_ts[date_col]:
            ym = period_ym(value) if pd.notna(value) else ""
            funnel_periods.append(f"{ym}-01" if ym else "")
        funnel_ts["period"] = funnel_periods
        funnel_ts["events_count"] = 1.0
        season_result = seasonality_summary(funnel_ts, value_col="events_count", period_col="period")
        if season_result.get("available"):
            p.sections.append(("Воронка: сезонные индексы", season_result["seasonal_indices"],
                             season_result["assumption"]))
            p.metrics_payload["sections"]["funnel_seasonality"] = {
                "seasonal_indices": records(season_result["seasonal_indices"]),
                "components": records(season_result["components"]),
                "strength_seasonal": season_result["strength_seasonal"],
                "strength_trend": season_result["strength_trend"],
                "mode_used": season_result["mode_used"],
                "assumption": season_result["assumption"],
            }
