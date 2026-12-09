"""Авточерновик колоды (deck-plan) и оценка её качества (Quality Score).

Улучшение 02 код-ревью. После расчёта метрик автоматически генерируется
черновик deck-plan.json (схема 2.1) и оценивается его качество. Агент
дорабатывает черновик, а не пишет план с нуля.

Валидатор принимает и версию 2.0, и 2.1 deck-plan.
"""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from ..reporting import ReportData


# --------------------------------------------------------------------------
# Валидация deck-plan (2.0 и 2.1)
# --------------------------------------------------------------------------

def validate_deck_plan(plan: dict | Any) -> list[str]:
    """Валидировать deck-plan. Возвращает список проблем (пустой = OK).

    Принимает dict (deck-plan 2.0 или 2.1) или объект с полями version/slides.
    """
    issues: list[str] = []

    if isinstance(plan, dict):
        version = plan.get("version", "2.0")
        slides = plan.get("slides", [])
        title = plan.get("title", "")
        message = plan.get("message", "")
    else:
        version = getattr(plan, "version", "2.0")
        slides = getattr(plan, "slides", [])
        title = getattr(plan, "title", "")
        message = getattr(plan, "message", "")

    if not slides:
        issues.append("ERROR: нет слайдов в плане")
        return issues

    if version not in ("2.0", "2.1"):
        issues.append(f"WARN: неизвестная версия плана {version!r}, ожидается 2.0 или 2.1")

    if not title:
        issues.append("WARN: не указан заголовок колоды (title)")

    if not message:
        issues.append("WARN: не сформулирована ключевая мысль (message)")

    for i, slide in enumerate(slides):
        if isinstance(slide, dict):
            headline = slide.get("headline", "")
            kind = slide.get("kind")
            bullets = slide.get("bullets")
            emphasis = slide.get("emphasis")
        else:
            headline = getattr(slide, "headline", "")
            kind = getattr(slide, "kind", None)
            bullets = getattr(slide, "bullets", None)
            emphasis = getattr(slide, "emphasis", None)

        if not headline or len(str(headline)) < 3:
            issues.append(f"ERROR: слайд {i}: заголовок короче 3 символов")

        valid_kinds = {
            "title", "agenda", "kpi", "chart", "table", "bullets",
            "insights", "comparison", "waterfall", "recommendation",
            "appendix", "two_column", "quote",
        }
        if kind and kind not in valid_kinds:
            issues.append(f"ERROR: слайд {i}: неизвестный kind {kind!r}")

        if bullets is not None and len(bullets) > 5:
            issues.append(f"WARN: слайд {i}: больше 5 bullet'ов")

        valid_emphasis = {"normal", "high", "warning", "positive"}
        if emphasis and emphasis not in valid_emphasis:
            issues.append(f"WARN: слайд {i}: недопустимое emphasis {emphasis!r}")

    return issues


def _suggestions(plan: dict | Any, issues: list[str]) -> list[str]:
    """Подсказки по улучшению плана на основе проблем."""
    suggestions: list[str] = []
    if any(i.startswith("ERROR") for i in issues):
        suggestions.append("Исправьте ошибки (ERROR) перед публикацией колоды.")
    if any("ключевая мысль" in i for i in issues):
        suggestions.append("Добавьте message — одну главную мысль колоды.")
    if any("заголовок колоды" in i for i in issues):
        suggestions.append("Добавьте title колоды.")

    kinds = []
    if isinstance(plan, dict):
        kinds = [s.get("kind") for s in plan.get("slides", []) if isinstance(s, dict)]
    else:
        kinds = [getattr(s, "kind", None) for s in getattr(plan, "slides", [])]

    if "recommendation" not in kinds:
        suggestions.append("Добавьте слайд с рекомендациями (kind=recommendation).")
    if kinds.count("chart") + kinds.count("table") < 1 and len(kinds) > 6:
        suggestions.append("Добавьте хотя бы один слайд с графиком или таблицей.")
    return suggestions


# --------------------------------------------------------------------------
# Quality Score
# --------------------------------------------------------------------------

