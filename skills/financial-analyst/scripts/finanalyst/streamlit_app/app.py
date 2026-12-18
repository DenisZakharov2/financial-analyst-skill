"""Точка входа Streamlit приложения."""
from __future__ import annotations

import streamlit as st

from .pages import (  # noqa: E402
    page_charts,
    page_config,
    page_reports,
    page_results,
    page_run,
    page_scenarios,
    page_upload,
)
from .state import get_state


def main():
    """Точка входа Streamlit приложения."""
    # Сайдбар навигации
    st.sidebar.title("📊 Financial Analyst")
    st.sidebar.caption("Версия 2.3.1")

    pages = {
        "📁 Загрузка данных": page_upload,
        "⚙️ Конфигурация": page_config,
        "🚀 Запуск": page_run,
        "📈 Результаты": page_results,
        "🎲 Сценарии": page_scenarios,
        "📊 Графики": page_charts,
        "📄 Отчёты": page_reports,
    }

    # Сохраняем выбранную страницу в session_state
    if "current_page" not in st.session_state:
        st.session_state.current_page = "📁 Загрузка данных"

    # Навигация в сайдбаре
    selected = st.sidebar.radio(
        "Навигация",
        list(pages.keys()),
        index=list(pages.keys()).index(st.session_state.current_page),
        key="nav_radio",
    )
    st.session_state.current_page = selected

    # Информация о состоянии
    state = get_state()
    if state.tables_loaded:
        st.sidebar.success(f"✅ Данные загружены ({len(state.tables)} таблиц)")
        if state.data_dir:
            st.sidebar.caption(f"📂 {state.data_dir}")
    else:
        st.sidebar.warning("⏳ Данные не загружены")

    if state.results:
        st.sidebar.success("✅ Анализ выполнен")
    elif state.running:
        st.sidebar.info("🔄 Анализ выполняется...")

    # Запуск выбранной страницы
    pages[selected]()


if __name__ == "__main__":
    main()
