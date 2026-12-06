from __future__ import annotations

import pandas as pd

from ...adapters import cbr_survey
from ...core import period_labels
from ...drivers import macro_lead_lag
from ...metrics import MetricError, macro_anomalies, macro_dynamics
from ...visuals import build_dashboard, chart_anomalies, chart_correlation, chart_forecast, chart_series
from ..pipeline import _Pipeline
from ..utils import (
    _correlations,
    _pick_industry,
    _safe_chart,
    _series,
    headline_row,
    records,
    short,
)
from .finance import _run_forecast


def _stage_macro(p: _Pipeline) -> None:
    """Раздел «Макро»: динамика показателя, аномалии, прогноз, корреляции, драйверы."""
    survey = p.tables.get("macro_survey")
    if survey is not None and not survey.empty:
        missing = sorted({"period_start", "industry", "indicator", "value"} - set(survey.columns))
        if missing:
            p.warnings.append(f"macro_survey: нет колонок {', '.join(missing)} — рыночный раздел пропущен.")
            survey = None
    if survey is None or survey.empty:
        return
    indicator = p.args.indicator or cbr_survey.choose_indicator(survey)
    available = sorted(str(value) for value in survey["indicator"].dropna().unique())
    if indicator not in available:
        raise MetricError(
            "Показатель %r не найден в macro_survey. Доступны: %s"
            % (indicator, ", ".join(available[:10]) or "нет")
        )
    industry = _pick_industry(survey, indicator)
    series = _series(survey, indicator, industry)
    # period_start может быть датой или текстом: .dt на тексте падает.
    # Применяем macro_dynamics для расчёта change_pct и yoy_pct
    series = macro_dynamics(series, value_col="value")
    dynamics_view = series.tail(36).assign(
        period_start=lambda d: period_labels(d["period_start"]))
    cols = [c for c in ("period_start", "value", "change_pct", "yoy_pct") if c in dynamics_view.columns]
    p.sections.append(("Макро: динамика показателя", dynamics_view[cols],
                     f"Показатель: {indicator}. Отрасль: {industry}."))
    anomalies = macro_anomalies(series, value_col="value", group_cols=())
    if not anomalies.empty:
        view = anomalies.assign(period_start=lambda d: period_labels(d["period_start"]))
        p.sections.append(("Макро: аномалии", view[["period_start", "value", "_z"]].rename(
            columns={"period_start": "Период", "value": "Значение", "_z": "Z-score"}), ""))
    p.metrics_payload["sections"]["macro"] = {
        "indicator": indicator,
        "industry": industry,
        "points": int(len(series)),
        "anomalies": records(anomalies),
    }
    p.headline.append(headline_row(f"{short(indicator)} (последнее)", series["value"].iloc[-1],
                                 "п.", f"macro_survey, {industry}"))
    macro_categories = series["period_start"].astype(str).tolist()[:8]
    macro_values = series["value"].astype(float).tolist()[:8]
    _safe_chart(
        p,
        "Динамика по отрасли",
        "Ошибка построения графика макро-динамики",
        lambda: chart_series(series, "value", "period_start", p.charts_dir / "macro.png",
                             label=industry, chart_formats=p.chart_formats),
        spec={
            "type": "line",
            "categories": macro_categories,
            "series": {indicator: macro_values},
            "source": "macro_survey",
            "show_data_labels": False,
        },
    )
    if not anomalies.empty:
        _safe_chart(p, "Аномалии по отрасли", "Ошибка построения графика аномалий",
                    lambda: chart_anomalies(anomalies, p.charts_dir / "anomalies.png", label=industry, chart_formats=p.chart_formats))

    forecast = _run_forecast(series, p.args)
    p.metrics_payload["sections"]["forecast"] = forecast
    if forecast.get("available"):
        p.assumptions.append(forecast["assumption"])
        frame = pd.DataFrame({
            "Период": [period[:7] if period.endswith("-01") else period
                       for period in forecast["periods"]],
            **{name: values for name, values in forecast["scenarios"].items()},
        })
        model_note = ""
        if forecast.get("method_used"):
            model_note = (f"Модель: {forecast['method_used']}; "
                          f"MAE: {forecast['mae']}; "
                          f"sMAPE: {forecast.get('smape_pct')} %; "
                          f"MASE: {forecast.get('mase')}")
        else:
            model_note = (f"MAE: {forecast['mae']}; "
                          f"MAPE: {forecast['mape_pct'] if forecast['mape_pct'] is not None else '— (все факты в бэктесте = 0)'} %")
        p.sections.append(("Прогноз: значения", frame, model_note))
        _safe_chart(
            p,
            "Прогноз по сценариям",
            "Ошибка построения графика прогноза",
            lambda: chart_forecast(forecast, p.charts_dir / "forecast.png", chart_formats=p.chart_formats),
            spec={
                "type": "line",
                "categories": forecast.get("periods", []),
                "series": {name: values for name, values in forecast.get("scenarios", {}).items()},
                "source": "finance",
                "show_data_labels": False,
            },
        )

    # Корреляции показателей внутри отрасли: перестановочный p-value не даёт
    # принять случайную связь за вывод, число проверенных пар фиксируется.
    correlation = _correlations(survey, industry)
    if not correlation["pairs"].empty:
        note = "Корреляция не означает причинность: это связь, а не механизм."
        p.sections.append(("Макро: корреляции показателей", correlation["pairs"], note))
        p.assumptions.append(
            f"{note} Проверено пар: {correlation['tested']}; "
            f"показаны {len(correlation['pairs'])} с наибольшим |r|; "
            "в матрицу вошло не более 8 показателей по покрытию."
        )
        p.metrics_payload["sections"]["correlations"] = {
            "industry": industry,
            "tested": int(correlation["tested"]),
            "pairs": records(correlation["pairs"]),
        }
        _safe_chart(p, "Корреляционная матрица", "Ошибка построения графика корреляций",
                    lambda: chart_correlation(correlation["matrix"], p.charts_dir / "correlation.png", chart_formats=p.chart_formats))

    if "html" in p.formats:
        build_dashboard(survey, indicator, p.out_dir / "dashboard.html",
                        title=f"Дашборд: {indicator}",
                        generated_at=p.metrics_payload.get("meta", {}).get("generated_at"))

    # --- Лаговые связи макропоказателей (--drivers) ---
    if getattr(p.args, "drivers", False):
        industry_frame = survey[survey["industry"] == industry]
        lead_lag = macro_lead_lag(
            industry_frame,
            period_col="period" if "period" in industry_frame.columns else "period_start",
            max_lag=getattr(p.args, "drivers_max_lag", 3),
        )
        if lead_lag.get("available"):
            p.sections.append(("Макро: опережающие связи (Грейнджер)", lead_lag["links"],
                             lead_lag["assumption"]))
            p.assumptions.append(lead_lag["assumption"])
            p.metrics_payload["sections"]["macro_lead_lag"] = {
                "links": records(lead_lag["links"]),
                "max_lag_used": lead_lag["max_lag_used"],
                "periods_analyzed": lead_lag["periods_analyzed"],
                "significant_count": lead_lag["significant_count"],
                "assumption": lead_lag["assumption"],
            }
            p.headline.append(headline_row(
                "Значимых лаговых связей (FDR < 0.05)", lead_lag["significant_count"], "шт.",
                "macro_survey"))
        else:
            p.warnings.append(f"Лаговая причинность не рассчитана: {lead_lag.get('assumption', '')}")
