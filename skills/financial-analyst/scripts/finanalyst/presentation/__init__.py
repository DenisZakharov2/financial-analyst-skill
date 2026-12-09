"""Пакет presentation: генерация PPTX-презентаций.

Выделен из reporting.py (улучшение 01 код-ревью). Содержит только PPTX-специфичную
логику: модели слайдов, layouts, builder, нативные графики, запись PPTX,
авточерновик колоды и оценка качества (улучшение 02).
reporting.py оставляет обратносовместимый API.
"""

from .builder import DeckBuilder
from .draft import draft_deck_plan, score_deck_plan, validate_deck_plan
from .models import DeckBuildContext, SlideRenderSpec
from .writer import write_pptx

__all__ = [
    "DeckBuilder",
    "SlideRenderSpec",
    "DeckBuildContext",
    "write_pptx",
    "draft_deck_plan",
    "score_deck_plan",
    "validate_deck_plan",
]
