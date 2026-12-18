"""Построение конфига пайплайна из элементов UI."""
from __future__ import annotations

from .state import get_state


def build_config_from_ui() -> dict:
    """Построить конфиг из UI элементов."""
    state = get_state()
    return {
        "source": state.config.get("source", "files"),
        "data_dir": str(state.data_dir) if state.data_dir else "./assets/sample",
        "out_dir": str(state.out_dir) if state.out_dir else "./reports",
        "output_formats": state.config.get("output_formats", ["html", "xlsx"]),
        "title": state.config.get("title", "Финансовый аналитический отчёт"),
        "forecast_horizon": state.config.get("forecast_horizon", 4),
        "forecast_band": state.config.get("forecast_band", 1.0),
        "forecast_model": state.config.get("forecast_model", "auto"),
        "strict": state.config.get("strict", False),
        "pii_mode": state.config.get("pii_mode", "strict"),
        "chunksize": state.config.get("chunksize"),
        "lifetime_months": state.config.get("lifetime_months", 24.0),
        "ab_test": state.config.get("ab_test", {}),
        "segmentation": state.config.get("segmentation", {}),
        "cohort": state.config.get("cohort", {}),
        "migration": state.config.get("migration", {}),
        "vintage": state.config.get("vintage", {}),
        "credit_risk": state.config.get("credit_risk", {}),
        "drivers": state.config.get("drivers", {}),
        "comparison": state.config.get("comparison", {}),
        "unit_economics": state.config.get("unit_economics", {}),
        "scenario": state.config.get("scenario", {}),
    }
