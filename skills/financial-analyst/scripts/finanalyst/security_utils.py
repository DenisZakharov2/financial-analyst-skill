"""Утилиты безопасности: нейтрализация формул в CSV/XLSX, валидация SQL-идентификаторов."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# Символы, с которых может начинаться формула в Excel/LibreOffice/Google Sheets
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
_SQL_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")


def validate_sql_identifier(ident: str, label: str = "идентификатор") -> str:
    """Проверить SQL-идентификатор (схема, таблица, колонка) на допустимые символы."""
    if not isinstance(ident, str) or not _SQL_IDENT_RE.match(ident):
        raise ValueError(
            f"Недопустимый SQL-{label}: {ident!r}. "
            "Разрешены только латинские буквы, цифры и подчёркивание (до 63 символов)."
        )
    return ident


def quote_sql_identifier(ident: str, label: str = "идентификатор") -> str:
    """Провалидировать и квотировать SQL-идентификатор двойными кавычками."""
    return f'"{validate_sql_identifier(ident, label=label)}"'


def _neutralize_cell(value: Any) -> Any:
    """Нейтрализовать отдельную строковую ячейку, не повреждая числа и None."""
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" ")
    if value[0] in _FORMULA_PREFIXES or (stripped and stripped[0] in _FORMULA_PREFIXES):
        return "'" + value
    return value


def neutralize_formulas(df: Any) -> Any:
    """Нейтрализовать формулы в DataFrame перед записью в CSV/XLSX.

    Поддерживает колонки object, StringDtype (pandas 2.x/pyarrow) и category.
    Не искажает числовые значения (в т.ч. отрицательные числа) и NaN/None.
    """
    import pandas as pd
    from pandas.api.types import is_object_dtype, is_string_dtype

    if not isinstance(df, pd.DataFrame):
        return df

    result = df.copy()
    for col in result.columns:
        dtype = result[col].dtype
        if is_object_dtype(dtype) or is_string_dtype(dtype):
            result[col] = result[col].map(_neutralize_cell)
        elif isinstance(dtype, pd.CategoricalDtype):
            new_cats = [_neutralize_cell(c) for c in result[col].cat.categories]
            if new_cats != list(result[col].cat.categories):
                result[col] = result[col].astype("object").map(_neutralize_cell)

    return result


def write_csv_safe(df: Any, path: Path | str | None = None, **kwargs) -> str:
    """Записать DataFrame в CSV с нейтрализацией формул."""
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
