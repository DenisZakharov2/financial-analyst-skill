"""Пример плагина v2: суммарный баланс портфеля.

Демонстрационный плагин для справочника `references/plugins.md`.
Выполняется только через безопасный загрузчик v2 (`plugin_loader_v2`)
в изолированном subprocess с ресурсными лимитами.
"""
from __future__ import annotations

import pandas as pd
from finanalyst.plugins import PluginContext


def compute(tables: dict[str, pd.DataFrame], ctx: PluginContext) -> pd.DataFrame:
    """Вернуть суммарный баланс портфеля в виде однострокового DataFrame."""
    portfolio = tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        return pd.DataFrame({"metric": ["total_balance"], "value": [0.0]})
    total = float(portfolio["balance"].sum()) if "balance" in portfolio.columns else 0.0
    return pd.DataFrame({"metric": ["total_balance"], "value": [total]})


# Метаданные для обратной совместимости со старым реестром плагинов.
compute._metric_name = "total_balance_v2"
compute._display_name = "Total Balance (plugin v2)"
compute._description = "Пример плагина v2: суммарный баланс портфеля"
compute._required_tables = ["portfolio"]
compute._required_columns = {"portfolio": ["balance"]}
compute._output_schema = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "metric": {"type": "string"},
            "value": {"type": "number"},
        },
        "required": ["metric", "value"],
    },
}
