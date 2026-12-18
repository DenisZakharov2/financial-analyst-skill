"""Графики matplotlib и интерактивный HTML-дашборд (Plotly, офлайн).

Пакет разбит на подмодули:
- visuals/config.py — get_visuals_config, apply_visuals_config, setup_matplotlib
- visuals/charts.py — chart_portfolio, chart_funnel, chart_series, chart_anomalies,
  chart_forecast, chart_correlation, managed_figure, records
- visuals/dashboard.py — build_dashboard, build_full_dashboard

Все имена по-прежнему экспортируются из finanalyst.visuals — обратная
совместимость не ломается.
"""
from __future__ import annotations

from .charts import (
    chart_anomalies,
    chart_correlation,
    chart_forecast,
    chart_funnel,
    chart_portfolio,
    chart_series,
    managed_figure,
    records,
)
from .config import (
    apply_visuals_config,
    get_visuals_config,
    setup_matplotlib,
)
from .dashboard import (
    build_dashboard,
    build_full_dashboard,
)

__all__ = [
    "apply_visuals_config",
    "build_dashboard",
    "build_full_dashboard",
    "chart_anomalies",
    "chart_correlation",
    "chart_forecast",
    "chart_funnel",
    "chart_portfolio",
    "chart_series",
    "get_visuals_config",
    "managed_figure",
    "records",
    "setup_matplotlib",
]
