"""Нативные графики PowerPoint и KPI-карточки.

Перенесено из reporting.py (улучшение 01). Все функции работают с
объектами python-pptx напрямую.
"""

from __future__ import annotations

from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_DATA_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from ..presentation.quality import PPTX_FONT_FAMILY, PPTX_SMALL_PT, _clip_text, _rgb


def _add_kpi_cards(slide, kpis: list[dict], left: float, top: float,
                   width: float, height: float, font_family: str | None) -> None:
    """Карточки KPI: до 6 карточек в 2 строки по 3, без наложений, одинакового размера."""
    colors = {
        "positive": RGBColor(0x19, 0x6F, 0x3D),
        "negative": RGBColor(0xC0, 0x39, 0x2B),
        "neutral": RGBColor(0x1B, 0x4F, 0x72),
    }

    card_w = width / 3 - 0.15
    card_h = min(1.7, height / 2 - 0.15)
    gap_x = 0.15
    gap_y = 0.15
    start_x = left + 0.15
    start_y = top

    for i, kpi in enumerate(kpis[:6]):
        row, col = divmod(i, 3)
        cx = start_x + col * (card_w + gap_x)
        cy = start_y + row * (card_h + gap_y)

        shape = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(cx), Inches(cy), Inches(card_w), Inches(card_h)
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(0xF8, 0xF9, 0xF9)
        shape.line.color.rgb = RGBColor(0xE5, 0xE8, 0xE8)
        shape.adjustments[0] = 0.1

        tf = shape.text_frame
        tf.word_wrap = True
        tf.auto_size = None
        tf.margin_left = Inches(0.1)
        tf.margin_right = Inches(0.1)
        tf.margin_top = Inches(0.12)
        tf.margin_bottom = Inches(0.12)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE

        p = tf.paragraphs[0]
        p.text = str(kpi.get("value", "—"))
        p.font.size = Pt(24)
        p.font.bold = True
        p.font.color.rgb = colors.get(kpi.get("sentiment", "neutral"), colors["neutral"])
        p.font.name = font_family
        p.alignment = PP_ALIGN.CENTER

        p2 = tf.add_paragraph()
        p2.text = _clip_text(kpi.get("label", ""), 22)
        p2.font.size = Pt(11)
        p2.font.color.rgb = RGBColor(0x2C, 0x3E, 0x50)
        p2.font.name = font_family
        p2.alignment = PP_ALIGN.CENTER
        p2.space_before = Pt(4)

        if kpi.get("delta"):
            p3 = tf.add_paragraph()
            p3.text = str(kpi["delta"])
            p3.font.size = Pt(10)
            p3.font.color.rgb = colors.get(kpi.get("sentiment", "neutral"), colors["neutral"])
            p3.font.name = font_family
            p3.alignment = PP_ALIGN.CENTER


def _add_native_chart(slide, spec: dict, left: float, top: float,
                      width: float, height: float, font_family: str | None) -> None:
    """Нативный график PowerPoint (вместо PNG) для категорийных данных."""
    chart_type = spec.get("type", "column")
    categories = spec.get("categories", [])
    series = spec.get("series", {})
    title = spec.get("title", "")
    show_labels = spec.get("show_data_labels", False)
    legend_pos = spec.get("legend_position", "bottom")

    type_map = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE,
        "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
    }
    xl_type = type_map.get(chart_type, XL_CHART_TYPE.COLUMN_CLUSTERED)

    safe_categories = [_clip_text(c, 18) for c in categories]
    chart_data = CategoryChartData()
    chart_data.categories = safe_categories
    for name, values in series.items():
        chart_data.add_series(_clip_text(name, 22), values)

    graphic_frame = slide.shapes.add_chart(
        xl_type,
        Inches(left), Inches(top), Inches(width), Inches(height),
        chart_data,
    )
    chart = graphic_frame.chart

    if legend_pos == "none" or len(series) <= 1:
        chart.has_legend = False
    else:
        chart.has_legend = True
        pos_map = {"bottom": XL_LEGEND_POSITION.BOTTOM, "right": XL_LEGEND_POSITION.RIGHT}
        chart.legend.position = pos_map.get(legend_pos, XL_LEGEND_POSITION.BOTTOM)
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)

    if title:
        chart.has_title = True
        chart.chart_title.text_frame.text = _clip_text(title, 60)
        chart.chart_title.text_frame.paragraphs[0].font.size = Pt(14)

    if show_labels and len(categories) <= 8:
        plot = chart.plots[0]
        plot.has_data_labels = True
        data_labels = plot.data_labels
        data_labels.font.size = Pt(9)
        data_labels.font.bold = False
        data_labels.position = XL_DATA_LABEL_POSITION.OUTSIDE_END

    if chart.category_axis:
        chart.category_axis.tick_labels.font.size = Pt(10)
    if chart.value_axis:
        chart.value_axis.tick_labels.font.size = Pt(10)
        chart.value_axis.has_major_gridlines = True


def _split_dataframe_for_slides(frame, max_rows: int = 8, max_cols: int = 6):
    """Разбить таблицу на части, которые помещаются на слайд."""
    import pandas as pd

    if frame.empty:
        return []
    parts = []
    columns = list(frame.columns[:max_cols])
    for start in range(0, len(frame), max_rows):
        parts.append(frame.iloc[start:start + max_rows][columns].copy())
    return parts
