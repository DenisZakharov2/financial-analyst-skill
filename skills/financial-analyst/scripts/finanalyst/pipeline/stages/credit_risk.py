from __future__ import annotations

import pandas as pd

from ...credit_risk import (
    CreditRiskConfig,
    calculate_credit_risk,
    credit_risk_summary_frame,
)
from ..pipeline import _Pipeline
from ..utils import headline_row


def _stage_credit_risk(p: _Pipeline) -> None:
    """Кредитный риск (--credit-risk): PD/LGD/EAD, Expected Loss, RWA (Basel IRB)."""
    if not getattr(p.args, "credit_risk", False):
        return

    portfolio = p.tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        p.warnings.append("Кредитный риск пропущен: нет таблицы portfolio.")
        return

    config = CreditRiskConfig()
    result = calculate_credit_risk(portfolio, config)

    if not result.get("available"):
        p.warnings.append(f"Кредитный риск: {result.get('assumption', 'недоступно')}")
        return

    # Summary frame for report
    summary_frame = credit_risk_summary_frame(result)
    p.sections.append((
        "Кредитный риск: PD, LGD, EAD, Expected Loss, RWA",
        summary_frame,
        result["assumption"],
    ))

    # Detailed breakdowns
    if result.get("summary_by_product"):
        prod_frame = pd.DataFrame(result["summary_by_product"])
        p.sections.append((
            "Кредитный риск: разбивка по продуктам",
            prod_frame,
            "EAD-weighted averages per product.",
        ))

    if result.get("summary_by_bucket"):
        bucket_frame = pd.DataFrame(result["summary_by_bucket"])
        p.sections.append((
            "Кредитный риск: разбивка по PAR-бакетам",
            bucket_frame,
            "EAD-weighted averages per PAR bucket.",
        ))

    # Store in metrics payload
    p.metrics_payload["sections"]["credit_risk"] = {
        "portfolio": result["portfolio"],
        "summary_by_product": result.get("summary_by_product"),
        "summary_by_bucket": result.get("summary_by_bucket"),
        "assumption": result["assumption"],
    }

    # Headline
    port = result["portfolio"]
    p.headline.append(headline_row(
        "Ожидаемые потери (EL)", port["total_expected_loss"] / 1e6, "млн руб.", "credit_risk", digits=1
    ))
    p.headline.append(headline_row(
        "RWA", port["total_rwa"] / 1e6, "млн руб.", "credit_risk", digits=1
    ))
    p.headline.append(headline_row(
        "Капитал (8% RWA)", port["capital_requirement"] / 1e6, "млн руб.", "credit_risk", digits=1
    ))
