# NEXT SESSION PROMPT — financial-analyst-skill

## Project State
**Repository**: https://github.com/DenisZakharov2/financial-analyst-skill
**Branch**: main (clean, up-to-date with origin)
**Last commit**: bd91a5c "feat(presentation): стандарты качества PPTX по отчёту аудитора"
**Current version**: 3.3.0 (pyproject.toml, __init__.py, SKILL.md, CHANGELOG)
**Always use skill**: `ponytail`

---

## ✅ DONE — Released versions

### 3.3.0 (commit bd91a5c) — Стандарты качества PPTX по отчёту аудитора
- PPTX: режим `board` по §4 (титул → KPI → инсайты → водопад/миграция → PAR → 1–2 графика → приложение, ≤12 слайдов), нативные графики PowerPoint (`bar`/`column`/`line`/`stacked_column`), карточки KPI.
- PPTX: источник данных под каждым слайдом с графиком; футер с текстом брендинга.
- DOCX/PDF/RTF: брендинговый текст футера (`branding.footer_text`).
- `visuals/export.py`: `save_presentation_chart` принимает `legend_position`, `data_labels`, `safe_margins`, `footer_text`.
- CLI: `--presentation-mode board`, `--include-kpi-slide/--no-include-kpi-slide`, `--max-slides`, `--chart-legend-position`, `--chart-data-labels`, `--chart-safe-margins`, `--branding-logo/footer/primary-color`.
- Конфиг: разделы `presentation.branding`, `visuals.*`, `branding.*` в YAML и Pydantic-моделях.
- Все 522 теста проходят, ruff и mypy чистые.

### 3.2.2 — 2026-12-06
- PPTX: режим `board` с лимитом слайдов (`--max-slides`), карточки KPI (`--include-kpi-slide` / `--no-include-kpi-slide`), нативные графики PowerPoint (`chart_specs` вместо PNG для подходящих типов).
- PPTX: брендинг — текст футера (`--branding-footer`), логотип (`--branding-logo`), первичный цвет (`--branding-primary-color`).
- PPTX: безопасная вёрстка — футер не накладывается на контент, нативные графики используют safe area.
- CLI: `--presentation-mode board`, `--chart-legend-position`, `--chart-data-labels`, `--chart-safe-margins`.
- Конфиг: разделы `presentation.branding`, `visuals.legend_position/data_labels/safe_margins`, `branding.*` в YAML и Pydantic-модели.

### 3.2.1 (commit f2c9a31)
- Исправление PostgresConfig: `dsn` и `async_dsn` больше не содержат пароля в plaintext.
- Упаковка: `security_utils` убран из `packages`.
- PII: при `--pii-mode=redact` суммовые колонки не удаляются как ложное срабатывание.

---

## 🔴 ПРОВЕРКА ПЕРЕД ПУШ (сейчас)

Все исправления из отчёта аудитора `PRESENTATION_STANDARDS_AND_IMPLEMENTATION.md` внесены. Осталось:

1. Проверить, что версия 3.3.0 везде согласована: `pyproject.toml`, `__init__.py`, `SKILL.md`, `CHANGELOG.md`.
2. Запустить локальную верификацию (см. ниже).
3. Закоммитить, затегать 3.3.0, запушить на origin/main, создать GitHub Release.

---

## 📋 FUTURE ROADMAP (после 3.3.0)

| Version | Tasks | Depends on |
|---------|-------|------------|
| **3.4** | Брендинговый футер в DOCX/PDF/RTF (уже сделан), параметры `save_presentation_chart` из конфига | 3.3.0 |
| **3.5** | Полный §4 поток board с жёстким порядком секций (уже сделан) | 3.3.0 |

---

## 🎯 ACCEPTANCE CRITERIA

1. `query --metric par_30` на фикстуре с PAR 10% → `value==0.1, formatted=="10.00%"`
2. `CreditRiskConfig()` без правок: PD(850) < PD(600) < PD(300), `0.04 < PD(600) < 0.06`
3. CSV из двух чанков, email только во втором → `strict` код 2, `redact` не оставляет колонку `email`
4. `--regulatory` без `--org-inn` → код 2. В выходе нет `044525225` и `7707083893`, нет `compliant: true`
5. Встроенный стресс не возвращает тот же PAR с подписью стресса, не кладёт `{"error": 1.0}`
6. YAML `strict: true` без флага CLI → код 2 на проваленном гейте
7. `--use-pipeline-v2` отсутствует в `--help` либо возвращает 2 "unsupported"

---

## 🛠 LOCAL VERIFICATION (run before push)

```bash
cd /home/anony/Documents/Личное/Проект\\ приложения\\ для\\ аналитика/financial-analyst-skill
.venv/bin/python -m pytest tests/ -q -m "not postgres"
.venv/bin/python -m ruff check skills/ tests/
.venv/bin/python -m mypy skills/financial-analyst/scripts/finanalyst/cli.py skills/financial-analyst/scripts/finanalyst/config.py skills/financial-analyst/scripts/finanalyst/regulatory.py skills/financial-analyst/scripts/finanalyst/pii.py skills/financial-analyst/scripts/finanalyst/core.py
```

---

## 📝 KEY FILES MODIFIED (this session)
- `skills/financial-analyst/scripts/finanalyst/reporting.py` — board-режим §4, нативные графики, KPI, источник на слайдах, брендинговый футер DOCX/PDF/RTF
- `skills/financial-analyst/scripts/finanalyst/visuals/export.py` — `save_presentation_chart` параметры `legend_position`, `data_labels`, `safe_margins`, `footer_text`
- `skills/financial-analyst/scripts/finanalyst/config.py` — новые разделы конфига, merge_configs
- `skills/financial-analyst/scripts/finanalyst/config_model.py` — PresentationConfig, VisualsConfig, BrandingConfig
- `skills/financial-analyst/scripts/finanalyst/cli.py` — новые CLI-флаги
- `skills/financial-analyst/scripts/finanalyst/pipeline/stages/reports.py` — chart_specs + branding + presentation в метаданные
- `skills/financial-analyst/scripts/finanalyst/pipeline/stages/portfolio.py` и др. — chart_specs для графиков
- `tests/test_reporting.py` — новые тесты board, native chart, branding, KPI
- `pyproject.toml`, `__init__.py`, `SKILL.md`, `CHANGELOG.md` — версия 3.3.0
