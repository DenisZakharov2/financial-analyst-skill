"""Профессиональные графики для банковской отчётности.

Waterfall (PVM / Bridge), Migration Matrix (тепловая карта), Vintage Curves.
Используют save_presentation_chart из visuals/export.py для единого стиля.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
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
