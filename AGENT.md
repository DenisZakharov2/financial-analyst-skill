# Financial Analyst Skill — Agent Integration Guide

This document describes how AI coding agents (Claude, Cursor, Aider, Continue, Cody, etc.) can use the **Financial Analyst Skill** programmatically.

## Quick Start

```bash
# Install
pip install -e .

# Run analysis on CSV/Excel/ODS/Parquet/Feather data
financial-analyst --data-dir ./data --out ./reports --strict

# Fast dataset profiling before running full pipeline (for agents)
financial-analyst inspect --data-dir ./data --json

# Query a single metric (accepts both par_30 and par30)
financial-analyst query --metric par_30 --data-dir ./data --json

# Run as a native MCP server (requires: pip install '.[mcp]')
financial-analyst-mcp
```

## CLI Commands

### Full Analysis Pipeline
```bash
financial-analyst [OPTIONS]

Options:
  --config PATH              YAML config file (CLI flags override)
  --source {files,postgres}  Data source (default: files)
  --data-dir PATH            Directory with table files (required for files)
  --out PATH                 Output directory (default: ./reports)
  --format LIST              Report formats: docx,pdf,xlsx,pptx,rtf,html
  --pptx-template PATH       Custom .pptx template (theme, layouts, slide size)
  --presentation-mode MODE   PPTX density: executive | keynote | balanced
  --chart-formats LIST       Chart formats: png,svg (default: both)
  --strict                   Exit code 2 on quality gate failure
  --json-errors              Emit structured JSON error payloads to stderr
  --pii-mode {strict,redact,off}  PII handling (default: strict)
  --forecast-model {legacy,auto,linear,ets,arx,sarimax}
  --ab-test                  Run A/B test evaluation
  --segment                  RFM+Risk segmentation
  --cohort                   Cohort analysis
  --credit-risk              PD/LGD/EAD, Basel IRB
  --insurance                Insurance metrics (Loss Ratio, Combined Ratio)
  --pension                  NPF metrics (Return, Sharpe, Tracking Error)
  --regulatory               Regulatory reports (CoF, NBKI, Basel Pillar 3)
  --bi-export                Export metrics for BI (Parquet, CSV, JSONL)
  --streaming                Memory-efficient mode for large datasets
```

### Query Single Metric (Agent-Friendly)
```bash
financial-analyst query --metric METRIC_NAME --data-dir PATH [--filter KEY=VALUE] [--json]

Supported metrics:
  par_30, par_60, par_90     Portfolio at Risk ratios
  nim                        Net Interest Margin
  cac, arpu, ltv_gross, ltv_cac  Unit economics
  loss_ratio, frequency, severity  Insurance metrics
  pension_return, tracking_error, allocation_drift  NPF metrics
```

**JSON Output Schema** (stable, versioned):
```json
{
  "metric": "par_30",
  "value": 0.092,
  "raw_value": 0.092,
  "formatted": "9.20%",
  "unit": "ratio",
  "status": "ok",
  "explanation": {
    "formula": "sum(balance where dpd >= 30) / sum(balance)",
    "numerator": 156120.5,
    "denominator": 16969410.19,
    "filters": ["dpd >= 30"],
    "source_tables": ["portfolio"],
    "source_columns": ["balance", "dpd"],
    "grain": "snapshot",
    "contract": "references/metric-contracts.md#par-30"
  },
  "warnings": [],
  "chart_path": null
}
```

## Exit Codes
| Code | Meaning | Action |
|------|---------|--------|
| 0 | Success | Read `metrics.json`, check `warnings` |
| 2 | Data/config/input error | Fix input, don't retry blindly |
| 1 | Unexpected error (bug) | Show full traceback |

