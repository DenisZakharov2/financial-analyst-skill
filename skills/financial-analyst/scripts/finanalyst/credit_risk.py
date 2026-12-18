"""Credit Risk metrics: PD, LGD, EAD, Expected Loss, RWA (Basel II/III IRB).

Calculates Basel-style credit risk metrics from portfolio data.
Requires optional columns: score, default_flag, lgd, ead.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class CreditRiskConfig:
    """Configuration for credit risk calculations."""

    # PD calibration: map score to PD using logistic calibration
    # PD = 1 / (1 + exp(a + b * score))
    # Default a=-3.0, b=+0.01: score 300 -> PD~0.50, score 600 -> PD~0.047, score 850 -> PD~0.004.
    pd_calibration_a: float = -3.0
    pd_calibration_b: float = 0.01
    default_pd: float = 0.02
    default_lgd: float = 0.45
    ccf: float = 0.5
    asset_correlation: float = 0.24
    maturity: float = 2.5


def _score_to_pd(score: pd.Series, a: float, b: float) -> pd.Series:
    """Convert score to PD using overflow-safe logistic calibration."""
    from scipy.special import expit

    linear = -(a + b * score.astype(float))
    return pd.Series(expit(linear), index=score.index, dtype=float)


def _calculate_pd(
    portfolio: pd.DataFrame,
    config: CreditRiskConfig,
) -> pd.Series:
    """Calculate Probability of Default per account."""
    pd_series = pd.Series(config.default_pd, index=portfolio.index, dtype=float)

    if "default_flag" in portfolio.columns:
        defaulted = pd.to_numeric(portfolio["default_flag"], errors="coerce").fillna(0).astype(int) == 1
        pd_series[defaulted] = 1.0

    if "dpd" in portfolio.columns:
        dpd_default = pd.to_numeric(portfolio["dpd"], errors="coerce").fillna(0) >= 90
        pd_series[dpd_default] = 1.0

    if "score" in portfolio.columns:
        scores = pd.to_numeric(portfolio["score"], errors="coerce")
        mask = (pd_series < 1.0) & scores.notna()
        if mask.any():
            pd_series.loc[mask] = _score_to_pd(scores.loc[mask], config.pd_calibration_a, config.pd_calibration_b)

    return pd_series.fillna(config.default_pd).clip(0.0, 1.0)


def _calculate_lgd(portfolio: pd.DataFrame, config: CreditRiskConfig) -> pd.Series:
    """Calculate Loss Given Default per account."""
    if "lgd" in portfolio.columns:
        lgd = pd.to_numeric(portfolio["lgd"], errors="coerce")
        return lgd.clip(0.0, 1.0).fillna(config.default_lgd)
    return pd.Series(config.default_lgd, index=portfolio.index, dtype=float)


def _calculate_ead(
    portfolio: pd.DataFrame,
    config: CreditRiskConfig,
) -> pd.Series:
    """Calculate Exposure at Default per account."""
    if "ead" in portfolio.columns:
        ead = pd.to_numeric(portfolio["ead"], errors="coerce")
        return ead.clip(lower=0.0).fillna(0.0)

    balance = (
        pd.to_numeric(portfolio["balance"], errors="coerce").fillna(0.0)
        if "balance" in portfolio.columns
        else pd.Series(0.0, index=portfolio.index, dtype=float)
    )
    limit = (
        pd.to_numeric(portfolio["limit_amount"], errors="coerce").fillna(0.0)
        if "limit_amount" in portfolio.columns
        else pd.Series(0.0, index=portfolio.index, dtype=float)
    )

    undrawn = (limit - balance).clip(lower=0.0)
    ead = balance + config.ccf * undrawn
    return ead.clip(lower=0.0)


def _vasicek_k_vectorized(
    pd_arr: np.ndarray,
    lgd_arr: np.ndarray,
    rho: float,
    maturity: float,
) -> np.ndarray:
    """Vectorized Basel II/III IRB capital requirement K with maturity adjustment."""
    from scipy.stats import norm

    k = np.zeros_like(pd_arr, dtype=float)
    valid = (pd_arr > 0.0) & (pd_arr < 1.0)
    if not np.any(valid):
        return k

    pd_v = np.clip(pd_arr[valid], 1e-6, 1.0 - 1e-6)
    lgd_v = lgd_arr[valid]
    z = norm.ppf(0.999)
    g_pd = norm.ppf(pd_v)
    base_k = lgd_v * norm.cdf(((1.0 - rho) ** -0.5) * g_pd + ((rho / (1.0 - rho)) ** 0.5) * z) - pd_v * lgd_v
    # Basel II/III IRB maturity adjustment: b(PD) = (0.11852 - 0.05478 * ln(PD))^2
    b_pd = (0.11852 - 0.05478 * np.log(pd_v)) ** 2
    denom = np.maximum(1.0 - 1.5 * b_pd, 1e-6)
    maturity_adj = (1.0 + (maturity - 2.5) * b_pd) / denom
    k[valid] = np.maximum(base_k * maturity_adj, 0.0)
    return k


def _safe_weighted_avg(values: pd.Series, weights: pd.Series) -> float:
    w_sum = float(weights.sum())
    if w_sum <= 0.0:
        return float(values.mean()) if len(values) > 0 else 0.0
    return float(np.average(values, weights=weights))


def calculate_credit_risk(
    portfolio: pd.DataFrame,
    config: CreditRiskConfig | None = None,
    include_account_level: bool | None = None,
) -> dict:
    """Calculate full credit risk metrics for portfolio."""
    if portfolio is None or portfolio.empty:
        warnings.warn("calculate_credit_risk: empty portfolio")
        return {
            "available": False,
            "assumption": "Portfolio table is empty.",
        }

    if config is None:
        config = CreditRiskConfig()

    df = portfolio.copy()
    if "account_id" not in df.columns:
        warnings.warn("credit_risk: account_id column missing")
        return {"available": False, "assumption": "Missing account_id column."}

    pd_series = _calculate_pd(df, config)
    lgd_series = _calculate_lgd(df, config)
    ead_series = _calculate_ead(df, config)
    el_series = pd_series * lgd_series * ead_series

    total_ead = float(ead_series.sum())
    if total_ead > 0:
        portfolio_pd = float((pd_series * ead_series).sum() / total_ead)
        portfolio_lgd = float((lgd_series * ead_series).sum() / total_ead)
    else:
        portfolio_pd = config.default_pd
        portfolio_lgd = config.default_lgd

    total_expected_loss = float(el_series.sum())

    # Vectorized Basel II/III IRB RWA using account-level LGD and maturity adjustment
    k_arr = _vasicek_k_vectorized(
        pd_series.to_numpy(dtype=float),
        lgd_series.to_numpy(dtype=float),
        config.asset_correlation,
        config.maturity,
    )
    rwa_per_account = pd.Series(ead_series.to_numpy(dtype=float) * k_arr * 12.5, index=df.index)
    total_rwa = float(rwa_per_account.sum())
    capital_requirement = total_rwa * 0.08

    def _summarize(group_col: str) -> list[dict] | None:
        if group_col not in df.columns:
            return None
        tmp = pd.DataFrame({
            group_col: df[group_col],
            "pd": pd_series,
            "lgd": lgd_series,
            "ead": ead_series,
            "el": el_series,
            "rwa": rwa_per_account,
        })
        rows = []
        for g_val, grp in tmp.groupby(group_col, dropna=False):
            rows.append({
                group_col: g_val,
                "accounts": int(len(grp)),
                "total_ead": round(float(grp["ead"].sum()), 4),
                "avg_pd": round(_safe_weighted_avg(grp["pd"], grp["ead"]), 4),
                "avg_lgd": round(_safe_weighted_avg(grp["lgd"], grp["ead"]), 4),
                "total_el": round(float(grp["el"].sum()), 4),
                "total_rwa": round(float(grp["rwa"].sum()), 4),
            })
        return rows

    summary_by_product = _summarize("product_code")
    summary_by_bucket = _summarize("par_bucket")

    emit_accounts = (len(df) <= 50_000) if include_account_level is None else include_account_level
    account_level = (
        {
            "pd": pd_series.round(6).to_dict(),
            "lgd": lgd_series.round(4).to_dict(),
            "ead": ead_series.round(2).to_dict(),
            "expected_loss": el_series.round(2).to_dict(),
        }
        if emit_accounts
        else None
    )

    return {
        "available": True,
        "account_level": account_level,
        "portfolio": {
            "portfolio_pd": round(portfolio_pd, 6),
            "portfolio_lgd": round(portfolio_lgd, 4),
            "total_ead": round(total_ead, 2),
            "total_expected_loss": round(total_expected_loss, 2),
            "total_rwa": round(total_rwa, 2),
            "capital_requirement": round(capital_requirement, 2),
            "el_ratio": round(total_expected_loss / total_ead if total_ead > 0 else 0.0, 6),
        },
        "summary_by_product": summary_by_product,
        "summary_by_bucket": summary_by_bucket,
        "assumption": (
            f"PD: score calibration (a={config.pd_calibration_a}, b={config.pd_calibration_b}) "
            f"or default_flag/dpd>=90 -> 1.0, else default {config.default_pd}. "
            f"LGD: account-level column or default {config.default_lgd}. "
            f"EAD: balance + {config.ccf}*undrawn or column. "
            f"RWA: Basel IRB (rho={config.asset_correlation}, M={config.maturity})."
        ),
    }


def credit_risk_summary_frame(result: dict) -> pd.DataFrame:
    """Format credit risk result as DataFrame for reporting."""
    if not result.get("available"):
        return pd.DataFrame()

    port = result["portfolio"]
    rows = [
        {"Метрика": "Средний PD (EAD-weighted)", "Значение": f"{port['portfolio_pd']:.4%}", "Ед.": ""},
        {"Метрика": "Средний LGD (EAD-weighted)", "Значение": f"{port['portfolio_lgd']:.2%}", "Ед.": ""},
        {"Метрика": "Общий EAD", "Значение": f"{port['total_ead']:,.0f}", "Ед.": "руб."},
        {"Метрика": "Ожидаемые потери (EL)", "Значение": f"{port['total_expected_loss']:,.0f}", "Ед.": "руб."},
        {"Метрика": "Отношение EL / EAD", "Значение": f"{port['el_ratio']:.4%}", "Ед.": ""},
        {"Метрика": "RWA (Basel IRB)", "Значение": f"{port['total_rwa']:,.0f}", "Ед.": "руб."},
        {"Метрика": "Требование к капиталу (8%)", "Значение": f"{port['capital_requirement']:,.0f}", "Ед.": "руб."},
    ]
    return pd.DataFrame(rows)
