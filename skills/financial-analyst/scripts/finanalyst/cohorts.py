"""Когортный анализ: старт когорты и retention-кривые.

Соглашения — references/cohorts.md:

* старт когорты — месяц первого продукта (``portfolio.open_date``), иначе
  ``registration_date`` из ``clients``;
* клиент активен в месяце, если у него есть счёт с ненулевым остатком, который
  ещё не закрыт к концу месяца;
* результат — доля активных клиентов когорты по возрасту в месяцах (retention %,
  возраст 0 = месяц старта), с правым цензурированием по дате среза.
"""

from __future__ import annotations

import pandas as pd

from .core import parse_period


def _period_ym(value) -> str | None:
    """Перевести дату/строку в ``YYYY-MM``, ``None`` если не разобралось."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    start, _ = parse_period(value)
    if pd.isna(start):
        return None
    return f"{int(start.year):04d}-{int(start.month):02d}"


def _ym_to_int(ym: str) -> int:
    """Перевести ``YYYY-MM`` в число месяцев с начала эры."""
    year, month = map(int, ym.split("-"))
    return year * 12 + month - 1


def cohort_starts(
    clients: pd.DataFrame | None,
    portfolio: pd.DataFrame | None,
) -> pd.Series:
    """Месяц когорты каждого клиента (``YYYY-MM``)."""
    starts: dict[object, str] = {}
    if portfolio is not None and "client_id" in portfolio.columns and "open_date" in portfolio.columns:
        work = portfolio.dropna(subset=["client_id", "open_date"])
        first = (
            work.assign(ym=[_period_ym(value) for value in work["open_date"]])
            .dropna(subset=["ym"])
            .groupby("client_id")["ym"]
            .min()
        )
        starts.update(first.to_dict())
    if clients is not None and "client_id" in clients.columns and "registration_date" in clients.columns:
        for client, reg_date in zip(clients["client_id"], clients["registration_date"]):
            if client in starts:
                continue
            ym = _period_ym(reg_date)
            if ym is not None:
                starts[client] = ym
    return pd.Series(starts, dtype="object")


def retention_curves(
    starts: pd.Series,
    portfolio: pd.DataFrame | None,
    max_age: int = 12,
    as_of_date: str | None = None,
) -> pd.DataFrame:
    """Доля активных клиентов когорты по возрасту в месяцах.

    Строки — возраст в месяцах (0 — месяц старта), столбцы — месяцы когорт,
    значения — retention в процентах (0.0 — нет удержанных в наблюдаемом месяце,
    NaN — правое цензурирование: месяц ещё не наступил на дату среза
    или все клиенты когорты уже закрылись).
    """
    if starts.empty or portfolio is None or "client_id" not in portfolio.columns:
        return pd.DataFrame()

    work = portfolio.dropna(subset=["client_id"]).copy()
    has_open = "open_date" in work.columns
    has_close = "close_date" in work.columns
    has_balance = "balance" in work.columns
    if has_balance:
        work["balance"] = pd.to_numeric(work["balance"], errors="coerce")

    open_yms = [_period_ym(v) for v in work["open_date"]] if has_open else [None] * len(work)
    close_yms = [_period_ym(v) if pd.notna(v) else None for v in work["close_date"]] if has_close else [None] * len(work)

    # Глобальный cap только при явном as_of_date (правое цензурирование по дате среза)
    cap_n: int | None = None
    if as_of_date is not None:
        as_of_ym = _period_ym(as_of_date)
        if as_of_ym is not None:
            cap_n = _ym_to_int(as_of_ym)

    balances = work["balance"].tolist() if has_balance else [1.0] * len(work)
    client_ids = work["client_id"].tolist()

    # client_end: конечный месяц наблюдения для каждого клиента с валидной open_date
    # (включая zero-balance — они живы, но не активны)
    client_end: dict[object, int] = {}
    # client_months: месяцы активности только для клиентов с ненулевым балансом
    client_months: dict[object, set[int]] = {}
    for cid, open_ym, close_ym, bal in zip(client_ids, open_yms, close_yms, balances):
        if open_ym is None:
            continue
        start_n = _ym_to_int(open_ym)
        close_n = _ym_to_int(close_ym) if close_ym is not None else None

        # Конец наблюдения: start + max_age, обрезанный close_date и global cap (только as_of_date)
        end_n = start_n + max_age
        if close_n is not None:
            end_n = min(end_n, close_n)
        if cap_n is not None:
            end_n = min(end_n, cap_n)

        if end_n < start_n:
            continue

        client_end[cid] = end_n

        # Активен только если баланс ненулевой
        if has_balance and (pd.isna(bal) or float(bal) == 0.0):
            continue
        months = client_months.setdefault(cid, set())
        months.update(range(start_n, end_n + 1))

    cohort_of: dict[object, str] = {}
    cohort_size: dict[str, int] = {}
    for client, ym in starts.items():
        cohort_of[client] = ym
        cohort_size[ym] = cohort_size.get(ym, 0) + 1

    cohorts_sorted = sorted(cohort_size.keys())
    retained: dict[int, dict[str, float]] = {age: {} for age in range(max_age + 1)}
    observable: dict[int, dict[str, int]] = {age: {} for age in range(max_age + 1)}

    for cohort_ym in cohorts_sorted:
        base = _ym_to_int(cohort_ym)
        for age in range(max_age + 1):
            retained[age][cohort_ym] = 0.0
            observable[age][cohort_ym] = 0

    # Observable: все клиенты когорты, которые ещё не закрылись и не right-censored
    for client, end_n in client_end.items():
        client_cohort: str | None = cohort_of.get(client)
        if client_cohort is None:
            continue
        assert client_cohort is not None
        base = _ym_to_int(client_cohort)
        for age in range(max_age + 1):
            month_n = base + age
            if month_n > end_n:
                continue
            observable[age][client_cohort] = observable[age].get(client_cohort, 0) + 1

    # Retained: только клиенты с ненулевым балансом, активные в месяце
    for client, months in client_months.items():
        client_cohort2: str | None = cohort_of.get(client)
        if client_cohort2 is None:
            continue
        assert client_cohort2 is not None
        base = _ym_to_int(client_cohort2)
        end_n = client_end[client]
        for age in range(max_age + 1):
            month_n = base + age
            if month_n > end_n:
                continue
            if month_n in months:
                retained[age][client_cohort2] = retained[age].get(client_cohort2, 0.0) + 1.0

    data: dict[int, dict[str, float]] = {}
    for age in range(max_age + 1):
        data[age] = {}
        for cohort_ym in cohorts_sorted:
            obs = observable[age].get(cohort_ym, 0)
            if obs == 0:
                data[age][cohort_ym] = float("nan")
            else:
                data[age][cohort_ym] = retained[age].get(cohort_ym, 0.0) / obs * 100.0

    frame = pd.DataFrame(data).T
    if frame.empty:
        return frame
    frame.index.name = "age_months"
    return frame.sort_index()
