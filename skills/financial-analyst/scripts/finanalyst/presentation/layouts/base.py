"""Базовый макет слайда."""

from __future__ import annotations

from pptx.util import Inches, Pt

from ..models import SlideRenderSpec
from ..quality import PPTX_BODY_PT, PPTX_SAFE_MARGIN, PPTX_SMALL_PT, PPTX_TITLE_PT, _rgb, _safe_add_textbox


class BaseLayout:
    """Базовый макет: заголовок + опциональный контент + футер."""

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

        # Заголовок
        _safe_add_textbox(
            slide,
            margin,
            title_top,
            content_width,
            title_height,
            spec.headline,
            PPTX_TITLE_PT,
            bold=True,
        )

        # Контент (по умолчанию — bullets)
        if spec.bullets:
            text = "\n".join(f"• {b}" for b in spec.bullets[:5])
            _safe_add_textbox(
                slide,
                margin,
                content_top,
                content_width,
                content_bottom - content_top,
                text,
                PPTX_BODY_PT,
            )

        if spec.insight:
            _safe_add_textbox(
                slide,
                margin,
                content_bottom - 0.35,
                content_width,
                0.3,
                spec.insight,
                PPTX_SMALL_PT,
                color_key="secondary",
            )

        # Футер
        self._add_footer(slide, slide_width, slide_height, margin, footer_top, ctx)

    def _add_footer(self, slide, slide_width, slide_height, margin, footer_top, ctx) -> None:
        from pptx.enum.text import PP_ALIGN

        footer = ctx.branding.get("footer_text", "Financial Analyst Skill")
        box = _safe_add_textbox(
            slide,
            slide_width - margin - 0.9,
            footer_top,
            0.9,
            0.3,
            footer,
            PPTX_SMALL_PT,
            color_key="muted",
        )
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