def score_deck_plan(plan: dict | Any) -> dict:
    """Оценить качество deck-plan по шкале 0–100.

    Возвращает dict с полями score, grade, issues, suggestions.
    """
    if isinstance(plan, dict):
        plan_dict = plan
    else:
        plan_dict = {
            "version": getattr(plan, "version", "2.0"),
            "slides": getattr(plan, "slides", []),
            "title": getattr(plan, "title", ""),
            "message": getattr(plan, "message", ""),
        }

    issues = validate_deck_plan(plan_dict)
    score = 100
    score -= 12 * sum(1 for i in issues if i.startswith("ERROR"))
    score -= 4 * sum(1 for i in issues if i.startswith("WARN"))

    kinds = [s.get("kind") for s in plan_dict.get("slides", []) if isinstance(s, dict)]
    if "recommendation" not in kinds:
        score -= 8
    if kinds.count("chart") + kinds.count("table") < 1 and len(plan_dict.get("slides", [])) > 6:
        score -= 6
    if not plan_dict.get("message"):
        score -= 5

    score = max(0, min(100, score))
    return {
        "score": score,
        "grade": "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D",
        "issues": issues,
        "suggestions": _suggestions(plan_dict, issues),
    }


# --------------------------------------------------------------------------
# Auto-draft deck plan
# --------------------------------------------------------------------------

def _title_from_insights(insights: list[dict], report: ReportData) -> str:
    if insights:
        top = insights[0]
        return f"{top.get('driver', 'Ключевой вывод')}: {top.get('value', '')}"[:120]
    return "Итоги анализа портфеля и рисков"


def _headline_from_insight(ins: dict) -> str:
    driver = str(ins.get("driver", "") or "").strip()
    value = str(ins.get("value", "") or "").strip()
    if driver and value:
        return f"{driver}: {value}"[:120]
    return driver or value or "Вывод"


def draft_deck_plan(
    report: ReportData,
    mode: str = "balanced",
    max_slides: int | None = None,
) -> dict[str, Any]:
    """Сгенерировать черновик deck-plan 2.1 из отчёта ReportData.

    Использует insights из metrics.json: сортирует по severity и contribution_pct,
    добавляет титул, KPI (для board/executive), слайды инсайтов, заглушку
    рекомендаций. Вычисляет quality_score через score_deck_plan.
    """
    insights = sorted(
        report.insights or [],
        key=lambda x: (
            x.get("severity") == "high",
            abs(float(x.get("contribution_pct") or 0)),
        ),
        reverse=True,
    )

    slides: list[dict] = []

    # Title
    title = _title_from_insights(insights, report)
    slides.append({
        "kind": "title",
        "headline": title,
        "note": "Главная мысль колоды. Уточните при необходимости.",
    })

    if mode in ("board", "executive"):
        slides.append({
            "kind": "kpi",
            "headline": "Ключевые показатели периода",
            "section": "Ключевые показатели",
        })

    for ins in insights[:4]:
        slides.append({
            "kind": "insights" if mode == "keynote" else "bullets",
            "headline": _headline_from_insight(ins),
            "insight": ins.get("value"),
            "bullets": [ins.get("value", "")] if mode != "keynote" else None,
            "emphasis": "high" if ins.get("severity") == "high" else "normal",
            "note": f"Источник: insights → {ins.get('driver')}",
        })

    # Recommendation placeholder
    slides.append({
        "kind": "recommendation",
        "headline": "Рекомендуемые действия",
        "bullets": [
            "Уточнить 1–3 конкретных меры",
            "Назначить ответственных",
            "Определить сроки",
        ],
        "note": "Агент должен заменить заглушки реальными рекомендациями.",
    })

    plan = {
        "version": "2.1",
        "title": report.meta.get("title") or "Финансовый анализ",
        "message": title,
        "audience": mode,
        "framework": "scqa",
        "auto_generated": True,
        "slides": slides[: max_slides or 12],
    }
    plan["quality_score"] = score_deck_plan(plan)["score"]
    return plan
