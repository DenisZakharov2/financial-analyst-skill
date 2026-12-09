"""DeckBuilder: сборка PPTX-колоды из набора SlideRenderSpec.

Перенесено из reporting.py (улучшение 01 код-ревью). Инкапсулирует всю PPTX-специфичную
логику: создание слайдов, отрисовка заголовков, таблиц, графиков, карточек KPI,
оглавления, инсайтов, футеров.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pptx import Presentation as _Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches

from .models import DeckBuildContext
from .native_charts import _add_kpi_cards, _add_native_chart, _split_dataframe_for_slides
from .quality import (
    PPTX_BODY_PT,
    PPTX_LINE_IN,
    PPTX_SAFE_MARGIN,
    PPTX_SMALL_PT,
    PPTX_TABLE_HEADER_IN,
    PPTX_TABLE_ROW_IN,
    PPTX_TITLE_PT,
    TABLE_CELL_FILL,
    TABLE_HEADER_FILL,
    _apply_text_style,
    _chart_title,
    _clip_text,
    _fill_cell,
    _insight_line,
    _safe_add_textbox,
)


# column_title lives in reporting.py (avoid circular import at module level)
def _column_title(column: str) -> str:
    from ..reporting import column_title
    return column_title(column)


def _numeric_positions(frame):
    import pandas as pd
    return {index for index, column in enumerate(frame.columns)
            if pd.api.types.is_numeric_dtype(frame[column])}


def _column_widths(columns, total_width):
    count = len(columns)
    if count == 0:
        return []
    if count == 1:
        return [total_width]
    if count == 2:
        return [total_width * 0.6, total_width * 0.4]
    first_share = 0.28 if count >= 4 else 0.4
    rest = (total_width * (1 - first_share)) / (count - 1)
    return [total_width * first_share] + [rest] * (count - 1)


def _fmt_num(value, digits: int = 2) -> str:
    import math

    import numpy as np

    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "—"
    if isinstance(value, (int, np.integer)):
        return f"{int(value):,}".replace(",", " ")
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return "—"
    if number != 0 and abs(number) < 10 ** -digits:
        digits = min(8, max(digits, int(-math.floor(math.log10(abs(number)))) + 1))
    text = f"{number:,.{digits}f}".replace(",", " ").replace(".", ",")
    return text


def _fmt_cell(value, column: str = "") -> str:
    import pandas as pd

    if hasattr(value, 'strftime') and hasattr(value, 'year') and hasattr(value, 'month') and hasattr(value, 'day'):
        try:
            return f"{int(value.day):02d}.{int(value.month):02d}.{int(value.year):04d}"
        except (AttributeError, ValueError):
            pass
    if isinstance(value, str):
        return value
    if column.endswith("_pct") or column in {"share_pct", "from_start_pct", "stage_pct"}:
        formatted = _fmt_num(value, digits=2)
        return "—" if formatted == "—" else f"{formatted} %"
    if column == "_z":
        if pd.isna(value):
            return "—"
        return f"{float(value):.2f}".replace(".", ",")
    return _fmt_num(value)


class DeckBuilder:
    """Строит PPTX-презентацию из отчёта, плана и конфига."""

    def __init__(self, ctx: DeckBuildContext):
        self.ctx = ctx
        self.report = ctx.report
        self.plan = ctx.plan
        self.mode = ctx.mode
        self.presentation_cfg = ctx.presentation_cfg
        self.branding = ctx.branding
        self.chart_specs = ctx.chart_specs or {}
        self.font_family: str | None = None

    def build(self, path: Path):
        """Собрать презентацию, сохранить в ``path`` и вернуть объект Presentation."""
        template_path = self.ctx.template_path
        if template_path:
            template_path_obj = Path(template_path)
            if not template_path_obj.exists():
                raise ValueError(f"Шаблон PPTX не найден: {template_path_obj}")
            prs = _Presentation(str(template_path_obj))
            self.font_family = None  # шрифт и фон берутся из темы шаблона
        else:
            prs = _Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            self.font_family = "Calibri"

        blank_layout = next(
            (layout for layout in prs.slide_layouts
             if layout.name.strip().lower() in {"blank", "пустой"}),
            prs.slide_layouts[-1],
        )

        slide_width = (prs.slide_width or Inches(13.333)) / 914400
        slide_height = (prs.slide_height or Inches(7.5)) / 914400
        margin = PPTX_SAFE_MARGIN
        content_width = slide_width - 2 * margin
        title_top = margin
        title_height = 0.9
        content_top = title_top + title_height + 0.3
        footer_top = slide_height - margin - 0.3
        content_bottom = footer_top - 0.2

        def add_title(slide, text: str) -> None:
            _safe_add_textbox(slide, margin, title_top, content_width, title_height,
                              _clip_text(text, 120), PPTX_TITLE_PT, bold=True,
                              font_family=self.font_family)

        def add_footer(slide) -> None:
            footer = self.branding.get("footer_text", "Financial Analyst Skill")
            box = _safe_add_textbox(slide, slide_width - margin - 0.9, footer_top, 0.9, 0.3,
                                    footer, PPTX_SMALL_PT, color_key="muted",
                                    font_family=self.font_family)
            box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT

        # Титульный слайд
        slide = prs.slides.add_slide(blank_layout)
        add_title(slide, self.report.title)
        if self.report.subtitle:
            _safe_add_textbox(slide, margin, title_top + title_height + 0.1, content_width, 0.4,
                              _clip_text(self.report.subtitle, 120), PPTX_BODY_PT,
                              color_key="secondary", font_family=self.font_family)
        footer_text = (f"{self._report_timestamp('%d.%m.%Y')} · "
                       f"financial-analyst {self.report.meta.get('version', '')}").strip()
        _safe_add_textbox(slide, margin, footer_top, content_width - 0.9, 0.3,
                          footer_text, PPTX_SMALL_PT, color_key="muted",
                          font_family=self.font_family)
        add_footer(slide)

        # KPI-слайд
        include_kpi = self.presentation_cfg.get("include_kpi_slide", True)
        if include_kpi and self.report.headline:
            slide = prs.slides.add_slide(blank_layout)
            add_title(slide, "Ключевые показатели")
            _add_kpi_cards(slide, self.report.headline[:6], margin, content_top,
                           content_width, content_bottom - content_top, self.font_family)
            add_footer(slide)

        content_sections = [(name, frame) for name, frame, _ in self.report.sections
                            if frame is not None and not frame.empty]
        charts = [(name, chart_path) for name, chart_path in self.report.charts.items()
                  if chart_path is not None and Path(chart_path).exists()]

        # Режим board: особый порядок разделов
        if self.mode == "board":
            def section_order(item):
                name = item[0].lower()
                if any(k in name for k in ("инсайт", "insight", "вывод")):
                    return 0
                if any(k in name for k in ("миграц", "водопад", "pvm", "bridge")):
                    return 1
                if any(k in name for k in ("пар", "portfolio", "par")):
                    return 2
                return 3

            def chart_order(item):
                name = item[0].lower()
                if any(k in name for k in ("миграц", "водопад", "pvm", "bridge")):
                    return 0
                if any(k in name for k in ("пар", "portfolio", "par")):
                    return 1
                return 2

            content_sections.sort(key=section_order)
            charts.sort(key=chart_order)

            slides_added = 1  # титльный слайд
            if include_kpi and self.report.headline:
                slides_added += 1  # KPI-слайд
            insights = getattr(self.report, "insights", []) or []
            if self.mode == "board" and insights:
                slide = prs.slides.add_slide(blank_layout)
                slides_added += 1
                add_title(slide, "Инсайты и выводы")
                insight_texts = []
                for ins in insights[:4]:
                    driver = str(ins.get("driver", "") or "").strip()
                    value = str(ins.get("value", "") or "").strip()
                    sev = str(ins.get("severity", "") or "").strip()
                    if driver and value:
                        insight_texts.append(f"• {driver}: {value} ({sev})")
                    elif driver:
                        insight_texts.append(f"• {driver} ({sev})")
                if insight_texts:
                    _safe_add_textbox(
                        slide, margin, content_top, content_width,
                        content_bottom - content_top, "\n".join(insight_texts),
                        PPTX_BODY_PT, font_family=self.font_family
                    )
                add_footer(slide)

        # Содержание, если много разделов
        if len(content_sections) + len(charts) > 4:
            names = [name for name, _ in content_sections]
            names += [_chart_title(name) for name, _ in charts]
            limit = max(1, int((content_bottom - content_top) // PPTX_LINE_IN))
            slide = prs.slides.add_slide(blank_layout)
            add_title(slide, "Содержание")
            _safe_add_textbox(slide, margin + 0.2, content_top, content_width - 0.4,
                              content_bottom - content_top, "\n".join(names[:limit]),
                              PPTX_BODY_PT, font_family=self.font_family)
            add_footer(slide)

        # Режим задаёт плотность таблиц и лимит слайдов.
        max_rows = {"executive": 10, "keynote": 6}.get(self.mode, 8)
        max_cols = {"executive": 7, "keynote": 5}.get(self.mode, 6)
        fit_rows = int((content_bottom - content_top - PPTX_TABLE_HEADER_IN) // PPTX_TABLE_ROW_IN)
        max_rows = max(2, min(max_rows, fit_rows))
        max_slides = int(self.presentation_cfg.get("max_slides", 12))
        slides_limit = max_slides if self.mode == "board" else None

        slides_added = 1  # титльный слайд уже добавлен
        if include_kpi and self.report.headline:
            slides_added += 1  # KPI-слайд
        if self.mode == "board":
            insights = getattr(self.report, "insights", []) or []
            if insights:
                slides_added += 1  # слайд инсайтов
        if len(content_sections) + len(charts) > 4:
            slides_added += 1  # слайд содержания

        for name, frame in content_sections:
            if slides_limit is not None and slides_added >= slides_limit:
                break
            parts = _split_dataframe_for_slides(frame, max_rows=max_rows, max_cols=max_cols)
            for index, part in enumerate(parts):
                if slides_limit is not None and slides_added >= slides_limit:
                    break
                slide = prs.slides.add_slide(blank_layout)
                slides_added += 1
                title = name if len(parts) == 1 else f"{name} ({index + 1}/{len(parts)})"
                add_title(slide, title)

                rows = len(part) + 1
                table_height = PPTX_TABLE_HEADER_IN + PPTX_TABLE_ROW_IN * len(part)
                shape = slide.shapes.add_table(rows, len(part.columns), Inches(margin),
                                               Inches(content_top), Inches(content_width),
                                               Inches(table_height))
                table = shape.table
                table.first_row = True
                table.horz_banding = False
                widths = _column_widths([str(column) for column in part.columns], content_width)
                for j, width in enumerate(widths):
                    exact = content_width - sum(widths[:j]) if j == len(widths) - 1 else width
                    table.columns[j].width = Inches(exact)
                limits = [max(6, int((width - 0.2) / 0.085)) for width in widths]
                numeric = _numeric_positions(part)
                for j, column in enumerate(part.columns):
                    cell = table.cell(0, j)
                    cell.text = _clip_text(_column_title(column), limits[j] * 2)
                    _fill_cell(cell, TABLE_HEADER_FILL)
                    for paragraph in cell.text_frame.paragraphs:
                        _apply_text_style(paragraph, PPTX_SMALL_PT, bold=True,
                                          font_family=self.font_family)
                        paragraph.alignment = PP_ALIGN.RIGHT if j in numeric else PP_ALIGN.LEFT
                for i, row in enumerate(part.itertuples(index=False), start=1):
                    for j, column in enumerate(part.columns):
                        cell = table.cell(i, j)
                        cell.text = _clip_text(_fmt_cell(row[j], column), limits[j])
                        _fill_cell(cell, TABLE_CELL_FILL)
                        for paragraph in cell.text_frame.paragraphs:
                            _apply_text_style(paragraph, PPTX_SMALL_PT,
                                              font_family=self.font_family)
                            if j in numeric:
                                paragraph.alignment = PP_ALIGN.RIGHT
                add_footer(slide)

        for name, chart_path in charts:
            if slides_limit is not None and slides_added >= slides_limit:
                break
            slide = prs.slides.add_slide(blank_layout)
            slides_added += 1
            add_title(slide, _chart_title(name))

            spec = self.chart_specs.get(name)
            if spec and self.presentation_cfg.get("native_charts", True):
                _add_native_chart(slide, spec, margin, content_top, content_width,
                                  content_bottom - content_top, self.font_family)
            else:
                insight = _insight_line(getattr(self.report, "insights", []))
                reserve = 0.4 if (insight and self.mode != "executive") else 0.0
                available_height = content_bottom - content_top - reserve

                from PIL import Image as PILImage
                iw: float
                ih: float
                try:
                    with PILImage.open(chart_path) as image:
                        iw, ih = image.size
                except Exception:
                    iw, ih = float(content_width), float(max(1.0, available_height))
                ratio = min(content_width / iw, max(1.0, available_height) / ih)
                image_width, image_height = iw * ratio, ih * ratio
                left = margin + (content_width - image_width) / 2
                slide.shapes.add_picture(
                    str(chart_path), Inches(left), Inches(content_top),
                    width=Inches(image_width), height=Inches(image_height)
                )

                if insight and self.mode != "executive":
                    _safe_add_textbox(
                        slide, margin, content_bottom - 0.35, content_width, 0.3,
                        _clip_text(insight, 140), PPTX_SMALL_PT,
                        color_key="secondary", font_family=self.font_family
                    )

            add_footer(slide)

            source = spec.get("source") if spec else ""
            if source:
                _safe_add_textbox(
                    slide, margin, content_bottom - 0.3, content_width, 0.25,
                    f"Источник: {source}", PPTX_SMALL_PT,
                    color_key="muted", font_family=self.font_family
                )

        # Нативные графики для specs без PNG
        chart_names = {name for name, _ in charts}
        for name, spec in self.chart_specs.items():
            if slides_limit is not None and slides_added >= slides_limit:
                break
            if name in chart_names:
                continue
            slide = prs.slides.add_slide(blank_layout)
            slides_added += 1
            add_title(slide, spec.get("title", _chart_title(name)))
            _add_native_chart(slide, spec, margin, content_top, content_width,
                              content_bottom - content_top, self.font_family)
            add_footer(slide)

            source = spec.get("source") if spec else ""
            if source:
                _safe_add_textbox(
                    slide, margin, content_bottom - 0.3, content_width, 0.25,
                    f"Источник: {source}", PPTX_SMALL_PT,
                    color_key="muted", font_family=self.font_family
                )

        prs.save(str(path))
        return prs

    def _report_timestamp(self, fmt: str = "%d.%m.%Y") -> str:
        generated_at = self.report.meta.get("generated_at")
        if generated_at:
            try:
                dt = datetime.fromisoformat(str(generated_at).replace('Z', '+00:00'))
            except (ValueError, AttributeError):
                dt = datetime.now()
        else:
            dt = datetime.now()
        if fmt == "%d.%m.%Y":
            return f"{dt.day:02d}.{dt.month:02d}.{dt.year:04d}"
        elif fmt == "%d.%m.%Y %H:%M":
            return f"{dt.day:02d}.{dt.month:02d}.{dt.year:04d} {dt.hour:02d}:{dt.minute:02d}"
        else:
            return dt.strftime(fmt)

