"""Макет слайда сравнения двух срезов."""

from __future__ import annotations

from ..models import SlideRenderSpec
from ..quality import PPTX_BODY_PT, PPTX_SAFE_MARGIN, PPTX_SMALL_PT, PPTX_TITLE_PT, _safe_add_textbox


class ComparisonLayout:
    """Макет сравнения базового и целевого среза (Bridge/PVM)."""

    def render(self, slide, spec: SlideRenderSpec, ctx) -> None:
        slide_width = (ctx.prs.slide_width or 13.333)
        slide_height = (ctx.prs.slide_height or 7.5)
        margin = PPTX_SAFE_MARGIN
        content_width = slide_width - 2 * margin
        content_top = margin + 0.9 + 0.3
        content_bottom = slide_height - margin - 0.5

        _safe_add_textbox(
            slide, margin, margin, content_width, 0.9,
            spec.headline, PPTX_TITLE_PT, bold=True,
        )
        if spec.bullets:
            text = "\n".join(f"• {b}" for b in spec.bullets[:5])
            _safe_add_textbox(
                slide, margin, content_top, content_width, content_bottom - content_top,
                text, PPTX_BODY_PT,
            )
        if spec.insight:
            _safe_add_textbox(
                slide, margin, content_bottom - 0.35, content_width, 0.3,
                spec.insight, PPTX_SMALL_PT, color_key="secondary",
            )
