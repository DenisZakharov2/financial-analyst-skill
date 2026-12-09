"""Макет слайда с графиком."""

from __future__ import annotations

from ..models import SlideRenderSpec
from ..quality import PPTX_BODY_PT, PPTX_SAFE_MARGIN, PPTX_SMALL_PT, PPTX_TITLE_PT, _clip_text, _safe_add_textbox


class ChartLayout:
    """Макет со встроенным графиком (PNG или нативный)."""

    def render(self, slide, spec: SlideRenderSpec, ctx) -> None:
        slide_width = (ctx.prs.slide_width or 13.333)  # placeholder, переопределяется в builder
        # Отрисовка происходит в DeckBuilder через native_charts/writer;
        # этот макет отвечает за заголовок, insight и источник.
        _safe_add_textbox(
            slide, PPTX_SAFE_MARGIN, PPTX_SAFE_MARGIN,
            slide_width - 2 * PPTX_SAFE_MARGIN, 0.9,
            spec.headline, PPTX_TITLE_PT, bold=True,
        )
        if spec.insight:
            _safe_add_textbox(
                slide, PPTX_SAFE_MARGIN, 6.6, slide_width - 2 * PPTX_SAFE_MARGIN, 0.3,
                spec.insight, PPTX_SMALL_PT, color_key="secondary",
            )
        if spec.source:
            _safe_add_textbox(
                slide, PPTX_SAFE_MARGIN, 6.95, slide_width - 2 * PPTX_SAFE_MARGIN, 0.25,
                f"Источник: {spec.source}", PPTX_SMALL_PT, color_key="muted",
            )
