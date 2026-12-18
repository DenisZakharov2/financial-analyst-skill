"""Профессиональные графики для банковской отчётности.

Waterfall (PVM / Bridge), Migration Matrix (тепловая карта), Vintage Curves.
Используют save_presentation_chart из visuals/export.py для единого стиля.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .export import save_presentation_chart
from .themes import get_palette


def chart_waterfall(
    steps: list[tuple[str, float | None]],
    *,
    title: str = "Разложение изменения",
    source: str = "расчёт",
    out_path: str | None = None,
    theme: str = "banking_light",
    currency: str = "млн ₽",
    chart_formats: list[str] | None = None,
) -> Path | None:
    """Waterfall-график (каскадный диаграмма).

    Args:
        steps: список (название, значение). Положительные — рост, отрицательные — снижение.
               Если последнее значение None — считается как автоитог (сумма предыдущих).
        title: заголовок графика.
        source: подпись источника в футере.
        out_path: путь для сохранения (без расширения).
        theme: имя темы оформления.
        currency: единица измерения по оси Y.

    Returns:
        Объект plt.Figure.
    """
    labels = [s[0] for s in steps]
    values: list[float] = [s[1] if s[1] is not None else 0.0 for s in steps]

    # Автоитог если последний None
    if values and steps[-1][1] is None:
        values[-1] = sum(v for v, (_, orig) in zip(values, steps) if orig is not None)

    fig, ax = plt.subplots(figsize=(11, 6))
    palette = get_palette("banking")
    pos_color = "#196F3D"
    neg_color = "#C0392B"
    total_color = palette[0]

    cumulative = 0.0
    for i, (label, val) in enumerate(zip(labels, values)):
        is_last = i == len(values) - 1
        if is_last:
            ax.bar(i, val, color=total_color, width=0.6)
            ax.text(
                i,
                val + abs(val) * 0.02 if val != 0 else 0.1,
                f"{val:,.1f}",
                ha="center",
                va="bottom",
                fontsize=9,
            )
        else:
            bottom = cumulative if val >= 0 else cumulative + val
            color = pos_color if val >= 0 else neg_color
            ax.bar(i, abs(val), bottom=bottom, color=color, width=0.6)
            ax.text(
                i,
                bottom + abs(val) + abs(val) * 0.02,
                f"{val:+,.1f}",
                ha="center",
                va="bottom",
                fontsize=9,
            )
            cumulative += val

    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=25, ha="right")
    ax.set_ylabel(currency)
    ax.set_title(title)
    ax.axhline(0, color="#BFC9CA", linewidth=0.8)

    if out_path:
        saved = save_presentation_chart(fig, out_path, title=title, source=source, theme=theme, formats=chart_formats)
        return saved[0] if saved else None
    return None


def chart_migration_matrix(
    matrix: pd.DataFrame,
    *,
    title: str = "Матрица миграции PAR",
    source: str = "portfolio",
    out_path: str | None = None,
    theme: str = "banking_light",
    chart_formats: list[str] | None = None,
) -> Path | None:
    """Тепловая карта матрицы миграции PAR-бакетов.

    matrix: DataFrame с индексом = бакет на начало периода,
            колонками = бакет на конец периода,
            значениями = доля (0..1) или количество.
    """
    fig, ax = plt.subplots(figsize=(9, 7))
    data = matrix.values.astype(float)
    im = ax.imshow(data, cmap="RdYlGn_r", aspect="auto", vmin=0)

    ax.set_xticks(range(len(matrix.columns)))
    ax.set_yticks(range(len(matrix.index)))
    ax.set_xticklabels(matrix.columns, rotation=45, ha="right")
    ax.set_yticklabels(matrix.index)
    ax.set_xlabel("Бакет на конец периода")
    ax.set_ylabel("Бакет на начало периода")

    for i in range(data.shape[0]):
        for j in range(data.shape[1]):
            val = data[i, j]
            color = "white" if val > data.max() * 0.6 else "black"
            text = f"{val:.1%}" if val <= 1 else f"{val:.0f}"
            ax.text(j, i, text, ha="center", va="center", color=color, fontsize=8)

    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set_title(title)

    if out_path:
        saved = save_presentation_chart(fig, out_path, title=title, source=source, theme=theme, formats=chart_formats)
        return saved[0] if saved else None
    return None


def chart_vintage_curves(
    vintages: dict[str, pd.Series],
    *,
    title: str = "Кривые винтажей (накопительный дефолт)",
    source: str = "portfolio",
    out_path: str | None = None,
    theme: str = "banking_light",
    chart_formats: list[str] | None = None,
) -> Path | None:
    """Кривые дефолта по поколениям выдач (винтажам).

    vintages: {"2024-01": pd.Series(index=месяцы_на_балансе, values=накопительный_дефолт), ...}
    """
    fig, ax = plt.subplots(figsize=(10, 6))
    palette = get_palette("banking")

    for i, (label, series) in enumerate(vintages.items()):
        color = palette[i % len(palette)]
        ax.plot(series.index, series.values * 100, label=label, color=color, linewidth=2)

    ax.set_xlabel("Месяцев на балансе")
    ax.set_ylabel("Накопительный дефолт, %")
    ax.legend(title="Винтаж", loc="upper left", frameon=False)
    ax.set_title(title)
    ax.set_ylim(bottom=0)

    if out_path:
        saved = save_presentation_chart(fig, out_path, title=title, source=source, theme=theme, formats=chart_formats)
        return saved[0] if saved else None
    return None

# --------------------------------------------------------------------------
# Перенесено из visuals/__init__.py при разбиении пакета на подмодули
# (config.py, charts.py, dashboard.py). Все имена остаются доступными через
# finanalyst.visuals — обратная совместимость не ломается.
# --------------------------------------------------------------------------

PALETTE = {
    "navy": "#1f2937",
    "slate": "#374151",
    "grid": "#e5e7eb",
    "positive": "#10b981",
    "negative": "#ef4444",
    "warning": "#f59e0b",
    "neutral": "#3b82f6",
    "white": "#ffffff",
    "muted": "#6b7280",
}

SERIES_COLORS = ["#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#ef4444",
                 "#0891b2", "#65a30d", "#db2777"]

CHART_TITLES = {
    "portfolio": "Структура портфеля по типам продуктов",
    "funnel": "Воронка: доля дошедших до этапа",
    "macro": "Динамика показателя",
    "anomalies": "Аномалии показателя",
    "forecast": "Прогноз: базовый сценарий и границы",
    "correlation": "Корреляционная матрица",
}


def _empty(path: Path) -> None:
    if path.exists():
        path.unlink()


@contextmanager
def managed_figure(*args, **kwargs):
    """Создать фигуру matplotlib и гарантированно закрыть её.

    Без `finally` фигура оставалась в менеджере matplotlib, если построение
    прерывалось исключением: при пакетной генерации это давало утечку памяти
    и предупреждение «More than 20 figures have been opened».
    """
    fig, ax = plt.subplots(*args, **kwargs)
    try:
        yield fig, ax
    finally:
        plt.close(fig)


def records(frame: pd.DataFrame | None) -> list[dict]:
    """Convert DataFrame to list of dicts for JSON serialization."""
    if frame is None or frame.empty:
        return []
    return frame.to_dict("records")


def chart_portfolio(rows: pd.DataFrame, path: Path,
                    chart_formats: list[str] | None = None) -> Path | None:
    if rows is None or rows.empty or "total_balance" not in rows:
        _empty(path)
        return None
    data = rows.dropna(subset=["total_balance"]).sort_values("total_balance")
    if data.empty or not data["total_balance"].abs().sum():
        _empty(path)
        return None

    with managed_figure(figsize=(9, 4.5)) as (fig, ax):
        ax.barh(data["product_type"], data["total_balance"] / 1e6,
                color=PALETTE["neutral"], height=0.6)
        for y, value in enumerate(data["total_balance"] / 1e6):
            ax.text(value, y, f" {value:,.1f}", va="center", fontsize=9,
                    color=PALETTE["slate"])
        ax.set_xlabel("Остаток, млн руб.")
        ax.set_title(CHART_TITLES["portfolio"])
        ax.grid(axis="x")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    # Use save_presentation_chart for multi-format export (PNG + SVG)
    save_presentation_chart(
        fig,
        path.with_suffix(""),  # path without extension
        title=CHART_TITLES["portfolio"],
        source="portfolio",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_funnel(rows: pd.DataFrame, path: Path,
                 chart_formats: list[str] | None = None) -> Path | None:
    if rows is None or rows.empty:
        _empty(path)
        return None
    with managed_figure(figsize=(9, 4.5)) as (fig, ax):
        share = rows["from_start_pct"].astype(float)
        ax.bar(rows["stage"], share, color=PALETTE["neutral"], width=0.6)
        for x, value in enumerate(share):
            if not np.isnan(value):
                ax.text(x, value + 1.5, f"{value:.1f}%", ha="center",
                        fontsize=9, color=PALETTE["slate"])
        ax.set_ylim(0, max(105, float(np.nanmax(share)) + 10))
        ax.set_ylabel("% от числа лидов")
        ax.set_title(CHART_TITLES["funnel"])
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        # Workaround for matplotlib tight_layout recursion bug in Python 3.14
        try:
            fig.tight_layout()
        except RecursionError:
            pass

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["funnel"],
        source="funnel",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_series(df: pd.DataFrame, value_col: str, period_col: str, path: Path,
                 title: str = CHART_TITLES["macro"], label: str = "",
                 chart_formats: list[str] | None = None) -> Path | None:
    if df is None or df.empty or value_col not in df:
        _empty(path)
        return None
    data = df.dropna(subset=[period_col, value_col])
    if data.empty:
        _empty(path)
        return None

    with managed_figure(figsize=(10, 4.5)) as (fig, ax):
        ax.plot(data[period_col], data[value_col], color=PALETTE["neutral"],
                linewidth=2.5, marker="o", markersize=6, label=label or None)
        if len(data) >= 6:
            window = max(3, min(12, len(data) // 4))
            ax.plot(data[period_col], data[value_col].rolling(window, min_periods=1).mean(),
                    color=PALETTE["warning"], linewidth=2.0, linestyle="--",
                    label=f"Скользящее среднее, {window} п.")
        ax.set_title(f"{title}{(' — ' + label) if label else ''}")
        ax.set_ylabel("Значение")
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        if label or len(data) >= 6:
            ax.legend(frameon=False, fontsize=9)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=title,
        subtitle=label or None,
        source="macro",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_anomalies(anomalies: pd.DataFrame, path: Path, label: str = "",
                    chart_formats: list[str] | None = None) -> Path | None:
    if anomalies is None or anomalies.empty or "_z" not in anomalies:
        _empty(path)
        return None
    data = anomalies.sort_values("_z")
    col = data["period_start"]
    if hasattr(col.dtype, 'kind') and col.dtype.kind == 'M':  # datetime64
        labels = [v.strftime("%Y-%m-%d") if hasattr(v, 'strftime') else str(v)[:10]
                  for v in col]
    else:
        labels = col.astype(str).tolist()
    with managed_figure(figsize=(10, 4.5)) as (fig, ax):
        colors = [PALETTE["negative"] if value > 0 else PALETTE["positive"]
                  for value in data["_z"]]
        ax.barh(labels, data["_z"], color=colors, height=0.6)
        ax.axvline(3, color=PALETTE["negative"], linestyle="--", linewidth=1)
        ax.axvline(-3, color=PALETTE["negative"], linestyle="--", linewidth=1)
        ax.set_xlabel("Робастный Z-score")
        ax.set_title(f"{CHART_TITLES['anomalies']}{(' — ' + label) if label else ''}")
        ax.grid(axis="x")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["anomalies"],
        subtitle=label or None,
        source="macro",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_forecast(forecast: dict, path: Path,
                   chart_formats: list[str] | None = None) -> Path | None:
    if not forecast or not forecast.get("available"):
        _empty(path)
        return None
    periods = forecast["periods"]
    scenarios = forecast["scenarios"]
    with managed_figure(figsize=(10, 4.5)) as (fig, ax):
        base = scenarios.get("базовый", [])
        ax.plot(periods, base, color=PALETTE["neutral"], linewidth=2.4,
                marker="o", label="Базовый")
        if "оптимистичный" in scenarios:
            ax.plot(periods, scenarios["оптимистичный"], color=PALETTE["positive"],
                    linewidth=1.4, linestyle="--", label="Оптимистичный")
        if "пессимистичный" in scenarios:
            ax.plot(periods, scenarios["пессимистичный"], color=PALETTE["negative"],
                    linewidth=1.4, linestyle="--", label="Пессимистичный")
        ax.fill_between(range(len(periods)), scenarios.get("пессимистичный", base),
                        scenarios.get("оптимистичный", base), color=PALETTE["neutral"],
                        alpha=0.08)
        ax.set_title(CHART_TITLES["forecast"])
        ax.set_ylabel("Прогнозное значение")
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=9)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["forecast"],
        source="forecast",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_correlation(corr: pd.DataFrame, path: Path,
                      chart_formats: list[str] | None = None) -> Path | None:
    if corr is None or corr.empty or len(corr) < 2:
        _empty(path)
        return None
    with managed_figure(figsize=(8, 6.5)) as (fig, ax):
        image = ax.imshow(corr.values, cmap="RdYlBu_r", vmin=-1, vmax=1,
                          aspect="auto")
        fig.colorbar(image, ax=ax, label="Коэффициент корреляции")
        ax.set_xticks(range(len(corr.columns)), corr.columns, rotation=45,
                      ha="right", fontsize=9)
        ax.set_yticks(range(len(corr.index)), corr.index, fontsize=9)
        for i in range(len(corr.index)):
            for j in range(len(corr.columns)):
                value = corr.iloc[i, j]
                if pd.notna(value):
                    ax.text(j, i, f"{value:.2f}", ha="center", va="center",
                            fontsize=8,
                            color="white" if abs(value) > 0.5 else "black")
        ax.set_title(CHART_TITLES["correlation"])
        # Workaround for matplotlib tight_layout recursion bug in Python 3.14
        try:
            fig.tight_layout()
        except RecursionError:
            pass

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["correlation"],
        source="macro",
        formats=chart_formats or ["png", "svg"],
    )
    return path
