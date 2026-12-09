"""Тесты плана презентации (deck.py) и сборки колоды по плану.

Проверяют:
- загрузку плана из JSON и понятные ошибки на мусоре
- проверки валидатора: ярлык, повтор, буллеты, бюджет слайдов
- сборку PPTX по плану: заголовки-выводы, заметки докладчика, раздатку
- обратную совместимость: без плана поведение прежнее
"""

from __future__ import annotations

import json

import pandas as pd
import pptx
import pytest
from finanalyst.deck import (
    DeckPlan,
    SlidePlan,
    is_label_headline,
    split_issues,
    validate_deck_plan,
)
from finanalyst.reporting import ReportData, write_pptx


def _plan_dict(slides, **extra):
    payload = {"version": "2.0", "slides": slides}
    payload.update(extra)
    return payload


def _write_plan(tmp_path, payload, name="deck.json"):
    path = tmp_path / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _report(meta=None):
    frame = pd.DataFrame({"a": range(1, 6)})
    return ReportData(title="Отчёт", subtitle="Тест",
                      sections=[("Портфель", frame, "")],
                      headline=[{"label": "Выручка", "value": "100"}],
                      insights=[{"driver": "Рост", "value": "18%", "severity": "high"}],
                      meta=meta or {})


class TestLoading:
    def test_load_plan(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict([
            {"headline": "Портфель вырос на 12%", "kind": "bullets",
             "bullets": ["Рост дал крупный сегмент"]},
        ], title="Колода", message="Просим утвердить меры"))
        plan = DeckPlan.load(path)
        assert plan.title == "Колода"
        assert plan.message == "Просим утвердить меры"
        assert plan.slides[0].kind == "bullets"
        assert plan.slides[0].bullets == ["Рост дал крупный сегмент"]

    def test_missing_file(self, tmp_path):
        with pytest.raises(ValueError, match="не найден"):
            DeckPlan.load(tmp_path / "нет.json")

    def test_broken_json(self, tmp_path):
        path = tmp_path / "broken.json"
        path.write_text("{не json}", encoding="utf-8")
        with pytest.raises(ValueError, match="JSON"):
            DeckPlan.load(path)

    def test_unknown_version(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict(
            [{"headline": "Тест"}], version="9.9"))
        with pytest.raises(ValueError, match="Версия"):
            DeckPlan.load(path)

    def test_unknown_kind(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict(
            [{"headline": "Тест", "kind": "карусель"}]))
        with pytest.raises(ValueError, match="вид слайда"):
            DeckPlan.load(path)

    def test_version_2_1_accepted(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict([{"headline": "Тест"}], version="2.1"))
        plan = DeckPlan.load(path)
        assert plan.version == "2.1"


class TestValidator:
    def test_label_headline_is_error(self):
        plan = DeckPlan.from_dict(_plan_dict([{"headline": "Итоги"}]))
        errors, _warnings = split_issues(validate_deck_plan(plan))
        assert errors, "ярлык в заголовке должен быть ошибкой"
        assert is_label_headline("Итоги")
        assert is_label_headline("График: Портфель")
        assert not is_label_headline("Портфель вырос на 12%")

    def test_duplicate_headline_is_error(self):
        plan = DeckPlan.from_dict(_plan_dict([
            {"headline": "Рост дал крупный сегмент"},
            {"headline": "Рост дал крупный сегмент"},
        ]))
        errors, _warnings = split_issues(validate_deck_plan(plan))
        assert any("повторяет" in item for item in errors), errors

    def test_too_many_bullets(self):
        plan = DeckPlan.from_dict(_plan_dict([
            {"headline": "Меры", "bullets": ["один", "два", "три", "четыре", "пять", "шесть"]},
        ]))
        errors, _warnings = split_issues(validate_deck_plan(plan))
        assert any("буллетов" in item for item in errors), errors

    def test_long_bullet(self):
        plan = DeckPlan.from_dict(_plan_dict([
            {"headline": "Меры", "bullets": [
                "пять слов ровно тут",
                "шесть слов уже тут да вот",
            ]},
        ]))
        errors, warnings = split_issues(validate_deck_plan(plan))
        assert any("длиннее 5 слов" in item for item in warnings), warnings
        assert not any("длиннее 5 слов" in item for item in errors), errors

    def test_bullet_over_hard_limit_is_error(self):
        plan = DeckPlan.from_dict(_plan_dict([
            {"headline": "Меры", "bullets": ["восемь слов это точно очень длинный буллет вот"]},
        ]))
        errors, _warnings = split_issues(validate_deck_plan(plan))
        assert any("длиннее 7 слов" in item for item in errors), errors

    def test_slide_budget_by_mode(self):
        slides = [{"headline": f"Вывод номер {index}"} for index in range(11)]
        plan = DeckPlan.from_dict(_plan_dict(slides, audience="keynote"))
        errors, _warnings = split_issues(validate_deck_plan(plan, "keynote"))
        assert any("лимите" in item for item in errors), errors
        errors, _warnings = split_issues(validate_deck_plan(plan, "executive"))
        assert not any("лимите" in item for item in errors), errors

    def test_chart_without_source_is_error(self):
        plan = DeckPlan.from_dict(_plan_dict([
            {"headline": "Динамика выручки", "kind": "chart"},
        ]))
        errors, _warnings = split_issues(validate_deck_plan(plan))
        assert any("без графика" in item for item in errors), errors

    def test_empty_plan(self):
        plan = DeckPlan.from_dict(_plan_dict([]))
        errors, _warnings = split_issues(validate_deck_plan(plan))
        assert errors


