"""Графики matplotlib и интерактивный HTML-дашборд (Plotly, офлайн)."""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # без дисплея
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ..metrics import robust_z
from .export import save_presentation_chart
from .themes import THEMES
from .themes import get_palette as get_theme_palette


def get_visuals_config(p) -> dict:
    """Получить конфиг визуализации из пайплайна с дефолтами."""
    visuals: dict[str, Any] = {}
    if hasattr(p, "config") and p.config is not None:
        if hasattr(p.config, "visuals"):
            visuals = p.config.visuals or {}
        elif isinstance(p.config, dict):
            visuals = p.config.get("visuals", {})
    if not visuals and hasattr(p, "args"):
        # fallback to defaults
        visuals = {
            "theme": "banking_light",
            "dpi": 300,
            "font_family": "DejaVu Sans",
            "palette": "banking",
            "language": "ru",
            "show_source": True,
            "show_watermark": False,
            "chart_width_inches": 10,
            "chart_height_inches": 6,
        }
    return visuals


def apply_visuals_config(p=None) -> None:
    """Применить настройки визуализации из конфига к matplotlib.

    Args:
        p: Pipeline object (optional). Если не передан, используются дефолты.
    """
    if p is not None:
        visuals = get_visuals_config(p)
    else:
        visuals = {
            "theme": "banking_light",
            "dpi": 300,
            "font_family": "DejaVu Sans",
            "palette": "banking",
            "language": "ru",
            "show_source": True,
            "show_watermark": False,
            "chart_width_inches": 10,
            "chart_height_inches": 6,
        }
    theme_name = visuals.get("theme", "banking_light")
    dpi = visuals.get("dpi", 300)
    font_family = visuals.get("font_family", "DejaVu Sans")
    palette_name = visuals.get("palette", "banking")

    theme = THEMES.get(theme_name, THEMES["banking_light"])
    get_theme_palette(palette_name)

    plt.rcParams.update({
        "font.family": font_family,
        "font.size": 10,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "axes.edgecolor": theme.get("axes.edgecolor", PALETTE["grid"]),
        "axes.labelcolor": theme.get("axes.labelcolor", PALETTE["slate"]),
        "axes.titlecolor": theme.get("axes.titlecolor", PALETTE["navy"]),
        "xtick.color": theme.get("xtick.color", PALETTE["muted"]),
        "ytick.color": theme.get("ytick.color", PALETTE["muted"]),
        "grid.color": theme.get("grid.color", PALETTE["grid"]),
        "grid.alpha": theme.get("grid.alpha", 0.7),
        "figure.facecolor": theme.get("figure.facecolor", PALETTE["white"]),
        "savefig.facecolor": theme.get("figure.facecolor", PALETTE["white"]),
        "savefig.dpi": dpi,
    })


# Backward compatibility alias
setup_matplotlib = apply_visuals_config


def records(frame: pd.DataFrame | None) -> list[dict]:
    """Convert DataFrame to list of dicts for JSON serialization."""
    if frame is None or frame.empty:
        return []
    return frame.to_dict("records")


def _generated_label(meta: dict | None) -> str:
    """Единая дата формирования: из ``meta["generated_at"]``, иначе текущее время.

    DOCX/PDF/RTF берут дату из того же ``meta``, поэтому HTML-дашборд обязан
    делать так же — иначе внутри одного прогона разъезжаются минуты, если
    генерация пересекает границу минуты.
    """
    import datetime as dt

    generated_at = (meta or {}).get("generated_at")
    if generated_at:
        try:
            return dt.datetime.fromisoformat(str(generated_at).replace("Z", "+00:00")).strftime("%d.%m.%Y %H:%M")
        except (ValueError, AttributeError):
            pass
    return dt.datetime.now().strftime("%d.%m.%Y %H:%M")


PALETTE = {
    "navy": "#1f2937",
    "slate": "#374151",
    "grid": "#e5e7eb",
    "positive": "#10b981",
    "negative": "#ef4444",
    "warning": "#f59e0b",
    "neutral": "#3b82f6",
    "white": "#ffffff",
    "muted": "#6b7280",
}

SERIES_COLORS = ["#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#ef4444",
                 "#0891b2", "#65a30d", "#db2777"]

CHART_TITLES = {
    "portfolio": "Структура портфеля по типам продуктов",
    "funnel": "Воронка: доля дошедших до этапа",
    "macro": "Динамика показателя",
    "anomalies": "Аномалии показателя",
    "forecast": "Прогноз: базовый сценарий и границы",
    "correlation": "Корреляционная матрица",
}


def _empty(path: Path) -> None:
    if path.exists():
        path.unlink()


@contextmanager
def managed_figure(*args, **kwargs):
    """Создать фигуру matplotlib и гарантированно закрыть её.

    Без `finally` фигура оставалась в менеджере matplotlib, если построение
    прерывалось исключением: при пакетной генерации это давало утечку памяти
    и предупреждение «More than 20 figures have been opened».
    """
    fig, ax = plt.subplots(*args, **kwargs)
    try:
        yield fig, ax
    finally:
        plt.close(fig)


