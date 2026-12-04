"""Пакеты профилей домена: generic, ru-bank, insurance, pension.

Профиль выбирается явно через ``--profile`` (или поле ``profile`` в YAML).
Каждый подпакет при импорте регистрирует свои метрики в общем
:class:`finanalyst.registry.MetricRegistry` и задаёт метаданные профиля
(валюта отображения, язык, описание).

Доступные профили:
    * ``generic``   — PAR, суммы, концентрация, мост двух файлов,
                      без привязки к рублю и русскому контуру.
    * ``ru-bank``   — российская банковская книга: PAR, NIM, макро ЦБ,
                      язык ru, валюта RUB.
    * ``insurance`` — полисы и убытки: written_loss_ratio, frequency,
                      severity.
    * ``pension``   — НПФ: holding_period_return, tracking_error,
                      allocation_drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

VALID_PROFILES: Final[tuple[str, ...]] = ("generic", "ru-bank", "insurance", "pension")


@dataclass(frozen=True)
class ProfileMeta:
    """Метаданные профиля: валюта отображения, язык, описание.

    ``allow_multi_currency`` — профиль разрешает смешивание валют в одном
    портфеле (требует fx_rates для приведения к базовой валюте).
    """

    key: str
    currency: str | None
    language: str  # "ru" | "en"
    description: str
    allow_multi_currency: bool = False


PROFILES: Final[dict[str, ProfileMeta]] = {
    "generic": ProfileMeta(
        key="generic",
        currency=None,
        language="en",
        description="Универсальный профиль: PAR, суммы, концентрация без привязки к валюте.",
        allow_multi_currency=True,
    ),
    "ru-bank": ProfileMeta(
        key="ru-bank",
        currency="RUB",
        language="ru",
        description="Российская банковская книга: PAR, NIM, макро ЦБ.",
    ),
    "insurance": ProfileMeta(
        key="insurance",
        currency="RUB",
        language="ru",
        description="Страхование: written_loss_ratio, frequency, severity.",
    ),
    "pension": ProfileMeta(
        key="pension",
        currency=None,
        language="ru",
        description="НПФ: holding_period_return, tracking_error, allocation_drift.",
    ),
}


def get_profile_meta(key: str) -> ProfileMeta:
    """Вернуть метаданные профиля по ключу.

    Если ключ неизвестен — возвращается ``generic``.
    """
    if key not in PROFILES:
        return PROFILES["generic"]
    return PROFILES[key]
