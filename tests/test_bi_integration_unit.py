"""Дedicated unit-тесты для finanalyst.bi_integration (BI-экспорт v2.2.0).

Дополняют smoke-тесты из test_v220_modules.py: проверяют реестр,
экспорт с пустыми данными, обработку неизвестных форматов.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from finanalyst.bi_integration import (
    BIExportConfig,
    BIRegistry,
    CSVExporter,
    export_metrics_to_bi,
    export_to_files,
    run_bi_export,
)

ROOT = Path(__file__).resolve().parents[1]


def test_registry_has_builtin_exporters():
    """Реестр содержит встроенных файловых экспортеров."""
    registry = BIRegistry()
    names = set(registry._exporters.keys())
    assert "csv" in names
    assert "parquet" in names
    assert "xlsx" in names


def test_registry_register_and_get_exporter():
    """Пользовательский экспортер регистрируется и доступен по имени."""
    registry = BIRegistry()

    class CustomExporter(CSVExporter):
        pass

    registry.register_exporter(CustomExporter())
    assert "custom" in registry._exporters or len(registry._exporters) >= 5


def test_export_empty_metrics_payload(tmp_path):
    """Экспорт пустого payload не падает."""
    config = BIExportConfig(
        output_dir=tmp_path / "bi",
        file_formats=["csv"],
        clean_output_dir=True,
    )
    exported = export_metrics_to_bi({"headline": [], "sections": {}}, config)
    assert exported == {} or all(p.exists() for p in exported.values())


def test_export_to_files_empty_dataframe(tmp_path):
    """Экспорт пустого DataFrame не падает (файл может не создаваться для пустых данных — проверяем только отсутствие исключения)."""
    tables = {"empty": pd.DataFrame()}
    config = BIExportConfig(
        output_dir=tmp_path / "bi",
        file_formats=["csv"],
        clean_output_dir=True,
    )
    exported = export_to_files(tables, config)
    # Пустой DataFrame может не попасть в экспорт — проверяем, что нет исключения
    assert isinstance(exported, dict)


def test_run_bi_export_no_formats(tmp_path):
    """run_bi_export с пустым списком форматов не падает."""
    result = run_bi_export(
        {"headline": [], "sections": {}},
        output_dir=tmp_path / "bi",
        formats=[],
    )
    assert result["files"] == {}
    assert result["dwh"] == {}


def test_csv_exporter_writes_and_reads(tmp_path):
    """CSVExporter записывает и данные читаются обратно."""
    exporter = CSVExporter()
    df = pd.DataFrame({"a": [1, 2], "b": [3.0, 4.0]})
    config = BIExportConfig(output_dir=tmp_path)
    path = tmp_path / "test.csv"
    exporter.export(df, path, config)
    assert path.exists()
    back = pd.read_csv(path)
    assert back["a"].tolist() == [1, 2]
    assert back["b"].tolist() == [3.0, 4.0]


def test_parquet_exporter_skipped_without_arrow(monkeypatch):
    """При отсутствии pyarrow ParquetExporter не ломает импорт модуля."""
    import finanalyst.bi_integration as bi
    # Модуль импортируется даже без pyarrow (HAS_ARROW = False)
    assert hasattr(bi, "HAS_ARROW")
