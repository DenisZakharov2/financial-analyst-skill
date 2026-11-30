"""Changelog: текущая major-серия отделена от архива, версия сверху совпадает.

Правило (записано в шапке CHANGELOG.md): в CHANGELOG.md живёт только текущая
major-серия, всё старшее — в CHANGELOG_ARCHIVE.md. Без теста правило тихо
разваливается: файл снова начнёт расти, а записи продублируются.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = re.compile(r"^##\s+(\d+)\.(\d+)\.(\d+)\s+—", re.MULTILINE)


def _versions(name: str) -> list[tuple[int, int, int]]:
    text = (ROOT / name).read_text(encoding="utf-8")
    return [(int(major), int(minor), int(patch)) for major, minor, patch in HEADER.findall(text)]


def test_both_files_exist_and_link_each_other() -> None:
    live = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    archive = (ROOT / "CHANGELOG_ARCHIVE.md").read_text(encoding="utf-8")

    assert "CHANGELOG_ARCHIVE.md" in live, "нет ссылки на архив из живого changelog"
    assert "CHANGELOG.md" in archive, "нет ссылки на живой changelog из архива"
    assert "не растёт бесконечно" in live, "правило размера не записано в шапке"


def test_archive_holds_only_older_major_series() -> None:
    live = _versions("CHANGELOG.md")
    archive = _versions("CHANGELOG_ARCHIVE.md")

    assert live and archive
    assert max(v[0] for v in archive) < min(v[0] for v in live), (
        "в архиве есть записи текущей или более новой major-серии"
    )


def test_no_version_is_described_twice() -> None:
    live = set(_versions("CHANGELOG.md"))
    archive = set(_versions("CHANGELOG_ARCHIVE.md"))

    assert not (live & archive), f"дубли версий: {sorted(live & archive)}"


def test_newest_entry_matches_package_version() -> None:
    """Версия первой записи = версия пакета: bump без записи в changelog не пройдёт."""
    from finanalyst import __version__

    live = _versions("CHANGELOG.md")
    newest = ".".join(str(p) for p in live[0])

    assert newest == __version__, (
        f"вершина changelog {newest} ≠ версия пакета {__version__}"
    )


def test_entries_are_ordered_newest_first() -> None:
    live = _versions("CHANGELOG.md")
    assert live == sorted(live, reverse=True), "записи changelog не упорядочены по убыванию"
