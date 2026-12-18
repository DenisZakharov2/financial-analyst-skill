"""UI-компоненты: карточки метрик и таблицы со скачиванием."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from finanalyst.security_utils import write_csv_safe


def display_metric_card(label: str, value: str, delta: str | None = None):
    """Отобразить метрику в виде карточки."""
    st.metric(label, value, delta=delta)


def display_dataframe_with_download(df: pd.DataFrame, name: str, key: str):
    """Отобразить DataFrame с кнопкой скачивания."""
    if df.empty:
        st.info(f"Нет данных для {name}")
        return

    col1, col2 = st.columns([4, 1])
    with col1:
        st.dataframe(df, use_container_width=True, key=f"df_{key}")
    with col2:
        csv_str = write_csv_safe(df, None)
        csv_bytes = csv_str.encode("utf-8")
        st.download_button(
            "📥 CSV",
            csv_bytes,
            f"{name}.csv",
            "text/csv",
            key=f"dl_{key}",
        )
