"""Страницы приложения."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pandas as pd
import streamlit as st

from .components import display_dataframe_with_download, display_metric_card
from .config import build_config_from_ui
from .pipeline import run_pipeline_with_progress
from .state import get_state
from .uploads import (  # noqa: E501
    MAX_TOTAL_UPLOAD_MB,
    MAX_UPLOAD_MB,
    load_data_preview,
    save_uploaded_files,
    validate_table_columns,
    validate_uploads,
)

SKILL_DIR = Path(__file__).resolve().parent.parent.parent.parent
SAMPLE_DIR = SKILL_DIR / "assets" / "sample"


def page_upload():
    """Страница загрузки данных."""
    state = get_state()

    st.header("📁 Загрузка данных")

    st.markdown(
        """
    Загрузите CSV/Excel файлы с данными. Обязательные таблицы:
    - **portfolio** — портфель счетов
    - **clients** — клиенты
    - **finance** — финансовые данные
    - **products** — продукты
    - **funnel** — воронка продаж
    - **sales** — продажи
    """
    )

    # Drag-and-drop загрузка
    uploaded_files = st.file_uploader(
        "Перетащите файлы сюда или нажмите для выбора",
        type=["csv", "xlsx", "parquet"],
        accept_multiple_files=True,
        help=(
            "Ожидаемые имена файлов: portfolio.csv, clients.csv, finance.csv, "
            f"products.csv, funnel.csv, sales.csv. Лимит: {MAX_UPLOAD_MB} МБ на файл, "
            f"{MAX_TOTAL_UPLOAD_MB} МБ суммарно."
        ),
    )

    if uploaded_files:
        problems = validate_uploads(uploaded_files)
        for problem in problems:
            st.error(problem)
        if st.button("💾 Сохранить и загрузить", type="primary", disabled=bool(problems)):
            with st.spinner("Сохранение файлов..."):
                temp_dir = save_uploaded_files(uploaded_files)
                state.data_dir = temp_dir
                state.tables = load_data_preview(temp_dir)
                state.tables_loaded = True
                st.success(f"Файлы сохранены в {temp_dir}")

    # Или используем пример
    st.divider()
    st.subheader("Или используйте пример")
    if st.button("📂 Загрузить пример данных"):
        if SAMPLE_DIR.exists():
            state.data_dir = SAMPLE_DIR
            state.tables = load_data_preview(SAMPLE_DIR)
            state.tables_loaded = True
            st.success("Пример данных загружен")
        else:
            st.error("Пример данных не найден")

    # Превью загруженных таблиц
    if state.tables_loaded and state.tables:
        st.divider()
        st.subheader("Превью таблиц")

        tabs = st.tabs(list(state.tables.keys()))
        for i, (name, df) in enumerate(state.tables.items()):
            with tabs[i]:
                valid, missing = validate_table_columns(name, df)
                if valid:
                    st.success(f"✅ {name}: структура корректна")
                else:
                    st.warning(f"⚠️ {name}: отсутствуют колонки: {', '.join(missing)}")

                st.dataframe(df, use_container_width=True)
                st.caption(
                    f"Показано первых {len(df)} строк. Всего строк будет определено при запуске."
                )


def page_config():
    """Страница конфигурации."""
    state = get_state()

    st.header("⚙️ Конфигурация пайплайна")

    if not state.tables_loaded:
        st.warning("Сначала загрузите данные на вкладке 'Загрузка данных'")
        return

    with st.form("config_form"):
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("Основные")
            state.config["source"] = st.selectbox(
                "Источник данных",
                ["files", "postgres"],
                index=0,
            )
            state.config["title"] = st.text_input(
                "Заголовок отчёта",
                value=state.config.get("title", "Финансовый аналитический отчёт"),
            )
            state.config["output_formats"] = st.multiselect(
                "Форматы отчётов",
                ["docx", "pdf", "xlsx", "pptx", "rtf", "html"],
                default=state.config.get("output_formats", ["html", "xlsx"]),
            )

            st.subheader("Прогноз")
            state.config["forecast_horizon"] = st.number_input(
                "Горизонт прогноза (периодов)",
                min_value=1,
                max_value=24,
                value=state.config.get("forecast_horizon", 4),
            )
            state.config["forecast_band"] = st.number_input(
                "Ширина доверительного интервала (±band × MAE)",
                min_value=0.1,
                max_value=5.0,
                value=state.config.get("forecast_band", 1.0),
                step=0.1,
            )
            state.config["forecast_model"] = st.selectbox(
                "Модель прогноза",
                ["legacy", "auto", "linear", "ets", "arx", "sarimax"],
                index=["legacy", "auto", "linear", "ets", "arx", "sarimax"].index(
                    state.config.get("forecast_model", "auto")
                ),
            )

            state.config["lifetime_months"] = st.number_input(
                "Срок жизни клиента для LTV (мес.)",
                min_value=1,
                max_value=120,
                value=state.config.get("lifetime_months", 24),
            )

        with col2:
            st.subheader("Качество данных")
            state.config["strict"] = st.checkbox(
                "Строгий режим (ошибка при провале проверок)",
                value=state.config.get("strict", False),
            )
            state.config["pii_mode"] = st.selectbox(
                "Режим обработки ПДн",
                ["strict", "redact", "off"],
                index=["strict", "redact", "off"].index(state.config.get("pii_mode", "strict")),
            )
            state.config["chunksize"] = st.number_input(
                "Размер чанка (None = полная загрузка)",
                min_value=0,
                value=state.config.get("chunksize") or 0,
                help="0 = отключено",
            )
            if state.config["chunksize"] == 0:
                state.config["chunksize"] = None

            st.subheader("Модули (включить по необходимости)")

            # A/B тест
            with st.expander("🧪 A/B тест"):
                state.config.setdefault("ab_test", {})
                state.config["ab_test"]["enabled"] = st.checkbox(
                    "Включить A/B тест",
                    value=state.config["ab_test"].get("enabled", False),
                )
                if state.config["ab_test"]["enabled"]:
                    state.config["ab_test"]["metric"] = st.text_input(
                        "Метрика", value=state.config["ab_test"].get("metric", "value")
                    )
                    state.config["ab_test"]["metric_type"] = st.selectbox(
                        "Тип метрики",
                        ["continuous", "proportion", "ratio"],
                        index=["continuous", "proportion", "ratio"].index(
                            state.config["ab_test"].get("metric_type", "continuous")
                        ),
                    )

            # Сегментация
            with st.expander("🎯 Сегментация"):
                state.config.setdefault("segmentation", {})
                state.config["segmentation"]["enabled"] = st.checkbox(
                    "Включить сегментацию",
                    value=state.config["segmentation"].get("enabled", False),
                )
                if state.config["segmentation"]["enabled"]:
                    state.config["segmentation"]["no_cluster"] = st.checkbox(
                        "Только RFM+Risk (без кластеризации)",
                        value=state.config["segmentation"].get("no_cluster", False),
                    )

            # Когорты
            with st.expander("📈 Когортный анализ"):
                state.config.setdefault("cohort", {})
                state.config["cohort"]["enabled"] = st.checkbox(
                    "Включить когортный анализ",
                    value=state.config["cohort"].get("enabled", False),
                )

            # Кредитный риск
            with st.expander("🏦 Кредитный риск"):
                state.config.setdefault("credit_risk", {})
                state.config["credit_risk"]["enabled"] = st.checkbox(
                    "Включить кредитный риск",
                    value=state.config["credit_risk"].get("enabled", False),
                )

            # Драйверы
            with st.expander("📊 Драйверы (PVM, PAR shift)"):
                state.config.setdefault("drivers", {})
                state.config["drivers"]["enabled"] = st.checkbox(
                    "Включить драйверы",
                    value=state.config["drivers"].get("enabled", False),
                )

            # Сценарийный анализ
            with st.expander("🎲 Сценарийный анализ (What-if)"):
                state.config.setdefault("scenario", {})
                state.config["scenario"]["enabled"] = st.checkbox(
                    "Включить сценарный анализ",
                    value=state.config["scenario"].get("enabled", False),
                )
                if state.config["scenario"]["enabled"]:
                    state.config["scenario"]["preset"] = st.selectbox(
                        "Пресет сценариев",
                        [None, "standard", "all"],
                        format_func=lambda x: x or "Не выбран",
                    )

        submitted = st.form_submit_button("💾 Сохранить конфигурацию", type="primary")
        if submitted:
            st.success("Конфигурация сохранена")


def page_run():
    """Страница запуска пайплайна."""
    state = get_state()

    st.header("🚀 Запуск анализа")

    if not state.tables_loaded:
        st.warning("Сначала загрузите данные")
        return

    if not state.config:
        st.warning("Настройте конфигурацию")
        return

    # Показываем сводку конфигурации
    with st.expander("📋 Текущая конфигурация", expanded=False):
        st.json({k: v for k, v in state.config.items() if not k.startswith("_")})

    col1, col2, col3 = st.columns([1, 2, 1])

    with col1:
        if st.button("▶️ Запустить", type="primary", disabled=state.running, use_container_width=True):
            config = build_config_from_ui()
            thread = threading.Thread(target=run_pipeline_with_progress, args=(state, config))
            thread.start()

    with col2:
        if state.running:
            if st.button("⏹ Остановить", use_container_width=True):
                state.running = False
                st.warning("Остановка...")

    with col3:
        if state.results and st.button("🔄 Новый запуск", use_container_width=True):
            state.results = None
            state.metrics_payload = None
            state.scenario_results = None
            state.scenario_summary = None
            state.error = None
            st.rerun()

    # Прогресс-бар
    if state.running or state.progress > 0:
        st.progress(state.progress, text=state.status_message)

    # Ошибка
    if state.error:
        st.error(f"❌ {state.error}")

    # Результаты
    if state.results and not state.running:
        st.success("✅ Анализ завершен успешно!")

        # Ключевые метрики
        st.subheader("📊 Ключевые показатели")
        sections = state.results.get("sections", {})

        # Portfolio
        if "portfolio" in sections:
            portfolio_data = sections["portfolio"]
            if "totals" in portfolio_data:
                totals = portfolio_data["totals"]
                cols = st.columns(4)
                with cols[0]:
                    display_metric_card(
                        "Общий баланс",
                        f"{totals.get('total_balance', 0):,.0f} руб.",
                    )
                with cols[1]:
                    display_metric_card(
                        "PAR 30+",
                        f"{totals.get('par_30_pct', 0):.2f}%",
                    )
                with cols[2]:
                    display_metric_card(
                        "NPL",
                        f"{totals.get('npl_ratio', 0):.2f}%",
                    )
                with cols[3]:
                    display_metric_card(
                        "Кол-во счетов",
                        f"{totals.get('account_count', 0):,}",
                    )

        # Finance
        if "finance" in sections:
            finance_data = sections["finance"]
            if "summary" in finance_data:
                summary = finance_data["summary"]
                cols = st.columns(4)
                with cols[0]:
                    display_metric_card(
                        "NIM",
                        f"{summary.get('nim_pct', 0):.2f}%",
                    )
                with cols[1]:
                    display_metric_card(
                        "Выручка",
                        f"{summary.get('total_revenue', 0):,.0f} руб.",
                    )
                with cols[2]:
                    display_metric_card(
                        "Прибыль",
                        f"{summary.get('net_profit', 0):,.0f} руб.",
                    )
                with cols[3]:
                    display_metric_card(
                        "C/I",
                        f"{summary.get('cost_income_ratio', 0):.2f}%",
                    )

        # Unit Economics
        if "unit_economics" in sections:
            ue = sections["unit_economics"]
            if "summary" in ue:
                summary = ue["summary"]
                cols = st.columns(4)
                with cols[0]:
                    display_metric_card(
                        "LTV/CAC",
                        f"{summary.get('ltv_cac_ratio', 0):.2f}",
                    )
                with cols[1]:
                    display_metric_card(
                        "CAC Payback",
                        f"{summary.get('cac_payback_months', 0):.1f} мес.",
                    )
                with cols[2]:
                    display_metric_card(
                        "ARPU",
                        f"{summary.get('arpu', 0):,.0f} руб.",
                    )
                with cols[3]:
                    display_metric_card(
                        "LTV",
                        f"{summary.get('ltv_gross', 0):,.0f} руб.",
                    )


def page_results():
    """Страница результатов и метрик."""
    state = get_state()

    st.header("📈 Результаты и метрики")

    if not state.metrics_payload:
        st.info("Запустите анализ для получения результатов")
        return

    sections = state.metrics_payload.get("sections", {})

    # Табы по секциям
    section_names = list(sections.keys())
    if not section_names:
        st.warning("Нет данных в секциях")
        return

    tabs = st.tabs(section_names)

    for i, (name, tab) in enumerate(zip(section_names, tabs)):
        with tab:
            section_data = sections[name]

            # Если есть rows (DataFrame)
            if "rows" in section_data and section_data["rows"]:
                df = pd.DataFrame(section_data["rows"])
                display_dataframe_with_download(df, name, f"section_{name}")

            # Если есть summary
            if "summary" in section_data:
                st.subheader("Сводка")
                st.json(section_data["summary"])

            # Если есть totals
            if "totals" in section_data:
                st.subheader("Итоги")
                st.json(section_data["totals"])

            # Если есть profiles (сегментация)
            if "profiles" in section_data:
                st.subheader("Профили сегментов")
                df = pd.DataFrame(section_data["profiles"])
                display_dataframe_with_download(df, f"{name}_profiles", f"profiles_{name}")

            # Если есть curves (когорты)
            if "curves" in section_data:
                st.subheader("Retention кривые")
                df = pd.DataFrame(section_data["curves"])
                display_dataframe_with_download(df, f"{name}_curves", f"curves_{name}")


def page_scenarios():
    """Страница сценарийного анализа."""
    state = get_state()

    st.header("🎲 Сценарийный анализ (What-if)")

    if not state.scenario_results:
        st.info(
            "Сценарийный анализ не запущен. Включите его в конфигурации и запустите пайплайн."
        )
        return

    st.subheader("Сравнение сценариев")

    # DataFrame со сценариями
    if state.scenario_results:
        df = pd.DataFrame(state.scenario_results)
        display_dataframe_with_download(df, "scenarios_comparison", "scenarios_df")

        # Визуализация ключевых метрик
        if len(df) > 1:
            st.subheader("Визуализация отклонений от базового")

            # Находим числовые колонки
            numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()
            if "scenario" in df.columns:
                numeric_cols = [c for c in numeric_cols if c != "scenario"]

            if numeric_cols:
                metric = st.selectbox("Метрика для графика", numeric_cols)

                # Bar chart
                chart_data = df.set_index("scenario")[metric]
                st.bar_chart(chart_data)

    # Сводка отклонений
    if state.scenario_summary:
        st.subheader("Сводка отклонений от базового сценария")
        for scenario, diffs in state.scenario_summary.items():
            with st.expander(f"📊 {scenario}"):
                diff_df = pd.DataFrame(
                    {
                        "Метрика": k.replace("_abs", "").replace("_pct", ""),
                        "Абс. изменение": v if "_abs" in k else None,
                        "% изменение": v if "_pct" in k else None,
                    }
                    for k, v in diffs.items()
                )
                st.dataframe(diff_df, use_container_width=True)


def page_charts():
    """Страница графиков."""
    state = get_state()

    st.header("📊 Графики и визуализации")

    if not state.tables or not state.results:
        st.info("Запустите анализ для построения графиков")
        return

    tables = state.tables

    # Portfolio charts
    if "portfolio" in tables:
        with st.expander("📦 Портфель", expanded=True):
            col1, col2 = st.columns(2)

            with col1:
                try:
                    from finanalyst.visuals import chart_portfolio

                    fig = chart_portfolio(tables["portfolio"])
                    st.pyplot(fig)
                except Exception as e:
                    st.warning(f"Не удалось построить график портфеля: {e}")

            with col2:
                try:
                    # PAR распределение
                    df = tables["portfolio"]
                    if "par_bucket" in df.columns:
                        par_counts = df["par_bucket"].value_counts().sort_index()
                        st.bar_chart(par_counts)
                except Exception as e:
                    st.warning(f"Ошибка: {e}")

    # Funnel charts
    if "funnel" in tables:
        with st.expander("🔻 Воронка"):
            try:
                from finanalyst.visuals import chart_funnel

                fig = chart_funnel(tables["funnel"])
                st.pyplot(fig)
            except Exception as e:
                st.warning(f"Не удалось построить воронку: {e}")

    # Forecast charts
    if "finance" in tables:
        with st.expander("📈 Прогноз"):
            if "forecast" in state.results.get("sections", {}):
                forecast_data = state.results["sections"]["forecast"]
                if "rows" in forecast_data:
                    try:
                        from finanalyst.visuals import chart_forecast

                        fig = chart_forecast(forecast_data)
                        st.pyplot(fig)
                    except Exception as e:
                        st.warning(f"Ошибка прогноза: {e}")

    # Dashboard
    with st.expander("📋 Дашборд (комбинированный)"):
        if st.button("Построить дашборд"):
            try:
                with st.spinner("Построение..."):
                    from finanalyst.visuals import build_dashboard

                    fig = build_dashboard(tables, state.results)
                    st.pyplot(fig)
            except Exception as e:
                st.warning(f"Ошибка дашборда: {e}")


def page_reports():
    """Страница отчётов и скачивания."""
    state = get_state()

    st.header("📄 Отчёты")

    if not state.out_dir or not state.out_dir.exists():
        st.info("Отчёты появятся после запуска анализа")
        return

    st.subheader("Сгенерированные файлы")

    report_files = list(state.out_dir.glob("*"))
    if not report_files:
        st.info("Файлов отчётов не найдено")
        return

    for file_path in sorted(report_files):
        if file_path.is_file():
            col1, col2, col3 = st.columns([3, 1, 1])
            with col1:
                st.write(f"📄 {file_path.name}")
            with col2:
                size_kb = file_path.stat().st_size / 1024
                st.write(f"{size_kb:.1f} KB")
            with col3:
                with open(file_path, "rb") as f:
                    st.download_button(
                        "⬇️",
                        f.read(),
                        file_path.name,
                        key=f"dl_report_{file_path.name}",
                    )

    # metrics.json
    metrics_file = state.out_dir / "metrics.json"
    if metrics_file.exists():
        st.divider()
        st.subheader("metrics.json (просмотр)")
        with open(metrics_file, encoding="utf-8") as f:
            metrics = json.load(f)
        st.json(metrics, expanded=False)
