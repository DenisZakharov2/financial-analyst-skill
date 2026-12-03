"""Дedicated unit-тесты для finanalyst.memory_efficient (memory-efficient v2.2.0).

Дополняют smoke-тесты из test_v220_modules.py: проверяют крайние случаи
инкрементальных агрегаторов и слияния.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from finanalyst.memory_efficient import (
    ClientsAggregator,
    FinanceAggregator,
    FunnelAggregator,
    PortfolioAggregator,
    estimate_memory_usage,
    resolve_source_tables,
    update_aggregators,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"


def test_portfolio_aggregator_empty_dataframe():
    """Пустой DataFrame не ломает агрегатор портфеля."""
    aggregator = PortfolioAggregator()
    aggregator.update(pd.DataFrame())
    result = aggregator.finalize()
    assert result["total_rows"] == 0


def test_finance_aggregator_merge_empty():
    """Слияние с пустым агрегатором финансов не меняет данные."""
    left = FinanceAggregator()
    left.update(pd.DataFrame({
        "period": ["2024-01"],
        "interest_income": [100.0],
        "fee_income": [10.0],
    }))
    right = FinanceAggregator()
    right.update(pd.DataFrame())
    left.merge(right)
    result = left.finalize()
    assert result["total_revenue"] == 110.0


def test_funnel_aggregator_merge_disjoint_stages():
    """Слияние двух воронок с разными наборами этапов."""
    left = FunnelAggregator()
    left.update(pd.DataFrame({
        "stage": ["лид", "обращение"],
        "product_code": ["P1", "P1"],
    }))
    right = FunnelAggregator()
    right.update(pd.DataFrame({
        "stage": ["заявка", "активация"],
        "product_code": ["P1", "P1"],
    }))
    left.merge(right)
    result = left.finalize()
    stages = {row["stage"]: row["count"] for row in result["stages"]}
    assert stages["лид"] == 1
    assert stages["обращение"] == 1
    assert stages["заявка"] == 1
    assert stages["активация"] == 1


def test_clients_aggregator_empty():
    """Агрегатор клиентов с пустым входом."""
    aggregator = ClientsAggregator()
    aggregator.update(pd.DataFrame())
    result = aggregator.finalize()
    assert result["total_clients"] == 0
    assert result["segments"] == {}


def test_update_aggregators_unknown_table_ignored():
    """update_aggregators игнорирует таблицы, которых нет в sources."""
    portfolio = pd.DataFrame({"balance": [10.0]})
    aggregator = PortfolioAggregator()
    update_aggregators(
        {"portfolio": aggregator},
        {"portfolio": portfolio, "unknown_table": portfolio},
        {"portfolio": "portfolio"},
    )
    assert aggregator.finalize()["total_rows"] == 1


def test_resolve_source_tables_priority_portfolio_over_accounts(tmp_path):
    """Приоритет portfolio выше accounts при разрешении синонимов."""
    pd.DataFrame({"balance": [1.0]}).to_csv(tmp_path / "portfolio.csv", index=False)
    pd.DataFrame({"balance": [2.0]}).to_csv(tmp_path / "accounts.csv", index=False)
    sources = resolve_source_tables(tmp_path)
    assert sources == {"portfolio": "portfolio"}


def test_estimate_memory_usage_empty_dir(tmp_path):
    """estimate_memory_usage на пустой директории."""
    plan = estimate_memory_usage(tmp_path, chunksize=1000)
    assert plan["total_files"] == 0
    assert plan["estimated_rows"] == 0


def test_portfolio_aggregator_par_balance_weighted():
    """PAR в агрегаторе портфеля считается как доля баланса (как в batch _overall_par), а не как доля счетов."""
    agg = PortfolioAggregator()
    # 2 счета: один с балансом 100 и dpd=45 (просроченный), другой с балансом 900 и dpd=5 (текущий)
    chunk = pd.DataFrame({
        "account_id": ["A1", "A2"],
        "client_id": ["C1", "C2"],
        "balance": [100.0, 900.0],
        "dpd": [45, 5],
        "par_bucket": ["30+", "current"],
    })
    agg.update(chunk)
    result = agg.finalize()

    # Ожидаемый PAR 30: баланс с dpd >= 30 / общий баланс = 100 / 1000 = 0.10
    assert result["par30_pct"] == pytest.approx(0.10)
    assert result["par60_pct"] == pytest.approx(0.0)
    assert result["par90_pct"] == pytest.approx(0.0)

    # Баланс по бакетам сохранён
    assert agg.par_buckets_balance["30+"] == 100.0
    assert agg.par_buckets_balance["current"] == 900.0


def test_portfolio_aggregator_par_merge():
    """PAR сохраняется после слияния двух агрегаторов (параллельная обработка)."""
    left = PortfolioAggregator()
    left.update(pd.DataFrame({
        "account_id": ["A1"], "client_id": ["C1"], "balance": [100.0],
        "dpd": [45], "par_bucket": ["30+"],
    }))
    right = PortfolioAggregator()
    right.update(pd.DataFrame({
        "account_id": ["A2"], "client_id": ["C2"], "balance": [900.0],
        "dpd": [5], "par_bucket": ["current"],
    }))
    left.merge(right)
    result = left.finalize()
    assert result["par30_pct"] == pytest.approx(0.10)
    assert result["total_balance"] == 1000.0


def test_streaming_par_matches_batch_par(sample_dir):
    """Streaming PAR = batch PAR для тех же данных (единая формула)."""
    from finanalyst.core import load_tables
    from finanalyst.memory_efficient import run_streaming_pipeline
    from finanalyst.metrics import portfolio_summary

    # Batch
    tables = load_tables(sample_dir)
    batch_result = portfolio_summary(tables["portfolio"], tables.get("products"), tables.get("clients"))
    batch_par30 = batch_result["totals"]["par30_pct"]
    batch_par60 = batch_result["totals"]["par60_pct"]
    batch_par90 = batch_result["totals"]["par90_pct"]

    # Streaming
    stream_result = run_streaming_pipeline(sample_dir, chunksize=100)
    stream_par30 = stream_result["metrics"]["portfolio"]["totals"]["par30_pct"]
    stream_par60 = stream_result["metrics"]["portfolio"]["totals"]["par60_pct"]
    stream_par90 = stream_result["metrics"]["portfolio"]["totals"]["par90_pct"]

    assert stream_par30 == pytest.approx(batch_par30, rel=1e-6), f"PAR30: stream={stream_par30} vs batch={batch_par30}"
    assert stream_par60 == pytest.approx(batch_par60, rel=1e-6), f"PAR60: stream={stream_par60} vs batch={batch_par60}"
    assert stream_par90 == pytest.approx(batch_par90, rel=1e-6), f"PAR90: stream={stream_par90} vs batch={batch_par90}"
