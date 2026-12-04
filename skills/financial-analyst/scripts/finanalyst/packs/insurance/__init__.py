"""Страховой профиль: written_loss_ratio, frequency, severity.

Метрики честно называются: written_loss_ratio (убытки к застрахованной
премии), а не "earned loss ratio". Частота использует claim_count, если
колонка есть.
"""

from __future__ import annotations

from finanalyst import builtin_metrics  # noqa: F401  (регистрация метрик профиля)

from .. import PROFILES

__all__ = ["profile_meta"]

profile_meta = PROFILES["insurance"]
