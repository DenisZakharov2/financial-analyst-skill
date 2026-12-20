"""Вспомогательные функции конвейера: логирование, сериализация, сборка метрик.

Вынесены из ``cli.py`` при рефакторинге на ``pipeline/stages/``, чтобы стадии
могли ими использовать без циклических импортов.
"""

from __future__ import annotations

import argparse
from datetime import datetime

try:  # pandas/numpy нужны только в runtime стадий, а не при импорте пакета
    import numpy as np
    import pandas as pd
except ImportError:  # pragma: no cover - minimal env без pandas/numpy
    np = None  # type: ignore[assignment]
    pd = None  # type: ignore[assignment]

from .. import __version__


def log(args: argparse.Namespace, message: str) -> None:
    """Печатать сообщение, если не указан флаг --quiet."""
    if not args.quiet:
        print(message)


def short(text: str, limit: int = 70) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def headline_row(label: str, value, unit: str, source: str, digits: int = 2) -> dict:
    """Ключевой показатель: форматированная строка для отчёта и число для XLSX/JSON.

    For percentage units (%), the display value is multiplied by 100, but raw remains ratio.
    """
    from ..reporting import fmt_num

    raw = value
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        raw = None
        display_value = None
    else:
        # For percentage display, multiply by 100
        display_value = raw * 100 if unit == "%" else raw
    return {"label": label, "value": fmt_num(display_value, digits) if display_value is not None else "—", "raw": raw,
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


def _safe_chart(p, key: str, warning: str, build, spec: dict | None = None) -> None:
    """Строит график и кладёт его в p.charts.

    Обход бага tight_layout в matplotlib: RecursionError на новых версиях Python
    ожидаем и молча пропускается, прочий сбой превращается в предупреждение,
    чтобы ошибка одного графика не ломала весь отчёт.

    spec — опциональное описание нативного графика PowerPoint для этого ключа.
    """
    try:
        chart = build()
        if chart:
            p.charts[key] = chart
            if spec is not None:
                p.chart_specs[key] = spec
    except RecursionError:
        pass
    except Exception as e:
        p.warnings.append(f"{warning}: {e}")


# --- Макро-хелперы (ранее были в cli.py) ---

def _series(survey: pd.DataFrame, indicator: str, industry: str) -> pd.DataFrame:
    """Получить временной ряд для показателя и отрасли."""
    subset = survey[(survey["indicator"] == indicator) & (survey["industry"] == industry)]
    return (subset.groupby("period_start", as_index=False)["value"].mean()
              .sort_values("period_start"))


def _pick_industry(survey: pd.DataFrame, indicator: str) -> str:
    """Выбрать отрасль для показателя: предпочитаем «Экономика всего», иначе — самую большую по покрытию."""
    subset = survey[survey["indicator"] == indicator]
    for preferred in ("Экономика всего", "Экономика", "Всего"):
        if preferred in set(subset["industry"]):
            return preferred
    counts = subset.groupby("industry")["value"].count().sort_values(ascending=False)
    return str(counts.index[0])


def _correlations(survey: pd.DataFrame, industry: str, max_indicators: int = 8,
                  top_n: int = 10) -> dict:
    """Попарные корреляции показателей одной отрасли и матрица для графика.

    Ограничение ``max_indicators`` держит перестановочный тест (2000 итераций
    на пару) в разумном времени: восемь показателей — это 28 пар.
    """
    from ..metrics import macro_correlation

    subset = survey[survey["industry"] == industry]
    wide = (subset.pivot_table(index="period_start", columns="indicator", values="value",
                               aggfunc="first").sort_index())
    if wide.shape[1] < 2:
        return {"pairs": pd.DataFrame(), "matrix": pd.DataFrame(), "tested": 0}
    coverage = wide.notna().sum().sort_values(ascending=False)
    names = list(coverage.index[:max_indicators])
    pairs = []
    for position, left_name in enumerate(names):
        for right_name in names[position + 1:]:
            left = wide[[left_name]].rename(columns={left_name: "_left"}).reset_index()
            right = wide[[right_name]].rename(columns={right_name: "_right"}).reset_index()
            result = macro_correlation(left, right, "_left", "_right")
            if result["pearson"] is None:
                continue
            pairs.append({"indicator_1": str(left_name), "indicator_2": str(right_name),
                          "n": result["n"], "pearson": result["pearson"],
                          "spearman": result["spearman"], "p_value": result["p_value"]})
    if not pairs:
        return {"pairs": pd.DataFrame(), "matrix": pd.DataFrame(), "tested": 0}
    frame = pd.DataFrame(pairs)
    frame = (frame.reindex(frame["pearson"].abs().sort_values(ascending=False).index)
              .head(top_n).reset_index(drop=True))
    matrix = wide[names].corr(method="pearson").round(3)
    return {"pairs": frame, "matrix": matrix, "tested": len(pairs)}


# --- Инициализация metrics_payload ---

def _init_metrics_payload(p) -> None:
    """Инициализирует metrics_payload: метаданные, качество и накопители разделов."""
    if p.quality is None:
        raise ValueError("pipeline quality не инициализирован после _stage_quality")
    p.metrics_payload = {
        "meta": {
            "version": __version__,
            "schema_version": "2.3.0",
            "data_dir": p.data_dir.name,
            "adapter": p.args.adapter,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
        "quality": p.quality.to_dict(),
        "assumptions": p.assumptions,
        "warnings": p.warnings,
        "sections": {},
    }


# --- JSON-упаковщик с schema_version ---

SCHEMA_VERSION = "1.0"


def json_response(data: dict | list) -> dict:
    """Оборачивает JSON-ответ в единую схему с schema_version.

    Вызывается для всех stdout-JSON ответов CLI (--json, --explain --json,
    --validate --json, --json-errors) и MCP-инструментов.
    """
    if isinstance(data, dict) and "schema_version" not in data:
        return {"schema_version": SCHEMA_VERSION, **data}
    if isinstance(data, dict) and "schema_version" in data:
        return data
    return {"schema_version": SCHEMA_VERSION, "data": data}
