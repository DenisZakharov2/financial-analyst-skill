"""Экспорт графиков в презентационном качестве (300 DPI, темы, подпись источника).

Новые функции добавляются рядом с существующим visuals.py (теперь visuals/__init__.py).
Существующие функции построения графиков продолжают работать без изменений.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt

from .themes import THEMES


def apply_theme(fig: plt.Figure, theme: str = "banking_light") -> None:
    """Применить тему оформления к фигуре matplotlib."""
    style = THEMES.get(theme, THEMES["banking_light"])
    fig.patch.set_facecolor(style.get("figure.facecolor", "white"))
    for ax in fig.axes:
        ax.set_facecolor(style.get("axes.facecolor", "white"))
        for spine in ax.spines.values():
            spine.set_color(style.get("axes.edgecolor", "#D5D8DC"))
        if not style.get("axes.spines.top", True):
            ax.spines["top"].set_visible(False)
        if not style.get("axes.spines.right", True):
            ax.spines["right"].set_visible(False)
        ax.tick_params(colors=style.get("xtick.color", "#2C3E50"))
        ax.xaxis.label.set_color(style.get("axes.labelcolor", "#1C2833"))
        ax.yaxis.label.set_color(style.get("axes.labelcolor", "#1C2833"))
        ax.title.set_color(style.get("axes.titlecolor", "#1B4F72"))
        ax.grid(
            True,
            linestyle=style.get("grid.linestyle", "--"),
            alpha=style.get("grid.alpha", 0.7),
            color=style.get("grid.color", "#E5E8E8"),
        )


def add_footer(fig: plt.Figure, source: str, theme: str = "banking_light") -> None:
    """Добавить подпись источника и даты в левый нижний угол фигуры."""
    color = "#7F8C8D" if "dark" not in theme else "#AEB6BF"
    footer = (
        f"Источник: {source}  •  Сгенерировано {date.today().strftime('%d.%m.%Y')}  "
        f"•  Financial Analyst Skill"
    )
    fig.text(0.01, 0.01, footer, fontsize=8, color=color, ha="left", va="bottom")


def save_presentation_chart(
    fig: plt.Figure,
    path: str | Path,
    *,
    title: str | None = None,
    subtitle: str | None = None,
    source: str = "данные",
    theme: str = "banking_light",
    dpi: int = 300,
    formats: list[str] | None = None,
) -> list[Path]:
    """Сохранить график в презентационном качестве.

    Применяет тему, добавляет заголовок/подзаголовок/подпись источника,
    сохраняет в указанных форматах (по умолчанию PNG 300 DPI) и закрывает фигуру.

    Returns:
        Список путей к сохранённым файлам.
    """
    formats = formats or ["png"]
    apply_theme(fig, theme)

    if title and fig.axes:
        fig.axes[0].set_title(title, pad=12, fontsize=15, fontweight="medium")
    if subtitle and fig.axes:
        fig.axes[0].text(
            0.0,
            1.02,
            subtitle,
            transform=fig.axes[0].transAxes,
            fontsize=10,
            color="#566573",
            ha="left",
        )

    add_footer(fig, source, theme)

    saved: list[Path] = []
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    for fmt in formats:
        out = path.with_suffix(f".{fmt}")
        fig.savefig(
            out,
            dpi=dpi,
            bbox_inches="tight",
            facecolor=fig.get_facecolor(),
            edgecolor="none",
            format=fmt,
        )
        saved.append(out)

    plt.close(fig)
    return saved
