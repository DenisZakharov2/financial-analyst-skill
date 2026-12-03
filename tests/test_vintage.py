"""Tests for vintage analysis (--vintage flag)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from finanalyst.migration import vintage_analysis

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "financial-analyst" / "scripts"
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"


def _run(data_dir: Path, out_dir: Path, *extra: str) -> dict:
    """Run CLI and return parsed metrics.json."""
    command = [
        sys.executable, str(SCRIPTS / "analyze.py"),
        "--data-dir", str(data_dir),
        "--out", str(out_dir),
        "--format", "xlsx",
        "--quiet",
        *extra,
    ]
    result = subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT))
    assert result.returncode == 0, result.stderr or result.stdout
    return json.loads((out_dir / "metrics.json").read_text(encoding="utf-8"))


def _sample_copy(tmp_path: Path, name: str = "data") -> Path:
    target = tmp_path / name
    target.mkdir(parents=True, exist_ok=True)
    for path in SAMPLE.glob("*.csv"):
        shutil.copy(path, target / path.name)
    return target


def test_vintage_flag_adds_section(tmp_path):
    """--vintage adds vintage section to metrics.json."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out", "--vintage")

    assert "vintage" in payload["sections"], "vintage section missing"
    section = payload["sections"]["vintage"]
    assert "rows" in section
    assert section["rows"], "vintage rows empty"

    # Check structure
    rows = section["rows"]
    expected_columns = {"vintage", "accounts", "clients", "balance",
                        "par30_pct", "par60_pct", "par90_pct", "active_rate"}
    for row in rows:
        assert set(row.keys()) == expected_columns


def test_vintage_sum_balance_matches_portfolio_total(tmp_path):
    """Sum of vintage balances ≈ total portfolio balance."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out", "--vintage")

    vintage_rows = payload["sections"]["vintage"]["rows"]
    vintage_total = sum(row["balance"] for row in vintage_rows)

    # Get portfolio total from portfolio section
    portfolio_total = payload["sections"]["portfolio"]["totals"]["total_balance"]

    # Allow small difference due to filtering (as_of date)
    assert abs(vintage_total - portfolio_total) / portfolio_total < 0.01, \
        f"vintage total {vintage_total} vs portfolio {portfolio_total}"


def test_vintage_par_columns_range(tmp_path):
    """PAR значения — доли (0.0-1.0), не проценты (0-100)."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out", "--vintage")

    rows = payload["sections"]["vintage"]["rows"]
    for row in rows:
        for col in ["par30_pct", "par60_pct", "par90_pct"]:
            val = row[col]
            if val is not None:
                assert 0.0 <= val <= 1.0, f"{col}={val} не доля (0.0-1.0)"


def test_vintage_active_rate_range(tmp_path):
    """active_rate — доля (0.0-1.0), не процент (0-100)."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out", "--vintage")

    rows = payload["sections"]["vintage"]["rows"]
    for row in rows:
        val = row["active_rate"]
        assert 0.0 <= val <= 1.0, f"active_rate={val} не доля (0.0-1.0)"


def test_vintage_monotonic_months(tmp_path):
    """Vintages sorted chronologically."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out", "--vintage")

    rows = payload["sections"]["vintage"]["rows"]
    vintages = [row["vintage"] for row in rows]
    assert vintages == sorted(vintages), "vintages not sorted"


def test_vintage_without_portfolio_is_skipped(tmp_path):
    """--vintage without portfolio produces warning, no section."""
    data_dir = _sample_copy(tmp_path)
    (data_dir / "portfolio.csv").unlink()

    payload = _run(data_dir, tmp_path / "out", "--vintage")

    assert "vintage" not in payload["sections"]
    assert any("нет таблицы portfolio" in w for w in payload["warnings"])


