"""Нейтрализация опасных формул Excel при чтении таблиц.

Защита от инъекций через ячейки Excel:
- HYPERLINK — может выполнить код или перебросить на фишинг
- DDE / DDEEXECUTE — выполнение команд через DDE
- WEBSERVICE, ENCODEURL — вызов внешних ресурсов
- Начинающиеся с '=' формулы с опасными функциями

Правило: ячейка, содержащую dangerous formula, заменяет на её строковое
представление без формулы (или на None), и пишет предупреждение.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Опасные функции Excel, которые не должны исполняться
DANGEROUS_EXCEL_FUNCTIONS = frozenset({
    "HYPERLINK", "DDE", "DDEEXECUTE", "WEBSERVICE", "ENCODEURL",
    "CMD", "REGISTER", "CALL", "EXEC",
})

# Паттерн dangerous formula: начинается с = и содержит опасную функцию
_DANGEROUS_FORMULA_RE = re.compile(
    r"^\s*=\s*(" + "|".join(DANGEROUS_EXCEL_FUNCTIONS) + r")\s*\(",
    re.IGNORECASE,
)

# Любая формула, начинающаяся с =
_FORMULA_RE = re.compile(r"^\s*=")


def is_dangerous_formula(value: Any) -> bool:
    """Проверить, является ли значение опасной формулой Excel."""
    if not isinstance(value, str):
        return False
    return bool(_DANGEROUS_FORMULA_RE.match(value))


def is_any_formula(value: Any) -> bool:
    """Проверить, является ли значение любой формулой Excel (начинается с =)."""
    if not isinstance(value, str):
        return False
    return bool(_FORMULA_RE.match(value))


def sanitize_excel_cell(value: Any) -> Any:
    """Нейтрализовать одну ячейку Excel.

    - Если ячейка содержит опасную формулу — возвращает None с предупреждением.
    - Если ячейка содержит любую другую формулу — возвращает строковое
      представление без знака '=' (формула нейтрализована).
    - Иначе — возвращает значение без изменений.
    """
    if not isinstance(value, str):
        return value

    if is_dangerous_formula(value):
        logger.warning(
            "Нейтрализована опасная формула Excel: %s",
            value[:100],
        )
        return None

    if is_any_formula(value):
        # Нейтрализуем обычную формулу: убираем '=', оставляем текст
        neutralized = value[1:].strip()
        logger.debug("Нейтрализована формула Excel: %s", value[:100])
        return neutralized

    return value


def sanitize_excel_dataframe(df) -> Any:
    """Нейтрализовать все ячейки DataFrame, прочитанного из Excel.

    Возвращает DataFrame с нейтрализованными формулами.
    """
    import pandas as pd

    if df is None or not isinstance(df, pd.DataFrame):
        return df

    # Проверяем только строковые колонки
    for col in df.columns:
        if df[col].dtype == object:
            mask = df[col].apply(is_any_formula)
            if mask.any():
                df = df.copy()
                df.loc[mask, col] = df.loc[mask, col].apply(sanitize_excel_cell)
    return df
