"""Метрики для страховщиков: Written Loss Ratio и Combined Ratio.

Данные — опциональная таблица ``insurance_policies`` (см.
``references/data-dictionary.md``). Модуль подключается флагом ``--insurance``
и не влияет на остальной конвейер: без таблицы стадия молча пропускается.

Важно: «Loss Ratio» здесь — **written loss ratio** (убытки / застрахованная премия),
а не заработанная (earned). True loss ratio требует заработанной премии,
которой в выгрузке нет.
"""

from __future__ import annotations

import pandas as pd


def written_loss_ratio(policies: pd.DataFrame | None, claims: pd.DataFrame | None = None) -> dict:
    """Written Loss Ratio = сумма убытков / сумма застрахованной премии.

    Убытки берутся из отдельной таблицы ``insurance_claims``, если она есть,
    иначе — из колонки ``claim_amount`` самой таблицы полисов.
    """
    unavailable = {"name": "written_loss_ratio", "available": False, "value": None,
                   "formatted_value": "—"}
    if policies is None or policies.empty or "premium" not in policies.columns:
        return {**unavailable,
                "assumption": "Нет таблицы insurance_policies или колонки premium."}

    written = float(pd.to_numeric(policies["premium"], errors="coerce").sum())

    if claims is not None and not claims.empty and "claim_amount" in claims.columns:
        claims_sum = float(pd.to_numeric(claims["claim_amount"], errors="coerce").sum())
        source_tables = ["insurance_policies", "insurance_claims"]
    elif "claim_amount" in policies.columns:
        claims_sum = float(pd.to_numeric(policies["claim_amount"], errors="coerce").sum())
        source_tables = ["insurance_policies"]
    else:
        return {**unavailable,
                "assumption": "Нет колонки claim_amount — сумма убытков неизвестна."}

    if not written:
        return {**unavailable, "assumption": "Нулевая премия — Written Loss Ratio не определён."}

    value = claims_sum / written
    return {
        "name": "written_loss_ratio",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.1%}",
        "explanation": {
            "formula": "sum(claim_amount) / sum(premium)",
            "numerator": claims_sum,
            "denominator": written,
            "source_tables": source_tables,
        },
    }


def combined_ratio(loss_ratio_value: float | None, expense_ratio: float | None) -> dict:
    """Combined Ratio = Loss Ratio + Expense Ratio. Меньше 100 % — прибыль."""
    unavailable = {"name": "combined_ratio", "available": False, "value": None,
                   "formatted_value": "—",
                   "explanation": {"formula": "loss_ratio + expense_ratio"}}
    if loss_ratio_value is None or expense_ratio is None:
        return {**unavailable, "assumption": "Нет Loss Ratio или Expense Ratio."}

    value = float(loss_ratio_value + expense_ratio)
    return {
        "name": "combined_ratio",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.1%}",
        "explanation": {
            "formula": "loss_ratio + expense_ratio",
            "components": {"loss_ratio": float(loss_ratio_value),
                           "expense_ratio": float(expense_ratio)},
        },
    }


def reserve_coverage(policies: pd.DataFrame | None) -> dict:
    """Покрытие резервами: резервы / уже произошедшие убытки.

    Требует опциональной колонки ``reserve_amount`` (расширение словаря под
    российский рынок, 3.2). Значение больше 1 означает, что резервов хватает на
    все заявленные убытки; меньше 1 — дефицит. Без колонки метрика честно
    недоступна, а не равна нулю.
    """
    unavailable = {"name": "reserve_coverage", "available": False, "value": None,
                   "formatted_value": "—"}
    if policies is None or policies.empty:
        return {**unavailable, "assumption": "Нет таблицы insurance_policies."}
    if "reserve_amount" not in policies.columns:
        return {**unavailable,
                "assumption": "Нет колонки reserve_amount — покрытие резервами не считается."}
    if "claim_amount" not in policies.columns:
        return {**unavailable, "assumption": "Нет колонки claim_amount — базы для покрытия нет."}

    reserves = pd.to_numeric(policies["reserve_amount"], errors="coerce").sum()
    claims = pd.to_numeric(policies["claim_amount"], errors="coerce").sum()
    if not claims or pd.isna(claims) or pd.isna(reserves):
        return {**unavailable, "assumption": "Нулевые убытки или пустые резервы."}

    value = float(reserves / claims)
    return {
        "name": "reserve_coverage",
        "available": True,
        "value": value,
        "formatted_value": f"{value:.2f}×",
        "explanation": {
            "formula": "sum(reserve_amount) / sum(claim_amount)",
            "reserves_total": float(reserves),
            "claims_total": float(claims),
        },
    }


def frequency_severity(policies: pd.DataFrame | None,
                       claims: pd.DataFrame | None = None) -> dict:
    """Частота и средняя выплата страховых случаев.

    Частота = число случаев на один полис, средняя выплата = сумма убытков /
    число случаев. Случаи берутся из ``insurance_claims``, если таблица есть;
    иначе случаем считается полис с непустым ``claim_amount`` — тогда частота
    ограничена единицей, о чём метрика честно предупреждает в допущении.
    """
    unavailable = {"name": "frequency_severity", "available": False, "value": None,
                   "formatted_value": "—"}
    if policies is None or policies.empty:
        return {**unavailable,
                "assumption": "Нет таблицы insurance_policies — частота и выплата не считаются."}

    policies_count = len(policies)

    if claims is not None and not claims.empty and "claim_amount" in claims.columns:
        amount = pd.to_numeric(claims["claim_amount"], errors="coerce").dropna()
        cases = int(len(amount))
        total = float(amount.sum())
        source = ["insurance_policies", "insurance_claims"]
        scope = "число строк insurance_claims"
    elif "claim_amount" in policies.columns:
        amount = pd.to_numeric(policies["claim_amount"], errors="coerce")
        paid = amount[amount.fillna(0) > 0]
        cases = int(len(paid))
        total = float(paid.sum())
        source = ["insurance_policies"]
        scope = "полисы с claim_amount > 0; при нескольких случаях на полис частота занижена"
    else:
        return {**unavailable,
                "assumption": "Нет колонки claim_amount — ни частоты, ни средней выплаты."}

    if not policies_count or not cases:
        return {**unavailable,
                "assumption": "Нет полисов или нет ни одного случая — метрика не определена."}

    frequency = cases / policies_count
    severity = total / cases
    return {
        "name": "frequency_severity",
        "available": True,
        "value": frequency,
        "formatted_value": f"{frequency:.3f}",
        "explanation": {
            "formula": "cases / policies; severity = sum(claim_amount) / cases",
            "policies_count": policies_count,
            "cases_count": cases,
            "claims_total": total,
            "severity": severity,
            "cases_scope": scope,
            "source_tables": source,
        },
    }
