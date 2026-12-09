"""Макет KPI-карточек."""

from __future__ import annotations

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from ..models import SlideRenderSpec
from ..quality import PPTX_BODY_PT, PPTX_SAFE_MARGIN, PPTX_SMALL_PT, PPTX_TITLE_PT, _clip_text, _safe_add_textbox


class KPILayout:
    """Карточки KPI: до 6 карточек в 2 строки по 3."""

    CARD_COLORS = {
        "positive": RGBColor(0x19, 0x6F, 0x3D),
        "negative": RGBColor(0xC0, 0x39, 0x2B),
        "neutral": RGBColor(0x1B, 0x4F, 0x72),
    }

    def render(self, slide, spec: SlideRenderSpec, ctx) -> None:
        from pptx.enum.text import PP_ALIGN

        slide_width = (ctx.prs.slide_width or Inches(13.333)) / 914400
        slide_height = (ctx.prs.slide_height or Inches(7.5)) / 914400
        margin = PPTX_SAFE_MARGIN
        content_width = slide_width - 2 * margin
        title_top = margin
        title_height = 0.9
        content_top = title_top + title_height + 0.3
        footer_top = slide_height - margin - 0.3
        content_bottom = footer_top - 0.2

        _safe_add_textbox(
            slide, margin, title_top, content_width, title_height,
            spec.headline, PPTX_TITLE_PT, bold=True,
        )

        kpis = spec.raw.get("kpis", []) if spec.raw else []
        card_w = content_width / 3 - 0.15
        card_h = min(1.7, (content_bottom - content_top) / 2 - 0.15)
        gap_x = 0.15
        gap_y = 0.15
        start_x = margin + 0.15
        start_y = content_top

        for i, kpi in enumerate(kpis[:6]):
            row, col = divmod(i, 3)
            cx = start_x + col * (card_w + gap_x)
            cy = start_y + row * (card_h + gap_y)

            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(cx), Inches(cy), Inches(card_w), Inches(card_h),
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
            p.font.color.rgb = self.CARD_COLORS.get(kpi.get("sentiment", "neutral"), self.CARD_COLORS["neutral"])
            p.font.name = "Calibri"
            p.alignment = PP_ALIGN.CENTER

            p2 = tf.add_paragraph()
            p2.text = _clip_text(kpi.get("label", ""), 22)
            p2.font.size = Pt(11)
            p2.font.color.rgb = RGBColor(0x2C, 0x3E, 0x50)
            p2.font.name = "Calibri"
            p2.alignment = PP_ALIGN.CENTER
            p2.space_before = Pt(4)

            if kpi.get("delta"):
                p3 = tf.add_paragraph()
                p3.text = str(kpi["delta"])
                p3.font.size = Pt(10)
                p3.font.color.rgb = self.CARD_COLORS.get(kpi.get("sentiment", "neutral"), self.CARD_COLORS["neutral"])
                p3.font.name = "Calibri"
                p3.alignment = PP_ALIGN.CENTER

        self._add_footer(slide, slide_width, slide_height, margin, footer_top, ctx)

    def _add_footer(self, slide, slide_width, slide_height, margin, footer_top, ctx) -> None:
        from pptx.enum.text import PP_ALIGN
        from ..quality import _safe_add_textbox

        footer = ctx.branding.get("footer_text", "Financial Analyst Skill")
        box = _safe_add_textbox(
            slide, slide_width - margin - 0.9, footer_top, 0.9, 0.3,
            footer, PPTX_SMALL_PT, color_key="muted",
        )
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
