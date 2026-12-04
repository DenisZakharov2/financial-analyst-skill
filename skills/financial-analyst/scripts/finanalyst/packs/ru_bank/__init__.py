"""Российский банковский профиль: PAR, NIM, макро ЦБ, язык ru, валюта RUB.

Включает метрики российского банковского контура. Язык отчёта — ru,
валюта отображения — RUB.
"""

from __future__ import annotations

from finanalyst import builtin_metrics  # noqa: F401  (регистрация метрик профиля)

from .. import PROFILES

__all__ = ["profile_meta"]

profile_meta = PROFILES["ru-bank"]
