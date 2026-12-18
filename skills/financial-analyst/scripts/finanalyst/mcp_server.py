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

from .pipeline.utils import SCHEMA_VERSION, json_response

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
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "DATA_DIR_NOT_FOUND", "message": f"Каталог не найден: {data_dir}"}
    return json_response(inspect_dataset(path, sample_rows=sample_rows))


def tool_explain_metric(metric: str) -> dict[str, Any]:
    """Вернуть контракт, формулу, зерно и краевые случаи метрики из каталога."""
    from .explain import explain_metric_json, list_metrics

    if metric == "__list__":
        return {"schema_version": SCHEMA_VERSION, "status": "ok", "metrics": list_metrics()}
    return json_response(explain_metric_json(metric))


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
                "schema_version": SCHEMA_VERSION,
                "status": "error",
                "error_code": "UNKNOWN_METRIC",
                "message": f"Метрика {metric!r} не зарегистрирована.",
            }
        return json_response(result)
    except Exception as exc:  # noqa: BLE001
        return {
            "schema_version": SCHEMA_VERSION,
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
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "ok" if exit_code == 0 else "error",
        "exit_code": exit_code,
        "out_dir": str(out_path),
        "artifacts": sorted(p.name for p in out_path.iterdir()) if out_path.exists() else [],
    }


def tool_score_deck_plan(plan_path: str) -> dict[str, Any]:
    """Оценить качество JSON-плана презентации (deck-plan.json)."""
    from .presentation.draft import score_deck_plan

    p = Path(plan_path)
    if not p.exists():
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "FILE_NOT_FOUND", "message": f"Файл не найден: {plan_path}"}
    plan = json.loads(p.read_text(encoding="utf-8"))
    return json_response(score_deck_plan(plan))


def tool_run_scenario(
    data_dir: str,
    key_rate_change_bp: float = 0.0,
    inflation_change_pct: float = 0.0,
    unemployment_change_pct: float = 0.0,
) -> dict[str, Any]:
    """Быстрый what-if расчёт кредитного риска под макрошоком.

    Не запускает полный отчётный пайплайн — только пересчитывает PD/LGD/EL/RWA
    с мультипликаторами от макроэкономических шоков (ключевая ставка ЦБ,
    инфляция, безработица).

    Параметры
    ---------
    data_dir : str
        Каталог с CSV/Excel выгрузкой (нужна таблица portfolio).
    key_rate_change_bp : float
        Изменение ключевой ставки ЦБ, базисные пункты.
    inflation_change_pct : float
        Изменение инфляции, процентные пункты.
    unemployment_change_pct : float
        Изменение безработицы, процентные пункты.

    Возвращает
    --------
    dict со статусом, базовым и стресс-сценариями, дельтами.
    """
    from ..pipeline.stages.load import load_tables
    from .credit_risk import MacroShockConfig, stress_test_credit_risk

    path = Path(data_dir)
    if not path.exists() or not path.is_dir():
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "DATA_DIR_NOT_FOUND", "message": f"Каталог не найден: {data_dir}"}

    try:
        tables = load_tables(path)
    except Exception as exc:  # noqa: BLE001
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "LOAD_ERROR", "message": str(exc)}

    portfolio = tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NO_PORTFOLIO", "message": "Таблица portfolio не найдена или пуста"}

    shock = MacroShockConfig(
        key_rate_change_bp=key_rate_change_bp,
        inflation_change_pct=inflation_change_pct,
        unemployment_change_pct=unemployment_change_pct,
    )

    result = stress_test_credit_risk(portfolio, macro_shock=shock)
    if not result.get("available"):
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "CALC_ERROR", "message": result.get("assumption", "Ошибка расчёта")}

    return {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "macro_shock": result["macro_shock"],
        "base": result["base"],
        "stressed": result["stressed"],
        "delta": result["delta"],
        "delta_pct": result["delta_pct"],
        "nim_impact_pct": result["nim_impact_pct"],
        "assumption": result["assumption"],
    }


