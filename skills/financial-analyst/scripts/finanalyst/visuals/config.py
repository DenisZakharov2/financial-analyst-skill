"""Конфигурация визуализации и настройка matplotlib.

Перенесено из visuals/__init__.py при разбиении пакета на подмодули
(config.py, charts.py, dashboard.py). Имена остаются доступными через
finanalyst.visuals — обратная совместимость не ломается.
"""
from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")  # без дисплея
import matplotlib.pyplot as plt

from .charts import PALETTE
from .themes import THEMES
from .themes import get_palette as get_theme_palette


def get_visuals_config(p) -> dict:
    """Получить конфиг визуализации из пайплайна с дефолтами."""
    visuals: dict[str, Any] = {}
    if hasattr(p, "config") and p.config is not None:
        if hasattr(p.config, "visuals"):
            visuals = p.config.visuals or {}
        elif isinstance(p.config, dict):
            visuals = p.config.get("visuals", {})
    if not visuals and hasattr(p, "args"):
        # fallback to defaults
        visuals = {
            "theme": "banking_light",
            "dpi": 300,
            "font_family": "DejaVu Sans",
            "palette": "banking",
            "language": "ru",
            "show_source": True,
            "show_watermark": False,
            "chart_width_inches": 10,
            "chart_height_inches": 6,
        }
    return visuals


def apply_visuals_config(p=None) -> None:
    """Применить настройки визуализации из конфига к matplotlib.

    Args:
        p: Pipeline object (optional). Если не передан, используются дефолты.
    """
    if p is not None:
        visuals = get_visuals_config(p)
    else:
        visuals = {
            "theme": "banking_light",
            "dpi": 300,
            "font_family": "DejaVu Sans",
            "palette": "banking",
            "language": "ru",
            "show_source": True,
            "show_watermark": False,
            "chart_width_inches": 10,
            "chart_height_inches": 6,
        }
    theme_name = visuals.get("theme", "banking_light")
    dpi = visuals.get("dpi", 300)
    font_family = visuals.get("font_family", "DejaVu Sans")
    palette_name = visuals.get("palette", "banking")

    theme = THEMES.get(theme_name, THEMES["banking_light"])
    get_theme_palette(palette_name)

    plt.rcParams.update({
        "font.family": font_family,
        "font.size": 10,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "axes.edgecolor": theme.get("axes.edgecolor", PALETTE["grid"]),
        "axes.labelcolor": theme.get("axes.labelcolor", PALETTE["slate"]),
        "axes.titlecolor": theme.get("axes.titlecolor", PALETTE["navy"]),
        "xtick.color": theme.get("xtick.color", PALETTE["muted"]),
        "ytick.color": theme.get("ytick.color", PALETTE["muted"]),
        "grid.color": theme.get("grid.color", PALETTE["grid"]),
        "grid.alpha": theme.get("grid.alpha", 0.7),
        "figure.facecolor": theme.get("figure.facecolor", PALETTE["white"]),
        "savefig.facecolor": theme.get("figure.facecolor", PALETTE["white"]),
        "savefig.dpi": dpi,
    })


# Backward compatibility alias
setup_matplotlib = apply_visuals_config
