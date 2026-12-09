"""Тесты авточерновика колоды и quality score."""
from finanalyst.presentation.draft import draft_deck_plan, score_deck_plan


class FakeReport:
    """Минимальный мок ReportData с insights."""
    insights = [{"driver": "PAR 30", "value": "вырос до 6.4%", "severity": "high", "contribution_pct": 12}]
    meta = {"title": "Тест"}
    sections = []


def test_draft_contains_title_and_recommendation():
    plan = draft_deck_plan(FakeReport(), mode="balanced")
    kinds = [s["kind"] for s in plan["slides"]]
    assert "title" in kinds or plan["slides"][0]["kind"] == "title"
    assert any(s.get("kind") == "recommendation" for s in plan["slides"])
    assert plan["auto_generated"] is True
    assert "quality_score" in plan


def test_score_penalizes_missing_recommendation():
    plan = {
        "version": "2.1",
        "slides": [{"headline": "Тест", "kind": "bullets", "bullets": ["а", "б"]}],
    }
    result = score_deck_plan(plan)
    assert result["score"] < 100


def test_draft_respects_max_slides():
    plan = draft_deck_plan(FakeReport(), mode="balanced", max_slides=2)
    assert len(plan["slides"]) <= 2
