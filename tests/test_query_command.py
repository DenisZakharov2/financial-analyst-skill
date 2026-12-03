"""Тесты команды query (точечный запрос метрики для агентов).

Проверяют:
- par_30/par_60/par_90 с sample portfolio — ok с value, formatted, explanation
- nim с sample finance — ok
- неизвестная метрика → None, cmd_query возвращает код 2
- отсутствующий data-dir → код 2
- JSON output — валидный JSON со всеми обязательными ключами
- текстовый output — содержит метрику и формулу
- PAR 10% фикстура: value == 0.1, formatted == "10.00%"
- written_loss_ratio 45%: value == 0.45, formatted == "45.00%", metric == "written_loss_ratio"
- holding_period_return: metric == "holding_period_return"
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


def _run_query(data_dir: str, metric: str, json_out: bool = False) -> tuple[int, str, str]:
    """Запустить cmd_query напрямую, вернуть (code, stdout, stderr)."""
    import sys
    from io import StringIO

    from finanalyst.cli import build_parser, cmd_query

    argv = ["query", "--metric", metric, "--data-dir", data_dir]
    if json_out:
        argv.append("--json")

    parser = build_parser()
    args = parser.parse_args(argv)

    old_stdout, old_stderr = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = StringIO(), StringIO()
    try:
        code = cmd_query(args)
        stdout = sys.stdout.getvalue()
        stderr = sys.stderr.getvalue()
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr
    return code, stdout, stderr


def _load_tables(data_dir: Path):
    from finanalyst.core import load_tables

    return load_tables(data_dir)


SAMPLE_DIR = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "financial-analyst"
    / "assets"
    / "sample"
)


class TestQuerySingleMetric:
    """Прямой вызов _compute_single_metric через cmd_query с реальными sample данными."""

    def test_par_30_ok(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_30", json_out=True)
        assert code == 0, f"stderr: {stderr}"
        data = json.loads(stdout)
        assert data["metric"] == "par_30"
        assert data["status"] == "ok"
        assert data["value"] is not None
        assert isinstance(data["value"], (int, float))
        assert "formatted" in data
        assert data["unit"] == "ratio"
        expl = data["explanation"]
        assert "formula" in expl and expl["formula"]
        assert "source_tables" in expl and "portfolio" in expl["source_tables"]
        assert "scale" in expl and expl["scale"] == 1.0

    def test_par_60_ok(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_60", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        assert data["metric"] == "par_60"
        assert data["status"] == "ok"
        assert data["value"] is not None

    def test_par_90_ok(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_90", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        assert data["metric"] == "par_90"
        assert data["status"] == "ok"
        assert data["value"] is not None

    def test_par_30_text_output(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_30", json_out=False)
        assert code == 0
        assert "par_30:" in stdout
        assert "формула:" in stdout

    def test_nim_ok(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "nim", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        assert data["metric"] == "nim"
        assert data["status"] == "ok"
        assert data["value"] is not None
        expl = data["explanation"]
        assert "scale" in expl

    def test_unknown_metric_returns_code_2(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "nonexistent_metric_xyz", json_out=True)
        assert code == 2, f"ожидался код 2, получен {code}; stdout={stdout!r}"
        assert "Неизвестная метрика" in stderr

    def test_missing_data_dir_returns_code_2(self):
        code, stdout, stderr = _run_query("/nonexistent/path/12345", "par_30", json_out=True)
        assert code == 2, f"ожидался код 2, получен {code}; stderr={stderr!r}"

    def test_json_schema_keys(self):
        """JSON-ответ содержит все обязательные поля по схеме query_result.json."""
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_30", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        required = {"metric", "value", "formatted", "unit", "status", "explanation", "warnings"}
        assert required.issubset(set(data.keys())), f"отсутствуют ключи: {required - set(data.keys())}"
        assert data["status"] in ("ok", "insufficient_data", "error")
        # raw_value и chart_path больше не должны быть
        assert "raw_value" not in data
        assert "chart_path" not in data

    def test_par_30_value_in_range(self):
        """PAR 30 — доля от 0 до 1 (100%)."""
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_30", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        assert 0 <= data["value"] <= 1

    def test_load_tables_sample_works(self):
        """Контроль: load_tables реально загружает sample данные."""
        tables = _load_tables(SAMPLE_DIR)
        assert "portfolio" in tables
        assert len(tables["portfolio"]) > 0
        assert "balance" in tables["portfolio"].columns

    def test_env_pii_key_not_required_for_query(self):
        """query не требует PII-ключа (только чтение метрик, без redact)."""
        old = os.environ.pop("FINANALYST_PII_KEY", None)
        try:
            code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_30", json_out=True)
            assert code == 0, f"stderr: {stderr}"
        finally:
            if old is not None:
                os.environ["FINANALYST_PII_KEY"] = old


class TestQueryUnits:
    """Тесты проверки единиц измерения (ratio как доля, не проценты)."""

    def test_par_10_percent_is_ratio_not_double_percent(self, tmp_path):
        """Фикстура с PAR ровно 10%: value == 0.1, formatted == '10.00%'."""
        portfolio = tmp_path / "portfolio.csv"
        portfolio.write_text(
            "account_id,balance,dpd,product_code\n"
            "a,90,0,KR\n"
            "b,10,40,KR\n",
            encoding="utf-8",
        )
        code, stdout, stderr = _run_query(str(tmp_path), "par_30", json_out=True)
        assert code == 0, stderr
        data = json.loads(stdout)
        assert data["value"] == pytest.approx(0.1)
        assert data["formatted"] == "10.00%"
        expl = data["explanation"]
        assert expl["numerator"] == pytest.approx(10)
        assert expl["denominator"] == pytest.approx(100)
        assert expl.get("scale", 1) == pytest.approx(1)

    def test_written_loss_ratio_45_percent_not_4500(self, tmp_path):
        """Written loss ratio 45%: value == 0.45, formatted == '45.00%', metric == 'written_loss_ratio'."""
        # Создаем минимальные таблицы для insurance_written_loss_ratio
        policies = tmp_path / "insurance_policies.csv"
        policies.write_text(
            "policy_id,premium,product_code\n"
            "p1,100,INS\n"
            "p2,200,INS\n",
            encoding="utf-8",
        )
        claims = tmp_path / "insurance_claims.csv"
        claims.write_text(
            "claim_id,policy_id,claim_amount\n"
            "c1,p1,45\n"
            "c2,p2,90\n",
            encoding="utf-8",
        )
        code, stdout, stderr = _run_query(str(tmp_path), "written_loss_ratio", json_out=True)
        assert code == 0, stderr
        data = json.loads(stdout)
        assert data["value"] == pytest.approx(0.45)
        assert data["formatted"] == "45.00%"
        assert data["metric"] == "written_loss_ratio"
        assert data["unit"] == "ratio"

    def test_holding_period_return_keeps_name(self, tmp_path):
        """holding_period_return не переименовывается в period_return."""
        pension = tmp_path / "pension_portfolio.csv"
        pension.write_text(
            "account_id,period,market_value\n"
            "a,2024-01,100\n"
            "a,2024-02,110\n"
            "b,2024-01,200\n"
            "b,2024-02,210\n",
            encoding="utf-8",
        )
        code, stdout, stderr = _run_query(str(tmp_path), "holding_period_return", json_out=True)
        assert code == 0, stderr
        data = json.loads(stdout)
        assert data["metric"] == "holding_period_return"
        assert data["value"] is not None


class TestExplanationConsistency:
    """Тесты согласованности explanation (numerator/denominator/scale == value)."""

    def test_par_explanation_matches_value(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "par_30", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        if data["status"] == "ok" and data["value"] is not None:
            expl = data["explanation"]
            if expl.get("numerator") is not None and expl.get("denominator"):
                scale = expl.get("scale", 1)
                expected = expl["numerator"] / expl["denominator"] * scale
                assert abs(data["value"] - expected) <= 1e-6 * max(1, abs(data["value"]))

    def test_nim_explanation_matches_value(self):
        code, stdout, stderr = _run_query(str(SAMPLE_DIR), "nim", json_out=True)
        assert code == 0
        data = json.loads(stdout)
        if data["status"] == "ok" and data["value"] is not None:
            expl = data["explanation"]
            if expl.get("numerator") is not None and expl.get("denominator"):
                scale = expl.get("scale", 1)
                expected = expl["numerator"] / expl["denominator"] * scale
                assert abs(data["value"] - expected) <= 1e-6 * max(1, abs(data["value"]))
