from __future__ import annotations

import pandas as pd

from ...cohorts import cohort_starts, retention_curves
from ..pipeline import _Pipeline
from ..utils import headline_row, records


def _stage_cohort(p: _Pipeline) -> None:
    """Когорты (--cohort): старт когорты и retention-кривые по возрасту в месяцах.

    Соглашения — references/cohorts.md: старт когорты — месяц первого продукта
    из portfolio.open_date, иначе registration_date из clients. Клиент активен
    в месяце, если у него есть счёт с ненулевым остатком, не закрытый к концу
    месяца. Результат — доля активных когорты по возрасту (возраст 0 = месяц
    старта).
    """
    if not getattr(p.args, "cohort", False):
        return
    starts = cohort_starts(p.tables.get("clients"), p.tables.get("portfolio"))
    if starts.empty:
        p.warnings.append(
            "Когорты пропущены: нет разбираемых дат старта "
            "(portfolio.open_date или clients.registration_date)."
        )
        return

    portfolio = p.tables.get("portfolio")

    # Дата среза для правого цензурирования: CLI-флаг --as-of-date имеет приоритет,
    # иначе вычисляем автоматически из portfolio.open_date / close_date или finance.period.
    cli_as_of = getattr(p.args, "as_of_date", None)
    if cli_as_of is not None:
        as_of_date = cli_as_of
    else:
        as_of_date = None
        if portfolio is not None and "open_date" in portfolio.columns:
            open_dates = pd.to_datetime(portfolio["open_date"], errors="coerce").dropna()
            close_dates = (
                pd.to_datetime(portfolio["close_date"], errors="coerce").dropna()
                if "close_date" in portfolio.columns
                else pd.Series(dtype="datetime64[ns]")
            )
            if len(open_dates) or len(close_dates):
                candidates = []
                if len(open_dates):
                    candidates.append(open_dates.max())
                if len(close_dates):
                    candidates.append(close_dates.max())
                as_of_date = str(max(candidates).date())
        if as_of_date is None:
            finance = p.tables.get("finance")
            if finance is not None and "period" in finance.columns:
                periods = finance["period"].dropna().astype(str)
                if len(periods):
                    as_of_date = str(periods.max())

    curves = retention_curves(starts, portfolio, as_of_date=as_of_date)
    if curves.empty:
        p.warnings.append(
            "Когорты пропущены: портфель не даёт активных месяцев клиентов."
        )
        return
    frame = curves.reset_index()
    p.sections.append((
        "Когорты: удержание по возрасту (мес.)",
        frame,
        "Возраст 0 — месяц старта когорты. Клиент активен в месяце, если у "
        "него есть счёт с ненулевым остатком, не закрытый к концу месяца.",
    ))
    p.metrics_payload["sections"]["cohorts"] = {
        "starts": {str(client): ym for client, ym in starts.items()},
        "retention": records(frame),
        "cohorts": list(curves.columns),
    }
    p.headline.append(headline_row(
        "Клиентов в когортах", int(starts.size), "чел.", "clients, portfolio",
        digits=0,
    ))