class TestGeneration:
    def test_pptx_uses_plan_headlines(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict([
            {"headline": "Портфель вырос на 12%", "kind": "bullets",
             "bullets": ["Рост дал крупный сегмент"]},
            {"headline": "Просим утвердить три меры", "kind": "bullets",
             "bullets": ["Пересмотр лимитов", "Новые менеджеры"],
             "note": "Здесь совет принимает решение"},
        ], title="Портфель и риск",
           message="Просим утвердить меры по просрочке"))
        report = _report({"deck_plan": str(path)})
        out = write_pptx(report, tmp_path / "plan.pptx", mode="board")
        prs = pptx.Presentation(out)
        texts = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_text_frame and shape.text_frame.text.strip():
                    texts.append(shape.text_frame.text.strip())
        assert "Портфель вырос на 12%" in texts
        assert "Просим утвердить три меры" in texts
        assert "Просим утвердить меры по просрочке" in texts
        assert not any(text == "Итоги" for text in texts)

    def test_pptx_plan_adds_speaker_notes(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict([
            {"headline": "Решение нужно сегодня", "kind": "bullets",
             "bullets": ["Три меры"], "note": "Заметка для докладчика"},
        ]))
        report = _report({"deck_plan": str(path)})
        out = write_pptx(report, tmp_path / "notes.pptx", mode="board")
        prs = pptx.Presentation(out)
        notes = [slide.notes_slide.notes_text_frame.text for slide in prs.slides]
        assert any("Заметка для докладчика" in text for text in notes), notes

    def test_invalid_plan_stops_generation(self, tmp_path):
        path = _write_plan(tmp_path, _plan_dict([{"headline": "Итоги"}]))
        report = _report({"deck_plan": str(path)})
        with pytest.raises(ValueError, match="не прошёл проверку"):
            write_pptx(report, tmp_path / "bad.pptx", mode="board")

    def test_without_plan_behavior_unchanged(self, tmp_path):
        report = _report()
        out = write_pptx(report, tmp_path / "plain.pptx", mode="balanced")
        prs = pptx.Presentation(out)
        titles = [shape.text_frame.text.strip()
                  for slide in prs.slides for shape in slide.shapes
                  if shape.has_text_frame and shape.text_frame.text.strip()]
        assert "Отчёт" in titles

    def test_plan_deck_keeps_layout_guarantees(self, tmp_path):
        """Колода по плану соблюдает те же гарантии: safe area, без наложений,
        не больше трёх размеров и трёх цветов текста."""
        from itertools import combinations

        path = _write_plan(tmp_path, _plan_dict([
            {"headline": "Портфель вырос на 12%", "kind": "bullets",
             "bullets": ["Рост дал крупный сегмент", "Просрочка в SMB"]},
            {"headline": "Просим утвердить три меры", "kind": "table",
             "section": "Портфель", "source": "portfolio.csv"},
        ], title="Портфель", message="Просим утвердить меры"))
        report = _report({"deck_plan": str(path)})
        out = write_pptx(report, tmp_path / "quality.pptx", mode="board")
        prs = pptx.Presentation(out)
        width = prs.slide_width / 914400
        height = prs.slide_height / 914400
        sizes, colors = set(), set()
        for slide in prs.slides:
            boxes = [(shape.left / 914400, shape.top / 914400,
                      (shape.left + shape.width) / 914400,
                      (shape.top + shape.height) / 914400) for shape in slide.shapes]
            for left, top, right, bottom in boxes:
                assert left >= 0.5 - 0.01 and top >= 0.5 - 0.01, (left, top)
                assert right <= width - 0.5 + 0.01, (right, width)
                assert bottom <= height - 0.5 + 0.01, (bottom, height)
            for box_a, box_b in combinations(boxes, 2):
                overlap_w = min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])
                overlap_h = min(box_a[3], box_b[3]) - max(box_a[1], box_b[1])
                assert overlap_w <= 0.01 or overlap_h <= 0.01, (box_a, box_b)
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for paragraph in shape.text_frame.paragraphs:
                        if paragraph.font.size is not None:
                            sizes.add(round(paragraph.font.size.pt))
                        if paragraph.text.strip():
                            try:
                                colors.add(str(paragraph.font.color.rgb))
                            except (AttributeError, ValueError, TypeError):
                                pass
        assert len(sizes) <= 3, sizes
        assert len(colors) <= 3, colors

    def test_slide_plan_from_dict_accepts_title_alias(self):
        slide = SlidePlan.from_dict({"title": "Вывод одной строкой"})
        assert slide.headline == "Вывод одной строкой"
