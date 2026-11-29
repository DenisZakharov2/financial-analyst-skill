"""A/B-тест (--ab-test): считается до контроля качества."""

from __future__ import annotations

import pandas as pd

from ...experiments import run_ab_test
from ..pipeline import _Pipeline
from ..utils import headline_row, records


def _ab_source(tables: dict[str, pd.DataFrame], group_col: str) -> tuple[str | None, pd.DataFrame | None]:
    """Найти таблицу с колонкой групп пилота.

    Порядок предпочтения: ``sales`` (есть сумма и факт сделки), ``clients``,
    ``portfolio``.
    """
    for name in ("sales", "clients", "portfolio"):
        frame = tables.get(name)
        if frame is not None and not frame.empty and group_col in frame.columns:
            return name, frame
    return None, None


def _ab_metric_column(frame: pd.DataFrame, requested: str) -> str | None:
    """Определить колонку метрики: запрошенная либо первая подходящая из типовых."""
    if requested in frame.columns:
        return requested
    for candidate in ("value", "amount", "balance", "revenue"):
        if candidate in frame.columns:
            return candidate
    return None


def _stage_ab_test(p: _Pipeline) -> None:
    """A/B-тест (--ab-test): считается до контроля качества, потому что
    нарушение SRM делает результат теста недействительным, а не предупреждением."""
    if not getattr(p.args, "ab_test", False):
        return
    group_col = getattr(p.args, "ab_group_col", "experiment_group")
    p.ab_group_col = group_col
    ab_source_name, ab_frame = _ab_source(p.tables, group_col)
    if ab_frame is None:
        p.notes.append(
            f"A/B-тест пропущен: в таблицах нет колонки групп «{group_col}»."
        )
        return
    metric_col = _ab_metric_column(ab_frame, getattr(p.args, "ab_metric", "value"))
    if metric_col is None:
        p.notes.append(
            "A/B-тест пропущен: в таблице "
            f"«{ab_source_name}» нет колонки метрики "
            f"(искали «{getattr(p.args, 'ab_metric', 'value')}\", amount, balance, revenue)."
        )
        return
    p.ab_source_name = ab_source_name
    p.ab_result = run_ab_test(
        ab_frame,
        group_col=group_col,
        metric_col=metric_col,
        denominator_col=getattr(p.args, "ab_denominator", None),
        pre_metric_col=getattr(p.args, "ab_pre_metric", None),
        metric_type=getattr(p.args, "ab_metric_type", "continuous"),
        higher_is_better=not getattr(p.args, "ab_lower_is_better", False),
    )
