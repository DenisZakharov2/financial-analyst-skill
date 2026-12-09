"""План презентации: что колода говорит, а не как она размечена.

Модуль чистый: данные, загрузка плана и проверки. Генератор слайдов живёт
в reporting.py — он собирает слайды по плану и сохраняет все гарантии
качества вёрстки: safe area, не больше трёх размеров и трёх цветов текста,
один шрифт семейства.

Схема плана: references/schemas/deck-plan-2.0.json
Пример плана: templates/deck-plan.json
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DECK_PLAN_VERSION = "2.0"
SUPPORTED_VERSIONS = ("2.0",)

# Виды слайдов плана.
SLIDE_KINDS = ("title", "agenda", "kpi", "chart", "table", "bullets", "insights")

# Ярлыки вместо выводов: заголовок должен утверждать, а не называть раздел.
LABEL_HEADLINES = frozenset({
    "agenda", "results", "overview", "strategy", "intro", "introduction",
    "conclusion", "summary", "thank you", "thanks", "questions", "next steps",
    "recap", "tbd", "background", "problem", "solution", "objectives", "goals",
    "team", "timeline", "roadmap", "process", "details", "appendix",
    "содержание", "оглавление", "итоги", "результаты", "выводы", "заключение",
    "введение", "стратегия", "цели", "задачи", "команда", "анализ", "обзор",
    "детали", "приложение", "спасибо", "вопросы", "следующие шаги", "резюме",
    "аннотация", "показатели", "ключевые показатели", "график", "диаграмма",
    "таблица", "раздел", "разделы",
})

# Уточнения ярлыков: «График: Портфель», «Таблица PAR по сегментам».
LABEL_PREFIXES = ("график", "диаграмма", "таблица", "раздел")

# Лимиты колоды по режиму плотности.
MAX_SLIDES_BY_MODE = {
    "executive": 14,
    "keynote": 10,
    "balanced": 12,
    "board": 12,
}

MAX_BULLETS = 5
MAX_BULLET_WORDS = 5
HARD_BULLET_WORDS = 7
MAX_HEADLINE_WORDS = 12

ERROR = "ERROR"
WARNING = "WARN"


def _words(text: str) -> list[str]:
    return [word for word in re.split(r"\s+", str(text or "").strip()) if word]


def _normalize(text: str) -> str:
    return re.sub(r"[^0-9a-zа-яё]+", " ", str(text or "").lower()).strip()


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def is_label_headline(headline: str) -> bool:
    """Заголовок — ярлык, а не утверждение.

    Ловится и точное совпадение с ярлыком, и его однозначное уточнение
    вида «График: Портфель» — так подписываются графики в отчёте.
    """
    normalized = _normalize(headline)
    if normalized in LABEL_HEADLINES:
        return True
    return any(normalized.startswith(prefix + " ") for prefix in LABEL_PREFIXES)


def split_issues(issues: list[str]) -> tuple[list[str], list[str]]:
    """Разделить список проверок на ошибки и предупреждения."""
    errors = [item for item in issues if item.startswith(ERROR)]
    warnings = [item for item in issues if item.startswith(WARNING)]
    return errors, warnings


@dataclass
class SlidePlan:
    """Один слайд колоды: заголовок-вывод и его содержимое."""

    headline: str
    kind: str = "bullets"
    section: str | None = None
    chart: str | None = None
    bullets: list[str] = field(default_factory=list)
    insight: str | None = None
    note: str | None = None
    source: str | None = None
    appendix: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "SlidePlan":
        if not isinstance(data, dict):
            raise ValueError("Слайд плана должен быть объектом JSON")
        headline = _optional_str(data.get("headline")) or _optional_str(data.get("title")) or ""
        kind = str(data.get("kind") or "bullets").strip().lower()
        if kind not in SLIDE_KINDS:
            raise ValueError(
                f"Неизвестный вид слайда: {kind}. Доступны: {', '.join(SLIDE_KINDS)}"
            )
        raw_bullets = data.get("bullets") or []
        if isinstance(raw_bullets, str):
            raw_bullets = [raw_bullets]
        if not isinstance(raw_bullets, list):
            raise ValueError("Поле bullets должно быть списком строк")
        return cls(
            headline=headline,
            kind=kind,
            section=_optional_str(data.get("section")),
            chart=_optional_str(data.get("chart")),
            bullets=[str(item).strip() for item in raw_bullets if str(item).strip()],
            insight=_optional_str(data.get("insight")),
            note=_optional_str(data.get("note")),
            source=_optional_str(data.get("source")),
            appendix=bool(data.get("appendix", False)),
        )


@dataclass
class DeckPlan:
    """Колода целиком: о чём она и из каких слайдов состоит."""

    version: str = DECK_PLAN_VERSION
    title: str | None = None
    message: str | None = None
    audience: str = "balanced"
    framework: str = "scqa"
    slides: list[SlidePlan] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "DeckPlan":
        if not isinstance(data, dict):
            raise ValueError("План презентации должен быть объектом JSON")
        version = str(data.get("version") or DECK_PLAN_VERSION).strip()
        if version not in SUPPORTED_VERSIONS:
            raise ValueError(
                f"Версия плана {version} не поддерживается. Доступны: {', '.join(SUPPORTED_VERSIONS)}"
            )
        raw_slides = data.get("slides") or []
        if not isinstance(raw_slides, list):
            raise ValueError("Поле slides должно быть списком")
        audience = str(data.get("audience") or "balanced").strip().lower()
        framework = str(data.get("framework") or "scqa").strip().lower()
        return cls(
            version=version,
            title=_optional_str(data.get("title")),
            message=_optional_str(data.get("message")),
            audience=audience,
            framework=framework,
            slides=[SlidePlan.from_dict(item) for item in raw_slides],
        )

    @classmethod
    def load(cls, path: str | Path) -> "DeckPlan":
        file_path = Path(path)
        if not file_path.exists():
            raise ValueError(f"Файл плана презентации не найден: {file_path}")
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"План презентации — не корректный JSON: {exc}") from exc
        return cls.from_dict(data)

    def headlines(self) -> list[str]:
        return [slide.headline for slide in self.slides if slide.headline]


def validate_deck_plan(plan: DeckPlan, mode: str | None = None) -> list[str]:
    """Проверить план до сборки. Строка начинается с ERROR или WARN.

    ERROR — план нельзя собирать: колода врёт или перегружена.
    WARN — план собирается, но его стоит ужать.
    """
    issues: list[str] = []
    if not plan.slides:
        issues.append(f"{ERROR}: в плане нет ни одного слайда")
        return issues

    effective_mode = (mode or plan.audience or "balanced").lower()
    limit = MAX_SLIDES_BY_MODE.get(effective_mode, MAX_SLIDES_BY_MODE["balanced"])
    if len(plan.slides) > limit:
        issues.append(
            f"{ERROR}: {len(plan.slides)} слайдов при лимите {limit} для режима {effective_mode}"
        )

    seen: dict[str, int] = {}
    for index, slide in enumerate(plan.slides, start=1):
        prefix = f"Слайд {index}"
        if not slide.headline:
            issues.append(f"{ERROR}: {prefix}: пустой заголовок")
        else:
            if is_label_headline(slide.headline):
                issues.append(
                    f"{ERROR}: {prefix}: заголовок «{slide.headline}» — ярлык, а не вывод"
                )
            count = len(_words(slide.headline))
            if count > MAX_HEADLINE_WORDS:
                issues.append(
                    f"{WARNING}: {prefix}: заголовок длиннее {MAX_HEADLINE_WORDS} слов ({count})"
                )
            key = _normalize(slide.headline)
            if key in seen:
                issues.append(
                    f"{ERROR}: {prefix}: заголовок повторяет слайд {seen[key]}"
                )
            else:
                seen[key] = index
        if len(slide.bullets) > MAX_BULLETS:
            issues.append(
                f"{ERROR}: {prefix}: {len(slide.bullets)} буллетов при норме {MAX_BULLETS}"
            )
        for bullet in slide.bullets:
            count = len(_words(bullet))
            if count > HARD_BULLET_WORDS:
                issues.append(
                    f"{ERROR}: {prefix}: буллет длиннее {HARD_BULLET_WORDS} слов — «{bullet}»"
                )
            elif count > MAX_BULLET_WORDS:
                issues.append(
                    f"{WARNING}: {prefix}: буллет длиннее {MAX_BULLET_WORDS} слов — «{bullet}»"
                )
        if slide.kind in {"chart", "table"} and not (slide.chart or slide.section):
            issues.append(
                f"{ERROR}: {prefix}: слайд {slide.kind} без графика (chart) или раздела (section)"
            )
    return issues


# ----------------------------------------------------------------------
# Контраст цвета (WCAG 2.x)
# ----------------------------------------------------------------------

# Текстовые варианты акцентов: те же оттенки, но с контрастом не ниже 4.5:1.
# Акцент в исходной палитре пригоден для заливки и меток, но не для текста.
TEXT_SAFE_COLORS = {
    "positive": "#047857",
    "negative": "#B91C1C",
    "warning": "#B45309",
    "data": "#1D4ED8",
}


def parse_hex(value: str) -> tuple[int, int, int]:
    text = str(value).strip().lstrip("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6:
        raise ValueError(f"Некорректный HEX-цвет: {value}")
    try:
        return tuple(int(text[index:index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]
    except ValueError as exc:
        raise ValueError(f"Некорректный HEX-цвет: {value}") from exc


def _channel(value: int) -> float:
    ratio = value / 255
    if ratio <= 0.03928:
        return ratio / 12.92
    return ((ratio + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    red, green, blue = (_channel(value) for value in rgb)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(foreground: str, background: str = "#FFFFFF") -> float:
    """Коэффициент контраста двух цветов по WCAG 2.x."""
    first = relative_luminance(parse_hex(foreground))
    second = relative_luminance(parse_hex(background))
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


def audit_palette(palette: dict[str, str], background: str = "#FFFFFF") -> list[dict]:
    """Контраст каждого цвета на фоне: AA 4.5 для текста, 3.0 для крупного."""
    rows: list[dict] = []
    for role, value in palette.items():
        ratio = contrast_ratio(value, background)
        rows.append({
            "role": role,
            "hex": value,
            "ratio": round(ratio, 2),
            "aa_text": ratio >= 4.5,
            "aa_large": ratio >= 3.0,
            "aaa_text": ratio >= 7.0,
        })
    return rows


def palette_issues(palette: dict[str, str], background: str = "#FFFFFF") -> list[str]:
    """Цвета, которыми нельзя писать текст на фоне."""
    issues: list[str] = []
    for row in audit_palette(palette, background):
        if not row["aa_text"]:
            issues.append(
                f"{ERROR}: цвет «{row['role']}» {row['hex']} даёт контраст {row['ratio']}:1 "
                f"на фоне {background} — меньше 4.5:1, текст им писать нельзя"
            )
    return issues
