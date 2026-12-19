"""Тесты MCP-сервера (встроенные инструменты, без FastMCP).

Запуск:
    pytest -q tests/test_mcp_server.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "financial-analyst" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from finanalyst.mcp_server import (  # noqa: E402
    tool_explain_metric,
    tool_inspect_dataset,
    tool_query_metric,
    tool_run_analysis,
    tool_run_scenario,
    tool_score_deck_plan,
    tool_explain_variance,
)

SAMPLE_DIR = str(REPO_ROOT / "skills" / "financial-analyst" / "assets" / "sample")


class TestMcpInspectDataset:
    def test_returns_ok_for_existing_dir(self):
        res = tool_inspect_dataset(SAMPLE_DIR)
        assert res["status"] == "ok"
        assert "tables" in res or "columns" in res or "summary" in res

    def test_returns_error_for_missing_dir(self):
        res = tool_inspect_dataset("/nonexistent/path/12345")
        assert res["status"] == "error"
        assert res["error_code"] == "DATA_DIR_NOT_FOUND"


class TestMcpExplainMetric:
    def test_explain_par_30(self):
        res = tool_explain_metric("par_30")
        assert "error" not in res
        assert "formula" in res
        assert "grain" in res

    def test_explain_unknown_metric(self):
        res = tool_explain_metric("nonexistent_metric_xyz")
        assert "error" in res
        assert "available" in res

    def test_list_metrics(self):
        res = tool_explain_metric("__list__")
        assert res["status"] == "ok"
        assert isinstance(res["metrics"], list)
        assert len(res["metrics"]) > 0


class TestMcpQueryMetric:
    def test_query_par30_ok(self):
        res = tool_query_metric("par30", SAMPLE_DIR)
        assert res["status"] == "ok"
        assert "value" in res

    def test_query_par_30_alias(self):
        q1 = tool_query_metric("par30", SAMPLE_DIR)
        q2 = tool_query_metric("par_30", SAMPLE_DIR)
        assert q1["status"] == "ok"
        assert q2["status"] == "ok"
        assert q1["value"] == q2["value"]

    def test_query_unknown_metric(self):
        res = tool_query_metric("nonexistent_metric_xyz", SAMPLE_DIR)
        assert res["status"] == "error"
        assert res["error_code"] == "UNKNOWN_METRIC"

    def test_query_missing_data_dir(self):
        res = tool_query_metric("par30", "/nonexistent/path/12345")
        assert res["status"] == "error"
        assert res["error_code"] == "DATA_DIR_NOT_FOUND"

    def test_query_with_filters(self):
        res = tool_query_metric("par30", SAMPLE_DIR, filters=["region==Москва"])
        assert res["status"] == "ok"


class TestMcpScoreDeckPlan:
    def test_score_valid_plan(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(
                {
                    "slides": [
                        {"title": "Введение", "type": "title"},
                        {"title": "Метрики", "type": "content"},
                        {"title": "Выводы", "type": "summary"},
                        {"title": "Рекомендация", "type": "recommendation"},
                    ]
                },
                f,
            )
            plan_path = f.name
        try:
            res = tool_score_deck_plan(plan_path)
            assert "score" in res
            assert "grade" in res
            assert isinstance(res["score"], int)
            assert 0 <= res["score"] <= 100
        finally:
            Path(plan_path).unlink()

    def test_score_missing_file(self):
        res = tool_score_deck_plan("/nonexistent/plan.json")
        assert res["status"] == "error"
        assert res["error_code"] == "FILE_NOT_FOUND"

    def test_score_invalid_json(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write("{invalid json")
            plan_path = f.name
        try:
            with pytest.raises((json.JSONDecodeError, ValueError)):
                tool_score_deck_plan(plan_path)
        finally:
            Path(plan_path).unlink()


class TestMcpRunAnalysis:
    def test_run_analysis_missing_dir(self):
        res = tool_run_analysis(
            data_dir="/nonexistent/path/12345",
            out_dir="/tmp/mcp_test_out_12345",
        )
        assert res["status"] == "error"
        assert res["exit_code"] != 0


class TestMcpRunScenario:
    def test_run_scenario_ok(self):
        res = tool_run_scenario(
            data_dir=SAMPLE_DIR,
            key_rate_change_bp=100,
            inflation_change_pct=2.0,
            unemployment_change_pct=1.0,
        )
        assert res["status"] == "ok"
        assert "macro_shock" in res
        assert "base" in res
        assert "stressed" in res
        assert "delta" in res
        assert "delta_pct" in res

    def test_run_scenario_missing_dir(self):
        res = tool_run_scenario(data_dir="/nonexistent/path/12345")
        assert res["status"] == "error"
        assert res["error_code"] == "DATA_DIR_NOT_FOUND"

    def test_run_scenario_zero_shock(self):
        res = tool_run_scenario(data_dir=SAMPLE_DIR)
        assert res["status"] == "ok"
        # При нулевом шоке все дельты должны быть нулевыми
        assert all(v == 0.0 for v in res["delta_pct"].values())


class TestMcpExplainVariance:
    def test_explain_variance_ok(self):
        res = tool_explain_variance(
            data_dir=SAMPLE_DIR,
            metric="interest_income",
            period_a="2024-01",
            period_b="2024-02",
        )
        assert res["status"] == "ok"
        assert "plan_total" in res
        assert "fact_total" in res
        assert "delta_abs" in res
        assert "volume_effect" in res
        assert "price_effect" in res
        assert "mix_effect" in res
        assert "unexplained" in res

    def test_explain_variance_missing_dir(self):
        res = tool_explain_variance(
            data_dir="/nonexistent/path/12345",
            metric="interest_income",
            period_a="2024-01",
            period_b="2024-02",
        )
        assert res["status"] == "error"
        assert res["error_code"] == "DATA_DIR_NOT_FOUND"

    def test_explain_variance_unknown_metric(self):
        res = tool_explain_variance(
            data_dir=SAMPLE_DIR,
            metric="nonexistent_metric_xyz",
            period_a="2024-01",
            period_b="2024-02",
        )
        assert res["status"] == "error"
        assert res["error_code"] == "UNKNOWN_METRIC"
