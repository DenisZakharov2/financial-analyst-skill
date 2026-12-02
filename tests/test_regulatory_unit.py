"""Дedicated unit-тесты для finanalyst.regulatory (регуляторные отчёты v2.2.0).

Дополняют smoke-тесты из test_v220_modules.py: проверяют крайние случаи,
обработку неполных данных и структуру ответов при отсутствии таблиц.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from finanalyst.regulatory import (
    RegulatoryConfig,
    generate_regulatory_reports,
    save_regulatory_reports,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"


def _load_sample() -> dict[str, pd.DataFrame]:
    return {
        path.stem: pd.read_csv(path)
        for path in sorted(SAMPLE.glob("*.csv"))
    }


def test_partial_tables_generate_available_reports_only():
    """При отсутствии некоторых таблиц доступные формы всё равно генерируются."""
    tables = {"portfolio": pd.DataFrame({"balance": [100.0, 200.0]})}
    reports = generate_regulatory_reports(tables, RegulatoryConfig())

    assert "_meta" in reports
    # cof_101 нужна portfolio — должна быть доступна (form_code есть, sections не пустые)
    assert reports["cof_101"]["form_code"] == "illustration_balance"
    assert reports["cof_101"]["sections"]
    # cof_102 нужна finance — её нет, должна быть недоступна
    assert reports["cof_102"]["available"] is False
    assert "error" in reports["cof_102"]


def test_empty_tables_all_unavailable():
    """Пустой набор таблиц — все формы помечены недоступными."""
    reports = generate_regulatory_reports({})

    assert reports["_meta"]["included_reports"] == [
        "cof_101", "cof_102", "nbki", "basel_pillar3",
    ]
    for key in ("cof_101", "cof_102", "nbki", "basel_pillar3"):
        assert reports[key]["available"] is False
        assert "error" in reports[key]


def test_save_regulatory_reports_json_only(tmp_path):
    """Сохранение только в JSON (без xlsx) работает и не падает."""
    tables = _load_sample()
    reports = generate_regulatory_reports(tables, RegulatoryConfig())
    saved = save_regulatory_reports(reports, tmp_path / "reg", formats=["json"])

    # Все формы, кроме _meta, имеют json-артефакт
    expected = {"cof_101_json", "cof_102_json", "nbki_json", "basel_pillar3_json", "meta_json"}
    assert set(saved) == expected
    for path in saved.values():
        assert path.exists() and path.stat().st_size > 0


def test_save_regulatory_reports_empty_tables_only_meta(tmp_path):
    """При пустых таблиц сохраняется только meta_json."""
    reports = generate_regulatory_reports({})
    saved = save_regulatory_reports(reports, tmp_path / "reg", formats=["json", "xlsx"])

    assert list(saved) == ["meta_json"]


def test_regulatory_config_defaults():
    """RegulatoryConfig создаётся с пустыми реквизитами (нет дефолтных Сбера)."""
    config = RegulatoryConfig()
    assert config.org_name == ""
    assert config.org_bik == ""
    assert config.org_inn == ""
    assert config.org_okpo == ""
    assert config.reporting_date is not None


def test_basel_pillar3_has_capital_sections():
    """Базель Pillar3 содержит ожидаемые секции капитала."""
    tables = _load_sample()
    reports = generate_regulatory_reports(tables, RegulatoryConfig())

    basel = reports["basel_pillar3"]
    assert basel["form_code"] == "illustration_basel_pillar3"
    # Секции находятся на верхнем уровне отчёта, а не в «sections»
    expected = {"capital_adequacy", "leverage_ratio", "liquidity", "rwa_structure"}
    assert expected.issubset(set(basel.keys()))
    # compliance — not_evaluated, нет придуманных порогов
    assert basel["compliance"] == "not_evaluated"
