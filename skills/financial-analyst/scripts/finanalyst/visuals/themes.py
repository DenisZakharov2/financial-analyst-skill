"""Темы и палитры для профессиональных графиков.

Вызывается из visuals/export.py и может использоваться напрямую
для оформления графиков в стиле банковской отчётности.
"""

from __future__ import annotations

THEMES: dict[str, dict] = {
    "banking_light": {
        "figure.facecolor": "#FFFFFF",
        "axes.facecolor": "#FFFFFF",
        "axes.edgecolor": "#D5D8DC",
        "axes.labelcolor": "#1C2833",
        "axes.titlecolor": "#1B4F72",
        "text.color": "#1C2833",
        "xtick.color": "#2C3E50",
        "ytick.color": "#2C3E50",
        "grid.color": "#E5E8E8",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.8,
        "font.family": ["DejaVu Sans", "Arial", "sans-serif"],
        "font.size": 11,
        "axes.titlesize": 15,
        "axes.titleweight": "medium",
        "axes.labelsize": 11,
        "legend.frameon": False,
        "legend.fontsize": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
    },
    "banking_dark": {
        "figure.facecolor": "#1C2833",
        "axes.facecolor": "#1C2833",
        "axes.edgecolor": "#566573",
        "axes.labelcolor": "#F4F6F7",
        "axes.titlecolor": "#F4F6F7",
        "text.color": "#F4F6F7",
        "xtick.color": "#D5D8DC",
        "ytick.color": "#D5D8DC",
        "grid.color": "#2C3E50",
        "font.family": ["DejaVu Sans", "Arial", "sans-serif"],
        "axes.spines.top": False,
        "axes.spines.right": False,
    },
    "minimal": {
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "grid.alpha": 0.3,
        "font.family": ["DejaVu Sans"],
    },
}

PALETTES: dict[str, list[str]] = {
    "banking": ["#1B4F72", "#2874A6", "#5DADE2", "#E67E22", "#196F3D", "#C0392B", "#7F8C8D", "#F4D03F"],
    "risk": ["#196F3D", "#27AE60", "#F4D03F", "#E67E22", "#C0392B", "#7B241C"],
    "sequential": ["#EBF5FB", "#D4E6F1", "#AED6F1", "#5DADE2", "#2E86C1", "#1B4F72"],
    "diverging": ["#C0392B", "#E74C3C", "#F5B7B1", "#F4F6F7", "#AED6F1", "#2E86C1", "#1B4F72"],
}


def get_palette(name: str = "banking") -> list[str]:
    """Вернуть цветовую палитру по имени."""
    return PALETTES.get(name, PALETTES["banking"])
