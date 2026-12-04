"""Дополнительные входные форматы: Parquet, ODS и Feather/Arrow IPC."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from finanalyst.core import (
    COLUMNAR_SUFFIXES,
    SPREADSHEET_SUFFIXES,
    TEXT_SUFFIXES,
    DataLoadError,
    discover_table_files,
    load_tables,
    load_tables_streaming,
)
from finanalyst.memory_efficient import estimate_memory_usage


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"account_id": ["A1", "A2", "A3"], "balance": [100, 200, 300]})


def _raise_import_error(*_args, **_kwargs):
    raise ImportError("missing optional dependency")


def test_discover_sees_all_extra_formats(tmp_path: Path) -> None:
    for suffix in (".ods", ".parquet", ".feather", ".ipc"):
        (tmp_path / f"table_{suffix[1:]}{suffix}").write_bytes(b"")

    assert set(discover_table_files(tmp_path)) == {
        "table_ods", "table_parquet", "table_feather", "table_ipc",
    }
    assert {".ods", ".parquet", ".feather", ".ipc"} <= TEXT_SUFFIXES
    assert ".ods" in SPREADSHEET_SUFFIXES
    assert {".parquet", ".feather", ".ipc"} <= COLUMNAR_SUFFIXES


@pytest.mark.parametrize("suffix", [".parquet", ".feather", ".ipc"])
def test_load_columnar_formats(tmp_path: Path, suffix: str) -> None:
    pytest.importorskip("pyarrow")
    expected = _frame()
    path = tmp_path / f"portfolio{suffix}"
    if suffix == ".parquet":
        expected.to_parquet(path, index=False)
    else:
        expected.to_feather(path)

    tables = load_tables(tmp_path)

    pd.testing.assert_frame_equal(tables["portfolio"], expected)


def test_load_ods(tmp_path: Path) -> None:
    pytest.importorskip("odf")
    expected = _frame()
    expected.to_excel(tmp_path / "portfolio.ods", engine="odf", index=False)

    tables = load_tables(tmp_path)

    pd.testing.assert_frame_equal(tables["portfolio"], expected, check_dtype=False)


@pytest.mark.parametrize(
    ("suffix", "reader", "package"),
    [
        (".ods", "read_excel", "odfpy"),
        (".parquet", "read_parquet", "pyarrow"),
        (".feather", "read_feather", "pyarrow"),
        (".ipc", "read_feather", "pyarrow"),
    ],
)
def test_missing_optional_dependency_is_actionable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
    reader: str,
    package: str,
) -> None:
    path = tmp_path / f"portfolio{suffix}"
    path.write_bytes(b"broken")
    monkeypatch.setattr(pd, reader, _raise_import_error)

    with pytest.raises(DataLoadError) as exc_info:
        load_tables(tmp_path)

    message = str(exc_info.value)
    assert path.name in message
    assert package in message
    assert f"pip install {package}" in message


def test_streaming_loads_full_formats_only_in_first_chunk(tmp_path: Path) -> None:
    pytest.importorskip("pyarrow")
    pytest.importorskip("odf")
    pd.DataFrame({"account_id": [f"A{i}" for i in range(5)]}).to_csv(
        tmp_path / "portfolio.csv", index=False,
    )
    _frame().to_parquet(tmp_path / "clients.parquet", index=False)
    _frame().to_excel(tmp_path / "finance.ods", engine="odf", index=False)
    _frame().to_feather(tmp_path / "products.feather")

    chunks = list(load_tables_streaming(tmp_path, chunksize=2))

    assert len(chunks) == 3
    assert sum(len(chunk["portfolio"]) for chunk in chunks) == 5
    for name in ("clients", "finance", "products"):
        assert name in chunks[0]
        assert all(name not in chunk for chunk in chunks[1:])


def test_last_filename_wins_across_formats(tmp_path: Path) -> None:
    pytest.importorskip("pyarrow")
    pd.DataFrame({"balance": [1]}).to_csv(tmp_path / "portfolio.csv", index=False)
    pd.DataFrame({"balance": [2]}).to_parquet(tmp_path / "portfolio.parquet", index=False)

    tables = load_tables(tmp_path)

    assert list(tables["portfolio"]["balance"]) == [2]


def test_broken_parquet_raises_data_load_error(tmp_path: Path) -> None:
    pytest.importorskip("pyarrow")
    path = tmp_path / "portfolio.parquet"
    path.write_bytes(b"PAR1")

    with pytest.raises(DataLoadError) as exc_info:
        load_tables(tmp_path)

    assert path.name in str(exc_info.value)


def test_streamlit_preview_reads_extra_format(tmp_path: Path) -> None:
    pytest.importorskip("pyarrow")
    app = pytest.importorskip("finanalyst.streamlit_app")
    _frame().to_parquet(tmp_path / "portfolio.parquet", index=False)

    preview = app.load_data_preview(tmp_path, nrows=1)

    assert list(preview["portfolio"]["account_id"]) == ["A1"]


def test_upload_validator_accepts_extra_formats() -> None:
    app = pytest.importorskip("finanalyst.streamlit_app")
    uploads = [SimpleNamespace(name=f"portfolio{suffix}", size=1) for suffix in (".ods", ".parquet", ".feather", ".ipc")]

    assert app.validate_uploads(uploads) == []


def test_memory_estimate_counts_extra_formats(tmp_path: Path) -> None:
    for suffix in (".ods", ".parquet", ".feather", ".ipc"):
        (tmp_path / f"table_{suffix[1:]}{suffix}").write_bytes(b"x")

    estimate = estimate_memory_usage(tmp_path)

    assert estimate["total_files"] == 4
    assert set(estimate["file_sizes_mb"]) == {
        "table_ods.ods", "table_parquet.parquet", "table_feather.feather", "table_ipc.ipc",
    }
