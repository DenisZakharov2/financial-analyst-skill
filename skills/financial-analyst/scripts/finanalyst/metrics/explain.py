"""Хелпер для построения структуры ``explanation`` ключевых метрик.

Собирает описание того, как метрика посчитана: формула, числитель,
знаменатель, фильтры, исходные таблицы и колонки, зерно данных и ссылку
на контракт. Используется в ``portfolio_summary``, ``finance_summary``
и ``unit_economics`` — старые ключи с числами (``par30_pct``, ``nim_pct``,
``cac`` и т.д.) остаются на верхнем уровне, обратная совместимость сохраняется.
"""


def build_explanation(
    formula: str,
    *,
    numerator=None,
    denominator=None,
    filters: list[str] | None = None,
    source_tables: list[str] | None = None,
    source_columns: list[str] | None = None,
    grain: str = "snapshot",
    contract: str | None = None,
    scale: float = 1.0,
) -> dict:
    """Вернуть словарь ``explanation`` для одной метрики.

    Все поля кроме ``formula`` опциональны — absent fields пишутся как ``null``
    или пустой список, чтобы JSON Schema с валидацией не ломалась.
    """
    return {
        "formula": formula,
        "numerator": numerator,
        "denominator": denominator,
        "scale": scale,
        "filters": filters or [],
        "source_tables": source_tables or [],
        "source_columns": source_columns or [],
        "grain": grain,
        "contract": contract,
    }
