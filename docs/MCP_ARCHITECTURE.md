# Архитектура MCP-сервера `financial-analyst-mcp` (v3.5.0)

## Зачем нужен MCP-сервер

При работе через CLI (`subprocess`) AI-агент на каждый запрос `query --metric ...` заново запускает интерпретатор Python, импортирует `pandas`/`numpy` и перечитывает CSV/Excel-файлы с диска. Нативный сервер **Model Context Protocol (MCP)** (`finanalyst/mcp_server.py`) решает эту проблему:

1. **Единый долгоживущий процесс (stdio):** нулевые накладные расходы на повторный импорт библиотек.
2. **LRU-кеширование датасетов (`_DATASET_CACHE`):** таблицы кешируются по ключу `(resolved_data_dir, directory_fingerprint, pii_mode)`, где `directory_fingerprint` строится по `(filename, size, mtime_ns)`. При изменении любого файла в каталоге кеш автоматически инвалидируется.
3. **Типизированные JSON-инструменты:** агент получает строгую схему параметров и структурированные коды ошибок (`DATA_DIR_NOT_FOUND`, `PII_DETECTED`, `UNKNOWN_METRIC`).

## Доступные MCP-инструменты

| Инструмент | Параметры | Описание |
|---|---|---|
| `tool_inspect_dataset` | `data_dir: str`, `sample_rows: int = 500` | Профилирование таблиц, колонок, типов, валют, ПДн-флагов и списка рекомендуемых CLI-флагов |
| `tool_explain_metric` | `metric: str` (или `"__list__"`) | Контракт метрики: формула, зерно, числитель/знаменатель, краевые случаи (поддерживает алиасы `par30`/`par_30`) |
| `tool_query_metric` | `metric: str`, `data_dir: str`, `filters: list[str] \| None`, `pii_mode: str = "strict"` | Мгновенный расчёт одной метрики с фильтрами и кешированием таблиц |
| `tool_run_analysis` | `data_dir: str`, `out_dir: str`, `formats: str = "html,xlsx"`, `strict: bool = True`, `pii_mode: str = "strict"`, `extra_flags: list[str] \| None` | Запуск полного пайплайна и возврат `headline`, `insights`, `warnings` и списка артефактов |
| `tool_score_deck_plan` | `plan_path: str` | Валидация и оценка качества JSON-плана презентации (`deck-plan.json`) |

## Установка и подключение

```bash
pip install -e ".[mcp]"
```

### Конфигурация для Claude Desktop / Cursor / Gemini CLI (`mcpServers`)

```json
{
  "mcpServers": {
    "financial-analyst": {
      "command": "financial-analyst-mcp",
      "env": {
        "PYTHONDONTWRITEBYTECODE": "1",
        "FINANALYST_PII_KEY": "your-32-char-secret-key-if-using-redact"
      }
    }
  }
}
```

## Граница безопасности

- По умолчанию `pii_mode="strict"` блокирует чтение таблиц с открытыми ПДн до явного переключения на `redact` с ключом `FINANALYST_PII_KEY` из окружения.
- Сервер работает полностью локально по `stdio` и не требует сетевого доступа.
- Кеш ограничен 8 последними датасетами (`_MAX_CACHE_ENTRIES = 8`) во избежание неограниченного роста памяти.