def tool_explain_variance(
    data_dir: str,
    metric: str,
    period_a: str,
    period_b: str,
) -> dict[str, Any]:
    """Объяснить изменение метрики между двумя периодами (Period vs Period).

    Использует декомпозицию Bridge: объём, цена/ставка, микс, нераскрытый остаток.
    Подходит для метрик с колонками value + volume + price (выручка, маржа и т.п.).

    Параметры
    ---------
    data_dir : str
        Каталог с CSV/Excel выгрузкой (нужна таблица finance).
    metric : str
        Имя метрики (колонка в таблице finance).
    period_a : str
        Первый период (базовый, например "2024-01").
    period_b : str
        Второй период (текущий, например "2024-02").

    Возвращает
    --------
    dict с ключами plan_total, fact_total, delta_abs, delta_pct,
    volume_effect, price_effect, mix_effect, unexplained.
    """
    from ..pipeline.stages.load import load_tables
    from .metrics.bridge import period_vs_period

    path = Path(data_dir)
    if not path.exists() or not path.is_dir():
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "DATA_DIR_NOT_FOUND", "message": f"Каталог не найден: {data_dir}"}

    try:
        tables = load_tables(path)
    except Exception as exc:  # noqa: BLE001
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "LOAD_ERROR", "message": str(exc)}

    finance = tables.get("finance")
    if finance is None or finance.empty:
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NO_FINANCE", "message": "Таблица finance не найдена или пуста"}

    if metric not in finance.columns:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "error",
            "error_code": "UNKNOWN_METRIC",
            "message": f"Метрика '{metric}' не найдена в колонках finance: {list(finance.columns)}",
        }

    # Фильтруем по периодам
    if "period" not in finance.columns:
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NO_PERIOD", "message": "В finance нет колонки period"}

    finance = finance.copy()
    finance["period"] = finance["period"].astype(str)

    df_a = finance[finance["period"] == period_a]
    df_b = finance[finance["period"] == period_b]

    if df_a.empty:
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NO_DATA_PERIOD_A", "message": f"Нет данных за период {period_a}"}
    if df_b.empty:
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NO_DATA_PERIOD_B", "message": f"Нет данных за период {period_b}"}

    # Агрегируем по période
    agg_a = df_a.groupby("period", dropna=False)[[metric]].sum().reset_index()
    agg_b = df_b.groupby("period", dropna=False)[[metric]].sum().reset_index()

    # Для bridge нужно значение + объём + цена. Объём — количество записей,
    # цена — среднее значение на запись.
    agg_a["_volume"] = df_a.groupby("period").size().values
    agg_b["_volume"] = df_b.groupby("period").size().values
    agg_a["_price"] = agg_a[metric] / agg_a["_volume"]
    agg_b["_price"] = agg_b[metric] / agg_b["_volume"]

    result = period_vs_period(
        agg_b,  # current
        agg_a,  # prior
        value_col=metric,
        volume_col="_volume",
        price_col="_price",
    )
    if not result.get("available"):
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "CALC_ERROR", "message": result.get("assumption", "Ошибка расчёта")}

    return {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "metric": metric,
        "period_a": period_a,
        "period_b": period_b,
        "plan_total": result["plan_total"],
        "fact_total": result["fact_total"],
        "delta_abs": result["delta_abs"],
        "delta_pct": result["delta_pct"],
        "volume_effect": result["volume_effect"],
        "price_effect": result["price_effect"],
        "mix_effect": result["mix_effect"],
        "unexplained": result["unexplained"],
        "assumption": (
            f"Изменение {metric} с {period_a} на {period_b} разложено на эффект "
            f"объёма ({result['volume_effect']:+.2f}), цены ({result['price_effect']:+.2f}), "
            f"микса ({result['mix_effect']:+.2f}), нераскрытый остаток ({result['unexplained']:+.2f})."
        ),
    }


def resource_metric_explain() -> dict[str, Any]:
    """MCP resource: содержимое references/metric-explain.json.

    Возвращает каталог метрик с формулами, зёрном, числителем/знаменателем
    и краевыми случаями для всех метрик скилла.
    """
    from .explain import _catalog_path
    path = _catalog_path()
    if not path.exists():
        return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NOT_FOUND", "message": f"Файл не найден: {path}"}
    import json as _json
    return json_response(_json.loads(path.read_text(encoding="utf-8")))


def resource_metric_contracts() -> dict[str, Any]:
    """MCP resource: содержимое references/metric-contracts.md.

    Возвращает полное описание контрактов метрик в формате Markdown.
    """
    from pathlib import Path as _Path
    # Ищем metric-contracts.md в нескольких местах
    candidates = [
        _Path(__file__).resolve().parents[2] / "references" / "metric-contracts.md",
        _Path(__file__).resolve().parents[3] / "references" / "metric-contracts.md",
    ]
    for path in candidates:
        if path.exists():
            return {"schema_version": SCHEMA_VERSION, "status": "ok", "content": path.read_text(encoding="utf-8")}
    return {"schema_version": SCHEMA_VERSION, "status": "error", "error_code": "NOT_FOUND", "message": "metric-contracts.md не найден"}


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
    mcp.tool()(tool_run_scenario)
    mcp.tool()(tool_explain_variance)
    mcp.tool()(tool_score_deck_plan)
    mcp.resource()(resource_metric_explain)
    mcp.resource()(resource_metric_contracts)
    return mcp


def main() -> int:
    """Точка входа CLI `financial-analyst-mcp`."""
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    server = build_mcp_server()
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
