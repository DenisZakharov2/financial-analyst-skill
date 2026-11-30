"""Контракт кодов возврата CLI: таблица в SKILL.md должна совпадать с поведением.

План 2.3 обещал четыре разных кода (данные / quality gate / плагин / отчёт).
Реальность другая: 0 — успех, 2 — любой отказ данных/входа, 1 — непредвиденный
баг. Тест держит документацию привязанной к поведению: если кто-то решит
«улучшить» коды, тест упадёт и заставит обновить таблицу в SKILL.md.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "financial-analyst" / "scripts"
SAMPLE = ROOT / "skills" / "financial-analyst" / "assets" / "sample"
SKILL_MD = ROOT / "skills" / "financial-analyst" / "SKILL.md"


def _cli(*args: str) -> subprocess.CompletedProcess:
    command = [sys.executable, str(SCRIPTS / "analyze.py"), *args]
    return subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT), timeout=300)


def _sample_copy(tmp_path: Path, name: str = "data") -> Path:
    target = tmp_path / name
    shutil.copytree(SAMPLE, target)
    return target


def test_success_is_zero(tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = _cli("--data-dir", str(SAMPLE), "--out", str(out), "--quiet")
    assert result.returncode == 0, result.stderr or result.stdout
    assert (out / "metrics.json").exists()


def test_missing_data_dir_is_two(tmp_path: Path) -> None:
    result = _cli("--data-dir", str(tmp_path / "нет-каталога"), "--out", str(tmp_path / "o"))
    assert result.returncode == 2, result.stdout
    assert "не найден" in result.stderr


def test_unreadable_file_is_two(tmp_path: Path) -> None:
    """Битый xlsx — ошибка данных, а не «непредвиденное»: код 2, не 1."""
    data = _sample_copy(tmp_path)
    (data / "clients.xlsx").write_bytes(b"\x00\x01\x02 not really xlsx")

    result = _cli("--data-dir", str(data), "--out", str(tmp_path / "o"))
    assert result.returncode == 2, result.stdout
    assert "clients.xlsx" in result.stderr


def test_bad_chunksize_is_two(tmp_path: Path) -> None:
    result = _cli(
        "--data-dir", str(SAMPLE), "--out", str(tmp_path / "o"), "--chunksize", "50"
    )
    assert result.returncode == 2, result.stdout
    assert "chunksize" in result.stderr.lower()


def test_quality_gate_and_data_errors_share_code_two(tmp_path: Path) -> None:
    """Провал quality gate — тот же код 2, что и ошибка данных, а не отдельный."""
    data = _sample_copy(tmp_path)
    text = (data / "clients.csv").read_text(encoding="utf-8").splitlines()
    (data / "clients.csv").write_text(
        "\n".join([text[0] + ",email", *[f"{ln},ivan@example.ru" for ln in text[1:]]]),
        encoding="utf-8",
    )

    result = _cli("--data-dir", str(data), "--out", str(tmp_path / "o"), "--strict")
    assert result.returncode == 2, result.stdout


def test_skill_md_documents_the_same_codes() -> None:
    """Таблица кодов в SKILL.md перечисляет ровно 0, 1 и 2 — без обещанных 3 и 4."""
    text = SKILL_MD.read_text(encoding="utf-8")
    section = text.split("## Коды возврата", 1)[1].split("\n## ", 1)[0]
    documented = set(re.findall(r"^\|\s*`(\d)`\s*\|", section, re.MULTILINE))

    assert documented == {"0", "1", "2"}, f"таблица кодов разошлась с поведением: {documented}"
