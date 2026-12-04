"""Профиль НПФ: holding_period_return, tracking_error, allocation_drift.

Доходность — простая держательная (end/start - 1), не Sharpe на грязной
доходности. True pension return требует cash flows.
"""

from __future__ import annotations

from finanalyst import builtin_metrics  # noqa: F401  (регистрация метрик профиля)

from .. import PROFILES

__all__ = ["profile_meta"]

profile_meta = PROFILES["pension"]
