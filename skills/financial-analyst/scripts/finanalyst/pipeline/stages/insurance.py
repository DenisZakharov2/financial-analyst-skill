from __future__ import annotations

import pandas as pd

from ...insurance import combined_ratio, loss_ratio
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
    lr = loss_ratio(policies, claims)
    if not lr.get("available"):
        p.warnings.append(f"Страховые метрики: {lr.get('assumption')}")
        return

    metrics = {"loss_ratio": lr["value"]}
    explanation = {"loss_ratio": lr["explanation"]}

    er = _expense_ratio(policies)
    combined_value = None
    if er is not None:
        cr = combined_ratio(lr["value"], er)
        combined_value = cr["value"]
        metrics["combined_ratio"] = combined_value
        explanation["combined_ratio"] = cr["explanation"]
    else:
        p.warnings.append("Combined Ratio пропущен: нет колонки expense_amount.")

    frame = pd.DataFrame({
        "Метрика": ["Loss Ratio", "Combined Ratio"],
        "Значение, %": [round(lr["value"] * 100, 2),
                        round(combined_value * 100, 2) if combined_value is not None else None],
    })
    p.sections.append((
        "Страховые метрики: Loss Ratio и Combined Ratio",
        frame,
        "Loss Ratio = убытки / премия; Combined Ratio = Loss Ratio + Expense Ratio.",
    ))

    p.metrics_payload["sections"]["insurance"] = {
        "metrics": metrics,
        "explanations": explanation,
    }

    p.headline.append(headline_row("Loss Ratio", lr["value"] * 100, "%", "insurance", digits=1))
    if combined_value is not None:
        p.headline.append(headline_row("Combined Ratio", combined_value * 100,
                                       "%", "insurance", digits=1))
