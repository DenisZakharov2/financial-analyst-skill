"""Тесты системы визуализации (P1-0: темы, экспорт графиков).

Проверяют:
- THEMES содержит banking_light, banking_dark, minimal
- get_palette возвращает палитру
- apply_theme применяет тему к фигуре (цвета, сетка, сплайны)
- save_presentation_chart сохраняет PNG+SVG, DPI=300, подпись источника
- Неизвестная тема — fallback на banking_light
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import pytest

matplotlib.use("Agg")

from finanalyst.visuals.export import apply_theme, add_footer, save_presentation_chart
from finanalyst.visuals.themes import THEMES, PALETTES, get_palette


class TestThemes:
    def test_themes_contain_expected(self):
        assert "banking_light" in THEMES
        assert "banking_dark" in THEMES
        assert "minimal" in THEMES

    def test_banking_light_colors(self):
        theme = THEMES["banking_light"]
        assert theme["figure.facecolor"] == "#FFFFFF"
        assert theme["grid.color"] == "#E5E8E8"
        assert theme["axes.spines.top"] is False
        assert theme["axes.spines.right"] is False

    def test_get_palette_default(self):
        palette = get_palette()
        assert palette == PALETTES["banking"]
        assert len(palette) >= 4

    def test_get_palette_unknown_fallback(self):
        palette = get_palette("nonexistent_palette")
        assert palette == PALETTES["banking"]


class TestApplyTheme:
    def test_apply_theme_banking_light(self):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        apply_theme(fig, "banking_light")
        # figure facecolor — белый (RGBA = 1,1,1,1)
        r, g, b, a = fig.get_facecolor()
        assert (r, g, b) == (1.0, 1.0, 1.0)
        # axes spines
        assert ax.spines["top"].get_visible() is False
        assert ax.spines["right"].get_visible() is False
        plt.close(fig)

    def test_apply_theme_banking_dark(self):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        apply_theme(fig, "banking_dark")
        assert ax.spines["top"].get_visible() is False
        plt.close(fig)

    def test_apply_theme_unknown_fallback(self):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        # Неизвестная тема не должна падать — fallback на banking_light
        apply_theme(fig, "nonexistent_theme")
        assert ax.spines["top"].get_visible() is False
        plt.close(fig)


class TestAddFooter:
    def test_add_footer_contains_source_and_date(self):
        fig, ax = plt.subplots()
        add_footer(fig, "portfolio", theme="banking_light")
        texts = [t.get_text() for t in fig.texts]
        footer_text = [t for t in texts if "Источник:" in t]
        assert len(footer_text) == 1
        assert "portfolio" in footer_text[0]
        assert "Financial Analyst Skill" in footer_text[0]
        plt.close(fig)


class TestSavePresentationChart:
    def test_saves_png_and_svg(self, tmp_path: Path):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        out = tmp_path / "chart"
        saved = save_presentation_chart(
            fig,
            out,
            title="Тестовый график",
            subtitle="Подзаголовок",
            source="portfolio",
            theme="banking_light",
            dpi=300,
            formats=["png", "svg"],
        )
        assert len(saved) == 2
        png_path = tmp_path / "chart.png"
        svg_path = tmp_path / "chart.svg"
        assert png_path.exists()
        assert svg_path.exists()
        assert png_path in saved
        assert svg_path in saved
        # Размер файла PNG > 0 (реальный obraz)
        assert png_path.stat().st_size > 1000
        assert svg_path.stat().st_size > 100
        plt.close(fig)

    def test_default_format_is_png(self, tmp_path: Path):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        out = tmp_path / "chart_default"
        saved = save_presentation_chart(fig, out, title="График")
        assert len(saved) == 1
        assert saved[0].suffix == ".png"
        assert saved[0].exists()
        plt.close(fig)

    def test_title_and_subtitle_applied(self, tmp_path: Path):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        out = tmp_path / "chart_titled"
        save_presentation_chart(
            fig, out, title="Заголовок", subtitle="Подзаголовок", source="test"
        )
        # Проверяем, что заголовок установлен на eerste оси
        assert ax.get_title() == "Заголовок"
        plt.close(fig)

    def test_figure_closed_after_save(self):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        out = Path("/tmp/fa_visual_test_chart")
        save_presentation_chart(fig, out, formats=["png"])
        # Фигура должна быть закрыта (не видна в plt.get_fignums())
        import matplotlib.pyplot as _plt
        assert fig.number not in _plt.get_fignums()
        # Убираем файл
        png = Path("/tmp/fa_visual_test_chart.png")
        if png.exists():
            png.unlink()

    def test_invalid_format_raises(self, tmp_path: Path):
        fig, ax = plt.subplots()
        ax.plot([1, 2, 3], [1, 2, 3])
        out = tmp_path / "chart_bad"
        with pytest.raises(Exception):
            save_presentation_chart(fig, out, formats=["bad_format_xyz"])
        plt.close(fig)
