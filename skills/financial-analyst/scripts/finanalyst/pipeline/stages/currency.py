"""Стадия «Валютный гейт»: проверка смешивания валют и наличия курсов.

Правило (раздел 6.5 стратегии):
- Таблица ``fx_rates(currency, rate_date, rub_per_unit)`` либо отказ.
- Профиль говорит, можно ли складывать разные валюты.
- Без курса мультивалютный баланс — ``blocked``.
- В ``--strict`` ещё и exit 2.
"""

from __future__ import annotations

from ...policy.currency import check_currency_consistency
from ..pipeline import _Pipeline


def _stage_currency(p: _Pipeline) -> None:
    """Проверить валютную консистентность загруженных таблиц.

    Результат записывается в ``p.currency_check`` (CurrencyCheckResult) и
    ``p.warnings``. Если гейт не пройден в strict-режиме, вызывающий код
    должен вернуть exit 2.
    """
    config = p.config
    strict = bool(getattr(config, "strict", False))

    # allow_multi_currency из метаданных профиля
    from ...packs import get_profile_meta

    profile_meta = get_profile_meta(getattr(config, "profile", "generic") or "generic")
    allow_multi = bool(getattr(profile_meta, "allow_multi_currency", False))

    result = check_currency_consistency(
        p.tables,
        allow_multi_currency=allow_multi,
        strict=strict,
    )
    p.currency_check = result

    if not result.ok:
        p.warnings.append(
            f"Валютный гейт: {result.reason}"
        )
        # В strict-режиме также добавляем в quality-подобный флаг для exit 2
        p.currency_blocked = True
    else:
        p.currency_blocked = False
        if result.currencies:
            p.notes.append(
                f"Валюты: {', '.join(result.currencies)}"
                + (f", курс от {result.rate_date}" if result.rate_date else "")
            )
