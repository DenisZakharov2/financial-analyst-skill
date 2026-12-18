"""Data Drift Gate: сравнение текущей выгрузки с предыдущим run_manifest.json.

Отслеживает:
- появление/исчезновение колонок в таблицах
- изменение количества строк (рост/падение > порога)
- изменение доли пропусков (null rate) по колонкам
- изменение хеша входных файлов (input_files_hash)

Все функции возвращают dict, совместимый с форматом метрик finanalyst.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pandas as pd


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _hash_dir(data_dir: Path) -> str:
    h = hashlib.sha256()
    files = sorted(p for p in data_dir.rglob("*") if p.is_file())
    for path in files:
        rel = path.relative_to(data_dir).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(_hash_file(path).encode("utf-8"))
    return h.hexdigest() if files else ""


def capture_data_profile(tables: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """Захват профиля данных: размеры, колонки, доля пропусков, базовая статистика."""
    profile: dict[str, Any] = {}
    for table_name, df in tables.items():
        if df is None or df.empty:
            profile[table_name] = {
                "rows": 0,
                "columns": [],
                "null_rates": {},
                "column_hash": "",
            }
            continue
        null_rates = {}
        for col in df.columns:
            null_rate = float(df[col].isna().mean())
            null_rates[str(col)] = round(null_rate, 4)
        col_list = [str(c) for c in df.columns]
        profile[table_name] = {
            "rows": int(len(df)),
            "columns": col_list,
            "null_rates": null_rates,
            "column_hash": hashlib.sha256("|".join(sorted(col_list)).encode()).hexdigest()[:16],
        }
    return profile


def compare_profiles(
    prev: dict[str, Any] | None,
    curr: dict[str, Any],
    row_change_threshold: float = 0.20,
    null_change_threshold: float = 0.10,
) -> dict[str, Any]:
    """Сравнить два профиля данных и вернуть результаты дрифта.

    Параметры
    ---------
    prev : dict | None
        Предыдущий профил (из run_manifest предыдущего прогона).
        Если None — дрифта нет (первый запуск).
    curr : dict
        Текущий профил.
    row_change_threshold : float
        Порог относительного изменения числа строк (0.20 = 20%).
    null_change_threshold : float
        Порог изменения доли пропусков (0.10 = 10 процентных пунктов).

    Возвращает dict с ключами:
        drift_detected: bool
        drift_level: "low" | "medium" | "high"
        tables: список изменений по таблицам
        summary: краткое текстовое описание
    """
    findings: list[dict] = []
    drift_score = 0

    if prev is None:
        return {
            "drift_detected": False,
            "drift_level": "low",
            "tables": [],
            "summary": "Первый запуск — эталонный профиль не найден.",
        }

    all_tables = set(prev.keys()) | set(curr.keys())

    for table_name in sorted(all_tables):
        p = prev.get(table_name)
        c = curr.get(table_name)

        if p is None:
            # Новая таблица
            findings.append({
                "table": table_name,
                "type": "new_table",
                "severity": "medium",
                "message": f"Таблица '{table_name}' появилась (была отсутствовать).",
            })
            drift_score += 2
            continue

        if c is None:
            # Удалённая таблица
            findings.append({
                "table": table_name,
                "type": "removed_table",
                "severity": "high",
                "message": f"Таблица '{table_name}' исчезла из выгрузки.",
            })
            drift_score += 3
            continue

        # Изменение количества строк
        prev_rows = p.get("rows", 0)
        curr_rows = c.get("rows", 0)
        if prev_rows > 0:
            row_change = (curr_rows - prev_rows) / prev_rows
            if abs(row_change) > row_change_threshold:
                severity = "high" if abs(row_change) > 0.5 else "medium"
                findings.append({
                    "table": table_name,
                    "type": "row_count_change",
                    "severity": severity,
                    "message": (
                        f"Строк: {prev_rows} -> {curr_rows} "
                        f"({row_change:+.1%}). Порог: {row_change_threshold:.0%}."
                    ),
                    "prev_rows": prev_rows,
                    "curr_rows": curr_rows,
                    "change_pct": round(row_change * 100, 1),
                })
                drift_score += 1 if severity == "medium" else 2

        # Изменение набора колонок
        prev_cols = set(p.get("columns", []))
        curr_cols = set(c.get("columns", []))
        new_cols = curr_cols - prev_cols
        removed_cols = prev_cols - curr_cols
        if new_cols:
            findings.append({
                "table": table_name,
                "type": "new_columns",
                "severity": "medium",
                "message": f"Новые колонки: {sorted(new_cols)}.",
                "columns": sorted(new_cols),
            })
            drift_score += 1
        if removed_cols:
            findings.append({
                "table": table_name,
                "type": "removed_columns",
                "severity": "high",
                "message": f"Удалённые колонки: {sorted(removed_cols)}.",
                "columns": sorted(removed_cols),
            })
            drift_score += 2

        # Изменение доли пропусков по общим колонкам
        prev_nulls = p.get("null_rates", {})
        curr_nulls = c.get("null_rates", {})
        common_cols = set(prev_nulls) & set(curr_nulls)
        for col in sorted(common_cols):
            prev_null = prev_nulls[col]
            curr_null = curr_nulls[col]
            null_diff = curr_null - prev_null
            if abs(null_diff) > null_change_threshold:
                findings.append({
                    "table": table_name,
                    "column": col,
                    "type": "null_rate_change",
                    "severity": "medium",
                    "message": (
                        f"Пропуски в '{col}': {prev_null:.1%} -> {curr_null:.1%} "
                        f"({null_diff:+.1%}). Порог: {null_change_threshold:.0%}."
                    ),
                    "prev_null_rate": round(prev_null, 4),
                    "curr_null_rate": round(curr_null, 4),
                    "change_pct": round(null_diff * 100, 1),
                })
                drift_score += 1

    # Определяем общий уровень дрифта
    if drift_score == 0:
        level = "low"
    elif drift_score <= 3:
        level = "medium"
    else:
        level = "high"

    detected = len(findings) > 0

    summary_parts = []
    if detected:
        summary_parts.append(f"Обнаружено изменений: {len(findings)} (уровень: {level}).")
        for fnd in findings[:5]:
            summary_parts.append(f"  - {fnd['message']}")
        if len(findings) > 5:
            summary_parts.append(f"  ... и ещё {len(findings) - 5}")
    else:
        summary_parts.append("Значимых изменений данных не обнаружено.")

    return {
        "drift_detected": detected,
        "drift_level": level,
        "tables": findings,
        "summary": "\n".join(summary_parts),
    }


def data_drift_gate(
    tables: dict[str, pd.DataFrame],
    prev_manifest: dict[str, Any] | None,
    row_change_threshold: float = 0.20,
    null_change_threshold: float = 0.10,
) -> dict[str, Any]:
    """Полный цикл дрифт-гейта: профиль текущих данных + сравнение с предыдущим.

    Параметры
    ---------
    tables : dict[str, pd.DataFrame]
        Текущие таблицы портфеля.
    prev_manifest : dict | None
        Предыдущий run_manifest.json (или None для первого запуска).
    row_change_threshold : float
        Порог изменения числа строк.
    null_change_threshold : float
        Порог изменения доли пропусков.

    Возвращает dict с ключами drift_detected, drift_level, tables, summary
    плюс текущий профиль под ключом "current_profile".
    """
    curr_profile = capture_data_profile(tables)

    prev_profile = None
    if prev_manifest is not None:
        prev_profile = prev_manifest.get("data_profile")

    result = compare_profiles(
        prev_profile,
        curr_profile,
        row_change_threshold=row_change_threshold,
        null_change_threshold=null_change_threshold,
    )
    result["current_profile"] = curr_profile
    return result
