"""Промежуточные модели для сборки PPTX-колоды.

SlideRenderSpec — нормализованное описание одного слайда, независимое от
версии deck-plan (2.0 / 2.1). DeckBuilder принимает список spec'ов и
рендерит их в python-pptx Presentation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SlideRenderSpec:
    """Нормализованное описание одного слайда презентации."""

    kind: str
    headline: str
    bullets: list[str] | None = None
    insight: str | None = None
    note: str | None = None
    source: str | None = None
    chart_name: str | None = None
    section_name: str | None = None
    appendix: bool = False
    emphasis: str = "normal"
    raw: dict[str, Any] | None = None  # оригинальный слайд из плана


@dataclass
class DeckBuildContext:
    """Контекст сборки колоды: отчёт, план, режим, брендинг, конфиг."""

    report: Any
    plan: dict[str, Any]
    mode: str
    presentation_cfg: dict[str, Any]
    branding: dict[str, Any]
    chart_specs: dict[str, dict] = field(default_factory=dict)
    template_path: str | None = None
    max_slides: int | None = None
    include_kpi_slide: bool = True
    native_charts: bool = True
