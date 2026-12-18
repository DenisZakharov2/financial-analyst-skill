"""Регрессионные тесты исправлений глубокого code review (v3.5.0).

Запуск:
    PYTHONPATH=skills/financial-analyst/scripts python3 tests/test_review_fixes.py
    # или через pytest:
    pytest -q tests/test_review_fixes.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "financial-analyst" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class TestReviewFixes(unittest.TestCase):
    def test_01_cli_help_and_explain_fast_without_sqlalchemy(self):
        res = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "analyze.py"), "explain", "--list"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Доступно метрик:", res.stdout)

    def test_02_explain_direct_hit_with_metrics_no_unbound_local(self):
        from finanalyst.explain import explain_metric

        text = explain_metric("par30", metrics={"headline": [{"label": "PAR 30", "value": "1.2%"}]})
        self.assertIn("Формула:", text)

    def test_03_query_alias_par30_and_par_30(self):
        sample = REPO_ROOT / "skills" / "financial-analyst" / "assets" / "sample"
        res = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "analyze.py"), "query", "--metric", "par30", "--data-dir", str(sample), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["metric"], "par_30")
        self.assertEqual(payload["status"], "ok")

    def test_04_inspect_command_json(self):
        sample = REPO_ROOT / "skills" / "financial-analyst" / "assets" / "sample"
        res = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "analyze.py"), "inspect", "--data-dir", str(sample), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        profile = json.loads(res.stdout)
        self.assertEqual(profile["status"], "ok")
        self.assertIn("portfolio", profile["tables"])
        self.assertIn("par_30", profile["available_query_metrics"])

    def test_05_sql_write_guard_allowlist_and_bypasses(self):
        from finanalyst.policy.sql_write_guard import SqlWriteBlocked, SqlWriteGuard

        guard = SqlWriteGuard()
        # Безопасные запросы (включая REPLACE как строковую функцию)
        guard.check("SELECT REPLACE(name, 'a', 'b') FROM clients")
        guard.check("WITH t AS (SELECT * FROM portfolio) SELECT * FROM t")

        # Опасные обходы должны блокироваться
        for bad_sql in [
            "DELETE FROM portfolio",
            "DO $$ BEGIN DELETE FROM portfolio; END $$",
            "SELECT * INTO evil_tbl FROM portfolio",
            "SELECT pg_read_file('/etc/passwd')",
            "SET role postgres",
        ]:
            with self.assertRaises(SqlWriteBlocked, msg=f"Should block: {bad_sql}"):
                guard.check(bad_sql)

    def test_06_excel_formula_guard_and_security_utils(self):
        from finanalyst.policy.excel_formula_guard import (
            is_dangerous_formula,
            sanitize_excel_cell,
            sanitize_excel_dataframe,
        )
        from finanalyst.security_utils import neutralize_formulas, validate_sql_identifier

        # Leading spaces bypass & nested dangerous formula
        self.assertTrue(is_dangerous_formula("=IF(1,HYPERLINK(\"http://evil\"),0)"))
        self.assertTrue(is_dangerous_formula("+HYPERLINK(\"http://evil\")"))
        self.assertIsNone(sanitize_excel_cell("  =HYPERLINK(\"http://evil\")"))
        self.assertEqual(sanitize_excel_cell("  =SUM(A1:A2)"), "SUM(A1:A2)")

        # Negative numbers in object column are preserved, formulas neutralized
        df = pd.DataFrame({"val": [-123.45, "=CMD()", "  +1+1", "ok"]})
        safe = neutralize_formulas(df)
        self.assertEqual(safe["val"].iloc[0], -123.45)
        self.assertTrue(str(safe["val"].iloc[1]).startswith("'"))
        self.assertTrue(str(safe["val"].iloc[2]).startswith("'"))
        self.assertEqual(safe["val"].iloc[3], "ok")

        # StringDtype support
        df_str = pd.DataFrame({"s": pd.Series(["=1+1", "ok"], dtype="string")})
        san = sanitize_excel_dataframe(df_str)
        self.assertEqual(san["s"].iloc[0], "1+1")

        # SQL identifier validation blocks injection
        self.assertEqual(validate_sql_identifier("analytics_mart"), "analytics_mart")
        with self.assertRaises(ValueError):
            validate_sql_identifier("public; DROP TABLE portfolio; --")

    def test_07_plugin_loader_v2_exceptions_and_runner_path_traversal(self):
        from finanalyst.plugin_loader_v2 import PluginLoadError, PluginTimeoutError, compute_sha256
        from finanalyst.plugin_runner import _resolve_entry

        self.assertIsNot(PluginLoadError, Exception)
        self.assertIsNot(PluginTimeoutError, Exception)
        self.assertTrue(issubclass(PluginTimeoutError, PluginLoadError))

        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            (pdir / "plugin.py").write_text("def compute(t, c): return {}", encoding="utf-8")
            h1 = compute_sha256(pdir)
            (pdir / "plugin.json").write_text(json.dumps({"sha256": h1}), encoding="utf-8")
            h2 = compute_sha256(pdir)
            # Hash of directory must NOT change when plugin.json is written!
            self.assertEqual(h1, h2)

            with self.assertRaises(ValueError):
                _resolve_entry({"entry_point": "../../etc/passwd.py"}, pdir)

    def test_08_credit_risk_account_lgd_maturity_and_zero_ead(self):
        from finanalyst.credit_risk import CreditRiskConfig, calculate_credit_risk

        df_low_lgd = pd.DataFrame({
            "account_id": ["A1", "A2"],
            "product_code": ["MORT", "ZERO"],
            "balance": [1_000_000.0, 0.0],
            "dpd": [0, 0],
            "lgd": [0.15, 0.45],
            "score": [600, "N/A"],
        })
        df_high_lgd = df_low_lgd.copy()
        df_high_lgd.loc[0, "lgd"] = 0.75

        r_low = calculate_credit_risk(df_low_lgd, CreditRiskConfig(maturity=2.5))
        r_high = calculate_credit_risk(df_high_lgd, CreditRiskConfig(maturity=2.5))
        r_long_m = calculate_credit_risk(df_low_lgd, CreditRiskConfig(maturity=5.0))

        # Account-level LGD MUST affect RWA
        self.assertLess(r_low["portfolio"]["total_rwa"], r_high["portfolio"]["total_rwa"])
        # Maturity adjustment MUST increase RWA when M=5.0 > M=2.5
        self.assertGreater(r_long_m["portfolio"]["total_rwa"], r_low["portfolio"]["total_rwa"])
        # Zero-EAD product group must not raise ZeroDivisionError
        self.assertEqual(len(r_low["summary_by_product"]), 2)

    def test_09_cohorts_right_censoring(self):
        from finanalyst.cohorts import cohort_starts, retention_curves

        port = pd.DataFrame({
            "client_id": ["C1", "C2"],
            "open_date": ["2025-01-15", "2025-03-10"],
            "close_date": [None, None],
            "balance": [100.0, 200.0],
        })
        starts = cohort_starts(None, port)
        ret = retention_curves(starts, port, max_age=6, as_of_date="2025-03-31")
        # 2025-03 cohort at age 1 (2025-04) is in the future -> must be NaN (censored), not 100.0!
        self.assertTrue(pd.isna(ret.loc[1, "2025-03"]))
        self.assertEqual(ret.loc[0, "2025-03"], 100.0)
        self.assertEqual(ret.loc[2, "2025-01"], 100.0)

    def test_10_currency_latest_date_and_positive_rate(self):
        from finanalyst.policy.currency import check_currency_consistency

        tables = {
            "portfolio": pd.DataFrame({"currency": ["RUB", "USD"], "balance": [100, 10]}),
            "fx_rates": pd.DataFrame({
                "currency": ["USD", "USD", "RUB"],
                "rate_date": ["2026-01-01", "2026-02-01", "2026-02-01"],
                "rub_per_unit": [90.0, 95.5, 1.0],
            }),
        }
        res = check_currency_consistency(tables, allow_multi_currency=True)
        self.assertTrue(res.ok)
        self.assertEqual(res.rates["USD"], 95.5)
        self.assertEqual(res.rate_date, "2026-02-01")

    def test_11_mcp_tools_cache_and_query(self):
        from finanalyst.mcp_server import tool_explain_metric, tool_inspect_dataset, tool_query_metric

        sample = str(REPO_ROOT / "skills" / "financial-analyst" / "assets" / "sample")
        prof = tool_inspect_dataset(sample)
        self.assertEqual(prof["status"], "ok")
        q1 = tool_query_metric("par30", sample)
        q2 = tool_query_metric("par_30", sample)
        self.assertEqual(q1["status"], "ok")
        self.assertEqual(q1["value"], q2["value"])
        exp = tool_explain_metric("par_30")
        self.assertIn("formula", exp)

    def test_12_pyproject_includes_all_subpackages(self):
        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("[tool.setuptools.packages.find]", pyproject)
        self.assertIn("[tool.setuptools.package-data]", pyproject)


if __name__ == "__main__":
    unittest.main(verbosity=2)
