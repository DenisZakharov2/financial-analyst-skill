"""Тесты единого пути загрузки данных (v2.3.0).

До этой задачи обход каталога с данными был скопирован в четырёх местах и
расходился: `core.load_tables`, `core.load_tables_streaming`,
`memory_efficient._table_names`, превью Streamlit. Здесь закрепляется
инвариант: все потребители видят один и тот же набор таблиц под одними и
теми же именами, читают cp1251 и одинаково понимают, какой файл является
таблицей.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from finanalyst.core import (
    KNOWN_TABLES,
    TEXT_SUFFIXES,
    discover_table_files,
    load_tables,
    load_tables_streaming,
    normalize_table_name,
)
from finanalyst.memory_efficient import _table_names, estimate_memory_usage

CP1251 = "cp1251"


def _write_csv(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.write_text(text, encoding=encoding)


# ─────────────────────────── обход каталога ───────────────────────────


def test_normalize_table_name_lowercases_and_folds_yo() -> None:
    assert normalize_table_name(Path("ПОРТФЕЛЬ.csv")) == "портфель"
    assert normalize_table_name(Path("Ёж.xlsx")) == "еж"
    # «ё» и «е» — одна таблица, иначе выгрузка из 1С не находится
    assert normalize_table_name(Path("Елка.csv")) == normalize_table_name(Path("Ёлка.csv"))
    assert normalize_table_name(Path("  clients  .csv")) == "clients"


def test_discover_ignores_non_table_files(tmp_path: Path) -> None:
    _write_csv(tmp_path / "portfolio.csv", "a\n1\n")
    (tmp_path / "notes.txt").write_text("не таблица", encoding="utf-8")
    (tmp_path / "raw.parquet").write_bytes(b"PAR1")
    (tmp_path / "README.md").write_text("#", encoding="utf-8")

    assert set(discover_table_files(tmp_path)) == {"portfolio"}
    assert ".parquet" not in TEXT_SUFFIXES


def test_discover_skips_patterns_by_raw_stem(tmp_path: Path) -> None:
    _write_csv(tmp_path / "portfolio.csv", "a\n1\n")
    _write_csv(tmp_path / "~$portfolio.xlsx", "a\n1\n")

    assert set(discover_table_files(tmp_path, ("~$",))) == {"portfolio"}


def test_discover_missing_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        discover_table_files(tmp_path / "нет-такого-каталога")


def test_discover_last_extension_wins(tmp_path: Path) -> None:
    """Имя таблицы одно, файлов два — остаётся последний по имени (как раньше)."""
    _write_csv(tmp_path / "portfolio.csv", "a\n1\n")
    pd.DataFrame({"a": [2]}).to_excel(tmp_path / "portfolio.xlsx", index=False)

    found = discover_table_files(tmp_path)
    assert list(found) == ["portfolio"]
    assert found["portfolio"].suffix == ".xlsx"


# ───────────── один набор таблиц у всех потребителей ─────────────


def _canonical_dir(tmp_path: Path) -> Path:
    """Каталог, который ломает каждую из старых копий обхода каталога."""
    # cp1251 + ";" — выгрузка из АБС/1С
    _write_csv(
        tmp_path / "Портфель.csv",
        "account_id;balance\nA1;100\nA2;200\nA3;300\n",
        encoding=CP1251,
    )
    # «ё» в имени
    _write_csv(tmp_path / "Клиенты.csv", "client_id;name\nC1;Ёж\n", encoding=CP1251)
    _write_csv(tmp_path / "finance.csv", "period;amount\n2026-01;5\n2026-02;6\n")
    (tmp_path / "client_export.parquet").write_bytes(b"PAR1")
    return tmp_path


def test_all_consumers_see_the_same_tables(tmp_path: Path) -> None:
    data_dir = _canonical_dir(tmp_path)

    full = set(load_tables(data_dir))
    streamed: set[str] = set()
    for chunk in load_tables_streaming(data_dir, 2):
        streamed |= set(chunk)

    assert full == streamed == {"портфель", "клиенты", "finance"}
    assert _table_names(data_dir) == full
    assert set(discover_table_files(data_dir)) == full


def test_cp1251_semicolon_is_read_by_every_path(tmp_path: Path) -> None:
    data_dir = _canonical_dir(tmp_path)

    full = load_tables(data_dir)
    assert list(full["портфель"]["account_id"]) == ["A1", "A2", "A3"]
    assert list(full["клиенты"]["name"]) == ["Ёж"]

    rows = 0
    for chunk in load_tables_streaming(data_dir, 2):
        if "портфель" in chunk:
            rows += len(chunk["портфель"])
    assert rows == 3


def test_missing_dir_error_is_identical(tmp_path: Path) -> None:
    missing = tmp_path / "нет данных"
    with pytest.raises(FileNotFoundError):
        load_tables(missing)
    with pytest.raises(FileNotFoundError):
        list(load_tables_streaming(missing, 100))
    with pytest.raises(FileNotFoundError):
        estimate_memory_usage(missing)


def test_estimate_memory_counts_only_readable_files(tmp_path: Path) -> None:
    """Оценка памяти считает те же файлы, что читает конвейер: .parquet — нет."""
    data_dir = _canonical_dir(tmp_path)

    estimate = estimate_memory_usage(data_dir, chunksize=1000)
    assert estimate["total_files"] == 3
    assert "client_export.parquet" not in estimate["file_sizes_mb"]
    assert set(estimate["file_sizes_mb"]) == {"Портфель.csv", "Клиенты.csv", "finance.csv"}
    assert estimate["estimated_rows"] > 0


def test_streamlit_preview_matches_pipeline(tmp_path: Path) -> None:
    """Превью показывает ровно то, что реально пойдёт в расчёт.

    Все стадии загрузки конвейера отбрасывают таблицы вне словаря данных
    (``KNOWN_TABLES``) с пометкой в отчёте. Превью обязано делать то же —
    иначе оно обещает таблицу, которой в результате не будет.
    """
    app = pytest.importorskip("finanalyst.streamlit_app")
    data_dir = _canonical_dir(tmp_path)
    # cp1251 + ";" под каноническим именем, плюс мусорные файлы
    _write_csv(
        data_dir / "portfolio.csv",
        "account_id;balance\nA1;100\n",
        encoding=CP1251,
    )
    _write_csv(data_dir / "мусор.csv", "x\n1\n")
    _write_csv(data_dir / "Заметки аналитика.csv", "x\n1\n")

    preview = app.load_data_preview(data_dir)
    loaded = set(load_tables(data_dir))

    assert set(preview) == loaded & set(KNOWN_TABLES)
    assert "portfolio" in preview  # cp1251-файл виден, а не пропадает молча
    assert list(preview["portfolio"]["account_id"]) == ["A1"]
    assert "мусор" not in preview and "заметки аналитика" not in preview


def test_streamlit_preview_respects_nrows(tmp_path: Path) -> None:
    app = pytest.importorskip("finanalyst.streamlit_app")
    _write_csv(
        tmp_path / "finance.csv",
        "period;amount\n" + "".join(f"2026-{i:02d};{i}\n" for i in range(1, 13)),
    )

    assert len(app.load_data_preview(tmp_path, nrows=3)["finance"]) == 3
