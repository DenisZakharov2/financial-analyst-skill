"""Декомпозиция отклонений (Bridge / Waterfall): Plan vs Fact, Period vs Period.

Разбивает изменение метрики между двумя срезами на эффекты:
- объём (volume) — изменение количества при неизменной цене/ставке
- цена/ставка (price) — изменение цены/ставки при неизменном объёме
- микс (mix) — изменение структуры продуктов/сегментов
- остаток (unexplained) — то, что не объясняется тремя эффектами выше

Все функции возвращают dict, совместимый с форматом метрик finanalyst.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _safe_div(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """Безопасное деление: 0/0 -> 0, x/0 -> 0."""
    return pd.Series(np.where(denominator != 0, numerator / denominator, 0.0), index=numerator.index)


def bridge_plan_fact(
    plan: pd.DataFrame,
    fact: pd.DataFrame,
    value_col: str = "value",
    volume_col: str | None = None,
    price_col: str | None = None,
    group_cols: list[str] | None = None,
) -> dict:
    """Декомпозиция отклонения Факт vs План на объём, цену и микс.

    Параметры
    ---------
    plan : DataFrame
        Плановые значения с колонками value_col (и опционально volume_col, price_col).
    fact : DataFrame
        Фактические значения теми же колонками.
    value_col : str
        Название колонки с денежной метрикой (выручка, маржа и т.п.).
    volume_col : str | None
        Название колонки с объёмом (количество сделок, клиентов и т.п.).
        Если None — объём выводится как value / price.
    price_col : str | None
        Название колонки с ценой/ставкой. Если None — цена = value / volume.
    group_cols : list[str] | None
        Колонки для группировки (например, ["product_code", "region"]).
        Если None — агрегация по всему датасету.

    Возвращает
    --------
    dict с ключами:
        plan_total, fact_total, delta_abs, delta_pct,
        volume_effect, price_effect, mix_effect, unexplained,
        rows — детализация по группам (если group_cols заданы).
    """
    if plan is None or plan.empty or fact is None or fact.empty:
        return {
            "available": False,
            "assumption": "План и факт не должны быть пустыми.",
        }

    p = plan.copy()
    f = fact.copy()

    # Нормализуем group_cols
    if group_cols is None:
        group_cols = []
    available_group_cols = [c for c in group_cols if c in p.columns and c in f.columns]

    # Вычисляем объём и цену если не заданы явно
    if volume_col is None and volume_col not in p.columns:
        if price_col and price_col in p.columns and price_col in f.columns:
            p["_volume"] = _safe_div(p[value_col], p[price_col])
            f["_volume"] = _safe_div(f[value_col], f[price_col])
            volume_col = "_volume"
        else:
            # Без объёма и цены — только разница в стоимости (один эффект)
            p["_volume"] = 1.0
            f["_volume"] = 1.0
            volume_col = "_volume"
    if price_col is None and price_col not in p.columns:
        p["_price"] = _safe_div(p[value_col], p[volume_col])
        f["_price"] = _safe_div(f[value_col], f[volume_col])
        price_col = "_price"

    # Агрегируем по группам
    if available_group_cols:
        p_agg = p.groupby(available_group_cols, dropna=False)[[value_col, volume_col, price_col]].sum().reset_index()
        f_agg = f.groupby(available_group_cols, dropna=False)[[value_col, volume_col, price_col]].sum().reset_index()
    else:
        p_agg = p[[value_col, volume_col, price_col]].sum().to_frame().T
        f_agg = f[[value_col, volume_col, price_col]].sum().to_frame().T

    # Приводим цену к средневзвешенной (value / volume)
    p_agg["_price_w"] = _safe_div(p_agg[value_col], p_agg[volume_col])
    f_agg["_price_w"] = _safe_div(f_agg[value_col], f_agg[volume_col])

    # Объединяем план и факт по группам
    plan_col = f"{value_col}_plan"
    fact_col = f"{value_col}_fact"
    volume_plan_col = f"{volume_col}_plan"
    volume_fact_col = f"{volume_col}_fact"
    price_plan_col = f"{price_col}_plan"
    price_fact_col = f"{price_col}_fact"

    if available_group_cols:
        merged = p_agg.merge(f_agg, on=available_group_cols, how="outer", suffixes=("_plan", "_fact")).fillna(0)
    else:
        merged = pd.DataFrame({
            plan_col: [p_agg[value_col].iloc[0]],
            fact_col: [f_agg[value_col].iloc[0]],
            volume_plan_col: [p_agg[volume_col].iloc[0]],
            volume_fact_col: [f_agg[volume_col].iloc[0]],
            price_plan_col: [p_agg["_price_w"].iloc[0]],
            price_fact_col: [f_agg["_price_w"].iloc[0]],
        })

    # Эффекты по формулам Bridge:
    # Volume effect = (V_fact - V_plan) * P_plan
    # Price effect = (P_fact - P_plan) * V_plan
    # Mix effect = (V_fact - V_plan) * (P_fact - P_plan)  (взаимодействие)
    merged["volume_effect"] = (merged[volume_fact_col] - merged[volume_plan_col]) * merged[price_plan_col]
    merged["price_effect"] = (merged[price_fact_col] - merged[price_plan_col]) * merged[volume_plan_col]
    merged["mix_effect"] = (merged[volume_fact_col] - merged[volume_plan_col]) * (merged[price_fact_col] - merged[price_plan_col])

    plan_total = float(merged[plan_col].sum())
    fact_total = float(merged[fact_col].sum())
    delta_abs = fact_total - plan_total
    delta_pct = (delta_abs / plan_total * 100) if plan_total != 0 else None

    volume_effect_total = float(merged["volume_effect"].sum())
    price_effect_total = float(merged["price_effect"].sum())
    mix_effect_total = float(merged["mix_effect"].sum())
    unexplained = delta_abs - volume_effect_total - price_effect_total - mix_effect_total

    result: dict = {
        "available": True,
        "plan_total": round(plan_total, 2),
        "fact_total": round(fact_total, 2),
        "delta_abs": round(delta_abs, 2),
        "delta_pct": round(delta_pct, 2) if delta_pct is not None else None,
        "volume_effect": round(volume_effect_total, 2),
        "price_effect": round(price_effect_total, 2),
        "mix_effect": round(mix_effect_total, 2),
        "unexplained": round(unexplained, 2),
    }

    if available_group_cols:
        rows = []
        for _, row in merged.iterrows():
            group = {c: row[c] for c in available_group_cols}
            rows.append({
                **group,
                "plan": round(row[plan_col], 2),
                "fact": round(row[fact_col], 2),
                "delta": round(row[fact_col] - row[plan_col], 2),
                "volume_effect": round(row["volume_effect"], 2),
                "price_effect": round(row["price_effect"], 2),
                "mix_effect": round(row["mix_effect"], 2),
            })
        result["rows"] = rows

    return result


def period_vs_period(
    current: pd.DataFrame,
    prior: pd.DataFrame,
    value_col: str = "value",
    period_col: str = "period",
    volume_col: str | None = None,
    price_col: str | None = None,
) -> dict:
    """Сравнение периода с предыдущим (Period vs Period) с декомпозицией.

    Аналог bridge_plan_fact, но параметры берутся из двух таблиц с одинаковой
    структурой, различающейся значениями в period_col.

    Возвращает dict с полями bridge + список периодов.
    """
    if current is None or current.empty or prior is None or prior.empty:
        return {
            "available": False,
            "assumption": "Оба периода не должны быть пустыми.",
        }

    periods_current = sorted(current[period_col].astype(str).unique()) if period_col in current.columns else []
    periods_prior = sorted(prior[period_col].astype(str).unique()) if period_col in prior.columns else []

    result = bridge_plan_fact(
        plan=prior,
        fact=current,
        value_col=value_col,
        volume_col=volume_col,
        price_col=price_col,
    )
    result["periods"] = {
        "current": periods_current,
        "prior": periods_prior,
    }
    return result


def bridge_waterfall_series(
    periods: list[str],
    values: list[float],
) -> list[dict]:
    """Построить данные для Waterfall-диаграммы по последовательности периодов.

    Каждый элемент — шаг водопада: start, исходное значение, изменение, конечное.
    """
    if not periods or not values or len(periods) != len(values):
        return []

    steps: list[dict] = []
    running = 0.0
    for i, (period, val) in enumerate(zip(periods, values)):
        if i == 0:
            steps.append({
                "period": period,
                "type": "start",
                "value": round(val, 2),
                "running": round(val, 2),
            })
            running = val
        else:
            change = val - running
            steps.append({
                "period": period,
                "type": "change",
                "value": round(change, 2),
                "running": round(val, 2),
            })
            running = val
    return steps
