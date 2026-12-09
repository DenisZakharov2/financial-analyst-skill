"""Тесты CLI и конфига плана презентации.

Проверяют:
- флаг --deck-plan есть в парсере
- CLI-значение попадает в конфиг пайплайна
- YAML-конфиг принимает presentation.deck_plan
"""

from __future__ import annotations

from finanalyst.cli import build_parser
from finanalyst.config import PipelineConfig, merge_configs


def test_cli_has_deck_plan_flag():
    parser = build_parser()
    args = parser.parse_args(["--data-dir", "./data", "--deck-plan", "deck.json"])
    assert str(args.deck_plan) == "deck.json"


def test_merge_configs_propagates_deck_plan():
    config = merge_configs(None, {"deck_plan": "deck.json"}, None)
    assert config.presentation["deck_plan"] == "deck.json"


def test_yaml_presentation_accepts_deck_plan(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("presentation:\n  mode: board\n  deck_plan: deck.json\n",
                    encoding="utf-8")
    config = PipelineConfig.from_file(path, strict=True)
    assert config.presentation["deck_plan"] == "deck.json"
