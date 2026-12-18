"""Нейтрализация опасных формул Excel при чтении таблиц.

Защита от инъекций через ячейки Excel:
- HYPERLINK — может выполнить код или перебросить на фишинг
- DDE / DDEEXECUTE — выполнение команд через DDE
- WEBSERVICE, ENCODEURL — вызов внешних ресурсов
- Формулы с префиксами =, +, -, @, табуляцией или переносом строки (в т.ч. вложенные)

Правило: ячейка, содержащая опасную формулу, заменяется на None с предупреждением;
любая другая формула нейтрализуется удалением ведущего префикса формулы.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Опасные функции Excel, которые не должны исполняться
DANGEROUS_EXCEL_FUNCTIONS = frozenset({
    "HYPERLINK", "DDE", "DDEEXECUTE", "WEBSERVICE", "ENCODEURL",
    "CMD", "REGISTER", "CALL", "EXEC", "IMPORTXML", "IMPORTRANGE", "IMPORTDATA",
})

# Префикс формулы Excel (с учётом ведущих пробелов/управляющих символов)
_FORMULA_RE = re.compile(r"^[\s]*[=+\-@]")
_NUMERIC_LITERAL_RE = re.compile(r"^[\s]*[+-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?[\s]*$")

# Опасная функция в любом месте формулы (включая вложенные =IF(1,HYPERLINK(...),0))
_DANGEROUS_FUNC_RE = re.compile(
    r"\b(" + "|".join(sorted(DANGEROUS_EXCEL_FUNCTIONS)) + r")\s*\(",
    re.IGNORECASE,
)


def is_any_formula(value: Any) -> bool:
    """Проверить, является ли строковое значение формулой Excel."""
    if not isinstance(value, str) or not value:
        return False
    if _NUMERIC_LITERAL_RE.match(value):
        return False
    return bool(_FORMULA_RE.match(value)) or value[0] in ("\t", "\r", "\n")


def is_dangerous_formula(value: Any) -> bool:
    """Проверить, является ли значение опасной формулой Excel (в т.ч. вложенной)."""
    if not is_any_formula(value):
        return False
    return bool(_DANGEROUS_FUNC_RE.search(value))


def sanitize_excel_cell(value: Any) -> Any:
    """Нейтрализовать одну ячейку Excel."""
    if not isinstance(value, str):
        return value

    if is_dangerous_formula(value):
        logger.warning("Нейтрализована опасная формула Excel: %s", value[:100])
        return None

    if is_any_formula(value):
        # Сначала убираем ведущие пробелы/управляющие символы, затем префикс формулы
        stripped = value.lstrip(" \t\r\n")
        neutralized = stripped.lstrip("=+-@").strip()
        logger.debug("Нейтрализована формула Excel: %s", value[:100])
        return neutralized

    return value


def sanitize_excel_dataframe(df: Any) -> Any:
    """Нейтрализовать все ячейки DataFrame, прочитанного из Excel."""
    import pandas as pd
    from pandas.api.types import is_object_dtype, is_string_dtype

    if df is None or not isinstance(df, pd.DataFrame):
        return df

    copied = False
    for col in df.columns:
        dtype = df[col].dtype
        if not (is_object_dtype(dtype) or is_string_dtype(dtype) or isinstance(dtype, pd.CategoricalDtype)):
            continue
        series = df[col].astype("object") if isinstance(dtype, pd.CategoricalDtype) else df[col]
        mask = series.map(is_any_formula)
        if mask.any():
            if not copied:
                df = df.copy()
                copied = True
            if isinstance(df[col].dtype, pd.CategoricalDtype):
                df[col] = df[col].astype("object")
            df.loc[mask, col] = df.loc[mask, col].map(sanitize_excel_cell)
    return df
