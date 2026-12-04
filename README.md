# Financial Analyst Skill

[![ci](https://github.com/DenisZakharov2/financial-analyst-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/DenisZakharov2/financial-analyst-skill/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/DenisZakharov2/financial-analyst-skill)](https://github.com/DenisZakharov2/financial-analyst-skill/releases)
[![Python](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> **Финансовый аналитик для Hermes Agent** — локальный CLI-инструмент, который считает метрики по портфелю, воронке, финансам и рыночной статистике, и собирает отчёт с проверяемыми числами. Никакого SaaS, всё работает у вас на машине.

---

## Что это такое

**Financial Analyst Skill** — это автономный анализатор финансовых данных для банков, финтеха, страховщиков и НПФ. Вы даёте ему CSV, Excel, ODS, Parquet или Feather/Arrow IPC файлы с данными — он возвращает готовые отчёты (DOCX, PDF, XLSX, PPTX, HTML) и машиночитаемый `metrics.json` с трассировкой каждого числа.

**Главный принцип:** *числа считает код, выводы делает человек (или агент).* Никаких галлюцинаций — каждое значение в отчёте связано с формулой, исходными таблицами и колонками.

---

## Для чего нужен

| Задача | Как помогает |
|--------|--------------|
| **Быстрый аудит портфеля** | PAR 30/60/90, концентрация, миграция, vintage-кривые за минуты |
| **Юнит-экономика продукта** | CAC, ARPU, LTV, LTV/CAC, окупаемость — из сырых данных |
| **Регуляторная отчётность** | Формы 101/102 (ЦБ РФ), 135-ФЗ (НБКИ), Basel III Pillar 3 — один флагом |
| **A/B-тесты и эксперименты** | SRM, тест Уэлча/Манна-Уитни, CUPED, DiD — без ручного кода |
| **Сценарийный анализ** | What-if: рост ставок, падение конверсии, стресс-тесты — сравнение в одной таблице |
| **Интеграция в BI** | Parquet/CSV/JSONL + загрузка в ClickHouse, PostgreSQL, BigQuery |

---

## Что умеет (кратко)

- 📊 **Портфель:** объём, PAR, концентрация, миграционные матрицы, vintage
- 🔄 **Воронка:** конверсия, TAT (p50/p75/p90/p95), SLA, выживаемость
- 💰 **Финансы:** выручка, маржа, NIM, contribution
- 🎯 **Юнит-экономика:** CAC, ARPU, LTV (gross/net), LTV/CAC
- 🔮 **Прогноз:** линейный тренд / ETS / ARX / SARIMAX с автовыбором по бэктесту
- 📈 **Рыночная статистика:** сезонность, аномалии, корреляции, лаговые связи (Грейнджер)
- 🧪 **Эксперименты:** A/B с линеаризацией ratio-метрик, DiD, CUPED
- 🔍 **Факторный анализ:** PVM-декомпозиция, Шепли для PAR
- 👥 **Сегментация:** RFM + Risk, K-Means++
- ⚖️ **Кредитный риск:** PD/LGD/EAD, Expected Loss, RWA (Basel IRB)
- 🛡 **ПДн:** обнаружение и псевдонимизация (strict/redact/off)
- 📄 **Отчёты:** DOCX, PDF, XLSX, PPTX, RTF, HTML-дашборд (Plotly)
- 🏦 **Регуляторка:** КоФ 101/102, НБКИ 135-ФЗ, Basel III Pillar 3
- 🔌 **BI-экспорт:** Parquet, CSV, Feather, XLSX, JSONL → ClickHouse/PG/BigQuery
- ⚡ **Streaming:** memory-efficient для больших выгрузок (чанки, партиции, параллелизм)
- 🌐 **Streamlit UI:** веб-интерфейс без командной строки

---

## Быстрый старт (3 минуты)

```bash
# 1. Клонируем и ставим зависимости
git clone https://github.com/DenisZakharov2/financial-analyst-skill.git
cd financial-analyst-skill
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Запускаем на примере данных
python skills/financial-analyst/scripts/analyze.py \
  --data-dir skills/financial-analyst/assets/sample \
  --out ./reports \
  --strict
```

**Результат в `./reports`:**
- `financial_analyst_report.docx` / `.pdf` / `.xlsx` / `.pptx` / `.rtf` / `.html`
- `metrics.json` — все числа с формулами и допущениями
- `metrics.csv` — плоская таблица для Excel/BI

> **Альтернатива:** `pip install -e .` — появится команда `financial-analyst` с теми же флагами.
> Для ODS, Parquet и Feather/Arrow IPC: `pip install -e ".[extra-formats]"`.

---

## Кому подойдёт (целевая аудитория)

| Роль | Как использует |
|------|----------------|
| **Аналитик рисков / Кредитный аналитик** | Ежедневный расчёт PAR, миграции, PD/LGD, стресс-тестов |
| **Продуктовый аналитик в финтече** | Юнит-экономика, A/B-тесты, воронка, LTV/CAC |
| **CFO / Финансовый директор** | Быстрый P&L bridge, факторный анализ, сценарии |
| **Риск-менеджер в банке** | Регуляторные отчёты (101/102/135-ФЗ/Basel), контроль качества данных |
| **Data Scientist / ML-инженер** | Готовые признаки, метрики, чистый `metrics.json` для моделей |
| **Аудитор / Консультант** | Автономный запуск у клиента, никаких данных в облаке |

---

## Преимущества

✅ **Локально и приватно** — данные не уходят из периметра, никакого SaaS  
✅ **Проверяемость** — каждое число в отчёте имеет `explanation` с формулой, числителем/знаменателем, таблицами-источниками  
✅ **Российский контур из коробки** — страховщики (loss ratio, frequency/severity, резервы), НПФ (доходность, Шарп, tracking error, дрейф)  
✅ **Готовые отчёты для руководства** — DOCX/PDF/PPTX с графиками, таблицами и допущениями  
✅ **Агент-ориентированный API** — команда `query --json` возвращает строгую JSON Schema для ИИ-агентов  
✅ **Нет vendor lock-in** — открытый код, MIT, можно форкать и расширять плагинами  

---

## Ограничения (честно)

❌ **Не заменяет финансово-юридическую проверку** — это калькулятор, не юрист  
❌ **Прогноз — статистика, не причинность** — даже лучшие модели (ETS/ARX) экстраполируют прошлое  
❌ **Корреляция ≠ причинность** — лаговые связи Грейнджера показывают опережение, не причинно-следственную связь  
❌ **A/B-тест требует чистую рандомизацию** — клиент в двух группах = сломанный эксперимент (строгий режим остановит с кодом 2)  
❌ **Сезонность нужны ≥2 полных цикла** — на коротком ряду скилл честно скажет «недостаточно данных»  
❌ **Один каталог на запуск** — сравнение двух срезов через `--compare-dirs`  

---

## Документация

| Нужно | Файл |
|-------|------|
| 👤 **Для пользователей** (вы здесь) | `README.md` |
| 🔧 **Для разработчиков / интеграции** | [`TECHNICAL_README.md`](TECHNICAL_README.md) |
| 📐 Схемы таблиц и колонок | [`data-dictionary.md`](skills/financial-analyst/references/data-dictionary.md) |
| 📋 Контракты метрик | [`metric-contracts.md`](skills/financial-analyst/references/metric-contracts.md) |
| 🔌 API плагинов | [`plugins.md`](skills/financial-analyst/references/plugins.md) |
| ⚙️ Пример YAML-конфига | [`config.yaml.example`](config.yaml.example) |
| 🚀 Быстрый старт с примерами | [`examples/quickstart`](examples/quickstart) |

---

## Установка как скилла Hermes Agent

```bash
git clone https://github.com/DenisZakharov2/financial-analyst-skill.git ~/financial-analyst-skill
ln -s ~/financial-analyst-skill/skills/financial-analyst ~/.hermes/skills/financial-analyst
# Перезапустите сессию Hermes — скилл подхватится автоматически
```

---

## Лицензия

MIT. См. [LICENSE](LICENSE).

---

**Есть вопросы?** Открывайте [Issue](https://github.com/DenisZakharov2/financial-analyst-skill/issues) — отвечу.