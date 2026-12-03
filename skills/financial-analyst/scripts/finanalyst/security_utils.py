"""Утилиты безопасности: нейтрализация формул в CSV/XLSX, санитизация."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# Символы, с которых может начинаться формула в Excel/LibreOffice/Google Sheets
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def neutralize_formulas(df: Any) -> Any:
    """Нейтрализовать формулы в DataFrame перед записью в CSV/XLSX.

    Любая ячейка, начинающаяся с =, +, -, @, таба или переноса строки,
    получает префикс одинарной кавычки ('), что заставляет Excel
    интерпретировать значение как текст, а не формулу.

    Args:
        df: pandas DataFrame

    Returns:
        DataFrame с нейтрализованными строками
    """
    import pandas as pd

    if not isinstance(df, pd.DataFrame):
        return df

    result = df.copy()
    for col in result.columns:
        if result[col].dtype == object:
            # Векторизованная замена: если строка начинается с опасного префикса, добавляем '
            mask = result[col].astype(str).str.match(r"^[\=\+\-\@\t\r\n]")
            if mask.any():
                result.loc[mask, col] = "'" + result.loc[mask, col].astype(str)

    return result


def write_csv_safe(df: Any, path: Path | str | None = None, **kwargs) -> str:
    """Записать DataFrame в CSV с нейтрализацией формул.

    Если path is None, возвращает CSV-строку (не записывает в файл).
    """

    safe_df = neutralize_formulas(df)
    if path is None:
        return safe_df.to_csv(**kwargs)
    safe_df.to_csv(path, **kwargs)
    return ""


def write_excel_safe(df: Any, path: Path | str, **kwargs) -> None:
    """Записать DataFrame в Excel с нейтрализацией формул."""

    safe_df = neutralize_formulas(df)
    safe_df.to_excel(path, **kwargs)


def write_xlsx_safe(writer, sheet_name: str, df: Any, **kwargs) -> None:
    """Записать DataFrame в Excel writer с нейтрализацией формул."""

    safe_df = neutralize_formulas(df)
    safe_df.to_excel(writer, sheet_name=sheet_name, **kwargs)


def sanitize_sheet_name(name: str, max_len: int = 31) -> str:
    """Санитизировать имя листа Excel (макс 31 символ, без спецсимволов)."""

    # Excel не позволяет: [ ] : * ? / \
    safe = re.sub(r"[\[\]:*?/\\]", "_", str(name))
    return safe[:max_len]


def neutralize_formulas_in_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Нейтрализовать формулы во всех DataFrame внутри словаря."""
    import pandas as pd

    result = {}
    for key, value in data.items():
        if isinstance(value, pd.DataFrame):
            result[key] = neutralize_formulas(value)
        else:
            result[key] = value
    return result
