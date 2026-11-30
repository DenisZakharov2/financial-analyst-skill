"""Тесты на средние замечания аудита (гигиена секретов и ресурсные лимиты).

Проверяем ровно то, что раньше было «на глаз»:
- пароль БД не попадает в repr конфига;
- CLI отказывается от бессмысленного chunksize с понятным текстом;
- UI не принимает файлы сверх лимита, чужого формата и с путём в имени;
- шрифт для отчётов реально находится (нет тихого пропуска кириллицы).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "financial-analyst" / "scripts"
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"


# ---------------------------------------------------------------- секреты


def test_pg_config_repr_hides_password():
    """Пароль не должен печататься ни в repr конфига, ни в его dataclass-виде."""
    from finanalyst.adapters.postgres import PostgresConfig

    config = PostgresConfig(user="analyst", password="super-secret-pw", database="dwh")
    assert "super-secret-pw" not in repr(config)
    assert "super-secret-pw" not in str(config)


def test_pg_dsn_keeps_password_for_connection():
    """Пароль скрыт в выводе, но сама строка подключения его содержит."""
    from finanalyst.adapters.postgres import PostgresConfig

    config = PostgresConfig(
        host="db", port=5433, database="dwh", user="analyst", password="pw-123"
    )
    assert "pw-123" in config.dsn


# ------------------------------------------------------------- chunksize


def _run_cli(*extra: str) -> subprocess.CompletedProcess:
    command = [
        sys.executable,
        str(SCRIPTS / "analyze.py"),
        "--data-dir",
        str(SAMPLE),
        "--format",
        "xlsx",
        "--quiet",
        *extra,
    ]
    return subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT))


def test_cli_rejects_tiny_chunksize(tmp_path: Path):
    result = _run_cli("--out", str(tmp_path / "o"), "--chunksize", "5")
    assert result.returncode == 2, result.stdout
    assert "--chunksize=5" in result.stderr
    assert "слишком мало" in result.stderr


def test_cli_rejects_huge_chunksize(tmp_path: Path):
    result = _run_cli("--out", str(tmp_path / "o"), "--chunksize", "50000000")
    assert result.returncode == 2, result.stdout
    assert "слишком много" in result.stderr


def test_cli_accepts_normal_chunksize(tmp_path: Path):
    """Вменяемый chunksize не ломает обычный прогон."""
    out = tmp_path / "out"
    result = _run_cli("--out", str(out), "--chunksize", "5000")
    assert result.returncode == 0, result.stderr or result.stdout
    assert (out / "metrics.json").exists()


# ---------------------------------------------------------------- загрузка


streamlit = pytest.importorskip("streamlit", reason="streamlit не установлен")


class _FakeUpload:
    """Минимум от UploadedFile: имя, размер, буфер."""

    def __init__(self, name: str, size: int = 10):
        self.name = name
        self.size = size

    def getbuffer(self) -> bytes:
        return b"col\n1\n"


def test_upload_validator_accepts_normal_files():
    from finanalyst import streamlit_app

    assert streamlit_app.validate_uploads([_FakeUpload("portfolio.csv")]) == []


def test_upload_validator_rejects_oversized_file():
    from finanalyst import streamlit_app

    big = _FakeUpload("portfolio.csv", size=(streamlit_app.MAX_UPLOAD_MB + 1) * 1024 * 1024)
    problems = streamlit_app.validate_uploads([big])
    assert problems and "лимита" in problems[0]


def test_upload_validator_rejects_total_over_limit():
    from finanalyst import streamlit_app

    chunk = (streamlit_app.MAX_UPLOAD_MB - 1) * 1024 * 1024
    files = [_FakeUpload(f"t{i}.csv", size=chunk) for i in range(4)]
    problems = streamlit_app.validate_uploads(files)
    assert any("Суммарный" in problem for problem in problems)


def test_upload_validator_rejects_path_in_name():
    from finanalyst import streamlit_app

    problems = streamlit_app.validate_uploads([_FakeUpload("../../etc/passwd.csv")])
    assert any("путь" in problem for problem in problems)


def test_upload_validator_rejects_wrong_format():
    from finanalyst import streamlit_app

    problems = streamlit_app.validate_uploads([_FakeUpload("payload.exe")])
    assert any("формат" in problem for problem in problems)


def test_save_uploaded_files_refuses_bad_input(tmp_path: Path):
    """Функция сохранения сама отказывает, а не только UI."""
    from finanalyst import streamlit_app

    with pytest.raises(ValueError):
        streamlit_app.save_uploaded_files([_FakeUpload("../../etc/passwd.csv")])


def test_save_uploaded_files_writes_tables(tmp_path: Path):
    from finanalyst import streamlit_app

    target = streamlit_app.save_uploaded_files([_FakeUpload("portfolio.csv")])
    assert (target / "portfolio.csv").exists()


# ------------------------------------------------------------------ шрифт


def test_resolve_font_returns_existing_file():
    """resolve_font() обязан вернуть существующий TTF, а не молча пропустить."""
    from finanalyst.reporting import resolve_font

    font = resolve_font()
    assert Path(font).exists(), f"шрифт не найден: {font}"
    assert re.search(r"\.ttf$", str(font), re.IGNORECASE)
