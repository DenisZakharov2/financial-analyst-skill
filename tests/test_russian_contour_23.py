"""Российский контур 2.3.0: частота/выплата страховщика, tracking error, дрейф НПФ."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "financial-analyst" / "scripts"
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"
sys.path.insert(0, str(SCRIPTS))

from finanalyst.insurance import frequency_severity  # noqa: E402
from finanalyst.pension import allocation_drift, tracking_error  # noqa: E402


def test_frequency_severity_uses_claims_table():
    policies = pd.DataFrame({
        "policy_id": ["P1", "P2", "P3", "P4"],
        "premium": [100.0, 100.0, 100.0, 100.0],
    })
    claims = pd.DataFrame({
        "claim_id": ["C1", "C2"],
        "policy_id": ["P1", "P1"],
        "claim_amount": [300.0, 100.0],
    })

    result = frequency_severity(policies, claims)

    assert result["available"] is True
    assert result["value"] == pytest.approx(2 / 4)
    assert result["explanation"]["severity"] == pytest.approx(200.0)
    assert "insurance_claims" in result["explanation"]["source_tables"]


def test_frequency_severity_falls_back_to_policies_and_warns_in_assumption():
    policies = pd.DataFrame({
        "policy_id": ["P1", "P2", "P3", "P4"],
        "claim_amount": [0.0, 500.0, 0.0, 100.0],
    })

    result = frequency_severity(policies, None)

    assert result["available"] is True
    assert result["value"] == pytest.approx(2 / 4)
    assert result["explanation"]["severity"] == pytest.approx(300.0)
    assert result["explanation"]["source_tables"] == ["insurance_policies"]
    assert "занижена" in result["explanation"]["cases_scope"]


def test_frequency_severity_refuses_without_data():
    result = frequency_severity(pd.DataFrame({"policy_id": ["P1"]}), None)

    assert result["available"] is False
    assert result["value"] is None
    assert "claim_amount" in result["assumption"]


def test_tracking_error_zero_when_portfolio_matches_benchmark():
    returns = pd.Series([0.01, 0.02, -0.01])
    result = tracking_error(returns, returns.copy())

    assert result["available"] is True
    assert result["value"] == pytest.approx(0.0)


def test_tracking_error_annualized_and_guarded():
    returns = pd.Series([0.02, 0.04])
    bench = pd.Series([0.01, 0.01])

    result = tracking_error(returns, bench, periods_per_year=12)

    assert result["available"] is True
    assert result["value"] == pytest.approx(pd.Series([0.01, 0.03]).std() * 12 ** 0.5)
    unusable = tracking_error(pd.Series([0.01]), pd.Series([0.01]))
    assert unusable["available"] is False


def test_allocation_drift_measures_share_change():
    pension = pd.DataFrame({
        "period": ["2024-01", "2024-01", "2024-03", "2024-03"],
        "asset_class": ["bonds", "stocks", "bonds", "stocks"],
        "market_value": [800.0, 200.0, 500.0, 500.0],
    })

    result = allocation_drift(pension)

    assert result["available"] is True
    assert result["value"] == pytest.approx(0.3)
    assert result["explanation"]["biggest_change_class"] == "bonds"
    assert result["explanation"]["turnover_share"] == pytest.approx(0.3)


def test_allocation_drift_needs_two_periods():
    pension = pd.DataFrame({
        "period": ["2024-01"],
        "asset_class": ["bonds"],
        "market_value": [100.0],
    })

    result = allocation_drift(pension)

    assert result["available"] is False
    assert "два периода" in result["assumption"]


def _data_dir(tmp_path: Path) -> Path:
    target = tmp_path / "data"
    target.mkdir(parents=True, exist_ok=True)
    for path in SAMPLE.glob("*.csv"):
        shutil.copy(path, target / path.name)
    return target


def _run(data_dir: Path, out_dir: Path, *extra: str) -> tuple[int, dict, str]:
    command = [sys.executable, str(SCRIPTS / "analyze.py"),
               "--data-dir", str(data_dir), "--out", str(out_dir),
               "--format", "xlsx", "--quiet", *extra]
    result = subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT))
    metrics = {}
    metrics_path = out_dir / "metrics.json"
    if metrics_path.exists():
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    return result.returncode, metrics, result.stdout + result.stderr


def test_cli_insurance_gains_frequency_and_severity_without_losing_old_keys(tmp_path):
    data_dir = _data_dir(tmp_path)
    pd.DataFrame({
        "policy_id": ["P1", "P2", "P3"],
        "product_code": ["OSAGO", "OSAGO", "KASKO"],
        "premium": [1000, 1200, 800],
        "expense_amount": [150, 180, 120],
        "start_date": ["2024-01-01", "2024-01-15", "2024-02-01"],
    }).to_csv(data_dir / "insurance_policies.csv", index=False)
    pd.DataFrame({
        "claim_id": ["C1", "C2"],
        "policy_id": ["P1", "P2"],
        "claim_amount": [400, 300],
    }).to_csv(data_dir / "insurance_claims.csv", index=False)

    code, metrics, log = _run(data_dir, tmp_path / "out", "--insurance")

    assert code == 0, log
    insurance = metrics["sections"]["insurance"]["metrics"]
    assert insurance["loss_ratio"] == pytest.approx(700 / 3000)  # старый ключ не тронут
    assert insurance["frequency"] == pytest.approx(2 / 3)
    assert insurance["severity"] == pytest.approx(350.0)


def test_cli_pension_gains_tracking_error_and_allocation_drift(tmp_path):
    data_dir = _data_dir(tmp_path)
    pd.DataFrame({
        "period": ["2024-01", "2024-01", "2024-02", "2024-02", "2024-03", "2024-03"],
        "asset_class": ["bonds", "stocks", "bonds", "stocks", "bonds", "stocks"],
        "market_value": [800.0, 200.0, 810.0, 260.0, 830.0, 300.0],
        "benchmark_return": [0.005] * 6,
    }).to_csv(data_dir / "pension_portfolio.csv", index=False)

    code, metrics, log = _run(data_dir, tmp_path / "out", "--pension")

    assert code == 0, log
    pension = metrics["sections"]["pension"]["metrics"]
    assert "period_return" in pension  # старые ключи не тронуты
    assert "sharpe_ratio" in pension
    assert pension["tracking_error"] > 0
    # bonds: 0.8 → 830/1130, stocks: 0.2 → 300/1130; сдвиг 0.0655 в обе стороны
    assert pension["allocation_drift"] == pytest.approx(0.0655, abs=0.002)


def _run_query(data_dir: Path, metric: str) -> tuple[int, dict | None, str]:
    command = [sys.executable, str(SCRIPTS / "analyze.py"), "query",
               "--metric", metric, "--data-dir", str(data_dir), "--json"]
    result = subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT))
    payload = None
    if result.returncode == 0 and result.stdout.strip():
        payload = json.loads(result.stdout.splitlines()[-1])
    return result.returncode, payload, result.stdout + result.stderr


def test_query_serves_new_metrics_alongside_old_ones(tmp_path):
    data_dir = _data_dir(tmp_path)
    pd.DataFrame({
        "policy_id": ["P1", "P2"],
        "premium": [100.0, 100.0],
        "claim_amount": [50.0, 0.0],
    }).to_csv(data_dir / "insurance_policies.csv", index=False)

    code, payload, log = _run_query(data_dir, "frequency")
    assert code == 0, log
    assert payload is not None
    assert payload["metric"] == "frequency"
    assert payload["value"] == pytest.approx(0.5)

    code, payload, log = _run_query(data_dir, "loss_ratio")
    assert code == 0, log
    assert payload is not None
    assert payload["value"] == pytest.approx(0.25)  # 50 / 200 премии — доля (0.25 = 25%)

    code, payload, log = _run_query(data_dir, "tracking_error")
    assert code == 0  # известная метрика, но нет таблицы НПФ — status insufficient_data, не тихий ноль
    assert payload is not None
    assert payload["status"] == "insufficient_data"
    assert payload["value"] is None
