"""Валютный гейт: проверка, что баланс не смешивает валюты без курса.

Правило (раздел 6.5 стратегии):
- Таблица ``fx_rates(currency, rate_date, rub_per_unit)`` либо отказ.
- Профиль говорит, можно ли складывать разные валюты.
- Без курса мультивалютный баланс — ``blocked``.
- В ``--strict`` ещё и exit 2.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class CurrencyCheckResult:
    ok: bool
    status: str  # "ok" | "blocked" | "insufficient_data"
    reason: str | None
    currencies: list[str]  # валюты, найденные в данных
    rates: dict[str, float]  # currency -> rub_per_unit из fx_rates
    rate_date: str | None  # дата курса из fx_rates


def _detect_currencies(tables: dict[str, pd.DataFrame]) -> list[str]:
    """Собрать уникальные валюты из portfolio и finance."""
    found: set[str] = set()
    for table_name in ("portfolio", "finance"):
        df = tables.get(table_name)
        if df is None or "currency" not in df.columns:
            continue
        # currency — строковый код, не число
        for v in df["currency"].dropna().astype(str).str.strip().str.upper():
            if v:
                found.add(v)
    return sorted(found)


def check_currency_consistency(
    tables: dict[str, pd.DataFrame],
    allow_multi_currency: bool = False,
    strict: bool = False,
) -> CurrencyCheckResult:
    """Проверить, можно ли считать баланс без валютного гейта.

    Args:
        tables: загруженные таблицы (может содержать ``fx_rates``).
        allow_multi_currency: профиль разрешает смешивание валют
            (например, ``generic`` — да, ``ru-bank`` — нет).
        strict: если True и гейт не пройден — результат ``blocked``
            (вызывающий код должен вернуть exit 2).

    Returns:
        CurrencyCheckResult с вердиктом и причиной.
    """
    currencies = _detect_currencies(tables)

    if not currencies:
        return CurrencyCheckResult(
            ok=True,
            status="ok",
            reason=None,
            currencies=[],
            rates={},
            rate_date=None,
        )

    # Есть валюты. Проверяем fx_rates.
    fx = tables.get("fx_rates")
    rates: dict[str, float] = {}
    rate_date: str | None = None

    if fx is not None and not fx.empty and {"currency", "rub_per_unit"}.issubset(fx.columns):
        fx_clean = fx.dropna(subset=["currency", "rub_per_unit"]).copy()
        fx_clean["currency"] = fx_clean["currency"].astype(str).str.strip().str.upper()
        fx_clean["rub_per_unit"] = pd.to_numeric(fx_clean["rub_per_unit"], errors="coerce")
        fx_clean = fx_clean.dropna(subset=["rub_per_unit"])
        fx_clean = fx_clean[fx_clean["rub_per_unit"] > 0]
        if "rate_date" in fx_clean.columns:
            fx_clean["_sort_dt"] = pd.to_datetime(fx_clean["rate_date"], errors="coerce")
            fx_clean = fx_clean.sort_values("_sort_dt", na_position="first")
            dates = fx_clean["rate_date"].dropna().astype(str).str.strip()
            if not dates.empty:
                rate_date = str(dates.iloc[-1])
        rates = dict(zip(fx_clean["currency"], fx_clean["rub_per_unit"].astype(float)))

    # Если только одна валюта — всё ок, курс не нужен
    if len(currencies) == 1:
        return CurrencyCheckResult(
            ok=True,
            status="ok",
            reason=None,
            currencies=currencies,
            rates=rates,
            rate_date=rate_date,
        )

    # Несколько валют
    if allow_multi_currency:
        # Профиль разрешает смешивание — нужен курс для каждой валюты
        missing = [c for c in currencies if c not in rates]
        if missing:
            return CurrencyCheckResult(
                ok=False,
                status="blocked",
                reason=(
                    "Мультивалютный баланс без курсов для: "
                    + ", ".join(missing)
                    + ". Положите fx_rates(currency, rate_date, rub_per_unit)."
                ),
                currencies=currencies,
                rates=rates,
                rate_date=rate_date,
            )
        return CurrencyCheckResult(
            ok=True,
            status="ok",
            reason=None,
            currencies=currencies,
            rates=rates,
            rate_date=rate_date,
        )

    # Профиль НЕ разрешает смешивание (ru-bank, insurance, pension)
    return CurrencyCheckResult(
        ok=False,
        status="blocked",
        reason=(
            "Профиль не допускает смешивания валют: найдены "
            + ", ".join(currencies)
            + ". Используйте профиль generic или приведите к одной валюте."
        ),
        currencies=currencies,
        rates=rates,
        rate_date=rate_date,
    )
