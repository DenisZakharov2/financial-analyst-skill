"""Тесты команды query (точечный запрос метрики для агентов).

Проверяют:
- par_30/par_60/par_90 с sample portfolio — ok с value, formatted, explanation
- nim с sample finance — ok
- неизвестная метрика → None, cmd_query возвращает код 2
- отсутствующий data-dir → код 2
- JSON output — валидный JSON со всеми обязательными ключами
- текстовый output — содержит метрику и формулу
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

SAMPLE_DIR = Path(
    "/home/anony/Documents/Личное/Проект приложения для аналитика/"
    "financial-analyst-skill/skills/financial-analyst/assets/sample"
)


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


class TestQuerySingleMetric:
    """Прямой вызов _compute_single_metric через cmd_query с реальными sample данных."""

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
        required = {"metric", "value", "formatted", "unit", "status", "explanation", "warnings", "chart_path"}
        assert required.issubset(set(data.keys())), f"отсутствуют ключи: {required - set(data.keys())}"
        assert data["status"] in ("ok", "insufficient_data", "error")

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
