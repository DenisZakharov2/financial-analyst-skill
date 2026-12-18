"""Состояние сессии приложения."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import streamlit as st


@dataclass
class AppState:
    """Состояние приложения в session_state."""

    data_dir: Path | None = None
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    tables_loaded: bool = False
    config: dict = field(default_factory=dict)
    results: dict | None = None
    metrics_payload: dict | None = None
    scenario_results: list | None = None
    scenario_summary: dict | None = None
    running: bool = False
    progress: float = 0.0
    status_message: str = ""
    error: str | None = None
    charts_dir: Path | None = None
    out_dir: Path | None = None


def get_state() -> AppState:
    """Получить или создать состояние приложения."""
    if "app_state" not in st.session_state:
        st.session_state.app_state = AppState()
    return st.session_state.app_state
