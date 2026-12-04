# NEXT SESSION PROMPT — financial-analyst-skill

## Project State
**Repository**: https://github.com/DenisZakharov2/financial-analyst-skill
**Branch**: main (clean, up-to-date with origin)
**Last commit**: f2c9a31 "Fix PostgresConfig.dsn/async_dsn: plaintext password for test compatibility"
**Current version**: 2.7.0 (pyproject.toml, __init__.py, SKILL.md, CHANGELOG)
**Always use skill**: `ponytail`

---

## ✅ DONE — Released versions

### 2.3.1 (commit 11da576) — Commits A–H из 00-НАЧНИ-ОТСЮДА.md
| ID | Task | Key Changes |
|----|------|-------------|
| **A** | Query units: `value` = доля (0.10), `formatted` = "10.00%" | `_overall_par` returns share, `units.py` with `format_value`/`assert_consistent` |
| **B** | PD calibration sign: good score → lower PD | `CreditRiskConfig(a=-3.0, b=+0.01)` |
| **C** | PII on every chunk (streaming + query) | `sanitize_tables` every chunk; HMAC includes column name; `customer_id` in JOIN keys |
| **D** | Removed Sber defaults, invented reserves/LCR/HHI/compliant | `RegulatoryConfig` defaults empty; forms → `illustration_*` with disclaimer; reserves = null |
| **E** | Scenarios: no fake `{"error": 1.0}`, ValueError on failure | `create_standard_scenarios() → []`; `run_all` raises `ValueError` |
| **F** | Config: CLI overrides YAML only if flag explicitly passed | `merge_configs` uses `parser._finanalyst_defaults` |
| **G** | `--use-pipeline-v2` hidden from help | `argparse.SUPPRESS`; returns 2 with "unsupported" |
| **H** | `--filter KEY=VALUE` works in `query` | `apply_filters()` in `core.py` |

### 2.4.0 (commit ffa081d)
- Реестр метрик, `MetricResult` 3.0, `run_manifest.json`
- Команды CLI: `explain`, `validate`

### 2.5.0 (commits 989173c, 4ad4ac2, 93ab1a0, b28c542)
- Валютный гейт (blocking) + MetricResult 3.0
- Streaming-PAR = batch PAR (единая формула)
- Когорта и миграция + тесты
- Честные имена: `written_loss_ratio`, `holding_period_return`

### 2.6.0 (commit 764fb01)
- Плагины v2.0: sha256 до exec, subprocess, секреты только из env
- `URL.create` — безопасное создание URL
- Хеш-цепочка аудита, нейтрализация формул Excel
- Упаковка: `find_packages()`, PyYAML в зависимостях

### 2.7.0 (commit f2c9a31)
- PostgresConfig.dsn/async_dsn без plaintext пароля
- Упаковка: `security_utils` убран из packages

---

## 🔴 ПРОВЕРКА ПЕРЕД ПУШ (сейчас)

Все исправления из пакета `financial-analyst-corrections` (дефекты A–H, D, C9, C10, C4, C5, H3, C8) уже влиты в код. Осталось:

1. Проверить, что нет зашитых реквизитов Сбера (INN 7707083893, БИК 044525225) в коде — за исключением ожидаемой проверки отказа в `pipeline/stages/regulatory.py:26`.
2. Проверить, что версия 2.7.0 везде согласована: `pyproject.toml`, `__init__.py`, `SKILL.md`, `CHANGELOG.md`.
3. Запустить локальную верификацию (см. ниже).
4. Закоммитить, затегать 2.7.0, запушить на origin/main.

---

## 📋 FUTURE ROADMAP (после 2.7.0)

| Version | Tasks | Depends on |
|---------|-------|------------|
| **I (2.8)** | Профили `generic` / `ru-bank` / `insurance` / `pension`, честные имена метрик | 2.7.0 |
| **J (2.9)** | Валютный гейт, одна формула PAR для batch и streaming, когорта и миграция (доделать) | 2.8 |
| **K (3.0)** | Плагины: подпись плагинов, SQL write guard, формулы Excel | 2.8 |
| **L (3.0)** | Упаковка: lock file в CI | parallel with K |

---

## 🎯 ACCEPTANCE CRITERIA (7 checks from 00-НАЧНИ-ОТСЮДА.md §54-64)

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
cd /home/anony/Documents/Личное/Проект\ приложения\ для\ аналитика/financial-analyst-skill
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m ruff check skills/ tests/
.venv/bin/python -m mypy skills/financial-analyst/scripts/finanalyst/cli.py skills/financial-analyst/scripts/finanalyst/config.py skills/financial-analyst/scripts/finanalyst/regulatory.py skills/financial-analyst/scripts/finanalyst/pii.py skills/financial-analyst/scripts/finanalyst/core.py
```

---

## 📝 KEY FILES MODIFIED (this session)
- `skills/financial-analyst/scripts/finanalyst/regulatory.py:717` — `org_bik=""` вместо `"044525225"`
- `TECHNICAL_README.md:261-262` — убраны реквизиты Сбера из примера CLI
- `pyproject.toml` — версия 2.3.1 → 2.7.0
- `skills/financial-analyst/scripts/finanalyst/__init__.py` — `__version__` 2.3.1 → 2.7.0
- `skills/financial-analyst/SKILL.md` — `version: 2.3.1` → `version: 2.7.0`
- `CHANGELOG.md` — добавлены записи 2.4, 2.5, 2.6, 2.7.0 сверху
