"""Макет слайда с таблицей."""

from __future__ import annotations

from ..models import SlideRenderSpec
from ..quality import (
    PPTX_SAFE_MARGIN,
    PPTX_TITLE_PT,
    _safe_add_textbox,
)


class TableLayout:
    """Макет со столбчатой таблицей."""

    def render(self, slide, spec: SlideRenderSpec, ctx) -> None:
        slide_width = (ctx.prs.slide_width or 13.333)
        _safe_add_textbox(
            slide, PPTX_SAFE_MARGIN, PPTX_SAFE_MARGIN,
            slide_width - 2 * PPTX_SAFE_MARGIN, 0.9,
            spec.headline, PPTX_TITLE_PT, bold=True,
        )
