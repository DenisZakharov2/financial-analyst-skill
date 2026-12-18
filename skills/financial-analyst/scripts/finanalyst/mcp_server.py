"""Нативный MCP-сервер (Model Context Protocol) для Financial Analyst Skill.

Предоставляет AI-агентам типизированные инструменты поверх детерминированного
расчётного ядра finanalyst с in-memory кешированием загруженных таблиц:
- inspect_dataset: быстрое профилирование каталога, схем, валют и ПДн
- explain_metric: формула, зерно, числитель/знаменатель и краевые случаи
- query_metric: точечный расчёт метрики с фильтрами и кешированием таблиц
- run_analysis: запуск полного пайплайна генерации отчётов и графиков
- score_deck_plan: оценка качества JSON-плана презентации

Установка опциональной зависимости:
    pip install ".[mcp]"

Запуск (stdio):
    financial-analyst-mcp
"""

from __future__ import annotations

import json
import os
from collections import OrderedDict
from pathlib import Path
from typing import Any

# LRU-кеш загруженных и нормализованных таблиц: (data_dir, fingerprint, pii_mode) -> tables
_MAX_CACHE_ENTRIES = 8
_DATASET_CACHE: OrderedDict[tuple[str, str, str], dict[str, Any]] = OrderedDict()


def _dir_fingerprint(data_dir: Path) -> str:
    """Вычислить быстрый отпечаток каталога по именам, размерам и mtime_ns файлов."""
    parts: list[str] = []
    if not data_dir.exists() or not data_dir.is_dir():
        return ""
    for item in sorted(data_dir.iterdir()):
        if item.is_file():
            st = item.stat()
            parts.append(f"{item.name}:{st.st_size}:{st.st_mtime_ns}")
    return "|".join(parts)


def _load_cached_tables(data_dir: Path, pii_mode: str = "strict") -> dict[str, Any]:
    """Загрузить таблицы из кеша или с диска с учётом режима ПДн."""
    from .adapters import client_csv
    from .core import load_tables
    from .pii import _resolve_hmac_key, sanitize_tables

    resolved = str(data_dir.resolve())
    fp = _dir_fingerprint(data_dir)
    cache_key = (resolved, fp, pii_mode)

    if cache_key in _DATASET_CACHE:
        _DATASET_CACHE.move_to_end(cache_key)
        return _DATASET_CACHE[cache_key]

    tables = load_tables(data_dir)
    tables, _ = client_csv.normalize(tables)
    if pii_mode != "off":
        hmac_key = _resolve_hmac_key(pii_mode, None) if pii_mode == "redact" else None
        tables, _ = sanitize_tables(tables, mode=pii_mode, secret_key=hmac_key)

    _DATASET_CACHE[cache_key] = tables
    while len(_DATASET_CACHE) > _MAX_CACHE_ENTRIES:
        _DATASET_CACHE.popitem(last=False)
    return tables


def tool_inspect_dataset(data_dir: str, sample_rows: int = 500) -> dict[str, Any]:
    """Профилировать каталог данных (таблицы, колонки, валюты, ПДн, рекомендуемые флаги)."""
    from .inspect_cmd import inspect_dataset

    path = Path(data_dir)
    if not path.exists() or not path.is_dir():
        return {"status": "error", "error_code": "DATA_DIR_NOT_FOUND", "message": f"Каталог не найден: {data_dir}"}
    return inspect_dataset(path, sample_rows=sample_rows)


def tool_explain_metric(metric: str) -> dict[str, Any]:
    """Вернуть контракт, формулу, зерно и краевые случаи метрики из каталога."""
    from .explain import explain_metric_json, list_metrics

    if metric == "__list__":
        return {"status": "ok", "metrics": list_metrics()}
    return explain_metric_json(metric)


def tool_query_metric(
    metric: str,
    data_dir: str,
    filters: list[str] | None = None,
    pii_mode: str = "strict",
) -> dict[str, Any]:
    """Рассчитать одну метрику по каталогу данных с использованием LRU-кеша."""
    from .cli import _compute_single_metric
    from .core import apply_filters

    path = Path(data_dir)
    if not path.exists() or not path.is_dir():
        return {"status": "error", "error_code": "DATA_DIR_NOT_FOUND", "message": f"Каталог не найден: {data_dir}"}
    try:
        tables = _load_cached_tables(path, pii_mode=pii_mode)
        if filters:
            tables = apply_filters(tables, filters)
        result = _compute_single_metric(metric, tables)
        if result is None:
            return {
                "status": "error",
                "error_code": "UNKNOWN_METRIC",
                "message": f"Метрика {metric!r} не зарегистрирована.",
            }
        return result
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "error_code": "PII_DETECTED" if "ПДн" in str(exc) else "QUERY_ERROR",
            "message": str(exc),
        }


def tool_run_analysis(
    data_dir: str,
    out_dir: str,
    formats: str = "html,xlsx",
    strict: bool = True,
    pii_mode: str = "strict",
    extra_flags: list[str] | None = None,
) -> dict[str, Any]:
    """Запустить полный пайплайн анализа и вернуть сводку артефактов и инсайтов."""
    from .cli import main as cli_main

    argv = [
        "--data-dir", data_dir,
        "--out", out_dir,
        "--format", formats,
        "--pii-mode", pii_mode,
        "--json-errors",
    ]
    if strict:
        argv.append("--strict")
    if extra_flags:
        argv.extend(extra_flags)

    exit_code = cli_main(argv)
    out_path = Path(out_dir)
    metrics_path = out_path / "metrics.json"
    summary: dict[str, Any] = {
        "status": "ok" if exit_code == 0 else "error",
        "exit_code": exit_code,
        "out_dir": str(out_path),
        "artifacts": sorted(p.name for p in out_path.iterdir()) if out_path.exists() else [],
    }
    if metrics_path.exists():
        data = json.loads(metrics_path.read_text(encoding="utf-8"))
        summary["headline"] = data.get("headline", [])
        summary["insights"] = data.get("insights", [])
        summary["warnings"] = data.get("warnings", [])
    return summary


def tool_score_deck_plan(plan_path: str) -> dict[str, Any]:
    """Оценить качество JSON-плана презентации (deck-plan.json)."""
    from .presentation.draft import score_deck_plan

    p = Path(plan_path)
    if not p.exists():
        return {"status": "error", "error_code": "FILE_NOT_FOUND", "message": f"Файл не найден: {plan_path}"}
    plan = json.loads(p.read_text(encoding="utf-8"))
    return score_deck_plan(plan)


def build_mcp_server():
    """Создать экземпляр FastMCP-сервера (требуется пакет `mcp`)."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            "Для запуска MCP-сервера установите опциональную зависимость: pip install '.[mcp]'"
        ) from exc

    mcp = FastMCP("financial-analyst")
    mcp.tool()(tool_inspect_dataset)
    mcp.tool()(tool_explain_metric)
    mcp.tool()(tool_query_metric)
    mcp.tool()(tool_run_analysis)
    mcp.tool()(tool_score_deck_plan)
    return mcp


def main() -> int:
    """Точка входа CLI `financial-analyst-mcp`."""
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    server = build_mcp_server()
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
