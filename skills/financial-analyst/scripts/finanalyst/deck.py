"""План презентации (deck plan): загрузка, валидация и сборка колоды по плану.

Модуль реализует функциональность из версии 3.4.0: загрузка плана из JSON,
валидация заголовков-выводов (не ярлыков), проверка буллетов и бюджета слайдов,
сборка PPTX по плану через `write_pptx` (поддержка ``report.meta["deck_plan"]``).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Модели плана
# --------------------------------------------------------------------------


# Допустимые виды слайдов (см. deck-plan-2.1.json)
_VALID_SLIDE_KINDS = {
    "title", "agenda", "kpi", "chart", "table", "bullets",
    "insights", "comparison", "waterfall", "recommendation",
    "appendix", "two_column", "quote",
}


@dataclass
class SlidePlan:
    """Описание одного слайда в плане презентации."""

    headline: str
    kind: str = "bullets"
    bullets: list[str] | None = None
    insight: str | None = None
    note: str | None = None
    section: str | None = None
    source: str | None = None
    chart: str | None = None
    layout: str | None = None
    appendix: bool = False
    emphasis: str = "normal"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SlidePlan":
        """Создать SlidePlan из словаря.

        Поддерживает алиас ``title`` → ``headline``.
        """
        headline = data.get("headline") or data.get("title") or ""
        kind = str(data.get("kind", "bullets"))
        if kind not in _VALID_SLIDE_KINDS:
            raise ValueError(
                f"Неизвестный вид слайда: {kind!r}, "
                f"допустимые: {', '.join(sorted(_VALID_SLIDE_KINDS))}"
            )
        return cls(
            headline=str(headline),
            kind=kind,
            bullets=data.get("bullets"),
            insight=data.get("insight"),
            note=data.get("note"),
            section=data.get("section"),
            source=data.get("source"),
            chart=data.get("chart"),
            layout=data.get("layout"),
            appendix=bool(data.get("appendix", False)),
            emphasis=str(data.get("emphasis", "normal")),
        )


@dataclass
class DeckPlan:
    """План презентации: заголовок, ключевая мысль, список слайдов."""

    title: str
    message: str | None = None
    slides: list[SlidePlan] = field(default_factory=list)
    version: str = "2.0"
    audience: str | None = None
    framework: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeckPlan":
        """Создать DeckPlan из словаря."""
        slides = [SlidePlan.from_dict(s) for s in data.get("slides", [])]
        return cls(
            title=str(data.get("title", "")),
            message=data.get("message"),
            slides=slides,
            version=str(data.get("version", "2.0")),
            audience=data.get("audience"),
            framework=data.get("framework"),
        )

    @classmethod
    def load(cls, path: str | Path) -> "DeckPlan":
        """Загрузить план из JSON файла.

        Выбрасывает ValueError при отсутствии файла, битом JSON или
        неподдерживаемой версии.
        """
        path = Path(path)
        if not path.exists():
            raise ValueError(f"Файл плана не найден: {path}")

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"Некорректный JSON в файле плана: {exc}") from exc

        version = str(data.get("version", "2.0"))
        if version not in ("2.0", "2.1"):
            raise ValueError(
                f"Версия плана {version!r} не поддерживается, "
                "ожидается 2.0 или 2.1"
            )

        return cls.from_dict(data)


# --------------------------------------------------------------------------
# Валидация плана
# --------------------------------------------------------------------------

# Ярлыки (заголовки-теги, не выводы) — запрещены как заголовки слайдов
_LABEL_HEADLINES = {
    "итоги", "итог", "вывод", "выводы", "введение", "заключение",
    "обзор", "резюме", "доклад", "презентация", "слайд", "страница",
    "график", "диаграмма", "таблица", "портфель", "риск", "финансы",
}


def is_label_headline(text: str) -> bool:
    """Вернуть True, если заголовок является ярлыком (тегом), а не выводом.

    Ярлык — короткое обобщающее слово (1–2 слова), например "Итоги",
    "График: Портфель". Вывод содержит конкретную мысль с глаголом или
    цифрой, например "Портфель вырос на 12%".
    """
    if not text:
        return False
    stripped = text.strip()
    lower = stripped.lower()
    if lower in _LABEL_HEADLINES:
        return True
    # "График: ..." / "Диаграмма: ..." / "Таблица: ..." — тоже ярлыки
    if re.match(r"^(график|диаграмма|таблица|схема):\s", lower):
        return True
    return False


def _count_words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def validate_deck_plan(plan: DeckPlan | dict | Any, mode: str | None = None) -> list[str]:
    """Валидировать план презентации.

    Возвращает список проблем (пустой = OK). Каждая проблема начинается с
    "ERROR:" или "WARN:".
    """
    if isinstance(plan, dict):
        plan = DeckPlan.from_dict(plan)

    issues: list[str] = []

    if not plan.slides:
        issues.append("ERROR: план пуст, добавьте хотя бы один слайд")
        return issues

    # Проверка заголовков
    seen: set[str] = set()
    for slide in plan.slides:
        head = slide.headline.strip()
        if is_label_headline(head):
            issues.append(f"ERROR: заголовок '{head}' — ярлык, сформулируйте вывод")
        if head in seen:
            issues.append(f"ERROR: заголовок '{head}' повторяется в плане")
        seen.add(head)

        # Проверка буллетов
        bullets = slide.bullets or []
        if len(bullets) > 5:
            issues.append(
                f"ERROR: слайд '{head}': {len(bullets)} буллетов, "
                "больше 5 не допускается"
            )
        for bullet in bullets:
            wc = _count_words(bullet)
            if wc > 7:
                issues.append(
                    f"ERROR: буллет '{bullet[:40]}...' длиннее 7 слов "
                    f"({wc} слов)"
                )
            elif wc > 5:
                issues.append(
                    f"WARN: буллет '{bullet[:40]}...' длиннее 5 слов "
                    f"({wc} слов)"
                )

        if slide.kind == "chart" and not slide.source:
            issues.append(
                f"ERROR: график '{head}' без графика (source), "
                "укажите откуда взяты данные"
            )

    # Бюджет слайдов по режиму
    if mode:
        limits = {"keynote": 10}  # executive — без жёсткого лимита
        limit = limits.get(mode)
        if limit is not None and len(plan.slides) > limit:
            issues.append(
                f"ERROR: превышен лимит слайдов (лимите {limit} в режиме {mode}): "
                f"{len(plan.slides)} > {limit}"
            )

    return issues


def split_issues(issues: list[str]) -> tuple[list[str], list[str]]:
    """Разделить проблемы на ошибки и предупреждения."""
    errors = [i for i in issues if i.startswith("ERROR:")]
    warnings = [i for i in issues if i.startswith("WARN:")]
    return errors, warnings


# --------------------------------------------------------------------------
# Сборка колоды по плану
# --------------------------------------------------------------------------

def _render_deck_plan_slide(
    presentation: Any,
    blank_layout: Any,
    slide: SlidePlan,
    report: Any,
    chart_specs: dict[str, dict],
    presentation_cfg: dict[str, Any],
    mode: str,
    font_family: str | None,
    margin: float,
    content_width: float,
    title_top: float,
    title_height: float,
    content_top: float,
    content_bottom: float,
    footer_top: float,
    branding: dict[str, Any],
) -> None:
    """Нарисовать один слайд по плану."""
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches

    from .presentation.builder import _column_widths, _fmt_cell, _numeric_positions
    from .presentation.native_charts import (
        _add_kpi_cards,
        _add_native_chart,
        _split_dataframe_for_slides,
    )
    from .presentation.quality import (
        PPTX_BODY_PT,
        PPTX_LINE_IN,
        PPTX_SMALL_PT,
        PPTX_TITLE_PT,
        TABLE_CELL_FILL,
        TABLE_HEADER_FILL,
        _apply_text_style,
        _clip_text,
        _fill_cell,
        _insight_line,
        _safe_add_textbox,
    )
    from .reporting import _scaled_image_size, column_title

    slide_obj = presentation.slides.add_slide(blank_layout)

    def add_title(text: str) -> None:
        _safe_add_textbox(
            slide_obj, margin, title_top, content_width, title_height,
            _clip_text(text, 120), PPTX_TITLE_PT, bold=True,
            font_family=font_family,
        )

    def add_footer() -> None:
        footer = branding.get("footer_text", "Financial Analyst Skill")
        box = _safe_add_textbox(
            slide_obj, 13.333 - margin - 2.2, footer_top, 2.2, 0.3,
            footer, PPTX_SMALL_PT, color_key="muted", font_family=font_family,
        )
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT

    add_title(slide.headline)

    if slide.kind == "table":
        sections = {name: frame for name, frame, _ in report.sections
                    if frame is not None}
        frame = sections.get(slide.section or "")
        if frame is None or frame.empty:
            _safe_add_textbox(
                slide_obj, margin, content_top, content_width, 0.4,
                f"Раздел «{slide.section}» в отчёте не найден",
                PPTX_BODY_PT, color_key="secondary", font_family=font_family,
            )
        else:
            from .presentation.builder import _column_widths
            max_rows = {"executive": 10, "keynote": 6}.get(mode, 8)
            max_cols = {"executive": 7, "keynote": 5}.get(mode, 6)
            parts = _split_dataframe_for_slides(frame, max_rows=max_rows,
                                                max_cols=max_cols)
            for index, part in enumerate(parts):
                if index > 0:
                    slide_obj = presentation.slides.add_slide(blank_layout)
                    add_title(f"{slide.headline} ({index + 1}/{len(parts)})")
                rows = len(part) + 1
                table_height = 0.50 + 0.30 * len(part)
                shape = slide_obj.shapes.add_table(
                    rows, len(part.columns), Inches(margin),
                    Inches(content_top), Inches(content_width),
                    Inches(table_height),
                )
                table = shape.table
                table.first_row = True
                table.horz_banding = False
                widths = _column_widths(
                    [str(c) for c in part.columns], content_width
                )
                for j, width in enumerate(widths):
                    exact = content_width - sum(widths[:j]) \
                        if j == len(widths) - 1 else width
                    table.columns[j].width = Inches(exact)
                limits = [max(6, int((w - 0.2) / 0.085)) for w in widths]
                numeric = _numeric_positions(part)
                for j, column in enumerate(part.columns):
                    cell = table.cell(0, j)
                    cell.text = _clip_text(column_title(column), limits[j] * 2)
                    _fill_cell(cell, TABLE_HEADER_FILL)
                    for paragraph in cell.text_frame.paragraphs:
                        _apply_text_style(paragraph, PPTX_SMALL_PT, bold=True,
                                          font_family=font_family)
                        paragraph.alignment = PP_ALIGN.RIGHT \
                            if j in numeric else PP_ALIGN.LEFT
                for i, row in enumerate(part.itertuples(index=False), start=1):
                    for j, column in enumerate(part.columns):
                        cell = table.cell(i, j)
                        cell.text = _clip_text(_fmt_cell(row[j], column),
                                               limits[j])
                        _fill_cell(cell, TABLE_CELL_FILL)
                        for paragraph in cell.text_frame.paragraphs:
                            _apply_text_style(paragraph, PPTX_SMALL_PT,
                                              font_family=font_family)
                            if j in numeric:
                                paragraph.alignment = PP_ALIGN.RIGHT
        add_footer()
    elif slide.kind == "kpi":
        _add_kpi_cards(
            slide_obj, report.headline[:6], margin, content_top,
            content_width, content_bottom - content_top, font_family,
        )
        add_footer()
    elif slide.kind == "chart":
        name = slide.chart or slide.section or ""
        spec = chart_specs.get(name)
        chart_path = report.charts.get(name)
        if spec and presentation_cfg.get("native_charts", True):
            _add_native_chart(
                slide_obj, spec, margin, content_top, content_width,
                content_bottom - content_top, font_family,
            )
        elif chart_path:
            insight = slide.insight or _insight_line(
                getattr(report, "insights", [])
            )
            reserve = 0.4 if (insight and mode != "executive") else 0.0
            available_height = content_bottom - content_top - reserve
            iw, ih = _scaled_image_size(
                Path(chart_path), content_width, max(1.0, available_height)
            )
            left = margin + (content_width - iw) / 2
            slide_obj.shapes.add_picture(
                str(chart_path), Inches(left), Inches(content_top),
                width=Inches(iw), height=Inches(ih),
            )
            if insight and mode != "executive":
                _safe_add_textbox(
                    slide_obj, margin, content_bottom - 0.35,
                    content_width, 0.3,
                    _clip_text(insight, 140), PPTX_SMALL_PT,
                    color_key="secondary", font_family=font_family,
                )
        else:
            _safe_add_textbox(
                slide_obj, margin, content_top, content_width, 0.4,
                f"График «{name}» в отчёте не найден",
                PPTX_BODY_PT, color_key="secondary", font_family=font_family,
            )
        add_footer()
    elif slide.kind == "insights":
        insights = getattr(report, "insights", []) or []
        lines = []
        for ins in insights[:4]:
            driver = str(ins.get("driver", "") or "").strip()
            value = str(ins.get("value", "") or "").strip()
            if driver and value:
                lines.append(f"• {driver}: {value}")
            elif driver:
                lines.append(f"• {driver}")
        if lines:
            _safe_add_textbox(
                slide_obj, margin, content_top, content_width,
                content_bottom - content_top,
                "\n".join(lines), PPTX_BODY_PT, font_family=font_family,
            )
        add_footer()
    else:
        # bullets или любой другой вид — список буллетов
        bullets = slide.bullets or []
        if slide.insight and not bullets:
            bullets = [slide.insight]
        limit = max(1, int((content_bottom - content_top) // PPTX_LINE_IN))
        lines = [f"• {b}" for b in bullets[:limit]]
        _safe_add_textbox(
            slide_obj, margin, content_top, content_width,
            content_bottom - content_top,
            "\n".join(lines), PPTX_BODY_PT, font_family=font_family,
        )
        add_footer()

    # Speaker notes
    if slide.note:
        try:
            slide_obj.notes_slide.notes_text_frame.text = str(slide.note)
        except Exception:  # noqa: BLE001
            logger.debug("Не удалось записать заметки к слайду", exc_info=True)


def build_deck_plan(
    presentation: Any,
    blank_layout: Any,
    report: Any,
    plan: DeckPlan,
    mode: str,
    chart_specs: dict[str, dict],
    font_family: str | None,
    presentation_cfg: dict[str, Any],
    branding: dict[str, Any],
) -> None:
    """Собрать колоду по плану повествования на существующей презентации."""
    from pptx.util import Inches

    from .presentation.quality import (
        PPTX_BODY_PT,
        PPTX_SAFE_MARGIN,
        PPTX_SMALL_PT,
        PPTX_TITLE_PT,
        _clip_text,
        _safe_add_textbox,
    )

    slide_width = (presentation.slide_width or Inches(13.333)) / 914400
    slide_height = (presentation.slide_height or Inches(7.5)) / 914400
    margin = PPTX_SAFE_MARGIN
    content_width = slide_width - 2 * margin
    title_top = margin
    title_height = 0.9
    content_top = title_top + title_height + 0.3
    footer_top = slide_height - margin - 0.3
    content_bottom = footer_top - 0.2

    # Титул
    slide = presentation.slides.add_slide(blank_layout)
    _safe_add_textbox(
        slide, margin, title_top, content_width, title_height,
        _clip_text(plan.title or report.title, 120), PPTX_TITLE_PT,
        bold=True, font_family=font_family,
    )
    if plan.message:
        _safe_add_textbox(
            slide, margin, title_top + title_height + 0.1,
            content_width, 0.6, _clip_text(plan.message, 160),
            PPTX_BODY_PT, font_family=font_family,
        )
    elif report.subtitle:
        _safe_add_textbox(
            slide, margin, title_top + title_height + 0.1,
            content_width, 0.4, _clip_text(report.subtitle, 120),
            PPTX_BODY_PT, color_key="secondary", font_family=font_family,
        )
    footer_text = (
        f"{_report_timestamp(report, '%d.%m.%Y')} · "
        f"financial-analyst {report.meta.get('version', '')}"
    ).strip()
    _safe_add_textbox(
        slide, margin, footer_top, content_width - 2.2, 0.3,
        footer_text, PPTX_SMALL_PT, color_key="muted", font_family=font_family,
    )
    _add_footer(slide, slide_width, slide_height, margin, footer_top,
                branding, font_family)
    _add_notes(slide, plan.message)

    for slide_plan in plan.slides:
        _render_deck_plan_slide(
            presentation, blank_layout, slide_plan, report, chart_specs,
            presentation_cfg, mode, font_family,
            margin, content_width, title_top, title_height, content_top,
            content_bottom, footer_top, branding,
        )


def _add_footer(
    slide: Any, slide_width: float, slide_height: float,
    margin: float, footer_top: float,
    branding: dict[str, Any], font_family: str | None,
) -> None:
    from pptx.enum.text import PP_ALIGN

    from .presentation.quality import PPTX_SMALL_PT, _safe_add_textbox

    footer = branding.get("footer_text", "Financial Analyst Skill")
    box = _safe_add_textbox(
        slide, slide_width - margin - 2.2, footer_top, 2.2, 0.3,
        footer, PPTX_SMALL_PT, color_key="muted", font_family=font_family,
    )
    box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT


def _add_notes(slide: Any, note: str | None) -> None:
    if not note:
        return
    try:
        slide.notes_slide.notes_text_frame.text = str(note)
    except Exception:  # noqa: BLE001
        logger.debug("Не удалось записать заметки к слайду", exc_info=True)


def _report_timestamp(report: Any, fmt: str = "%d.%m.%Y") -> str:
    from datetime import datetime

    generated_at = report.meta.get("generated_at") if report.meta else None
    if generated_at:
        try:
            dt = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            dt = datetime.now()
    else:
        dt = datetime.now()
    if fmt == "%d.%m.%Y":
        return f"{dt.day:02d}.{dt.month:02d}.{dt.year:04d}"
    elif fmt == "%d.%m.%Y %H:%M":
        return f"{dt.day:02d}.{dt.month:02d}.{dt.year:04d} {dt.hour:02d}:{dt.minute:02d}"
    return dt.strftime(fmt)


# --------------------------------------------------------------------------
# Контрастность палитры презентации (WCAG 2.x)
# --------------------------------------------------------------------------

TEXT_SAFE_COLORS: dict[str, str] = {
    "primary": "#1F2937",
    "secondary": "#374151",
    "muted": "#6B7280",
    "text_positive": "#065F46",
    "text_negative": "#991B1B",
    "text_warning": "#92400E",
    "text_data": "#1D4ED8",
}


def parse_hex(value: str) -> tuple[int, int, int]:
    """Распарсить #RRGGBB или #RGB в кортеж (R, G, B) 0–255."""
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    if len(value) != 6:
        raise ValueError(f"Некорректный цвет: {value!r}")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _relative_luminance(r: int, g: int, b: int) -> float:
    """Относительная яркость по WCAG 2.x."""
    def channel(c: int) -> float:
        normalized = c / 255.0
        return normalized / 12.92 if normalized <= 0.03928 else ((normalized + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(color1: str, color2: str) -> float:
    """Коэффициент контраста между двумя цветами (WCAG 2.x).

    Возвращает значение от 1:1 до 21:1.
    """
    l1 = _relative_luminance(*parse_hex(color1))
    l2 = _relative_luminance(*parse_hex(color2))
    light = max(l1, l2)
    dark = min(l1, l2)
    return (light + 0.05) / (dark + 0.05)


def audit_palette(colors: dict[str, str]) -> list[dict[str, object]]:
    """Аудит палитры: для каждого цвета считает контраст с белым и AA-статус."""
    rows: list[dict[str, object]] = []
    for role, hex_value in colors.items():
        ratio = contrast_ratio(hex_value, "#FFFFFF")
        rows.append({
            "role": role,
            "color": hex_value,
            "ratio": round(ratio, 2),
            "aa_text": ratio >= 4.5,
        })
    return rows


def palette_issues(colors: dict[str, str]) -> list[str]:
    """Вернуть список проблем палитры: цвета с контрастом < 4.5:1 для текста."""
    issues: list[str] = []
    for role, hex_value in colors.items():
        ratio = contrast_ratio(hex_value, "#FFFFFF")
        if ratio < 4.5:
            issues.append(
                f"ERROR: цвет '{role}' ({hex_value}) имеет контраст "
                f"{ratio:.2f}:1 на белом, меньше 4.5:1"
            )
    return issues

