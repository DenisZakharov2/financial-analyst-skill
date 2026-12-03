"""P3 «российский рынок»: страховые метрики (--insurance) и метрики НПФ (--pension).

Проверяем три уровня: чистые функции модулей, попадание новых таблиц в белый
список загрузчика и разделы в metrics.json при полном прогоне CLI.
"""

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

from finanalyst.core import KNOWN_TABLES  # noqa: E402
from finanalyst.insurance import combined_ratio, written_loss_ratio  # noqa: E402
from finanalyst.pension import portfolio_return, sharpe_ratio  # noqa: E402

# --- Чистые функции ---------------------------------------------------------

def test_known_tables_accepts_new_tables():
    """Без белого списка таблицы молча выбрасывались при загрузке."""
    assert {"insurance_policies", "insurance_claims", "pension_portfolio"} <= KNOWN_TABLES


def test_written_loss_ratio_from_policies_only():
    policies = pd.DataFrame({"premium": [1000, 1200, 800],
                             "claim_amount": [400, 300, 200]})
    result = written_loss_ratio(policies)
    assert result["available"] is True
    assert result["value"] == pytest.approx(900 / 3000)
    assert result["explanation"]["numerator"] == 900
    assert result["explanation"]["denominator"] == 3000


def test_written_loss_ratio_uses_claims_table_when_present():
    policies = pd.DataFrame({"premium": [1000, 1000, 1000]})
    claims = pd.DataFrame({"claim_amount": [100, 200, 300]})
    result = written_loss_ratio(policies, claims)
    assert result["value"] == pytest.approx(600 / 3000)
    assert result["explanation"]["source_tables"] == ["insurance_policies", "insurance_claims"]


def test_written_loss_ratio_refuses_without_data():
    assert written_loss_ratio(None)["available"] is False
    assert written_loss_ratio(pd.DataFrame({"premium": [100]}))["available"] is False
    zero = written_loss_ratio(pd.DataFrame({"premium": [0], "claim_amount": [10]}))
    assert zero["available"] is False


def test_combined_ratio_sums_components():
    result = combined_ratio(0.3, 0.15)
    assert result["available"] is True
    assert result["value"] == pytest.approx(0.45)
    assert combined_ratio(None, 0.15)["available"] is False


def test_portfolio_return_end_over_start():
    result = portfolio_return(pd.Series([1000, 1100, 1200]))
    assert result["value"] == pytest.approx(0.2)
    assert portfolio_return(pd.Series([1000]))["available"] is False


def test_sharpe_ratio_annualized_and_guarded():
    result = sharpe_ratio(pd.Series([0.01, 0.02, -0.005, 0.015]), risk_free=0.0)
    assert result["available"] is True
    assert result["value"] > 0
    # Нулевая волатильность — отказ, а не деление на ноль.
    assert sharpe_ratio(pd.Series([0.01, 0.01, 0.01]))["available"] is False
    assert sharpe_ratio(pd.Series([0.01]))["available"] is False


# --- Сквозной прогон CLI ----------------------------------------------------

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


def _write_insurance(data_dir: Path) -> None:
    pd.DataFrame({
        "policy_id": ["P1", "P2", "P3"],
        "product_code": ["OSAGO", "OSAGO", "KASKO"],
        "premium": [1000, 1200, 800],
        "claim_amount": [400, 300, 200],
        "expense_amount": [150, 180, 120],
        "start_date": ["2024-01-01", "2024-01-15", "2024-02-01"],
    }).to_csv(data_dir / "insurance_policies.csv", index=False)


def _write_pension(data_dir: Path) -> None:
    pd.DataFrame({
        "period": ["2024-01", "2024-02", "2024-03", "2024-04"],
        "asset_class": ["bonds", "bonds", "bonds", "bonds"],
        "market_value": [1000.0, 1010.0, 1025.0, 1040.0],
        "benchmark_return": [0.005, 0.005, 0.004, 0.004],
    }).to_csv(data_dir / "pension_portfolio.csv", index=False)


def test_cli_flags_are_harmless_without_tables(tmp_path):
    """Флаги включены, таблиц нет — прогон не падает, разделов нет."""
    data_dir = _data_dir(tmp_path)
    code, metrics, log = _run(data_dir, tmp_path / "out", "--insurance", "--pension")
    assert code == 0, log
    assert "insurance" not in metrics["sections"]
    assert "pension" not in metrics["sections"]


def test_cli_insurance_and_pension_sections(tmp_path):
    data_dir = _data_dir(tmp_path)
    _write_insurance(data_dir)
    _write_pension(data_dir)
    out_dir = tmp_path / "out"
    code, metrics, log = _run(data_dir, out_dir, "--insurance", "--pension")
    assert code == 0, log

    insurance = metrics["sections"]["insurance"]["metrics"]
    assert insurance["written_loss_ratio"] == pytest.approx(0.3)
    assert insurance["combined_ratio"] == pytest.approx(0.45)

    pension = metrics["sections"]["pension"]["metrics"]
    assert pension["holding_period_return"] == pytest.approx(1040.0 / 1000.0 - 1)
    assert "sharpe_ratio" in pension
