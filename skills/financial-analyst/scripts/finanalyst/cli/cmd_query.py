"""Точечные запросы метрик (команда query). Бывшая часть монолитного cli.py."""

from __future__ import annotations

import argparse
import json
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..registry import MetricResult


def _compute_single_metric(metric: str, tables: dict) -> dict | None:
    """Рассчитать одну метрику по загруженным таблицам (для команды query).

    Ищет метрику в реестре и вызывает зарегистрированную функцию.
    Если метрика не зарегистрирована — возвращает None (код 2 в cmd_query).
    """
    from ..builtin_metrics import registry
    from .main import _normalize_metric_name
    metric = _normalize_metric_name(metric)
    entry = registry.get(metric)
    if entry is None:
        # Пробуем без учёта регистра и без нижнего подчёркивания
        normalized = metric.lower().replace("_", "").replace("-", "")
        for mid in registry.list():
            if mid.lower().replace("_", "").replace("-", "") == normalized:
                entry = registry.get(mid)
                break
    if entry is None:
        return None

    func, _contract = entry
    result: MetricResult = func(tables)
    return result.to_dict()


def _wrap(name: str, value, explanation: dict | None, unit: str = "ratio", warnings: list[str] | None = None, currency: str | None = None) -> dict:
    """Обернуть значение метрики в единый формат ответа query.

    value — канон. Для ratio это доля. formatted строится из value один раз.
    """
    from ..units import assert_consistent, format_value
    if value is None or (isinstance(value, float) and value != value):  # NaN
        status = "insufficient_data"
        formatted: str | None = "—"
        numeric = None
    else:
        status = "ok"
        numeric = float(value)
        formatted = format_value(numeric, "ratio" if unit in ("percent", "%") else unit, currency)

    if status == "ok" and explanation and numeric is not None:
        assert_consistent(
            numeric,
            explanation.get("numerator"),
            explanation.get("denominator"),
            float(explanation.get("scale", 1.0)),
        )

    return {
        "metric": name,
        "value": numeric,
        "formatted": formatted,
        "unit": "ratio" if unit in ("percent", "%") else unit,
        "status": status,
        "explanation": explanation or {
            "formula": "",
            "scale": 1.0,
            "filters": [],
            "source_tables": [],
            "source_columns": [],
            "grain": "snapshot",
            "contract": "",
        },
        "warnings": warnings or [],
    }


def cmd_query(args: argparse.Namespace) -> int:
    """Точечный запрос одной метрики (для coding-агентов, P1-2)."""
    from ..core import load_tables
    from .cmd_run import _emit_error

    if not args.data_dir:
        return _emit_error(
            "--data-dir обязателен для команды query",
            code=2,
            error_code="MISSING_DATA_DIR",
            as_json=bool(getattr(args, "json", False) or getattr(args, "json_errors", False)),
        )

    try:
        tables = load_tables(args.data_dir)
    except FileNotFoundError as exc:
        return _emit_error(
            f"Ошибка данных: {exc}",
            code=2,
            error_code="FILE_NOT_FOUND",
            as_json=bool(getattr(args, "json", False) or getattr(args, "json_errors", False)),
        )

    # --filter KEY=VALUE (можно несколько раз)
    if getattr(args, "filter", None):
        from ..core import apply_filters
        tables = apply_filters(tables, args.filter)

    # PII: query по умолчанию strict, не принимает off без явно переданного флага
    pii_mode = getattr(args, "pii_mode", "strict")
    if pii_mode != "off":
        from ..pii import _resolve_hmac_key, sanitize_tables
        hmac_key = _resolve_hmac_key(pii_mode, None)
        tables, _ = sanitize_tables(tables, mode=pii_mode, secret_key=hmac_key)
    elif pii_mode == "off":
        print("WARNING: pii checks disabled", file=sys.stderr)

    result = _compute_single_metric(args.metric, tables)
    if result is None:
        return _emit_error(
            f"Неизвестная метрика или нет данных: {args.metric}",
            code=2,
            error_code="UNKNOWN_METRIC",
            as_json=bool(getattr(args, "json", False) or getattr(args, "json_errors", False)),
        )

    if args.json:
        from ..pipeline.utils import json_ready, json_response
        print(json.dumps(json_response(json_ready(result)), ensure_ascii=False))
    else:
        # Текстовый вывод: metric: formatted (unit)
        unit = result.get("unit", "")
        suffix = f" ({unit})" if unit else ""
        print(f"{result['metric']}: {result['formatted']}{suffix}")
        if result.get("explanation", {}).get("formula"):
            print(f"  формула: {result['explanation']['formula']}")
        if result.get("warnings"):
            for w in result["warnings"]:
                print(f"  ⚠ {w}")
    return 0
