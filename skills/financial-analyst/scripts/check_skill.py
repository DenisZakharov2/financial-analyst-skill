#!/usr/bin/env python3
"""Проверка самого скилла: frontmatter, ссылки, локальные пути, текст.

Запуск: python scripts/check_skill.py
Код возврата: 0 — всё в порядке, 1 — есть ошибки.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
REQUIRED = ("name", "description", "version", "author", "license", "platforms", "allowed-tools")
LINK_PATTERN = re.compile(r"`((?:references|scripts|templates|assets)/[^`]+)`")
ABS_PATH_MARKERS = ("/home/", "/Users/", "C:\\")
# Описание скилла — единственный текст, который видит LLM-роутер до активации.
# Спецификация Agent Skills допускает до 1024 символов; лимит в 60 символов
# заставлял скрывать от роутера ключевые возможности скилла.
MAX_DESCRIPTION_LEN = 300

WORD_RE = re.compile(r"[A-Za-z\u0410-\u042f\u0430-\u044f\u0401\u0451]+")
INLINE_CODE_RE = re.compile(r"`[^`]+`")


def read_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        raise ValueError("SKILL.md должен начинаться с ---")
    end = text.find("\n---", 3)
    if end < 0:
        raise ValueError("Не найден закрывающий ---")
    result: dict[str, str] = {}
    for line in text[3:end].splitlines():
        match = re.match(r"^([a-z0-9_-]+):\s*(.+)$", line)
        if match:
            result[match[1]] = match[2].strip().strip("\"'")
    return result


def check_text(path: Path) -> list[str]:
    issues: list[str] = []
    in_code = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        clean_line = INLINE_CODE_RE.sub(" ", line)
        # Check double spaces on original line (not cleaned) to avoid false positives
        # from inline code removal (e.g., em-dash + space + `code` -> em-dash + spaces)
        if re.search(r"\S  +\S", line) and not line.lstrip().startswith("|"):
            issues.append(f"{path.name}:{number}: двойной пробел")
        for match in WORD_RE.finditer(clean_line):
            word = match.group()
            latin = any("LATIN" in unicodedata.name(ch, "") for ch in word)
            cyrillic = any("CYRILLIC" in unicodedata.name(ch, "") for ch in word)
            if latin and cyrillic:
                issues.append(f"{path.name}:{number}: смешение алфавитов в {word!r}")
    return issues


def main() -> int:
    errors: list[str] = []
    skill_md = SKILL_DIR / "SKILL.md"
    if not skill_md.exists():
        print("Нет SKILL.md")
        return 1

    text = skill_md.read_text(encoding="utf-8")
    try:
        meta = read_frontmatter(text)
    except ValueError as exc:
        print(f"Frontmatter: {exc}")
        return 1

    for key in REQUIRED:
        if key not in meta:
            errors.append(f"frontmatter: нет поля {key}")

    description = meta.get("description", "")
    if len(description) > MAX_DESCRIPTION_LEN:
        errors.append(
            f"description: {len(description)} символов, максимум {MAX_DESCRIPTION_LEN}"
        )
    if not description.endswith("."):
        errors.append("description: нет точки в конце")

    body = text[text.find("\n---", 3) + 4:]
    if len(body.strip()) < 1000:
        errors.append("тело SKILL.md слишком короткое")

    for link in sorted(set(LINK_PATTERN.findall(text))):
        if not (SKILL_DIR / link).exists():
            errors.append(f"битая ссылка: {link}")

    self_path = Path(__file__).resolve()
    for path in SKILL_DIR.rglob("*"):
        if path == self_path:
            continue
        if not path.is_file() or path.suffix not in {".md", ".py", ".tmpl", ".csv"}:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for marker in ABS_PATH_MARKERS:
            if marker in content:
                errors.append(f"локальный путь в {path.relative_to(SKILL_DIR)}")
                break
        # Проверка текста применяется ко всем markdown и шаблонам, включая
        # references/: опечатки и смешение алфавитов в справочниках видны
        # пользователю не реже, чем в SKILL.md.
        if path.suffix in {".md", ".tmpl"}:
            errors.extend(check_text(path))

    if errors:
        print("Найдены проблемы:")
        for error in errors:
            print(f"  - {error}")
        return 1

    # Проверка побайтового совпадения metric-explain.json между
    # skills/financial-analyst/references/ и scripts/finanalyst/references/
    # (копия для wheel). Дубли должны быть одинаковы, иначе explain --list
    # будет показывать разные формулы в зависимости от способа установки.
    ref_json = SKILL_DIR / "references" / "metric-explain.json"
    wheel_json = SKILL_DIR / "scripts" / "finanalyst" / "references" / "metric-explain.json"
    if ref_json.exists() and wheel_json.exists():
        if ref_json.read_bytes() != wheel_json.read_bytes():
            errors.append(
                "metric-explain.json: копии в references/ и scripts/finanalyst/references/ "
                "различаются — синхронизировать файлы"
            )
    elif ref_json.exists() != wheel_json.exists():
        errors.append(
            "metric-explain.json: присутствует только в одном из двух каталогов "
            "(references/ или scripts/finanalyst/references/)"
        )

    print(f"OK: {meta['name']} {meta['version']}, description {len(description)} символов, "
          f"ссылки и пути в порядке.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
