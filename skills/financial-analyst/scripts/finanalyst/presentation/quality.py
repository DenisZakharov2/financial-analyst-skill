"""Проверки качества вёрстки PPTX: safe area, лимиты шрифтов и цветов.

Перенесено из reporting.py (улучшение 01). Жёсткие лимиты из
references/presentation-quality.md: не более трёх размеров и трёх цветов
текста, безопасные поля не менее 0.5 дюйма, отсутствие наложений фигур.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt


# Жёсткие лимиты из references/presentation-quality.md
PPTX_TITLE_PT = 28
PPTX_BODY_PT = 16
PPTX_SMALL_PT = 12
PPTX_SAFE_MARGIN = 0.6  # дюймы; правило требует не меньше 0.5
PPTX_FONT_FAMILY = "Calibri"
PPTX_LINE_IN = 0.27      # строка 16 pt
PPTX_TABLE_ROW_IN = 0.30
PPTX_TABLE_HEADER_IN = 0.50

TEXT_COLORS = {
    "primary": (0x1F, 0x29, 0x37),
    "secondary": (0x37, 0x41, 0x51),
    "muted": (0x6B, 0x72, 0x80),
}
TABLE_HEADER_FILL = (0xF3, 0xF4, 0xF6)
TABLE_CELL_FILL = (0xFF, 0xFF, 0xFF)

# DOCX — те же лимиты: ≤3 размера, ≤3 цвета основного текста
DOCX_SIZES = {"title": 26, "heading": 16, "body": 10, "cell": 9}
DOCX_COLORS = {
    "primary": (0x1F, 0x29, 0x37),
    "secondary": (0x37, 0x41, 0x51),
    "muted": (0x6B, 0x72, 0x80),
}


@dataclass
class SlideBounds:
    """Границы contenarea слайда в дюймах."""

    slide_width: float
    slide_height: float
    margin: float = PPTX_SAFE_MARGIN

    @property
    def content_width(self) -> float:
        return self.slide_width - 2 * self.margin

    @property
    def title_top(self) -> float:
        return self.margin

    @property
    def title_height(self) -> float:
        return 0.9

    @property
    def content_top(self) -> float:
        return self.title_top + self.title_height + 0.3

    @property
    def footer_top(self) -> float:
        return self.slide_height - self.margin - 0.3

    @property
    def content_bottom(self) -> float:
        return self.footer_top - 0.2

    def inside_safe_area(self, left: float, top: float, width: float, height: float) -> bool:
        """True, если прямоугольник полностью внутри safe area."""
        right = left + width
        bottom = top + height
        return (
            left >= self.margin - 0.01
            and top >= self.margin - 0.01
            and right <= self.slide_width - self.margin + 0.01
            and bottom <= self.slide_height - self.margin + 0.01
        )


def check_no_overlaps(boxes: list[tuple[float, float, float, float]]) -> list[str]:
    """Проверить отсутствие наложений между прямоугольниками (left, top, right, bottom).

    Возвращает список описаний пар с наложением (пустой = OK).
    """
    issues: list[str] = []
    from itertools import combinations

    for (a, b) in combinations(boxes, 2):
        overlap_w = min(a[2], b[2]) - max(a[0], b[0])
        overlap_h = min(a[3], b[3]) - max(a[1], b[1])
        if overlap_w > 0.01 and overlap_h > 0.01:
            issues.append(f"наложение: {a} и {b}")
    return issues


def check_font_limits(sizes: set[int], colors: set[str | None]) -> list[str]:
    """Проверить лимиты: не более 3 размеров и 3 цветов текста."""
    issues: list[str] = []
    if len(sizes) > 3:
        issues.append(f"слишком много размеров шрифта: {sorted(sizes)}")
    if None in colors:
        issues.append("параграф без цвета текста")
    if len(colors) > 3:
        issues.append(f"слишком много цветов текста: {sorted(colors)}")
    return issues


# --------------------------------------------------------------------------
# Вспомогательные PPTX-функции (перенесены из reporting.py)
# --------------------------------------------------------------------------

def _rgb(color_key: str) -> RGBColor:
    red, green, blue = TEXT_COLORS.get(color_key, TEXT_COLORS["primary"])
    return RGBColor(red, green, blue)


def _fill_cell(cell, color: tuple[int, int, int]) -> None:
    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor(*color)


def _apply_text_style(paragraph, size_pt: int, bold: bool = False,
                      color_key: str = "primary",
                      font_family: str | None = PPTX_FONT_FAMILY) -> None:
    """Единый стиль текста; не больше трёх размеров и трёх цветов на отчёт."""
    font = paragraph.font
    if font_family:
        font.name = font_family
    font.size = Pt(size_pt)
    font.bold = bold
    font.color.rgb = _rgb(color_key)


def _safe_add_textbox(slide, left: float, top: float, width: float, height: float,
                      text: str, size: int = PPTX_BODY_PT, bold: bool = False,
                      color_key: str = "primary",
                      font_family: str | None = PPTX_FONT_FAMILY):
    """Textbox с переносом строк внутри заранее рассчитанной области слайда."""
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.text = text
    for paragraph in frame.paragraphs:
        _apply_text_style(paragraph, size, bold, color_key, font_family)
    return box


def _clip_text(text: str, limit: int) -> str:
    """Обрезать строку по ширине ячейки: перенос раздувает строку таблицы."""
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _insight_line(insights: list[dict]) -> str | None:
    """Одна строка вывода из insights. Предпочитает high/medium severity."""
    if not insights:
        return None
    candidates = [i for i in insights if str(i.get("severity", "")).lower() in ("high", "medium")]
    item = candidates[0] if candidates else insights[0]
    driver = str(item.get("driver") or "").strip()
    value = str(item.get("value") or "").strip()
    if driver and value:
        return f"{driver}: {value}"
    return driver or value or None


def _rgb_from_hex(hex_str: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    """Распарсить #RRGGBB в кортеж RGB; при ошибке — fallback."""
    if not hex_str or not hex_str.startswith("#") or len(hex_str) != 7:
        return fallback
    try:
        return tuple(int(hex_str[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
    except ValueError:
        return fallback


def _chart_title(name: str) -> str:
    return f"График: {name}"