def test_vintage_default_flags_do_not_change_report(tmp_path):
    """Without --vintage flag, default report unchanged."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out")

    assert set(payload["sections"]) == {"portfolio", "funnel", "funnel_tat", "finance", "unit_economics"}
    assert "vintage" not in payload["sections"]


def test_vintage_report_files_created(tmp_path):
    """Reports generated with vintage section."""
    data_dir = _sample_copy(tmp_path)
    out_dir = tmp_path / "out"
    command = [
        sys.executable, str(SCRIPTS / "analyze.py"),
        "--data-dir", str(data_dir), "--out", str(out_dir),
        "--format", "docx,xlsx",
        "--vintage", "--quiet",
    ]
    result = subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT))
    assert result.returncode == 0, result.stderr or result.stdout
    assert (out_dir / "financial_analyst_report.docx").exists()
    assert (out_dir / "financial_analyst_report.xlsx").exists()


def test_vintage_par30_ge_par60_ge_par90(tmp_path):
    """PAR30 >= PAR60 >= PAR90 for each vintage (contract check)."""
    data_dir = _sample_copy(tmp_path)
    payload = _run(data_dir, tmp_path / "out", "--vintage")

    rows = payload["sections"]["vintage"]["rows"]
    for row in rows:
        p30 = row["par30_pct"]
        p60 = row["par60_pct"]
        p90 = row["par90_pct"]
        if p30 is not None and p60 is not None:
            assert p30 >= p60 - 1e-9, f"par30 ({p30}) < par60 ({p60}) for {row['vintage']}"
        if p60 is not None and p90 is not None:
            assert p60 >= p90 - 1e-9, f"par60 ({p60}) < par90 ({p90}) for {row['vintage']}"


def test_vintage_with_delinquent_accounts(tmp_path):
    """Vintage correctly computes PAR for delinquent accounts."""
    data_dir = _sample_copy(tmp_path)
    # Modify portfolio to have known delinquency
    portfolio = pd.read_csv(data_dir / "portfolio.csv")
    # Make first vintage (2024-01) have delinquency
    portfolio.loc[portfolio["open_date"].str.startswith("2024-01"), "dpd"] = 45
    portfolio.to_csv(data_dir / "portfolio.csv", index=False)

    payload = _run(data_dir, tmp_path / "out", "--vintage")

    rows = payload["sections"]["vintage"]["rows"]
    jan_row = next(r for r in rows if r["vintage"] == "2024-01")
    assert jan_row["par30_pct"] > 0, "Expected PAR30 > 0 for delinquent vintage"


# --- Unit tests for vintage_analysis (direct function calls) ---

def test_vintage_analysis_returns_ratios_not_percentages():
    """PAR и active_rate — доли (0.0-1.0), не проценты (0-100)."""
    df = pd.DataFrame({
        "open_date": ["2024-01-10"],
        "client_id": ["C1"],
        "balance": [100.0],
        "dpd": [45],
        "close_date": [None],
    })
    result = vintage_analysis(df)
    row = result.loc["2024-01"]
    assert row["par30_pct"] == pytest.approx(1.0)
    assert row["par30_pct"] <= 1.0
    assert row["active_rate"] == pytest.approx(1.0)
    assert row["active_rate"] <= 1.0


def test_vintage_analysis_par_monotonicity():
    """par30_pct >= par60_pct >= par90_pct для каждой винтажи."""
    df = pd.DataFrame({
        "open_date": ["2024-01-10"] * 4,
        "client_id": ["C1", "C2", "C3", "C4"],
        "balance": [250.0] * 4,
        "dpd": [0, 45, 75, 120],
        "close_date": [None] * 4,
    })
    result = vintage_analysis(df)
    row = result.loc["2024-01"]
    assert row["par30_pct"] >= row["par60_pct"] >= row["par90_pct"]
    # PAR30: все 4 счета с dpd>=30 (45,75,120) → 750/1000 = 0.75
    assert row["par30_pct"] == pytest.approx(0.75)
    # PAR60: 2 счета (75,120) → 500/1000 = 0.5
    assert row["par60_pct"] == pytest.approx(0.5)
    # PAR90: 1 счет (120) → 250/1000 = 0.25
    assert row["par90_pct"] == pytest.approx(0.25)


def test_vintage_analysis_empty_portfolio():
    """Пустой портфель — пустой DataFrame с правильными колонками."""
    result = vintage_analysis(None)
    assert result.empty
    assert list(result.columns) == [
        "accounts", "clients", "balance", "par30_pct", "par60_pct",
        "par90_pct", "active_rate",
    ]


def test_vintage_analysis_no_open_date():
    """Без колонки open_date — пустой результат."""
    df = pd.DataFrame({"balance": [100.0], "dpd": [0]})
    result = vintage_analysis(df)
    assert result.empty
