from __future__ import annotations
from ..pipeline import _Pipeline
from ..utils import headline_row, records




def _stage_plugins(p: _Pipeline) -> None:
    """Загрузка и выполнение пользовательских плагинов метрик.

    Выполняется после загрузки данных и контроля качества, но до расчёта основных метрик.
    Плагины могут добавлять свои разделы в отчёт и метрики в payload.
    """
    plugins_config = p.config.plugins
    if not plugins_config:
        return

