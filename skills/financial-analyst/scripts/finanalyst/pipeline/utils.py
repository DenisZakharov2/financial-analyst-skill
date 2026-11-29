"""Вспомогательные функции конвейера: логирование, сериализация, сборка метрик.

Вынесены из ``cli.py`` при рефакторинге на ``pipeline/stages/``, чтобы стадии
могли ими использовать без циклических импортов.
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from ..reporting import fmt_num


def log(args: argparse.Namespace, message: str) -> None:
    """Печатать сообщение, если не указан флаг --quiet."""
    if not args.quiet:
        print(message)


def short(text: str, limit: int = 70) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def headline_row(label: str, value, unit: str, source: str, digits: int = 2) -> dict:
    """Ключевой показатель: форматированная строка для отчёта и число для XLSX/JSON."""
    raw = value
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        raw = None
    return {"label": label, "value": fmt_num(value, digits), "raw": raw,
            "digits": digits, "unit": unit, "source": source}


def json_ready(value):
    """Привести значение к строгому JSON: NaN и NaT → null, numpy → Python.

    ``json.dumps`` по умолчанию пишет NaN, а это невалидный JSON.
    """
    if isinstance(value, dict):
        return {key: json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if np.isnan(number) or np.isinf(number) else number
    if hasattr(value, "strftime") and hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day"):
        try:
            return f"{int(value.year):04d}-{int(value.month):02d}-{int(value.day):02d}"
        except (AttributeError, ValueError):
            pass
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def flatten_metrics(sections: list[tuple[str, pd.DataFrame, str]]) -> list[dict]:
    rows: list[dict] = []
    for name, frame, _ in sections:
        if frame is None or frame.empty:
            continue
        numeric = frame.select_dtypes(include=[np.number]).columns
        dimension = frame.columns[0] if len(frame.columns) else None
        dimension_idx = 0 if dimension else None
        for row in frame.itertuples(index=False):
            for col_idx, column in enumerate(frame.columns):
                if column not in numeric:
                    continue
                value = row[col_idx]
                if pd.isna(value):
                    continue
                dim_value = str(row[dimension_idx]) if dimension_idx is not None else ""
                rows.append({
                    "section": name,
                    "metric": column,
                    "dimension": dim_value,
                    "value": float(value) if isinstance(value, (float, np.floating)) else value,
                })
    return rows


def headline_rows(headline: list[dict]) -> list[dict]:
    """Ключевые показатели в плоском виде (для metrics.csv)."""
    rows: list[dict] = []
    for item in headline:
        raw = item.get("raw")
        if raw is None or (isinstance(raw, float) and np.isnan(raw)):
            continue
        rows.append({
            "section": "Ключевые показатели",
            "metric": str(item.get("label", "")),
            "dimension": str(item.get("unit", "")),
            "value": float(raw) if isinstance(raw, (float, np.floating)) else raw,
        })
    return rows


def flat_values(section: str, values: dict) -> list[dict]:
    """Числовые поля словаря метрик (юнит-экономика) в плоском виде."""
    rows: list[dict] = []
    for key, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
            continue
        number = float(value)
        if not np.isfinite(number):
            continue
        rows.append({"section": section, "metric": str(key), "dimension": "", "value": number})
    return rows


def records(frame: pd.DataFrame | None) -> list[dict]:
    if frame is None or frame.empty:
        return []
    clean = frame.copy()
    for column in clean.columns:
        clean[column] = [
            None if (isinstance(v, float) and np.isnan(v)) else v
            for v in clean[column]
        ]
    clean = clean.astype(object).where(pd.notna(clean), None)
    for column in clean.columns:
        col_dtype = frame[column].dtype
        if hasattr(col_dtype, 'kind') and col_dtype.kind == 'M':  # datetime64
            clean[column] = [
                v.strftime("%Y-%m-%d") if hasattr(v, 'strftime') else str(v)[:10]
                for v in frame[column]
            ]
    return clean.to_dict(orient="records")


def _safe_chart(p, key: str, warning: str, build) -> None:
    """Строит график и кладёт его в p.charts.

    Обход бага tight_layout в matplotlib: RecursionError на новых версиях Python
    ожидаем и молча пропускается, прочий сбой превращается в предупреждение,
    чтобы ошибка одного графика не ломала весь отчёт.
    """
    try:
        chart = build()
        if chart:
            p.charts[key] = chart
    except RecursionError:
        pass
    except Exception as e:
        p.warnings.append(f"{warning}: {e}")
