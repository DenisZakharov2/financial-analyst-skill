"""Команда explain для метрик: формула, зерно, числитель/знаменатель, краевые случаи.

Улучшение 05 код-ревью. Даёт агенту и пользователю быстрый способ получить
информацию о метрике без необходимости запускать полный пайплайн.

Источники информации:
1. references/metric-explain.json — структурированный каталог метрик.
2. references/metric-contracts.md — ссылка на полный контракт.
3. Фактические значения из metrics.json (если указан --data-dir / --out).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _catalog_path() -> Path:
    # Пробуем несколько путей, так как при editable install __file__ может указывать в site-packages
    # При обычной установке references/ находится рядом с explain.py (parents[0])
    candidates = [
        # 1. finanalyst/references/ (при установке через wheel)
        Path(__file__).resolve().parents[0] / "references" / "metric-explain.json",
        # 2. skills/financial-analyst/scripts/finanalyst/references (источник правды) - от исходного файла
        Path(__file__).resolve().parents[2] / "references" / "metric-explain.json",
        # 3. repo root / references (фоллбек)
        Path(__file__).resolve().parents[3] / "references" / "metric-explain.json",
    ]
    for c in candidates:
        if c.exists():
            return c
    # Последний фоллбек - вернуть первый (даже если не существует, чтобы ошибка была понятной)
    return candidates[0]


def load_explain_catalog() -> dict[str, dict[str, Any]]:
    """Загрузить каталог метрик из references/metric-explain.json."""
    path = _catalog_path()
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("metrics", {})


def explain_metric(name: str, metrics: dict | None = None) -> str:
    """Вернуть человек-читаемое объяснение метрики.

    Args:
        name: Имя метрики (par30, cac, ltv_cac и т.д.)
        metrics: Опционально, содержимое metrics.json для подстановки текущего значения.

    Returns:
        Отформатированный текст с формулой, зерном, значением и ссылкой на контракт.
    """
    catalog = load_explain_catalog()
    key = name.lower().replace("-", "").replace("_", "")
    info: dict[str, Any] | None = None

    matched_key = name
    # Прямой поиск
    if name in catalog:
        info = catalog[name]
    else:
        # Поиск по нормализованному ключу
        for catalog_key, catalog_value in catalog.items():
            normalized = catalog_key.lower().replace("-", "").replace("_", "")
            if normalized == key:
                info = catalog_value
                matched_key = catalog_key
                break

    if info is None:
        available = ", ".join(sorted(catalog.keys()))
        return f"Метрика «{name}» не найдена в каталоге. Доступные: {available}"

    lines: list[str] = []
    lines.append(info["title"])
    lines.append("─" * len(info["title"]))
    lines.append(f"Формула: {info['formula']}")
    lines.append(f"Зерно: {info['grain']}")
    lines.append(f"Единица: {info.get('unit', '—')}")

    if metrics:
        value = _find_value(metrics, name, matched_key)
        if value is not None:
            lines.append(f"Текущее значение: {value}")
            lines.append("  (из metrics.json)")

    lines.append("")
    lines.append("Числитель: " + str(info.get("numerator", "—")))
    lines.append("Знаменатель: " + str(info.get("denominator", "—")))

    edge_cases = info.get("edge_cases", [])
    if edge_cases:
        lines.append("")
        lines.append("Краевые случаи:")
        for case in edge_cases:
            lines.append(f"- {case}")

    see_also = info.get("see_also", [])
    if see_also:
        lines.append("")
        lines.append("См. также: " + ", ".join(see_also))

    contract_link = info.get("contract_link", "")
    if contract_link:
        lines.append("")
        lines.append(f"Подробнее: {contract_link}")

    return "\n".join(lines)


def explain_metric_json(name: str, metrics: dict | None = None) -> dict[str, Any]:
    """Вернуть объяснение метрики в виде dict (для --json вывода)."""
    catalog = load_explain_catalog()
    key = name.lower().replace("-", "").replace("_", "")
    info: dict[str, Any] | None = None

    if name in catalog:
        info = catalog[name]
    else:
        for catalog_key, catalog_value in catalog.items():
            normalized = catalog_key.lower().replace("-", "").replace("_", "")
            if normalized == key:
                info = catalog_value
                break

    if info is None:
        return {
            "error": f"Метрика «{name}» не найдена",
            "available": sorted(catalog.keys()),
        }

    result: dict[str, Any] = {
        "metric": name,
        "title": info["title"],
        "formula": info["formula"],
        "grain": info["grain"],
        "numerator": info.get("numerator"),
        "denominator": info.get("denominator"),
        "unit": info.get("unit"),
        "edge_cases": info.get("edge_cases", []),
        "see_also": info.get("see_also", []),
        "contract_link": info.get("contract_link"),
    }

    if metrics:
        value = _find_value(metrics, name, list(catalog.keys())[0] if info else name)
        if value is not None:
            result["current_value"] = value

    return result


def list_metrics() -> list[str]:
    """Вернуть список всех имён метрик из каталога."""
    return sorted(load_explain_catalog().keys())


def _find_value(metrics: dict, name: str, fallback_key: str) -> Any | None:
    """Найти значение метрики в metrics.json по разным ключам."""
    # Ищем в sections
    sections = metrics.get("sections", {})
    for section_name, section in sections.items():
        if isinstance(section, dict):
            rows = section.get("rows", [])
            for row in rows:
                if isinstance(row, dict):
                    for k, v in row.items():
                        if k.lower().replace("_", "") == fallback_key.lower().replace("_", ""):
                            return v
        elif isinstance(section, list):
            for row in section:
                if isinstance(row, dict):
                    for k, v in row.items():
                        if k.lower().replace("_", "") == fallback_key.lower().replace("_", ""):
                            return v

    # Ищем в headlines
    for item in metrics.get("headline", []):
        if isinstance(item, dict):
            label = str(item.get("label", "")).lower()
            if name.lower() in label or label in name.lower():
                return item.get("value") or item.get("raw")

    # Ищем по ключу metrics_payload
    for candidate in (name, name.replace("_", ""), name.replace("-", "")):
        if candidate in metrics:
            return metrics[candidate]

    return None
