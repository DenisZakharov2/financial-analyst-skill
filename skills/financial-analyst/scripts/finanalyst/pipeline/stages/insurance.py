from __future__ import annotations

import pandas as pd

from ...insurance import combined_ratio, frequency_severity, reserve_coverage, written_loss_ratio
from ..pipeline import _Pipeline
from ..utils import headline_row


def _expense_ratio(policies: pd.DataFrame) -> float | None:
    """Expense Ratio = расходы / премия, если в таблице есть колонка расходов."""
    if "expense_amount" not in policies.columns or "premium" not in policies.columns:
        return None
    premium = float(pd.to_numeric(policies["premium"], errors="coerce").sum())
    if not premium:
        return None
    expense = float(pd.to_numeric(policies["expense_amount"], errors="coerce").sum())
    return expense / premium


def _stage_insurance(p: _Pipeline) -> None:
    """Страховые метрики (--insurance): Loss Ratio, Combined Ratio."""
    if not getattr(p.args, "insurance", False):
        return

    policies = p.tables.get("insurance_policies")
    if policies is None or policies.empty:
        p.warnings.append("Страховые метрики пропущены: нет таблицы insurance_policies.")
        return

    claims = p.tables.get("insurance_claims")
    lr = written_loss_ratio(policies, claims)
    if not lr.get("available"):
        p.warnings.append(f"Страховые метрики: {lr.get('assumption')}")
        return

    metrics = {"written_loss_ratio": lr["value"]}
    explanation = {"written_loss_ratio": lr["explanation"]}

    er = _expense_ratio(policies)
    combined_value = None
    if er is not None:
        cr = combined_ratio(lr["value"], er)
        combined_value = cr["value"]
        metrics["combined_ratio"] = combined_value
        explanation["combined_ratio"] = cr["explanation"]
    else:
        p.warnings.append("Combined Ratio пропущен: нет колонки expense_amount.")

    # Частота и средняя выплата: план 3.1 относит их к метрикам страховщика P1
    fs = frequency_severity(policies, claims)
    frequency = severity = None
    if fs.get("available"):
        frequency = fs["value"]
        severity = float(fs["explanation"]["severity"])
        metrics["frequency"] = frequency
        metrics["severity"] = severity
        explanation["frequency_severity"] = fs["explanation"]
        p.notes.append(
            f"Страховые метрики: случаев {fs['explanation']['cases_count']} "
            f"на {fs['explanation']['policies_count']} полисов "
            f"({fs['explanation']['cases_scope']})."
        )
    else:
        p.warnings.append(f"Частота и средняя выплата пропущены: {fs.get('assumption')}")

    rc = reserve_coverage(policies)
    coverage = None
    if rc.get("available"):
        coverage = rc["value"]
        metrics["reserve_coverage"] = coverage
        explanation["reserve_coverage"] = rc["explanation"]
    else:
        p.warnings.append(f"Покрытие резервами пропущено: {rc.get('assumption')}")

    frame = pd.DataFrame({
        "Метрика": ["Loss Ratio", "Combined Ratio", "Частота (случаев на полис)",
                    "Средняя выплата", "Покрытие резервами"],
        "Значение": [round(lr["value"], 4),
                     round(combined_value, 4) if combined_value is not None else None,
                     round(frequency, 4) if frequency is not None else None,
                     round(severity, 2) if severity is not None else None,
                     round(coverage, 2) if coverage is not None else None],
        "Единица": ["доля", "доля", "случаев/полис", "₽", "×"],
    })
    p.sections.append((
        "Страховые метрики: Loss Ratio, Combined Ratio, частота, средняя выплата, резервы",
        frame,
        "Loss Ratio = убытки / премия; Combined Ratio = Loss Ratio + Expense Ratio; "
        "частота = случаев / полисов; средняя выплата = убытки / случаев; "
        "покрытие резервами = резервы / убытки (колонка reserve_amount).",
    ))

    p.metrics_payload["sections"]["insurance"] = {
        "metrics": metrics,
        "explanations": explanation,
    }

    p.headline.append(headline_row("Loss Ratio", lr["value"] * 100, "%", "insurance", digits=1))
    if combined_value is not None:
        p.headline.append(headline_row("Combined Ratio", combined_value * 100,
                                       "%", "insurance", digits=1))
