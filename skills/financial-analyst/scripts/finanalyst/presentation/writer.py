"""Точка входа записи PPTX: write_pptx().

Перенесено из reporting.py (улучшение 01). reporting.py оставляет обратносовместимую
обёртку, delegating в эту функцию.
"""

from __future__ import annotations

from pathlib import Path

from .builder import DeckBuilder
from .models import DeckBuildContext


def write_pptx(report, path: Path, template_path=None, mode=None,
               chart_specs: dict | None = None) -> Path:
    """Записать PPTX-отчёт.

    Обратная совместимость: сигнатура та же, что была в reporting.py.
    Все PPTX-специфичные функции живут в пакете presentation/.
    """
    path = Path(path)
    mode = mode or report.meta.get("presentation_mode") or "balanced"
    presentation_cfg = report.meta.get("presentation") or {}
    branding = report.meta.get("branding") or {}
    chart_specs = chart_specs or report.chart_specs or {}
    # Шаблон может прийти либо аргументом (прямой вызов write_pptx),
    # либо через meta (write_reports -> WRITERS вызывает только с report/path).
    # Раньше reporting.write_pptx читал meta["pptx_template"] — сохраняем это.
    if template_path is None:
        template_path = (
            report.meta.get("pptx_template")
            or presentation_cfg.get("template")
        )

    ctx = DeckBuildContext(
        report=report,
        plan={},
        mode=mode,
        presentation_cfg=presentation_cfg,
        branding=branding,
        chart_specs=chart_specs,
        template_path=template_path,
        max_slides=presentation_cfg.get("max_slides"),
        include_kpi_slide=presentation_cfg.get("include_kpi_slide", True),
        native_charts=presentation_cfg.get("native_charts", True),
    )

    builder = DeckBuilder(ctx)
    builder.build(path)
    return path
