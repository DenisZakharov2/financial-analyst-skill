"""Раздел «Финансы»: показатели, юнит-экономика, сезонность и прогноз выручки."""

from __future__ import annotations

import pandas as pd

from ...metrics import finance_summary, unit_economics
from ...reporting import fmt_num
from ...seasonality_tat import seasonality_summary
from ..pipeline import _Pipeline
from ..utils import headline_row, records


def _run_forecast(revenue_series: pd.DataFrame, args) -> dict:
    """Прогноз по ряду: legacy (линейный тренд) или каскад моделей с бэктестом."""
    from ...forecast import forecast_advanced
    try:
        return forecast_advanced(
            revenue_series,
            value_col="value",
            period_col="period_start",
            horizon=getattr(args, "forecast_h", 4),
            band=getattr(args, "band", 1.0),
            method=getattr(args, "forecast_model", "legacy"),
            forecast_seasonality=getattr(args, "forecast_seasonality", "auto"),
            forecast_intervals=getattr(args, "forecast_intervals", True),
            fast_forecast=getattr(args, "fast_forecast", False),
        )
    except Exception as e:  # noqa: BLE001
        return {"available": False, "assumption": f"Прогноз не рассчитан: {e}"}


def _stage_finance(p: _Pipeline) -> None:
    """Раздел «Финансы»: показатели, юнит-экономика, сезонность и прогноз выручки."""
    finance = p.tables.get("finance")
    if finance is None or finance.empty:
        return
    portfolio = p.tables.get("portfolio")
    clients = p.tables.get("clients")
    fin = finance_summary(finance, portfolio, p.tables.get("products"))
    p.sections.append(("Финансовые показатели", fin["rows"], "Выручка = проценты + комиссии + премии; "
                                                    "прямые расходы = фондирование + резервы."))
    totals = fin["totals"]
    p.metrics_payload["sections"]["finance"] = {"totals": totals, "rows": records(fin["rows"])}
    p.headline.append(headline_row("Выручка", totals["revenue"] / 1e6, "млн руб.", "finance",
                                 digits=1))
    if totals.get("margin_pct") is not None:
        p.headline.append(headline_row("Валовая маржа", totals["margin_pct"], "%", "finance"))
    unit = unit_economics(finance, clients, portfolio, p.tables.get("sales"),
                          lifetime_months=p.args.lifetime_months)
    p.unit = unit
    p.assumptions.extend(unit["assumptions"])
    unit_frame = pd.DataFrame([
        {"Показатель": "Выручка", "Значение": fmt_num(unit["revenue"] / 1e6, 2), "Ед.": "млн руб."},
        {"Показатель": "Активные клиенты", "Значение": fmt_num(unit["active_clients"], 0), "Ед.": "чел."},
        {"Показатель": "Новые клиенты за период", "Значение": fmt_num(unit["new_clients"], 0),
         "Ед.": "чел."},
        {"Показатель": "ARPU (в месяц)", "Значение": fmt_num(unit["arpu"], 2), "Ед.": "руб./клиент"},
        {"Показатель": "CAC", "Значение": fmt_num(unit["cac"], 2), "Ед.": "руб./клиент"},
        {"Показатель": "LTV (gross)", "Значение": fmt_num(unit["ltv_gross"], 2), "Ед.": "руб."},
        {"Показатель": "LTV / CAC", "Значение": fmt_num(unit["ltv_cac"], 2), "Ед.": "x"},
        {"Показатель": "Окупаемость CAC", "Значение": fmt_num(unit["payback_months"], 1), "Ед.": "мес."},
    ])
    p.sections.append(("Юнит-экономика", unit_frame,
                     f"Срок жизни клиента: {unit['lifetime_months']:.0f} мес."))
    p.metrics_payload["sections"]["unit_economics"] = unit
    if unit["ltv_cac"] is not None:
        client_src = unit.get("client_source", "нет данных")
        ltv_source = f"finance, {client_src.split('.')[0]}" if "." in client_src else "finance, portfolio"
        p.headline.append(headline_row("LTV / CAC", unit["ltv_cac"], "x", ltv_source))

    # --- Сезонность финансов ---
    if "period" in fin["rows"].columns:
        fin_periods = fin["rows"][["period", "revenue"]].copy()
        fin_periods = fin_periods.dropna(subset=["period"])
        if not fin_periods.empty:
            season_result = seasonality_summary(fin_periods, value_col="revenue", period_col="period")
            if season_result.get("available"):
                p.sections.append(("Финансы: сезонные индексы", season_result["seasonal_indices"],
                                 season_result["assumption"]))
                p.metrics_payload["sections"]["finance_seasonality"] = {
                    "seasonal_indices": records(season_result["seasonal_indices"]),
                    "components": records(season_result["components"]),
                    "strength_seasonal": season_result["strength_seasonal"],
                    "strength_trend": season_result["strength_trend"],
                    "mode_used": season_result["mode_used"],
                    "assumption": season_result["assumption"],
                }

    # --- Прогноз выручки: только при явно выбранной модели ---
    if getattr(p.args, "forecast_model", "legacy") != "legacy" and "period" in fin["rows"].columns:
        revenue_series = (fin["rows"].groupby("period", as_index=False)["revenue"].sum()
                          .rename(columns={"period": "period_start", "revenue": "value"})
                          .sort_values("period_start"))
        revenue_forecast = _run_forecast(revenue_series, p.args)
        if revenue_forecast.get("available"):
            frame = pd.DataFrame({
                "Период": [period[:7] if period.endswith("-01") else period
                           for period in revenue_forecast["periods"]],
                **{name: values for name, values in revenue_forecast["scenarios"].items()},
            })
            p.sections.append(("Финансы: прогноз выручки", frame,
                             f"Модель: {revenue_forecast.get('method_used')}; "
                             f"MAE: {revenue_forecast['mae']}; "
                             f"sMAPE: {revenue_forecast.get('smape_pct')} %"))
            p.metrics_payload["sections"]["finance_forecast"] = revenue_forecast
            p.headline.append(headline_row(
                "Прогноз выручки (базовый сценарий)",
                revenue_forecast["scenarios"]["базовый"][0] / 1e6, "млн руб.", "finance", digits=1))
