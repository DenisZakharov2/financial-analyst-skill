"""Streamlit UI для Financial Analyst Skill.

Запуск:
    streamlit run skills/financial-analyst/scripts/finanalyst/streamlit_app/app.py

Или через установленный пакет:
    financial-analyst-streamlit
"""
from __future__ import annotations

import streamlit as st  # noqa: E402

from .app import main
from .components import display_dataframe_with_download, display_metric_card
from .config import build_config_from_ui
from .pages import (
    page_charts,
    page_config,
    page_reports,
    page_results,
    page_run,
    page_scenarios,
    page_upload,
)
from .pipeline import run_pipeline_with_progress
from .state import AppState, get_state
from .uploads import (
    ALLOWED_UPLOAD_SUFFIXES,
    EXPECTED_COLUMNS,
    MAX_TOTAL_UPLOAD_MB,
    MAX_UPLOAD_MB,
    load_data_preview,
    save_uploaded_files,
    validate_table_columns,
    validate_uploads,
)

st.set_page_config(
    page_title="Financial Analyst",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

__all__ = [
    "ALLOWED_UPLOAD_SUFFIXES",
    "AppState",
    "EXPECTED_COLUMNS",
    "MAX_TOTAL_UPLOAD_MB",
    "MAX_UPLOAD_MB",
    "build_config_from_ui",
    "display_dataframe_with_download",
    "display_metric_card",
    "get_state",
    "load_data_preview",
    "main",
    "page_charts",
    "page_config",
    "page_results",
    "page_reports",
    "page_run",
    "page_scenarios",
    "page_upload",
    "run_pipeline_with_progress",
    "save_uploaded_files",
    "validate_table_columns",
    "validate_uploads",
]