def chart_portfolio(rows: pd.DataFrame, path: Path, chart_formats: list[str] | None = None) -> Path | None:
    if rows is None or rows.empty or "total_balance" not in rows:
        _empty(path)
        return None
    data = rows.dropna(subset=["total_balance"]).sort_values("total_balance")
    if data.empty or not data["total_balance"].abs().sum():
        _empty(path)
        return None

    with managed_figure(figsize=(9, 4.5)) as (fig, ax):
        ax.barh(data["product_type"], data["total_balance"] / 1e6, color=PALETTE["neutral"], height=0.6)
        for y, value in enumerate(data["total_balance"] / 1e6):
            ax.text(value, y, f" {value:,.1f}", va="center", fontsize=9, color=PALETTE["slate"])
        ax.set_xlabel("Остаток, млн руб.")
        ax.set_title(CHART_TITLES["portfolio"])
        ax.grid(axis="x")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    # Use save_presentation_chart for multi-format export (PNG + SVG)
    save_presentation_chart(
        fig,
        path.with_suffix(""),  # path without extension
        title=CHART_TITLES["portfolio"],
        source="portfolio",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_funnel(rows: pd.DataFrame, path: Path, chart_formats: list[str] | None = None) -> Path | None:
    if rows is None or rows.empty:
        _empty(path)
        return None
    with managed_figure(figsize=(9, 4.5)) as (fig, ax):
        share = rows["from_start_pct"].astype(float)
        ax.bar(rows["stage"], share, color=PALETTE["neutral"], width=0.6)
        for x, value in enumerate(share):
            if not np.isnan(value):
                ax.text(x, value + 1.5, f"{value:.1f}%", ha="center", fontsize=9, color=PALETTE["slate"])
        ax.set_ylim(0, max(105, float(np.nanmax(share)) + 10))
        ax.set_ylabel("% от числа лидов")
        ax.set_title(CHART_TITLES["funnel"])
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        # Workaround for matplotlib tight_layout recursion bug in Python 3.14
        try:
            fig.tight_layout()
        except RecursionError:
            pass

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["funnel"],
        source="funnel",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_series(df: pd.DataFrame, value_col: str, period_col: str, path: Path,
                 title: str = CHART_TITLES["macro"], label: str = "",
                 chart_formats: list[str] | None = None) -> Path | None:
    if df is None or df.empty or value_col not in df:
        _empty(path)
        return None
    data = df.dropna(subset=[period_col, value_col])
    if data.empty:
        _empty(path)
        return None

    with managed_figure(figsize=(10, 4.5)) as (fig, ax):
        ax.plot(data[period_col], data[value_col], color=PALETTE["neutral"],
                linewidth=2.5, marker="o", markersize=6, label=label or None)
        if len(data) >= 6:
            window = max(3, min(12, len(data) // 4))
            ax.plot(data[period_col], data[value_col].rolling(window, min_periods=1).mean(),
                    color=PALETTE["warning"], linewidth=2.0, linestyle="--",
                    label=f"Скользящее среднее, {window} п.")
        ax.set_title(f"{title}{(' — ' + label) if label else ''}")
        ax.set_ylabel("Значение")
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        if label or len(data) >= 6:
            ax.legend(frameon=False, fontsize=9)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=title,
        subtitle=label or None,
        source="macro",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_anomalies(anomalies: pd.DataFrame, path: Path, label: str = "",
                    chart_formats: list[str] | None = None) -> Path | None:
    if anomalies is None or anomalies.empty or "_z" not in anomalies:
        _empty(path)
        return None
    data = anomalies.sort_values("_z")
    col = data["period_start"]
    if hasattr(col.dtype, 'kind') and col.dtype.kind == 'M':  # datetime64
        labels = [v.strftime("%Y-%m-%d") if hasattr(v, 'strftime') else str(v)[:10] for v in col]
    else:
        labels = col.astype(str).tolist()
    with managed_figure(figsize=(10, 4.5)) as (fig, ax):
        colors = [PALETTE["negative"] if value > 0 else PALETTE["positive"] for value in data["_z"]]
        ax.barh(labels, data["_z"], color=colors, height=0.6)
        ax.axvline(3, color=PALETTE["negative"], linestyle="--", linewidth=1)
        ax.axvline(-3, color=PALETTE["negative"], linestyle="--", linewidth=1)
        ax.set_xlabel("Робастный Z-score")
        ax.set_title(f"{CHART_TITLES['anomalies']}{(' — ' + label) if label else ''}")
        ax.grid(axis="x")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["anomalies"],
        subtitle=label or None,
        source="macro",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_forecast(forecast: dict, path: Path, chart_formats: list[str] | None = None) -> Path | None:
    if not forecast or not forecast.get("available"):
        _empty(path)
        return None
    periods = forecast["periods"]
    scenarios = forecast["scenarios"]
    with managed_figure(figsize=(10, 4.5)) as (fig, ax):
        base = scenarios.get("базовый", [])
        ax.plot(periods, base, color=PALETTE["neutral"], linewidth=2.4, marker="o", label="Базовый")
        if "оптимистичный" in scenarios:
            ax.plot(periods, scenarios["оптимистичный"], color=PALETTE["positive"],
                    linewidth=1.4, linestyle="--", label="Оптимистичный")
        if "пессимистичный" in scenarios:
            ax.plot(periods, scenarios["пессимистичный"], color=PALETTE["negative"],
                    linewidth=1.4, linestyle="--", label="Пессимистичный")
        ax.fill_between(range(len(periods)), scenarios.get("пессимистичный", base),
                        scenarios.get("оптимистичный", base), color=PALETTE["neutral"], alpha=0.08)
        ax.set_title(CHART_TITLES["forecast"])
        ax.set_ylabel("Прогнозное значение")
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=9)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["forecast"],
        source="forecast",
        formats=chart_formats or ["png", "svg"],
    )
    return path


def chart_correlation(corr: pd.DataFrame, path: Path, chart_formats: list[str] | None = None) -> Path | None:
    if corr is None or corr.empty or len(corr) < 2:
        _empty(path)
        return None
    with managed_figure(figsize=(8, 6.5)) as (fig, ax):
        image = ax.imshow(corr.values, cmap="RdYlBu_r", vmin=-1, vmax=1, aspect="auto")
        fig.colorbar(image, ax=ax, label="Коэффициент корреляции")
        ax.set_xticks(range(len(corr.columns)), corr.columns, rotation=45, ha="right", fontsize=9)
        ax.set_yticks(range(len(corr.index)), corr.index, fontsize=9)
        for i in range(len(corr.index)):
            for j in range(len(corr.columns)):
                value = corr.iloc[i, j]
                if pd.notna(value):
                    ax.text(j, i, f"{value:.2f}", ha="center", va="center", fontsize=8,
                            color="white" if abs(value) > 0.5 else "black")
        ax.set_title(CHART_TITLES["correlation"])
        # Workaround for matplotlib tight_layout recursion bug in Python 3.14
        try:
            fig.tight_layout()
        except RecursionError:
            pass

    save_presentation_chart(
        fig,
        path.with_suffix(""),
        title=CHART_TITLES["correlation"],
        source="macro",
        formats=chart_formats or ["png", "svg"],
    )
    return path


# --------------------------------------------------------------------------
# Дашборд
# --------------------------------------------------------------------------

DASHBOARD_TEMPLATE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<script>__PLOTLY__</script>
<style>
  :root { --navy:#1f2937; --slate:#374151; --muted:#6b7280; --line:#e5e7eb;
          --bg:#f8f9fa; --card:#ffffff; --accent:#3b82f6; }
  * { box-sizing: border-box; }
  body { margin:0; padding:24px; background:var(--bg); color:var(--navy);
         font-family:"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
  .wrap { max-width:1400px; margin:0 auto; }
  h1 { font-size:26px; margin:0 0 6px; }
  .meta { color:var(--muted); font-size:13px; margin-bottom:20px; }
  .filters { display:flex; flex-wrap:wrap; gap:16px; align-items:end;
             background:var(--card); border:1px solid var(--line); border-radius:10px;
             padding:16px; margin-bottom:20px; }
  .field { display:flex; flex-direction:column; gap:6px; min-width:220px; }
  .field label { font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
  select, input[type=range] { font:inherit; padding:8px 10px; border:1px solid var(--line);
             border-radius:8px; background:#fff; color:var(--navy); }
  input[type=range] { padding:0; accent-color:var(--accent); }
  .hint { font-size:12px; color:var(--muted); }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:20px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px;
          padding:16px; }
  .card h2 { font-size:16px; margin:0 0 12px; color:var(--slate); }
  .full { grid-column:1 / -1; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th { text-align:left; background:#f3f4f6; color:var(--slate); font-weight:600;
       padding:10px; border-bottom:1px solid var(--line); }
  td { padding:9px 10px; border-bottom:1px solid var(--line); }
  td.num { text-align:right; font-variant-numeric:tabular-nums; }
  tr:hover td { background:#f9fafb; }
  #loading { position:fixed; inset:0; background:rgba(255,255,255,.92); display:flex;
             align-items:center; justify-content:center; z-index:10; font-size:14px; color:var(--muted); }
  .spinner { width:32px; height:32px; border:3px solid var(--line); border-top-color:var(--accent);
             border-radius:50%; animation:spin .8s linear infinite; margin-right:12px; }
  @keyframes spin { to { transform:rotate(360deg); } }
  @media (max-width:1024px) { .grid { grid-template-columns:1fr; } body { padding:14px; } }
  @media (max-width:640px) { h1 { font-size:20px; } .field { min-width:100%; } }
</style>
</head>
<body>
<div id="loading"><div class="spinner"></div>Строим графики…</div>
<div class="wrap">
  <h1>__TITLE__</h1>
  <div class="meta">Показатель: <b>__INDICATOR__</b> · период: <span id="period-range"></span> · сформировано __GENERATED__</div>

  <div class="filters">
    <div class="field">
      <label for="industry">Отрасль</label>
      <select id="industry"></select>
    </div>
    <div class="field">
      <label for="window">Окно наблюдения: <span id="window-value"></span> периодов</label>
      <input type="range" id="window" min="3" step="1">
    </div>
    <div class="hint">График ниже перестраивается по выбранной отрасли и окну.</div>
  </div>

  <div class="grid">
    <div class="card full"><h2>Динамика показателя</h2><div id="chart-dynamics"></div></div>
    <div class="card"><h2>Z-score по выбранной отрасли</h2><div id="chart-zscore"></div></div>
    <div class="card"><h2>Сводка по отраслям</h2><div id="summary"></div></div>
  </div>
</div>
<script>
const DATA = __DATA__;

function fmt(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString("ru-RU", {maximumFractionDigits: 2});
}

function init() {
  const select = document.getElementById("industry");
  const slider = document.getElementById("window");
  const chartId = "chart-dynamics";
  const maxWindow = DATA.periods.length;
  if (!maxWindow || !DATA.industries.length) {
    document.getElementById("loading").textContent = "Нет данных для отображения";
    return;
  }

  DATA.industries.forEach(name => {
    const option = document.createElement("option");
    option.value = name; option.textContent = name;
    select.appendChild(option);
  });

  const startWindow = Math.min(24, maxWindow);
  slider.min = Math.min(3, maxWindow);
  slider.max = maxWindow;
  slider.value = startWindow;
  document.getElementById("window-value").textContent = startWindow;
  document.getElementById("period-range").textContent =
    DATA.periods[0] + " — " + DATA.periods[DATA.periods.length - 1];

  function xRange() {
    const size = Number(slider.value);
    const start = Math.max(0, DATA.periods.length - size);
    return [DATA.periods[start], DATA.periods[DATA.periods.length - 1]];
  }

  const traces = DATA.industries.map((name, index) => ({
    x: DATA.periods,
    y: DATA.series[name],
    type: "scatter",
    mode: "lines+markers",
    name: name,
    visible: index === 0,
    line: {width: 2.5},
    marker: {size: 6},
    hovertemplate: "%{x}<br>" + name + ": %{y:.2f}<extra></extra>"
  }));

  const layout = {
    margin: {l: 50, r: 20, t: 10, b: 70},
    height: 460,
    hovermode: "x unified",
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: {family: "Segoe UI, Roboto, Arial, sans-serif", size: 12, color: "#374151"},
    xaxis: {range: xRange(), gridcolor: "#eef1f4"},
    yaxis: {gridcolor: "#eef1f4", zerolinecolor: "#d1d5db"},
    legend: {orientation: "h", y: -0.25}
  };

  const graphDiv = document.getElementById(chartId);
  Plotly.newPlot(chartId, traces, layout, {displayModeBar: false, responsive: true})
    .then(() => graphDiv.on("plotly_restyle", syncFromLegend));

  function applyWindow() {
    const size = Number(slider.value);
    document.getElementById("window-value").textContent = size;
    Plotly.relayout(chartId, {"xaxis.range": xRange()});
  }
  slider.addEventListener("input", applyWindow);

  // Легенда и список отраслей не должны расходиться: если после клика по легенде
  // видимой осталась одна серия, переключаем фильтр и Z-score на неё.
  function syncFromLegend() {
    const graph = document.getElementById(chartId);
    const visible = (graph.data || [])
      .map((trace, index) => (trace.visible === true ? index : -1))
      .filter(index => index >= 0);
    if (visible.length !== 1) return;
    const name = DATA.industries[visible[0]];
    if (!name || name === select.value) return;
    select.value = name;
    renderZScore(name);
  }
  select.addEventListener("change", () => {
    const index = DATA.industries.indexOf(select.value);
    Plotly.restyle(chartId, {visible: DATA.industries.map((_, i) => i === index)});
    renderZScore(select.value);
  });

  function renderZScore(industry) {
    const points = DATA.anomalies.filter(item => item.industry === industry);
    const values = DATA.zseries[industry] || [];
    const trace = {
      x: DATA.periods,
      y: values,
      type: "bar",
      marker: {color: values.map(v => (v >= 0 ? "#ef4444" : "#10b981"))},
      hovertemplate: "%{x}<br>Z = %{y:.2f}<extra></extra>"
    };
    const zlayout = {
      margin: {l: 50, r: 20, t: 10, b: 60},
      height: 360,
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: {family: "Segoe UI, Roboto, Arial, sans-serif", size: 12, color: "#374151"},
      xaxis: {gridcolor: "#eef1f4"},
      yaxis: {gridcolor: "#eef1f4", range: [-4.5, 4.5]},
      shapes: [
        {type: "line", x0: 0, x1: 1, xref: "paper", y0: 3, y1: 3,
         line: {color: "#ef4444", width: 1, dash: "dash"}},
        {type: "line", x0: 0, x1: 1, xref: "paper", y0: -3, y1: -3,
         line: {color: "#ef4444", width: 1, dash: "dash"}}
      ]
    };
    Plotly.react("chart-zscore", [trace], zlayout, {displayModeBar: false, responsive: true});
    document.getElementById("chart-zscore").setAttribute("data-anomalies", points.length);
  }

  renderZScore(DATA.industries[0]);
  applyWindow();

  const rows = DATA.summary.map(item => `
    <tr><td>${item.industry}</td>
        <td class="num">${fmt(item.last)}</td>
        <td class="num">${fmt(item.mean)}</td>
        <td class="num">${fmt(item.min)}</td>
        <td class="num">${fmt(item.max)}</td>
        <td class="num">${item.anomalies}</td></tr>`).join("");
  document.getElementById("summary").innerHTML = `
    <table><thead><tr><th>Отрасль</th><th>Последнее</th><th>Среднее</th>
    <th>Мин</th><th>Макс</th><th>Аномалий</th></tr></thead><tbody>${rows}</tbody></table>`;

  document.getElementById("loading").style.display = "none";
}

window.addEventListener("load", init);
</script>
</body>
</html>
"""


def build_dashboard(survey: pd.DataFrame, indicator: str, path: Path,
                    title: str = "Интерактивный дашборд",
                    generated_at: str | None = None) -> Path | None:
    """Собрать офлайн-дашборд: фильтр по отрасли + окно наблюдения (только для macro_survey)."""
    if survey is None or survey.empty:
        return None
    data = survey[survey["indicator"] == indicator].dropna(subset=["period_start", "value"])
    if data.empty:
        return None

    wide = (data.pivot_table(index="period_start", columns="industry", values="value", aggfunc="first")
                .sort_index())
    periods = []
    for p in wide.index:
        if hasattr(p, 'strftime') and hasattr(p, 'year') and hasattr(p, 'month'):
            try:
                periods.append(f"{int(p.year):04d}-{int(p.month):02d}")
            except (AttributeError, ValueError):
                periods.append(str(p)[:7])
        else:
            periods.append(str(p)[:7])
    industries = [str(c) for c in wide.columns]

    series = {str(c): [None if pd.isna(v) else round(float(v), 3) for v in wide[c]] for c in wide.columns}

    zseries = {}
    anomalies = []
    for industry in industries:
        values = wide[industry]
        # Та же функция, что в разделе аномалий: дашборд и отчёт не должны
        # расходиться на одном и том же ряду.
        z = robust_z(values)
        zseries[industry] = [None if pd.isna(v) else round(float(v), 3) for v in z]
        for period, value, score in zip(periods, values, z):
            if pd.notna(score) and abs(score) > 3:
                anomalies.append({"industry": industry, "period": period,
                                  "value": round(float(value), 3), "z": round(float(score), 3)})

    summary = []
    for industry in industries:
        values = wide[industry].dropna()
        summary.append({
            "industry": industry,
            "last": round(float(values.iloc[-1]), 3) if len(values) else None,
            "mean": round(float(values.mean()), 3) if len(values) else None,
            "min": round(float(values.min()), 3) if len(values) else None,
            "max": round(float(values.max()), 3) if len(values) else None,
            "anomalies": sum(1 for a in anomalies if a["industry"] == industry),
        })

    payload = {
        "indicator": indicator,
        "periods": periods,
        "industries": industries,
        "series": series,
        "zseries": zseries,
        "anomalies": anomalies,
        "summary": summary,
    }

    import html

    from plotly.offline import get_plotlyjs

    safe_title = html.escape(title)
    safe_indicator = html.escape(indicator)
    safe_data = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c").replace("</", "<\\/")

    html_out = (DASHBOARD_TEMPLATE
            .replace("__PLOTLY__", get_plotlyjs())
            .replace("__DATA__", safe_data)
            .replace("__TITLE__", safe_title)
            .replace("__INDICATOR__", safe_indicator)
            .replace("__GENERATED__", _generated_label({"generated_at": generated_at})))
    path.write_text(html_out, encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# Comprehensive Interactive Dashboard (all sections)
# --------------------------------------------------------------------------

FULL_DASHBOARD_TEMPLATE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<script>__PLOTLY__</script>
<style>
  :root { --navy:#1f2937; --slate:#374151; --muted:#6b7280; --line:#e5e7eb;
          --bg:#f8f9fa; --card:#ffffff; --accent:#3b82f6; --accent-hover:#2563eb; }
  * { box-sizing: border-box; }
  body { margin:0; padding:0; background:var(--bg); color:var(--navy);
         font-family:"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
  .header { background:var(--card); border-bottom:1px solid var(--line);
            padding:16px 24px; position:sticky; top:0; z-index:100; }
  .header-content { max-width:1400px; margin:0 auto; display:flex; flex-wrap:wrap; gap:16px; align-items:center; }
  h1 { font-size:22px; margin:0; flex:1; }
  .meta { color:var(--muted); font-size:12px; }
  .filters { display:flex; flex-wrap:wrap; gap:12px; align-items:end; }
  .field { display:flex; flex-direction:column; gap:4px; min-width:180px; }
  .field label { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
  select { font:inherit; padding:6px 10px; border:1px solid var(--line);
           border-radius:6px; background:#fff; color:var(--navy); cursor:pointer; }
  .tabs { max-width:1400px; margin:0 auto; padding:0 24px; display:flex; gap:2px; overflow-x:auto; }
  .tab { padding:10px 16px; border:none; background:transparent; color:var(--muted);
         font:inherit; cursor:pointer; border-bottom:2px solid transparent;
         transition:all .15s; white-space:nowrap; }
  .tab:hover { color:var(--navy); background:#f3f4f6; }
  .tab.active { color:var(--accent); border-bottom-color:var(--accent); font-weight:600; }
  .tab-panel { display:none; max-width:1400px; margin:0 auto; padding:20px 24px; }
  .tab-panel.active { display:block; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(400px, 1fr)); gap:20px; }
  .grid-1 { grid-template-columns:1fr; }
  .grid-2 { grid-template-columns:repeat(auto-fit, minmax(350px, 1fr)); }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px;
          padding:16px; }
  .card h2 { font-size:15px; margin:0 0 12px; color:var(--slate); display:flex; align-items:center; gap:8px; }
  .card .chart { width:100%; min-height:350px; }
  .card .small-chart { min-height:250px; }
  .table-wrap { overflow-x:auto; }
  table { width:100%; border-collapse:collapse; font-size:12px; }
  th { text-align:left; background:#f3f4f6; color:var(--slate); font-weight:600;
       padding:8px; border-bottom:1px solid var(--line); position:sticky; top:0; }
  td { padding:7px 8px; border-bottom:1px solid var(--line); }
  td.num { text-align:right; font-variant-numeric:tabular-nums; }
  tr:hover td { background:#f9fafb; }
  .badge { display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; }
  .badge-positive { background:#dcfce7; color:#166534; }
  .badge-negative { background:#fee2e2; color:#991b1b; }
  .badge-neutral { background:#eff6ff; color:#1e40af; }
  .badge-warning { background:#fef3c7; color:#92400e; }
  .kpi-grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:12px; margin-bottom:20px; }
  .kpi { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:14px; }
  .kpi .label { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; margin-bottom:4px; }
  .kpi .value { font-size:22px; font-weight:600; color:var(--navy); }
  .kpi .unit { font-size:11px; color:var(--muted); }
  .drill-toggle { cursor:pointer; user-select:none; }
  .drill-toggle::before { content:"▸"; display:inline-block; width:14px; transition:transform .15s; }
  .drill-toggle.open::before { transform:rotate(90deg); }
  .drill-content { display:none; margin-top:12px; padding-top:12px; border-top:1px solid var(--line); }
  .drill-content.open { display:block; }
  .empty-state { text-align:center; color:var(--muted); padding:40px; font-size:14px; }
  .footer { max-width:1400px; margin:24px auto 0; padding:16px 24px; color:var(--muted); font-size:11px; border-top:1px solid var(--line); text-align:center; }
  @media (max-width:1024px) { .grid { grid-template-columns:1fr; } .header { padding:12px 16px; } }
  @media (max-width:640px) { h1 { font-size:18px; } .field { min-width:100%; } .card { padding:12px; } }
</style>
</head>
<body>
<div class="header">
  <div class="header-content">
    <h1>__TITLE__</h1>
    <div class="meta">Период: <span id="period-range"></span> · сформировано __GENERATED__</div>
    <div class="filters">
      <div class="field">
        <label for="filter-product">Продукт</label>
        <select id="filter-product"><option value="">Все</option></select>
      </div>
      <div class="field">
        <label for="filter-region">Регион</label>
        <select id="filter-region"><option value="">Все</option></select>
      </div>
      <div class="field">
        <label for="filter-segment">Сегмент</label>
        <select id="filter-segment"><option value="">Все</option></select>
      </div>
      <div class="field">
        <label for="filter-period">Период</label>
        <select id="filter-period"><option value="">Все</option></select>
      </div>
    </div>
  </div>
</div>

<div class="tabs" id="tabs">
  <button class="tab active" data-tab="overview">Обзор</button>
  <button class="tab" data-tab="portfolio">Портфель</button>
  <button class="tab" data-tab="funnel">Воронка и TAT</button>
  <button class="tab" data-tab="finance">Финансы и юнит-экономика</button>
  <button class="tab" data-tab="forecast">Прогноз</button>
  <button class="tab" data-tab="credit-risk">Кредитный риск</button>
  <button class="tab" data-tab="segmentation">Сегментация</button>
  <button class="tab" data-tab="macro">Рыночная статистика</button>
  <button class="tab" data-tab="quality">Контроль качества</button>
</div>

<div class="tab-panel active" id="panel-overview">
  <div class="kpi-grid" id="kpi-overview"></div>
  <div class="grid grid-2">
    <div class="card"><h2>Топ-5 продуктов по остатку</h2><div class="chart" id="chart-portfolio-top"></div></div>
    <div class="card"><h2>PAR 30/60/90</h2><div class="chart" id="chart-par"></div></div>
    <div class="card"><h2>Воронка: конверсия</h2><div class="chart" id="chart-funnel-overview"></div></div>
    <div class="card"><h2>Выручка и маржа</h2><div class="chart" id="chart-finance-overview"></div></div>
  </div>
</div>

<div class="tab-panel" id="panel-portfolio">
  <div class="card"><h2>Структура портфеля <span class="drill-toggle" data-target="drill-portfolio-structure">▸ Детализация по продуктам</span></h2>
    <div class="chart" id="chart-portfolio-structure"></div>
    <div class="drill-content" id="drill-portfolio-structure"><div class="table-wrap" id="table-portfolio-structure"></div></div>
  </div>
  <div class="card"><h2>PAR-бакеты <span class="drill-toggle" data-target="drill-par-buckets">▸ По продуктам</span></h2>
    <div class="chart" id="chart-par-buckets"></div>
    <div class="drill-content" id="drill-par-buckets"><div class="table-wrap" id="table-par-buckets"></div></div>
  </div>
  <div class="card"><h2>Концентрация Топ-10 клиентов <span class="drill-toggle" data-target="drill-top10">▸ Детали</span></h2>
    <div class="chart" id="chart-top10"></div>
    <div class="drill-content" id="drill-top10"><div class="table-wrap" id="table-top10"></div></div>
  </div>
  <div class="card"><h2>Баланс по статусам</h2><div class="chart" id="chart-status"></div></div>
</div>

<div class="tab-panel" id="panel-funnel">
  <div class="card"><h2>Воронка: конверсия по этапам <span class="drill-toggle" data-target="drill-funnel">▸ По каналам</span></h2>
    <div class="chart" id="chart-funnel"></div>
    <div class="drill-content" id="drill-funnel"><div class="table-wrap" id="table-funnel-channels"></div></div>
  </div>
  <div class="card"><h2>TAT: время прохождения этапов <span class="drill-toggle" data-target="drill-tat">▸ p50/p75/p90/p95</span></h2>
    <div class="chart" id="chart-tat"></div>
    <div class="drill-content" id="drill-tat"><div class="table-wrap" id="table-tat"></div></div>
  </div>
  <div class="card"><h2>SLA: выполнение нормативов</h2><div class="chart" id="chart-sla"></div></div>
  <div class="card"><h2>Зависший бэклог <span class="drill-toggle" data-target="drill-backlog">▸ Активные заявки</span></h2>
    <div class="chart" id="chart-backlog"></div>
    <div class="drill-content" id="drill-backlog"><div class="table-wrap" id="table-backlog"></div></div>
  </div>
  <div class="card"><h2>Кривая Каплана-Мейера</h2><div class="chart" id="chart-km"></div></div>
</div>

<div class="tab-panel" id="panel-finance">
  <div class="kpi-grid" id="kpi-finance"></div>
  <div class="card"><h2>Выручка по продуктам <span class="drill-toggle" data-target="drill-revenue">▸ Детализация</span></h2>
    <div class="chart" id="chart-revenue"></div>
    <div class="drill-content" id="drill-revenue"><div class="table-wrap" id="table-revenue"></div></div>
  </div>
  <div class="card"><h2>Расходы по статьям <span class="drill-toggle" data-target="drill-costs">▸ Детализация</span></h2>
    <div class="chart" id="chart-costs"></div>
    <div class="drill-content" id="drill-costs"><div class="table-wrap" id="table-costs"></div></div>
  </div>
  <div class="card"><h2>Юнит-экономика <span class="drill-toggle" data-target="drill-unit">▸ CAC, LTV, ARPU</span></h2>
    <div class="chart" id="chart-unit"></div>
    <div class="drill-content" id="drill-unit"><div class="table-wrap" id="table-unit"></div></div>
  </div>
  <div class="card"><h2>NIM и маржинальность</h2><div class="chart" id="chart-nim"></div></div>
</div>

<div class="tab-panel" id="panel-forecast">
  <div class="card"><h2>Прогноз с каскадом моделей <span class="drill-toggle" data-target="drill-forecast">▸ Метрики бэктеста</span></h2>
    <div class="chart" id="chart-forecast"></div>
    <div class="drill-content" id="drill-forecast"><div class="table-wrap" id="table-forecast-metrics"></div></div>
  </div>
  <div class="card"><h2>Сезонность и тренд</h2><div class="chart" id="chart-seasonality"></div></div>
  <div class="card"><h2>Аномалии ряда</h2><div class="chart" id="chart-anomalies"></div></div>
</div>

<div class="tab-panel" id="panel-credit-risk">
  <div class="kpi-grid" id="kpi-credit-risk"></div>
  <div class="grid grid-2">
    <div class="card"><h2>PD распределение <span class="drill-toggle" data-target="drill-pd">▸ По продуктам</span></h2>
      <div class="chart" id="chart-pd"></div>
      <div class="drill-content" id="drill-pd"><div class="table-wrap" id="table-pd-products"></div></div>
    </div>
    <div class="card"><h2>Expected Loss по продуктам <span class="drill-toggle" data-target="drill-el-products">▸ Детали</span></h2>
      <div class="chart" id="chart-el-products"></div>
      <div class="drill-content" id="drill-el-products"><div class="table-wrap" id="table-el-products"></div></div>
    </div>
    <div class="card"><h2>RWA и капитал <span class="drill-toggle" data-target="drill-rwa">▸ По PAR-бакетам</span></h2>
      <div class="chart" id="chart-rwa"></div>
      <div class="drill-content" id="drill-rwa"><div class="table-wrap" id="table-rwa-buckets"></div></div>
    </div>
    <div class="card"><h2>LGD и EAD профили</h2><div class="chart" id="chart-lgd-ead"></div></div>
  </div>
</div>

<div class="tab-panel" id="panel-segmentation">
  <div class="card"><h2>Матрица RFM + Risk <span class="drill-toggle" data-target="drill-rfm">▸ Таблица</span></h2>
    <div class="chart" id="chart-rfm"></div>
    <div class="drill-content" id="drill-rfm"><div class="table-wrap" id="table-rfm"></div></div>
  </div>
  <div class="card"><h2>Кластеры клиентов <span class="drill-toggle" data-target="drill-clusters">▸ Профили</span></h2>
    <div class="chart" id="chart-clusters"></div>
    <div class="drill-content" id="drill-clusters"><div class="table-wrap" id="table-clusters"></div></div>
  </div>
</div>

<div class="tab-panel" id="panel-macro">
  <div class="card"><h2>Динамика показателей <span class="drill-toggle" data-target="drill-macro-dynamics">▸ Аномалии</span></h2>
    <div class="chart" id="chart-macro-dynamics"></div>
    <div class="drill-content" id="drill-macro-dynamics"><div class="chart" id="chart-macro-anomalies"></div></div>
  </div>
  <div class="card"><h2>Структура и доли</h2><div class="chart" id="chart-macro-structure"></div></div>
  <div class="card"><h2>Лаговые связи (Грейнджер) <span class="drill-toggle" data-target="drill-granger">▸ Значимые пары</span></h2>
    <div class="drill-content" id="drill-granger"><div class="table-wrap" id="table-granger"></div></div>
  </div>
  <div class="card"><h2>Корреляционная матрица</h2><div class="chart" id="chart-macro-corr"></div></div>
</div>

<div class="tab-panel" id="panel-quality">
  <div class="card"><h2>Результаты проверок качества данных <span class="drill-toggle" data-target="drill-quality">▸ Детали</span></h2>
    <div class="table-wrap" id="table-quality"></div>
    <div class="drill-content" id="drill-quality"></div>
  </div>
  <div class="card"><h2>ПДн проверка</h2><div class="table-wrap" id="table-pii"></div></div>
</div>

<div class="footer">Financial Analyst Skill — интерактивный дашборд. Данные обновляются при каждом запуске.</div>
</body>
</html>"""

def build_full_dashboard(metrics_payload: dict, charts: dict, out_path: Path,
                         title: str = "Financial Analyst — Interactive Dashboard") -> Path | None:
    """Собрать полный интерактивный дашборд со всеми разделами анализа.

    Args:
        metrics_payload: словарь из p.metrics_payload (sections, headline, assumptions, insights, quality)
        charts: словарь путей к PNG графикам (p.charts)
        out_path: путь для сохранения HTML
        title: заголовок дашборда
    """
    if not metrics_payload.get("sections"):
        return None

    import base64
    import html
    from pathlib import Path

    try:
        from plotly.offline import get_plotlyjs
    except ImportError:
        print(
            "Для HTML-дашборда установите extra: pip install 'financial-analyst-skill[streamlit]'",
            file=__import__("sys").stderr,
        )
        return None

    sections = metrics_payload.get("sections", {})
    headline = metrics_payload.get("headline", [])
    insights = metrics_payload.get("insights", [])
    quality = metrics_payload.get("quality")

    # Подготовка данных для дашборда
    dashboard_data = {
        "headline": headline,
        "insights": insights,
        "sections": {},
        "quality": records(quality) if quality is not None and (isinstance(quality, pd.DataFrame) and not quality.empty or isinstance(quality, list) and quality) else [],
    }

    # Обрабатываем каждый раздел
    for section_name, section_data in sections.items():
        if isinstance(section_data, dict) and "rows" in section_data:
            df = pd.DataFrame(section_data["rows"])
        elif isinstance(section_data, list):
            df = pd.DataFrame(section_data)
        else:
            continue
        if df.empty:
            continue
        dashboard_data["sections"][section_name] = df.to_dict("records")

    # Кодируем PNG графики в base64
    chart_data = {}
    for name, chart_path in charts.items():
        if chart_path and Path(chart_path).exists():
            encoded = base64.b64encode(Path(chart_path).read_bytes()).decode("ascii")
            chart_data[name] = f"data:image/png;base64,{encoded}"

    payload = {
        "data": dashboard_data,
        "charts": chart_data,
    }

    safe_title = html.escape(title)
    safe_data = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c").replace("</", "<\\/")

    html_out = (FULL_DASHBOARD_TEMPLATE
            .replace("__PLOTLY__", get_plotlyjs())
            .replace("__DATA__", safe_data)
            .replace("__TITLE__", safe_title)
            .replace("__GENERATED__", _generated_label(metrics_payload.get("meta"))))

    out_path.write_text(html_out, encoding="utf-8")
    return out_path
