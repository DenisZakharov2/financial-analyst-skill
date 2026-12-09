"""Макеты слайдов PPTX (категории раскладки контента)."""

from .base import BaseLayout
from .kpi import KPILayout
from .chart import ChartLayout
from .table import TableLayout
from .bullets import BulletsLayout
from .insights import InsightsLayout
from .recommendation import RecommendationLayout
from .comparison import ComparisonLayout

__all__ = [
    "BaseLayout",
    "KPILayout",
    "ChartLayout",
    "TableLayout",
    "BulletsLayout",
    "InsightsLayout",
    "RecommendationLayout",
    "ComparisonLayout",
]

LAYOUT_REGISTRY: dict[str, type] = {
    "title": BaseLayout,
    "agenda": BaseLayout,
    "kpi": KPILayout,
    "chart": ChartLayout,
    "table": TableLayout,
    "bullets": BulletsLayout,
    "insights": InsightsLayout,
    "comparison": ComparisonLayout,
    "waterfall": ChartLayout,
    "recommendation": RecommendationLayout,
    "appendix": BaseLayout,
    "two_column": BaseLayout,
    "quote": BaseLayout,
}


def get_layout(kind: str) -> type:
    """Вернуть класс макета по kind (по умолчанию BaseLayout)."""
    return LAYOUT_REGISTRY.get(kind, BaseLayout)