## Output Artifacts
- `metrics.json` — structured metrics with `explanation` blocks, `schema_version`
- `metrics.csv` — flat table for verification
- `charts/*.png`, `charts/*.svg` — presentation-ready charts (300 DPI)
- `financial_analyst_report.{docx,pdf,xlsx,pptx,rtf,html}` — formatted reports
- `audit.jsonl` — run trace (run_id, stage_start/stage_end, tables_loaded)
- `bi_export/` — Parquet/CSV/JSONL for BI tools (if `--bi-export`)

## Input Data Schema
Required tables (CSV/Excel/ODS/Parquet/Feather):
- `portfolio` — accounts with `balance`, `dpd`, `product_type`, `client_id`
- `clients` — client attributes
- `products` — product catalog
- `sales` / `funnel_events` — funnel stages with `application_id`, `stage`, `event_date`
- `transactions` — financial transactions
- `finance` — P&L data
- `macro_*` — market statistics (optional)

Optional tables for extensions:
- `insurance_policies`, `insurance_claims` — for `--insurance`
- `pension_portfolio` — for `--pension`

## Configuration
YAML config (`config.yaml.example`):
```yaml
source: files
data_dir: ./data
out_dir: ./reports
pii_mode: strict
strict: false
forecast_horizon: 4
forecast_model: auto
output_formats: [docx, pdf, xlsx, pptx, html]
chart_formats: [png, svg]
visuals:
  theme: banking_light
  dpi: 300
  palette: banking
modules:
  credit_risk: false
  insurance: false
  pension: false
```

CLI flags override YAML; env vars (`PGHOST`, `FINANALYST_PII_KEY`, etc.) have lowest priority.

## Agent Usage Patterns

### 1. One-shot metric query
```python
import subprocess, json

result = subprocess.run([
    "financial-analyst", "query",
    "--metric", "par_30",
    "--data-dir", "./data",
    "--json"
], capture_output=True, text=True)

metric = json.loads(result.stdout)
print(f"PAR 30: {metric['formatted']}")  # "9.20%"
print(f"Formula: {metric['explanation']['formula']}")
```

### 2. Full analysis with structured output
```python
import subprocess
import json
from pathlib import Path

out_dir = Path("./reports")
subprocess.run([
    "financial-analyst",
    "--data-dir", "./data",
    "--out", str(out_dir),
    "--strict",
    "--format", "docx,pdf,xlsx,html",
    "--chart-formats", "png,svg"
], check=True)

# Read structured metrics
metrics = json.loads((out_dir / "metrics.json").read_text())
for section_name, section in metrics.get("sections", {}).items():
    print(f"Section: {section_name}")
```

### 3. Filtered query
```bash
financial-analyst query --metric par_30 \
  --data-dir ./data \
  --filter "product_type=consumer" \
  --filter "region=moscow" \
  --json
```

### Презентация / отчёт
Если пользователь просит PPTX, PDF или DOCX и не указал стиль:
1. Задай вопросы из `references/presentation-questionnaire.md` (≤10).
2. Выбери mode и template (если применимо).
3. Запусти генерацию в нужном формате с соответствующими параметрами.
4. Проверь, что результат соответствует `references/presentation-quality.md`.

```bash
financial-analyst --data-dir ./data --out ./reports --format pptx \
  --presentation-mode executive --pptx-template ./brand.pptx
```

## Error Handling
- Always check exit code
- On code 2: read stderr for actionable error message
- On code 1: capture full traceback for bug report
- `metrics.json` always contains `warnings` array — check it

## Versioning
- `metrics.json` includes `"schema_version": "2.3.0"`
- `"compatible_with": ["2.0", "2.1", "2.2"]` (planned)
- CLI interface is stable — new flags only added, never removed

## Requirements
- Python 3.10+
- Dependencies: `pandas`, `numpy`, `scipy`, `matplotlib`, `plotly`, `openpyxl`, `python-docx`, `python-pptx`, `reportlab`
- Optional: `sqlalchemy>=2.0`, `psycopg>=3.1` for PostgreSQL
- No network required (offline-first)

## License
MIT — Denis Zakharov (@DenisZakharov2), Hermes Agent