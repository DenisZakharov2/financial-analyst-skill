"""Генерация отчётов: DOCX, PDF, XLSX, PPTX, RTF и проверка текста.

Отчёт содержит только факты из metrics.json: ключевые показатели, таблицы,
допущения, ограничения и контроль качества. Интерпретацию и рекомендации
пишет агент по шаблону templates/report.md.tmpl, а не этот модуль.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd

from .core import QualityReport
from .deck import DeckPlan, split_issues, validate_deck_plan

PAGE_WIDTH_INCHES = 6.5

# Подписи колонок для отчётов: в metrics.json остаются машинные имена полей,
# в DOCX/PDF/XLSX/PPTX/HTML — русские заголовки.
COLUMN_TITLES = {
    "label": "Показатель",
    "value": "Значение",
    "unit": "Ед.",
    "source": "Источник",
    "period": "Период",
    "period_start": "Период",
    "period_type": "Тип периода",
    "product_type": "Тип продукта",
    "product_code": "Продукт",
    "accounts": "Счетов",
    "clients": "Клиентов",
    "total_balance": "Остаток, руб.",
    "total_limit": "Лимит, руб.",
    "avg_balance": "Средний остаток, руб.",
    "avg_limit": "Средний лимит, руб.",
    "avg_dpd": "Средний DPD, дн.",
    "par30_pct": "PAR 30, %",
    "par60_pct": "PAR 60, %",
    "par90_pct": "PAR 90, %",
    "stage": "Этап",
    "reached": "Дошедшие",
    "from_start_pct": "% от лида",
    "stage_pct": "% от этапа",
    "lost": "Потери",
    "revenue": "Выручка",
    "direct_costs": "Прямые расходы",
    "gross_margin": "Валовая маржа",
    "contribution": "Contribution",
    "opex": "Операционные расходы",
    "margin_pct": "Маржа, %",
    "category": "Категория",
    "instrument_type": "Инструмент",
    "value_mln_rub": "Значение, млн руб.",
    "profit_total_mln_rub": "Прибыль, млн руб.",
    "share_pct": "Доля, %",
    "change_pct": "Темп, %",
    "yoy_pct": "YoY, %",
    "_z": "Z-score",
    "indicator_1": "Показатель 1",
    "indicator_2": "Показатель 2",
    "n": "Наблюдений",
    "pearson": "Пирсон",
    "spearman": "Спирмен",
    "p_value": "p-value",
    "пессимистичный": "Пессимистичный",
    "базовый": "Базовый",
    "оптимистичный": "Оптимистичный",
    # Поэтапный TAT, SLA, бэклог и кривая Каплана-Мейера
    "transition": "Переход",
    "count": "Переходов",
    "mean_days": "Среднее, дн.",
    "median_p50_days": "Медиана (p50), дн.",
    "iqr_days": "IQR, дн.",
    "p75_days": "p75, дн.",
    "p90_days": "p90, дн.",
    "p95_days": "p95, дн.",
    "sla_threshold_days": "Норматив SLA, дн.",
    "sla_compliance_pct": "В SLA, %",
    "dimension": "Разрез",
    "segment": "Сегмент",
    "applications": "Заявок",
    "mean_total_days": "Средний TAT, дн.",
    "p50_total_days": "Медиана TAT, дн.",
    "p90_total_days": "p90 TAT, дн.",
    "current_stage": "Текущий этап",
    "stuck_applications": "Зависших заявок",
    "median_aging_days": "Медиана ожидания, дн.",
    "p90_aging_days": "p90 ожидания, дн.",
    "stage_rank": "Ранг этапа",
    "at_risk": "Дошли до этапа",
    "share_from_start_pct": "% от старта",
    "stage_hazard_pct": "Отток на этапе, %",
    "km_retention_pct": "Удержание КМ, %",
    # Сезонность и сравнение срезов
    "cycle_unit": "Период цикла",
    "seasonal_index": "Сезонный индекс",
    "interpretation_pct": "Отклонение, %",
    "bucket": "Корзина Bridge",
    "clients_count": "Клиентов",
    "balance_base": "Базовый остаток, руб.",
    "balance_target": "Целевой остаток, руб.",
    "balance_delta": "Изменение, руб.",
    "contribution_to_growth_pct": "Вклад в прирост, %",
    "metric": "Показатель",
    "delta_abs": "Изменение",
    "delta_pct": "Темп, %",
    "delta_pct_note": "Примечание",
    "value_base": "Значение (база)",
    "value_target": "Значение (цель)",
    # Сегментация клиентов (RFM + Risk и кластеризация)
    "rfm_segment": "Сегмент",
    "cluster_id": "Кластер",
    "portfolio_balance": "Остаток, руб.",
    "mean_balance": "Средний остаток, руб.",
    "avg_products": "Продуктов на клиента",
    "median_recency_days": "Медиана дней с активности",
    "delinquent_share_pct": "Доля с просрочкой, %",
    "clients_share_pct": "Доля клиентов, %",
    "portfolio_share_pct": "Доля портфеля, %",
    "products_count": "Продуктов",
    "recency_days": "Дней с активности",
    "max_dpd": "Макс. DPD, дн.",
    # Лаговые связи макропоказателей (тест Грейнджера)
    "cause_indicator": "Опережающий показатель",
    "effect_indicator": "Откликающийся показатель",
    "best_lag": "Лаг",
    "lag_corr": "Корреляция на лаге",
    "granger_f": "F-статистика",
    "p_value_raw": "p-value (исходный)",
    "p_value_fdr": "p-value (FDR)",
    "significant_fdr": "Значимо (FDR)",
}


def column_title(column: str) -> str:
    """Русская подпись колонки; неизвестное имя остаётся как есть."""
    return COLUMN_TITLES.get(str(column), str(column))


def _max_columns(report: "ReportData") -> int:
    """Максимальное число столбцов среди таблиц отчёта."""
    widest = 0
    for _name, frame, _note in report.sections:
        if frame is not None and not frame.empty:
            widest = max(widest, len(frame.columns))
    return widest


def _column_widths(columns: list[str], total_width: float) -> list[float]:
    """Ширины столбцов таблицы в пределах полосы набора.

    Первый столбец обычно содержит подписи (продукт, период, канал), поэтому
    ему отдаётся большая доля; остальные делят остаток поровну. Без явных
    ширин ReportLab подбирал их по содержимому, и широкая таблица выходила
    за поля страницы.
    """
    count = len(columns)
    if count == 0:
        return []
    if count == 1:
        return [total_width]
    if count == 2:
        return [total_width * 0.6, total_width * 0.4]
    first_share = 0.28 if count >= 4 else 0.4
    rest = (total_width * (1 - first_share)) / (count - 1)
    return [total_width * first_share] + [rest] * (count - 1)


def _scaled_image_size(path: Path, max_width: float, max_height: float) -> tuple[float, float]:
    """Размер изображения с сохранением пропорций.

    Фиксированные 6.9×3.4 дюйма искажали графики с нестандартным
    соотношением сторон (например, круговую диаграмму).
    """
    try:
        from PIL import Image as PILImage

        with PILImage.open(path) as image:
            width, height = image.size
    except Exception:  # noqa: BLE001 - при любой ошибке используем безопасный размер
        return max_width, max_height
    if not width or not height:
        return max_width, max_height
    ratio = min(max_width / width, max_height / height)
    return width * ratio, height * ratio


def _numeric_positions(frame: pd.DataFrame) -> set[int]:
    """Индексы числовых колонок: по ним числа выравниваются вправо."""
    return {index for index, column in enumerate(frame.columns)
            if pd.api.types.is_numeric_dtype(frame[column])}


@dataclass
class ReportData:
    title: str
    subtitle: str = ""
    headline: list[dict] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sections: list[tuple[str, pd.DataFrame, str]] = field(default_factory=list)
    quality: pd.DataFrame | None = None
    charts: dict[str, Path] = field(default_factory=dict)
    chart_specs: dict[str, dict] = field(default_factory=dict)
    meta: dict = field(default_factory=dict)
    insights: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------
# Форматирование
# --------------------------------------------------------------------------

def fmt_num(value, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "—"
    if isinstance(value, (int, np.integer)):
        return f"{int(value):,}".replace(",", " ")
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        # Бесконечность в отчёте — это дефект расчёта, а не число.
        return "—"
    if number != 0 and abs(number) < 10 ** -digits:
        # Мелкое значение не должно превращаться в «0,00»: показываем первые
        # значащие цифры, но не больше восьми знаков после запятой.
        digits = min(8, max(digits, int(-math.floor(math.log10(abs(number)))) + 1))
    text = f"{number:,.{digits}f}".replace(",", " ").replace(".", ",")
    return text


def _fmt_pct(value, digits: int = 2) -> str:
    """Процент с запятой как десятичным разделителем (правило style-ru)."""
    formatted = fmt_num(value, digits=digits)
    return "—" if formatted == "—" else f"{formatted} %"


def _fmt_cell(value, column: str = "") -> str:
    if hasattr(value, 'strftime') and hasattr(value, 'year') and hasattr(value, 'month') and hasattr(value, 'day'):
        try:
            return f"{int(value.day):02d}.{int(value.month):02d}.{int(value.year):04d}"
        except (AttributeError, ValueError):
            pass
    if isinstance(value, str):
        return value
    if column.endswith("_pct") or column in {"share_pct", "from_start_pct", "stage_pct"}:
        return _fmt_pct(value)
    if column == "_z":
        if pd.isna(value):
            return "—"
        return f"{float(value):.2f}".replace(".", ",")
    return fmt_num(value)


def _table_for_output(df: pd.DataFrame) -> pd.DataFrame:
    """Привести таблицу к строкам для DOCX/PDF/PPTX (без потери чисел в XLSX)."""
    out = df.copy()
    for column in out.columns:
        out[column] = [_fmt_cell(value, column) for value in out[column]]
    out.columns = [column_title(column) for column in out.columns]
    return out


# --------------------------------------------------------------------------
# Шрифт для PDF
# --------------------------------------------------------------------------

def resolve_font() -> Path:
    """Найти TTF с кириллицей: assets → matplotlib → система."""
    candidates = [
        Path(__file__).resolve().parents[2] / "assets" / "fonts" / "DejaVuSans.ttf",
    ]
    try:
        import matplotlib
        candidates.append(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf")
    except Exception:  # noqa: BLE001 - matplotlib может отсутствовать
        pass
    candidates += [
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/DejaVuSans.ttf"),
        Path("/Library/Fonts/DejaVuSans.ttf"),
    ]
    for path in candidates:
        if path.exists():
            return path
    raise RuntimeError(
        "Не найден TTF с кириллицей. Установите DejaVu Sans или положите "
        "DejaVuSans.ttf в assets/fonts/."
    )


# --------------------------------------------------------------------------
# DOCX
# --------------------------------------------------------------------------

def write_docx(report: ReportData, path: Path) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    document = Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(DOCX_SIZES["body"])
    style.font.color.rgb = RGBColor(*DOCX_COLORS["primary"])

    document.styles["Heading 1"].font.size = Pt(DOCX_SIZES["heading"])
    document.styles["Heading 1"].font.color.rgb = RGBColor(*DOCX_COLORS["primary"])
    document.styles["Heading 1"].font.name = "Calibri"

    title = document.add_heading(report.title, level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in title.runs:
        run.font.size = Pt(DOCX_SIZES["title"])
    if report.subtitle:
        subtitle = document.add_paragraph(report.subtitle)
        subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
        subtitle.runs[0].font.size = Pt(DOCX_SIZES["body"])
        subtitle.runs[0].font.color.rgb = RGBColor(*DOCX_COLORS["secondary"])

    document.add_paragraph(
        f"Дата формирования: {report_timestamp(report)} · "
        f"Версия скилла: {report.meta.get('version', '—')}"
    )

    if report.headline:
        document.add_heading("Ключевые показатели", level=1)
        table = document.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        headers = ("Показатель", "Значение", "Источник")
        for cell, text in zip(table.rows[0].cells, headers):
            cell.text = text
        for item in report.headline:
            row = table.add_row().cells
            row[0].text = str(item.get("label", ""))
            row[1].text = f"{item.get('value', '—')} {item.get('unit', '')}".strip()
            row[2].text = str(item.get("source", ""))

    if report.notes:
        document.add_heading("Источник данных", level=1)
        for note in report.notes:
            document.add_paragraph(note, style="List Bullet")

    if report.assumptions:
        document.add_heading("Допущения", level=1)
        for assumption in report.assumptions:
            document.add_paragraph(assumption, style="List Bullet")

    for name, frame, note in report.sections:
        document.add_heading(name, level=1)
        if note:
            document.add_paragraph(note)
        if frame is None or frame.empty:
            document.add_paragraph("Нет данных для этого раздела.")
            continue
        view = _table_for_output(frame)
        numeric = _numeric_positions(frame)
        table = document.add_table(rows=1, cols=len(view.columns))
        try:
            table.style = "Light Grid Accent 1"
        except KeyError:
            table.style = "Table Grid"
        for cell, column in zip(table.rows[0].cells, view.columns):
            cell.text = str(column)
        for row in view.itertuples(index=False):
            cells = table.add_row().cells
            for position, (cell, value) in enumerate(zip(cells, row)):
                cell.text = str(value)
                if position in numeric:
                    cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT

    if report.warnings:
        document.add_heading("Ограничения и предупреждения", level=1)
        for warning in report.warnings:
            document.add_paragraph(warning, style="List Bullet")

    if report.quality is not None and not report.quality.empty:
        document.add_heading("Контроль качества данных", level=1)
        view = _table_for_output(report.quality)
        table = document.add_table(rows=1, cols=len(view.columns))
        table.style = "Table Grid"
        for cell, column in zip(table.rows[0].cells, view.columns):
            cell.text = str(column)
        for row in view.itertuples(index=False):
            cells = table.add_row().cells
            for cell, value in zip(cells, row._asdict().values()):
                cell.text = str(value)

    for name, chart in report.charts.items():
        if not chart or not Path(chart).exists():
            continue
        document.add_heading(_chart_title(name), level=1)
        document.add_picture(str(chart), width=Inches(PAGE_WIDTH_INCHES))

    # Номер страницы в колонтитуле
    footer = document.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    branding = report.meta.get("branding") or {}
    footer_text = branding.get("footer_text", "Financial Analyst Skill")
    run = footer.add_run(f"{footer_text}  |  ")
    run.font.size = Pt(DOCX_SIZES["cell"])
    run.font.color.rgb = RGBColor(*DOCX_COLORS["muted"])
    field_begin = OxmlElement("w:fldChar")
    field_begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    field_end = OxmlElement("w:fldChar")
    field_end.set(qn("w:fldCharType"), "end")
    run._r.append(field_begin)
    run._r.append(instruction)
    run._r.append(field_end)

    document.save(str(path))
    return path


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------

def write_pdf(report: ReportData, path: Path) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font_path = resolve_font()
    pdfmetrics.registerFont(TTFont("DejaVu", str(font_path)))

    styles = getSampleStyleSheet()
    for item in styles.byName.values():
        if hasattr(item, "fontName"):
            item.fontName = "DejaVu"
    styles.add(ParagraphStyle(name="RuTitle", parent=styles["Title"], fontName="DejaVu",
                              fontSize=24, leading=28, alignment=TA_CENTER, spaceAfter=10))
    styles.add(ParagraphStyle(name="RuHeading", parent=styles["Heading1"], fontName="DejaVu",
                              fontSize=16, leading=20, spaceBefore=12, spaceAfter=6))
    styles.add(ParagraphStyle(name="RuBody", parent=styles["BodyText"], fontName="DejaVu",
                              fontSize=9, leading=12))
    styles.add(ParagraphStyle(name="RuCell", parent=styles["BodyText"], fontName="DejaVu",
                              fontSize=7.5, leading=9.5))

    # Разрешённые размеры основного текста (≤3–4 размера)
    # При создании стилей убедись, что fontSize входит в PDF_ALLOWED_SIZES
    # (текущие значения уже соответствуют)
    # Цвета в PDF задаются через ReportLab: только три фиксированных —
    # primary #1F2937, secondary #374151, muted #6B7280 (аналогично TEXT_COLORS).

    # Полезная ширина листа A4 при полях 40 pt слева и справа.
    available_width = A4[0] - 80
    # Чем больше столбцов, тем мельче кегль: иначе в когортной матрице
    # (12–24 месяца) текст не помещается в ячейку.
    cell_font = 6.5 if _max_columns(report) > 8 else 7.5
    cell_leading = cell_font + 2.0

    def page_number(canvas, doc):
        canvas.setFont("DejaVu", 8)
        canvas.setFillColor(colors.HexColor("#6b7280"))
        branding = report.meta.get("branding") or {}
        footer_text = branding.get("footer_text", "Financial Analyst Skill")
        canvas.drawRightString(A4[0] - 40, 25, f"{footer_text}  |  {doc.page}")

    document = SimpleDocTemplate(str(path), pagesize=A4,
                                 leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40)
    story: list = []
    story.append(Paragraph(escape(report.title), styles["RuTitle"]))
    if report.subtitle:
        story.append(Paragraph(escape(report.subtitle), styles["RuBody"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        f"Дата формирования: {report_timestamp(report)} · "
        f"версия скилла {escape(str(report.meta.get('version', '—')))}",
        styles["RuBody"]))
    story.append(Spacer(1, 12))

    def make_table(frame: pd.DataFrame, numeric: set[int] | None = None) -> Table:
        columns = list(frame.columns)
        data = [list(frame.columns)] + frame.astype(str).values.tolist()
        # Текст в ячейках оборачивается в Paragraph: иначе длинная строка
        # (например, примечание) выходила за границу колонки и налезала
        # на соседние столбцы.
        cell_style = ParagraphStyle(name="RuTableCell", parent=styles["RuCell"],
                                     fontSize=cell_font, leading=cell_leading)
        wrapped = [[Paragraph(escape(str(value)), cell_style) for value in row] for row in data]
        table = Table(wrapped, repeatRows=1, hAlign="LEFT",
                      colWidths=_column_widths(columns, available_width))
        rules = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f4f6")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#374151")),
            ("FONTNAME", (0, 0), (-1, -1), "DejaVu"),
            ("FONTSIZE", (0, 0), (-1, -1), cell_font),
            ("LEADING", (0, 0), (-1, -1), cell_leading),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        # Числа — по правому краю, как требует design-guide.
        rules += [("ALIGN", (position, 1), (position, -1), "RIGHT") for position in sorted(numeric or ())]
        table.setStyle(TableStyle(rules))
        return table

    if report.headline:
        story.append(Paragraph("Ключевые показатели", styles["RuHeading"]))
        frame = pd.DataFrame(report.headline)[["label", "value", "unit", "source"]]
        frame.columns = ["Показатель", "Значение", "Ед.", "Источник"]
        story.append(make_table(frame, {1}))
        story.append(Spacer(1, 8))

    if report.notes:
        story.append(Paragraph("Источник данных", styles["RuHeading"]))
        for item in report.notes:
            story.append(Paragraph("• " + escape(item), styles["RuBody"]))

    if report.assumptions:
        story.append(Paragraph("Допущения", styles["RuHeading"]))
        for item in report.assumptions:
            story.append(Paragraph("• " + escape(item), styles["RuBody"]))

    for name, frame, note in report.sections:
        story.append(Paragraph(escape(name), styles["RuHeading"]))
        if note:
            story.append(Paragraph(escape(note), styles["RuBody"]))
        if frame is None or frame.empty:
            story.append(Paragraph("Нет данных для этого раздела.", styles["RuBody"]))
            continue
        story.append(make_table(_table_for_output(frame), _numeric_positions(frame)))

    if report.warnings:
        story.append(Paragraph("Ограничения и предупреждения", styles["RuHeading"]))
        for item in report.warnings:
            story.append(Paragraph("• " + escape(item), styles["RuBody"]))

    if report.quality is not None and not report.quality.empty:
        story.append(Paragraph("Контроль качества данных", styles["RuHeading"]))
        story.append(make_table(_table_for_output(report.quality)))

    for name, chart in report.charts.items():
        if not chart or not Path(chart).exists():
            continue
        story.append(PageBreak())
        story.append(Paragraph(escape(_chart_title(name)), styles["RuHeading"]))
        width, height = _scaled_image_size(Path(chart), 6.9 * inch, 4.2 * inch)
        story.append(Image(str(chart), width=width, height=height))

    document.build(story, onFirstPage=page_number, onLaterPages=page_number)
    return path


# --------------------------------------------------------------------------
# XLSX
# --------------------------------------------------------------------------

def write_xlsx(report: ReportData, path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Отчёт"
    sheet["A1"] = report.title
    sheet["A1"].font = Font(bold=True, size=14)
    sheet["A2"] = f"Дата: {report_timestamp(report, '%d.%m.%Y')}"
    sheet["A2"].font = Font(size=9, color="6B7280")

    row = 4
    if report.headline:
        sheet.cell(row=row, column=1, value="Ключевые показатели").font = Font(bold=True, size=11)
        row += 1
        for column, header in enumerate(("Показатель", "Значение", "Ед.", "Источник"), start=1):
            cell = sheet.cell(row=row, column=column, value=header)
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", start_color="F3F4F6")
        row += 1
        for item in report.headline:
            sheet.cell(row=row, column=1, value=str(item.get("label", "")))
            raw = item.get("raw")
            value = raw if raw is not None else item.get("value")
            cell = sheet.cell(row=row, column=2, value=value)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                digits = max(int(item.get("digits", 2)), 0)
                if isinstance(value, float):
                    cell.number_format = "# ##0" + ("." + "0" * digits if digits else "")
                else:
                    cell.number_format = "# ##0"
            else:
                cell.value = str(value)
            sheet.cell(row=row, column=3, value=str(item.get("unit", "")))
            sheet.cell(row=row, column=4, value=str(item.get("source", "")))
            row += 1
        row += 1

    for name, frame, note in report.sections:
        if frame is None or frame.empty:
            continue
        safe_name = re.sub(r"[\\/*?:\[\]]", "", name)[:31] or "Лист"
        # Avoid duplicate sheet names by appending a counter if needed
        base_name = safe_name
        counter = 1
        while safe_name in workbook.sheetnames:
            safe_name = f"{base_name[:28]}_{counter}"
            counter += 1
        ws = workbook.create_sheet(safe_name)
        ws.cell(row=1, column=1, value=name).font = Font(bold=True, size=12)
        start = 3
        if note:
            ws.cell(row=2, column=1, value=note).font = Font(size=9, italic=True, color="6B7280")
        for j, column in enumerate(frame.columns, start=1):
            cell = ws.cell(row=start, column=j, value=column_title(column))
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", start_color="F3F4F6")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        for i, source_row in enumerate(frame.itertuples(index=False), start=start + 1):
            for j, column in enumerate(frame.columns, start=1):
                col_idx = frame.columns.get_loc(column)
                value = source_row[col_idx]
                if isinstance(value, (np.integer,)):
                    value = int(value)
                elif isinstance(value, (np.floating,)):
                    value = float(value)
                if isinstance(value, float) and np.isnan(value):
                    value = None
                elif isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
                    value = "'" + value
                cell = ws.cell(row=i, column=j, value=value)
                if isinstance(value, float):
                    cell.number_format = "# ##0.00"
                elif isinstance(value, int):
                    cell.number_format = "# ##0"
        for j, column in enumerate(frame.columns, start=1):
            # Calculate width based on both header and data
            header_width = len(column_title(column)) + 4
            data_width = 10
            if len(frame) > 0:
                try:
                    max_data_len = max(len(str(frame[column].iloc[k])) for k in range(min(len(frame), 100)))
                    data_width = max_data_len + 4
                except Exception:
                    pass
            width = max(10, min(38, max(header_width, data_width)))
            ws.column_dimensions[get_column_letter(j)].width = width
        ws.freeze_panes = ws.cell(row=start + 1, column=1)
        ws.auto_filter.ref = f"A{start}:{get_column_letter(len(frame.columns))}{start + len(frame)}"

    if report.quality is not None and not report.quality.empty:
        ws = workbook.create_sheet("Контроль качества")
        view = report.quality
        for j, column in enumerate(view.columns, start=1):
            cell = ws.cell(row=1, column=j, value=column_title(column))
            cell.font = Font(bold=True)
        for i, source_row in enumerate(view.itertuples(index=False), start=2):
            for j, column in enumerate(view.columns, start=1):
                col_idx = view.columns.get_loc(column)
                ws.cell(row=i, column=j, value=str(source_row[col_idx]))

    workbook.save(str(path))
    return path


# --------------------------------------------------------------------------
# PPTX — качество и шаблоны
# --------------------------------------------------------------------------

# Жёсткие лимиты из references/presentation-quality.md: не больше трёх размеров
# и трёх цветов текста. Значения вынесены сюда, чтобы тест и генератор
# проверяли одни и те же числа.
PPTX_TITLE_PT = 28
PPTX_BODY_PT = 16
PPTX_SMALL_PT = 12
PPTX_SAFE_MARGIN = 0.6  # дюймы; правило требует не меньше 0.5
FOOTER_WIDTH_IN = 2.2    # дюймы; блок подписи бренда в правом нижнем углу
PPTX_FONT_FAMILY = "Calibri"
PPTX_LINE_IN = 0.27      # строка 16 pt
PPTX_TABLE_ROW_IN = 0.30
PPTX_TABLE_HEADER_IN = 0.50

TEXT_COLORS = {
    "primary": (0x1F, 0x29, 0x37),
    "secondary": (0x37, 0x41, 0x51),
    "muted": (0x6B, 0x72, 0x80),
}
TABLE_HEADER_FILL = (0xF3, 0xF4, 0xF6)
TABLE_CELL_FILL = (0xFF, 0xFF, 0xFF)

# DOCX — те же лимиты: ≤3 размера, ≤3 цвета основного текста
DOCX_SIZES = {"title": 26, "heading": 16, "body": 10, "cell": 9}
DOCX_COLORS = {
    "primary": (0x1F, 0x29, 0x37),
    "secondary": (0x37, 0x41, 0x51),
    "muted": (0x6B, 0x72, 0x80),
}


def _rgb(color_key: str):
    from pptx.dml.color import RGBColor

    red, green, blue = TEXT_COLORS.get(color_key, TEXT_COLORS["primary"])
    return RGBColor(red, green, blue)


def _fill_cell(cell, color: tuple[int, int, int]) -> None:
    from pptx.dml.color import RGBColor

    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor(*color)


def _apply_text_style(paragraph, size_pt: int, bold: bool = False,
                      color_key: str = "primary",
                      font_family: str | None = PPTX_FONT_FAMILY) -> None:
    """Единый стиль текста; не больше трёх размеров и трёх цветов на отчёт."""
    from pptx.util import Pt

    font = paragraph.font
    if font_family:
        font.name = font_family
    font.size = Pt(size_pt)
    font.bold = bold
    font.color.rgb = _rgb(color_key)


def _safe_add_textbox(slide, left: float, top: float, width: float, height: float,
                      text: str, size: int = PPTX_BODY_PT, bold: bool = False,
                      color_key: str = "primary",
                      font_family: str | None = PPTX_FONT_FAMILY):
    """Textbox с переносом строк внутри заранее рассчитанной области слайда."""
    from pptx.util import Inches

    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.text = text
    for paragraph in frame.paragraphs:
        _apply_text_style(paragraph, size, bold, color_key, font_family)
    return box


def _clip_text(text: str, limit: int) -> str:
    """Обрезать строку по ширине ячейки: перенос раздувает строку таблицы."""
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _insight_line(insights: list[dict]) -> str | None:
    """Одна строка вывода из insights. Предпочитает high/medium severity."""
    if not insights:
        return None
    candidates = [i for i in insights if str(i.get("severity", "")).lower() in ("high", "medium")]
    item = candidates[0] if candidates else insights[0]
    driver = str(item.get("driver") or "").strip()
    value = str(item.get("value") or "").strip()
    if driver and value:
        return f"{driver}: {value}"
    return driver or value or None


def _rgb_from_hex(hex_str: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    """Распарсить #RRGGBB в кортеж RGB; при ошибке — fallback."""
    if not hex_str or not hex_str.startswith("#") or len(hex_str) != 7:
        return fallback
    try:
        return tuple(int(hex_str[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
    except ValueError:
        return fallback


def _add_kpi_cards(slide, kpis: list[dict], left: float, top: float,
                   width: float, height: float, font_family: str | None) -> None:
    """Карточки KPI: до 6 карточек в 2 строки по 3, без наложений, одинакового размера."""
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    colors = {
        "positive": RGBColor(0x19, 0x6F, 0x3D),
        "negative": RGBColor(0xC0, 0x39, 0x2B),
        "neutral": RGBColor(0x1B, 0x4F, 0x72),
    }

    card_w = width / 3 - 0.15
    card_h = min(1.7, height / 2 - 0.15)
    gap_x = 0.15
    gap_y = 0.15
    start_x = left + 0.15
    start_y = top

    for i, kpi in enumerate(kpis[:6]):
        row, col = divmod(i, 3)
        cx = start_x + col * (card_w + gap_x)
        cy = start_y + row * (card_h + gap_y)

        shape = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(cx), Inches(cy), Inches(card_w), Inches(card_h)
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(0xF8, 0xF9, 0xF9)
        shape.line.color.rgb = RGBColor(0xE5, 0xE8, 0xE8)
        shape.adjustments[0] = 0.1

        tf = shape.text_frame
        tf.word_wrap = True
        tf.auto_size = None
        tf.margin_left = Inches(0.1)
        tf.margin_right = Inches(0.1)
        tf.margin_top = Inches(0.12)
        tf.margin_bottom = Inches(0.12)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE

        p = tf.paragraphs[0]
        p.text = str(kpi.get("value", "—"))
        p.font.size = Pt(24)
        p.font.bold = True
        p.font.color.rgb = colors.get(kpi.get("sentiment", "neutral"), colors["neutral"])
        p.font.name = font_family
        p.alignment = PP_ALIGN.CENTER

        p2 = tf.add_paragraph()
        p2.text = _clip_text(kpi.get("label", ""), 22)
        p2.font.size = Pt(11)
        p2.font.color.rgb = RGBColor(0x2C, 0x3E, 0x50)
        p2.font.name = font_family
        p2.alignment = PP_ALIGN.CENTER
        p2.space_before = Pt(4)

        if kpi.get("delta"):
            p3 = tf.add_paragraph()
            p3.text = str(kpi["delta"])
            p3.font.size = Pt(10)
            p3.font.color.rgb = colors.get(kpi.get("sentiment", "neutral"), colors["neutral"])
            p3.font.name = font_family
            p3.alignment = PP_ALIGN.CENTER


def _add_native_chart(slide, spec: dict, left: float, top: float,
                      width: float, height: float, font_family: str | None) -> None:
    """Нативный график PowerPoint (вместо PNG) для категорийных данных."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Inches, Pt

    chart_type = spec.get("type", "column")
    categories = spec.get("categories", [])
    series = spec.get("series", {})
    title = spec.get("title", "")
    show_labels = spec.get("show_data_labels", False)
    legend_pos = spec.get("legend_position", "bottom")

    type_map = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE,
        "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
    }
    xl_type = type_map.get(chart_type, XL_CHART_TYPE.COLUMN_CLUSTERED)

    safe_categories = [_clip_text(c, 18) for c in categories]
    chart_data = CategoryChartData()
    chart_data.categories = safe_categories
    for name, values in series.items():
        chart_data.add_series(_clip_text(name, 22), values)

    graphic_frame = slide.shapes.add_chart(
        xl_type,
        Inches(left), Inches(top), Inches(width), Inches(height),
        chart_data,
    )
    chart = graphic_frame.chart

    if legend_pos == "none" or len(series) <= 1:
        chart.has_legend = False
    else:
        chart.has_legend = True
        pos_map = {"bottom": XL_LEGEND_POSITION.BOTTOM, "right": XL_LEGEND_POSITION.RIGHT}
        chart.legend.position = pos_map.get(legend_pos, XL_LEGEND_POSITION.BOTTOM)
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)

    if title:
        chart.has_title = True
        chart.chart_title.text_frame.text = _clip_text(title, 60)
        chart.chart_title.text_frame.paragraphs[0].font.size = Pt(14)

    if show_labels and len(categories) <= 8:
        plot = chart.plots[0]
        plot.has_data_labels = True
        data_labels = plot.data_labels
        data_labels.font.size = Pt(9)
        data_labels.font.bold = False
        from pptx.enum.chart import XL_DATA_LABEL_POSITION
        data_labels.position = XL_DATA_LABEL_POSITION.OUTSIDE_END

    if chart.category_axis:
        chart.category_axis.tick_labels.font.size = Pt(10)
    if chart.value_axis:
        chart.value_axis.tick_labels.font.size = Pt(10)
        chart.value_axis.has_major_gridlines = True


def _split_dataframe_for_slides(frame: pd.DataFrame, max_rows: int = 8,
                                max_cols: int = 6) -> list[pd.DataFrame]:
    """Разбить таблицу на части, которые помещаются на слайд."""
    if frame.empty:
        return []
    parts = []
    columns = list(frame.columns[:max_cols])
    for start in range(0, len(frame), max_rows):
        parts.append(frame.iloc[start:start + max_rows][columns].copy())
    return parts


def _fill_slide_table(slide, part, margin, content_top, content_width,
                       font_family):
    """Нарисовать таблицу на слайде: заголовок, ширины, выравнивание, заливка."""
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches

    rows = len(part) + 1
    table_height = PPTX_TABLE_HEADER_IN + PPTX_TABLE_ROW_IN * len(part)
    shape = slide.shapes.add_table(rows, len(part.columns), Inches(margin),
                                   Inches(content_top), Inches(content_width),
                                   Inches(table_height))
    table = shape.table
    table.first_row = True
    table.horz_banding = False
    widths = _column_widths([str(column) for column in part.columns], content_width)
    for j, width in enumerate(widths):
        exact = content_width - sum(widths[:j]) if j == len(widths) - 1 else width
        table.columns[j].width = Inches(exact)
    # 12 pt Calibri ≈ 0.085 дюйма на знак; заголовок занимает две строки.
    limits = [max(6, int((width - 0.2) / 0.085)) for width in widths]
    numeric = _numeric_positions(part)
    for j, column in enumerate(part.columns):
        cell = table.cell(0, j)
        cell.text = _clip_text(column_title(column), limits[j] * 2)
        _fill_cell(cell, TABLE_HEADER_FILL)
        for paragraph in cell.text_frame.paragraphs:
            _apply_text_style(paragraph, PPTX_SMALL_PT, bold=True,
                              font_family=font_family)
            paragraph.alignment = PP_ALIGN.RIGHT if j in numeric else PP_ALIGN.LEFT
    for i, row in enumerate(part.itertuples(index=False), start=1):
        for j, column in enumerate(part.columns):
            cell = table.cell(i, j)
            cell.text = _clip_text(_fmt_cell(row[j], column), limits[j])
            _fill_cell(cell, TABLE_CELL_FILL)
            for paragraph in cell.text_frame.paragraphs:
                _apply_text_style(paragraph, PPTX_SMALL_PT,
                                  font_family=font_family)
                if j in numeric:
                    paragraph.alignment = PP_ALIGN.RIGHT


def _render_plan_chart(slide, spec, report, chart_specs, presentation_cfg, mode,
                       margin, content_top, content_width, content_bottom,
                       font_family):
    """График слайда плана: нативный график, иначе PNG из папки charts."""
    from pptx.util import Inches

    name = spec.chart or spec.section or ""
    chart_spec = chart_specs.get(name)
    chart_path = report.charts.get(name)

    if chart_spec and presentation_cfg.get("native_charts", True):
        _add_native_chart(slide, chart_spec, margin, content_top, content_width,
                          content_bottom - content_top, font_family)
        source = spec.source or chart_spec.get("source")
        if source:
            _safe_add_textbox(slide, margin, content_bottom - 0.3, content_width, 0.25,
                              f"Источник: {source}", PPTX_SMALL_PT,
                              color_key="muted", font_family=font_family)
        return

    if chart_path and Path(chart_path).exists():
        insight = spec.insight or _insight_line(getattr(report, "insights", []))
        reserve = 0.4 if (insight and mode != "executive") else 0.0
        available_height = content_bottom - content_top - reserve
        image_width, image_height = _scaled_image_size(
            Path(chart_path), content_width, max(1.0, available_height)
        )
        left = margin + (content_width - image_width) / 2
        slide.shapes.add_picture(str(chart_path), Inches(left), Inches(content_top),
                                 width=Inches(image_width), height=Inches(image_height))
        if insight and mode != "executive":
            _safe_add_textbox(slide, margin, content_bottom - 0.35, content_width, 0.3,
                              _clip_text(insight, 140), PPTX_SMALL_PT,
                              color_key="secondary", font_family=font_family)
        if spec.source:
            _safe_add_textbox(slide, margin, content_bottom - 0.3, content_width, 0.25,
                              f"Источник: {spec.source}", PPTX_SMALL_PT,
                              color_key="muted", font_family=font_family)
        return

    _safe_add_textbox(slide, margin, content_top, content_width, 0.4,
                      f"График «{name}» в отчёте не найден", PPTX_BODY_PT,
                      color_key="secondary", font_family=font_family)


def _render_plan_insights(slide, report, margin, content_top, content_width,
                           height, font_family):
    """Слайд выводов: строки из insights с указанием серьёзности."""
    insights = getattr(report, "insights", []) or []
    lines: list[str] = []
    for insight in insights[:4]:
        driver = str(insight.get("driver", "") or "").strip()
        value = str(insight.get("value", "") or "").strip()
        severity = str(insight.get("severity", "") or "").strip()
        if driver and value:
            suffix = f" ({severity})" if severity else ""
            lines.append(f"• {driver}: {value}{suffix}")
        elif driver:
            lines.append(f"• {driver}")
    if lines:
        _safe_add_textbox(slide, margin, content_top, content_width, height,
                          "\n".join(lines), PPTX_BODY_PT, font_family=font_family)


def _render_deck_plan(presentation, blank_layout, report, plan, mode, chart_specs,
                      font_family, presentation_cfg, branding, *, slide_width,
                      slide_height, margin, content_width, title_top, title_height,
                      content_top, content_bottom, footer_top):
    """Собрать колоду по плану повествования.

    План задаёт содержание слайдов: заголовок-вывод, его опора и заметку
    докладчика. Гарантии вёрстки те же, что и у автоматической колоды:
    safe area, три размера, три цвета текста, один шрифт семейства.
    """
    from pptx.enum.text import PP_ALIGN

    def add_title(slide, text: str) -> None:
        _safe_add_textbox(slide, margin, title_top, content_width, title_height,
                          _clip_text(text, 120), PPTX_TITLE_PT, bold=True,
                          font_family=font_family)

    def add_footer(slide) -> None:
        footer = branding.get("footer_text", "Financial Analyst Skill")
        box = _safe_add_textbox(slide, slide_width - margin - FOOTER_WIDTH_IN,
                                footer_top, FOOTER_WIDTH_IN, 0.3,
                                footer, PPTX_SMALL_PT, color_key="muted",
                                font_family=font_family)
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT

    def add_note(slide, note: str | None) -> None:
        if not note:
            return
        try:
            slide.notes_slide.notes_text_frame.text = str(note)
        except Exception:  # noqa: BLE001 - заметка не должна ломать сборку
            pass

    def add_source(slide, text: str | None) -> None:
        if not text:
            return
        _safe_add_textbox(slide, margin, content_bottom - 0.3, content_width, 0.25,
                          _clip_text(text, 140), PPTX_SMALL_PT, color_key="muted",
                          font_family=font_family)

    # Титул: главная мысль плана идёт подзаголовком.
    slide = presentation.slides.add_slide(blank_layout)
    add_title(slide, plan.title or report.title)
    if plan.message:
        _safe_add_textbox(slide, margin, title_top + title_height + 0.1,
                          content_width, 0.6, _clip_text(plan.message, 160),
                          PPTX_BODY_PT, font_family=font_family)
    elif report.subtitle:
        _safe_add_textbox(slide, margin, title_top + title_height + 0.1,
                          content_width, 0.4, _clip_text(report.subtitle, 120),
                          PPTX_BODY_PT, color_key="secondary", font_family=font_family)
    footer_text = (f"{report_timestamp(report, '%d.%m.%Y')} · "
                   f"financial-analyst {report.meta.get('version', '')}").strip()
    _safe_add_textbox(slide, margin, footer_top, content_width - FOOTER_WIDTH_IN, 0.3,
                      footer_text, PPTX_SMALL_PT, color_key="muted",
                      font_family=font_family)
    add_footer(slide)
    add_note(slide, plan.message)

    sections = {name: frame for name, frame, _note in report.sections
                if frame is not None}
    max_rows = {"executive": 10, "keynote": 6}.get(mode, 8)
    max_cols = {"executive": 7, "keynote": 5}.get(mode, 6)
    fit_rows = int((content_bottom - content_top - PPTX_TABLE_HEADER_IN) // PPTX_TABLE_ROW_IN)
    max_rows = max(2, min(max_rows, fit_rows))

    for spec in plan.slides:
        kind = spec.kind

        if kind == "agenda":
            slide = presentation.slides.add_slide(blank_layout)
            add_title(slide, spec.headline)
            agenda = [item.headline for item in plan.slides
                      if item.kind != "agenda" and item.headline]
            limit = max(1, int((content_bottom - content_top) // PPTX_LINE_IN))
            _safe_add_textbox(slide, margin + 0.2, content_top, content_width - 0.4,
                              content_bottom - content_top,
                              "\n".join(f"{index + 1}. {item}"
                                        for index, item in enumerate(agenda[:limit])),
                              PPTX_BODY_PT, font_family=font_family)
            add_footer(slide)
            add_note(slide, spec.note)
            continue

        if kind == "table":
            frame = sections.get(spec.section or "")
            if frame is None or frame.empty:
                slide = presentation.slides.add_slide(blank_layout)
                add_title(slide, spec.headline)
                _safe_add_textbox(slide, margin, content_top, content_width, 0.4,
                                  f"Раздел «{spec.section}» в отчёте не найден",
                                  PPTX_BODY_PT, color_key="secondary",
                                  font_family=font_family)
                add_footer(slide)
                add_note(slide, spec.note)
                continue
            parts = _split_dataframe_for_slides(frame, max_rows=max_rows,
                                                max_cols=max_cols)
            for index, part in enumerate(parts):
                slide = presentation.slides.add_slide(blank_layout)
                title = (spec.headline if len(parts) == 1
                         else f"{spec.headline} ({index + 1}/{len(parts)})")
                add_title(slide, title)
                _fill_slide_table(slide, part, margin, content_top, content_width,
                                  font_family)
                add_source(slide, f"Источник: {spec.source}" if spec.source else None)
                add_footer(slide)
                add_note(slide, spec.note)
            continue

        slide = presentation.slides.add_slide(blank_layout)
        add_title(slide, spec.headline)
        if kind == "kpi":
            _add_kpi_cards(slide, report.headline[:6], margin, content_top,
                           content_width, content_bottom - content_top, font_family)
        elif kind == "chart":
            _render_plan_chart(slide, spec, report, chart_specs, presentation_cfg,
                               mode, margin, content_top, content_width,
                               content_bottom, font_family)
        elif kind == "insights":
            _render_plan_insights(slide, report, margin, content_top, content_width,
                                  content_bottom - content_top, font_family)
        else:
            lines = [f"• {bullet}" for bullet in spec.bullets]
            if not lines and spec.insight:
                lines = [spec.insight]
            limit = max(1, int((content_bottom - content_top) // PPTX_LINE_IN))
            _safe_add_textbox(slide, margin, content_top, content_width,
                              content_bottom - content_top, "\n".join(lines[:limit]),
                              PPTX_BODY_PT, font_family=font_family)
        if kind != "table":
            add_source(slide, f"Источник: {spec.source}" if spec.source else None)
        add_footer(slide)
        add_note(slide, spec.note)


def write_pptx(report: ReportData, path: Path, template_path: Path | None = None,
               mode: str | None = None,
               chart_specs: dict[str, dict] | None = None) -> Path:
    """PPTX с safe area, тремя размерами шрифта и тремя цветами текста.

    template_path — опциональный .pptx-шаблон; mode — executive | keynote | balanced.
    Незаданные аргументы берутся из report.meta (их кладёт CLI).
    """
    from pptx import Presentation
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches

    template = template_path if template_path is not None else report.meta.get("pptx_template")
    mode = mode or report.meta.get("presentation_mode") or "balanced"
    presentation_cfg = report.meta.get("presentation") or {}
    branding = report.meta.get("branding") or {}
    chart_specs = chart_specs or report.chart_specs or {}

    # План презентации: повествование и заголовки задаёт агент, скрипт проверяет
    # план и собирает слайды. Ошибки плана останавливают сборку.
    deck_plan = None
    plan_path = report.meta.get("deck_plan")
    if plan_path:
        deck_plan = DeckPlan.load(plan_path)
        errors, warnings = split_issues(validate_deck_plan(deck_plan, mode))
        if warnings:
            report.meta.setdefault("deck_plan_warnings", []).extend(warnings)
        if errors:
            raise ValueError(
                "План презентации не прошёл проверку:\n- " + "\n- ".join(errors)
            )

    if template:
        template = Path(template)
        if not template.exists():
            raise ValueError(f"Шаблон PPTX не найден: {template}")
        presentation = Presentation(str(template))
        font_family = None  # шрифт и фон берутся из темы шаблона
    else:
        presentation = Presentation()
        presentation.slide_width = Inches(13.333)
        presentation.slide_height = Inches(7.5)
        font_family = PPTX_FONT_FAMILY

    # В стандартном шаблоне blank — «Blank», в чужих берём последний layout.
    blank_layout = next(
        (layout for layout in presentation.slide_layouts
         if layout.name.strip().lower() in {"blank", "пустой"}),
        presentation.slide_layouts[-1],
    )

    slide_width = (presentation.slide_width or Inches(13.333)) / 914400
    slide_height = (presentation.slide_height or Inches(7.5)) / 914400
    margin = PPTX_SAFE_MARGIN
    content_width = slide_width - 2 * margin
    title_top = margin
    title_height = 0.9
    content_top = title_top + title_height + 0.3
    footer_top = slide_height - margin - 0.3
    content_bottom = footer_top - 0.2

    def add_title(slide, text: str) -> None:
        _safe_add_textbox(slide, margin, title_top, content_width, title_height,
                          _clip_text(text, 120), PPTX_TITLE_PT, bold=True,
                          font_family=font_family)

    def add_footer(slide) -> None:
        footer = branding.get("footer_text", "Financial Analyst Skill")
        # Блок футера шире прежних 0.9 дюйма: иначе подпись бренда
        # переносится на три строки в углу слайда.
        box = _safe_add_textbox(slide, slide_width - margin - FOOTER_WIDTH_IN,
                                footer_top, FOOTER_WIDTH_IN, 0.3,
                                footer, PPTX_SMALL_PT,
                                color_key="muted", font_family=font_family)
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT

    # Колода по плану: содержание слайдов полностью задано агентом.
    if deck_plan is not None:
        _render_deck_plan(
            presentation, blank_layout, report, deck_plan, mode, chart_specs,
            font_family, presentation_cfg, branding,
            slide_width=slide_width, slide_height=slide_height, margin=margin,
            content_width=content_width, title_top=title_top,
            title_height=title_height, content_top=content_top,
            content_bottom=content_bottom, footer_top=footer_top,
        )
        presentation.save(str(path))
        return path

    # Титульный слайд
    slide = presentation.slides.add_slide(blank_layout)
    add_title(slide, report.title)
    if report.subtitle:
        _safe_add_textbox(slide, margin, title_top + title_height + 0.1, content_width, 0.4,
                          _clip_text(report.subtitle, 120), PPTX_BODY_PT,
                          color_key="secondary", font_family=font_family)
    footer_text = (f"{report_timestamp(report, '%d.%m.%Y')} · "
                   f"financial-analyst {report.meta.get('version', '')}").strip()
    _safe_add_textbox(slide, margin, footer_top, content_width - FOOTER_WIDTH_IN, 0.3,
                      footer_text, PPTX_SMALL_PT, color_key="muted",
                      font_family=font_family)
    add_footer(slide)

    # KPI-слайд для режима board (или когда include_kpi_slide включён)
    include_kpi = presentation_cfg.get("include_kpi_slide", True)
    if include_kpi and report.headline:
        slide = presentation.slides.add_slide(blank_layout)
        add_title(slide, "Ключевые показатели")
        _add_kpi_cards(slide, report.headline[:6], margin, content_top,
                       content_width, content_bottom - content_top, font_family)
        add_footer(slide)

    content_sections = [(name, frame) for name, frame, _ in report.sections
                        if frame is not None and not frame.empty]
    charts = [(name, chart_path) for name, chart_path in report.charts.items()
              if chart_path and Path(chart_path).exists()]

    # §4 Поток board: Titel → KPI → инсайты → водопад/миграция → PAR → 1–2 графика → приложение.
    if mode == "board":
        def section_order(item: tuple[str, object]) -> int:
            name = item[0].lower()
            if any(k in name for k in ("инсайт", "insight", "вывод")):
                return 0
            if any(k in name for k in ("миграц", "водопад", "pvm", "bridge")):
                return 1
            if any(k in name for k in ("пар", "portfolio", "par")):
                return 2
            return 3  # приложение

        def chart_order(item: tuple[str, object]) -> int:
            name = item[0].lower()
            if any(k in name for k in ("миграц", "водопад", "pvm", "bridge")):
                return 0
            if any(k in name for k in ("пар", "portfolio", "par")):
                return 1
            return 2  # остальные графики

        content_sections.sort(key=section_order)
        charts.sort(key=chart_order)

        # Слайд с инсайтами для board-режима
        slides_added = 1  # титльный слайд уже добавлен
        if include_kpi and report.headline:
            slides_added += 1  # KPI-слайд
        insights = getattr(report, "insights", []) or []
        if mode == "board" and insights:
            slide = presentation.slides.add_slide(blank_layout)
            slides_added += 1  # слайд инсайтов
            add_title(slide, "Инсайты и выводы")
            insight_texts = []
            for ins in insights[:4]:
                driver = str(ins.get("driver", "") or "").strip()
                value = str(ins.get("value", "") or "").strip()
                sev = str(ins.get("severity", "") or "").strip()
                if driver and value:
                    insight_texts.append(f"• {driver}: {value} ({sev})")
                elif driver:
                    insight_texts.append(f"• {driver} ({sev})")
            if insight_texts:
                _safe_add_textbox(
                    slide, margin, content_top, content_width,
                    content_bottom - content_top, "\n".join(insight_texts),
                    PPTX_BODY_PT, font_family=font_family
                )
            add_footer(slide)

    # Содержание: не больше строк, чем помещается по высоте.
    if len(content_sections) + len(charts) > 4:
        names = [name for name, _ in content_sections]
        names += [_chart_title(name) for name, _ in charts]
        limit = max(1, int((content_bottom - content_top) // PPTX_LINE_IN))
        slide = presentation.slides.add_slide(blank_layout)
        add_title(slide, "Содержание")
        _safe_add_textbox(slide, margin + 0.2, content_top, content_width - 0.4,
                          content_bottom - content_top, "\n".join(names[:limit]),
                          PPTX_BODY_PT, font_family=font_family)
        add_footer(slide)

    # Режим задаёт плотность таблиц и лимит слайдов.
    max_rows = {"executive": 10, "keynote": 6}.get(mode, 8)
    max_cols = {"executive": 7, "keynote": 5}.get(mode, 6)
    fit_rows = int((content_bottom - content_top - PPTX_TABLE_HEADER_IN) // PPTX_TABLE_ROW_IN)
    max_rows = max(2, min(max_rows, fit_rows))
    max_slides = int(presentation_cfg.get("max_slides", 12))
    slides_limit = max_slides if mode == "board" else None

    slides_added = 1  # титльный слайд уже добавлен
    if include_kpi and report.headline:
        slides_added += 1  # KPI-слайд
    if mode == "board":
        insights = getattr(report, "insights", []) or []
        if insights:
            slides_added += 1  # слайд инсайтов
    if len(content_sections) + len(charts) > 4:
        slides_added += 1  # слайд содержания

    for name, frame in content_sections:
        if slides_limit is not None and slides_added >= slides_limit:
            break
        parts = _split_dataframe_for_slides(frame, max_rows=max_rows, max_cols=max_cols)
        for index, part in enumerate(parts):
            if slides_limit is not None and slides_added >= slides_limit:
                break
            slide = presentation.slides.add_slide(blank_layout)
            slides_added += 1
            title = name if len(parts) == 1 else f"{name} ({index + 1}/{len(parts)})"
            add_title(slide, title)

            _fill_slide_table(slide, part, margin, content_top, content_width,
                              font_family)
            add_footer(slide)

    for name, chart_path in charts:
        if slides_limit is not None and slides_added >= slides_limit:
            break
        slide = presentation.slides.add_slide(blank_layout)
        slides_added += 1
        add_title(slide, _chart_title(name))

        spec = chart_specs.get(name)
        if spec and presentation_cfg.get("native_charts", True):
            _add_native_chart(slide, spec, margin, content_top, content_width,
                              content_bottom - content_top, font_family)
        else:
            # Оставляем место под строку insight в режимах keynote/balanced
            insight = _insight_line(getattr(report, "insights", []))
            reserve = 0.4 if (insight and mode != "executive") else 0.0
            available_height = content_bottom - content_top - reserve

            image_width, image_height = _scaled_image_size(
                Path(chart_path), content_width, max(1.0, available_height)
            )
            left = margin + (content_width - image_width) / 2
            slide.shapes.add_picture(
                str(chart_path), Inches(left), Inches(content_top),
                width=Inches(image_width), height=Inches(image_height)
            )

            if insight and mode != "executive":
                _safe_add_textbox(
                    slide, margin, content_bottom - 0.35, content_width, 0.3,
                    _clip_text(insight, 140), PPTX_SMALL_PT,
                    color_key="secondary", font_family=font_family
                )

        add_footer(slide)

        # Источник данных под графиком
        source = spec.get("source") if spec else ""
        if source:
            _safe_add_textbox(
                slide, margin, content_bottom - 0.3, content_width, 0.25,
                f"Источник: {source}", PPTX_SMALL_PT,
                color_key="muted", font_family=font_family
            )

    # Нативные графики для specs без PNG: ключи chart_specs, которых нет в charts.
    chart_names = {name for name, _ in charts}
    for name, spec in chart_specs.items():
        if slides_limit is not None and slides_added >= slides_limit:
            break
        if name in chart_names:
            continue  # уже есть PNG-версия на этом же слайде
        slide = presentation.slides.add_slide(blank_layout)
        slides_added += 1
        add_title(slide, spec.get("title", _chart_title(name)))
        _add_native_chart(slide, spec, margin, content_top, content_width,
                          content_bottom - content_top, font_family)
        add_footer(slide)

        # Источник данных под нативным графиком
        source = spec.get("source") if spec else ""
        if source:
            _safe_add_textbox(
                slide, margin, content_bottom - 0.3, content_width, 0.25,
                f"Источник: {source}", PPTX_SMALL_PT,
                color_key="muted", font_family=font_family
            )

    presentation.save(str(path))
    return path


# --------------------------------------------------------------------------
# RTF
# --------------------------------------------------------------------------

def _rtf_escape(text: str) -> str:
    """Экранировать всё вне ASCII по спецификации RTF (\\uN со знаковым int16)."""
    out = []
    for char in str(text):
        code = ord(char)
        if char == "\n":
            out.append("\\par\n")
        elif code < 128:
            if char in "\\{}":
                out.append("\\" + char)
            else:
                out.append(char)
        elif code <= 0xFFFF:
            signed_code = code - 65536 if code > 32767 else code
            out.append(f"\\u{signed_code}?")
        else:
            # Суррогатная пара UTF-16 для символов за пределами BMP
            encoded = char.encode("utf-16-le")
            for i in range(0, len(encoded), 2):
                unit = int.from_bytes(encoded[i : i + 2], "little", signed=True)
                out.append(f"\\u{unit}?")
    return "".join(out)


def write_rtf(report: ReportData, path: Path) -> Path:
    lines: list[str] = ["{\\rtf1\\ansi\\deff0"]
    lines.append("{\\fonttbl{\\f0\\fnil\\fcharset0 Segoe UI;}{\\f1\\fmodern\\fcharset0 Courier New;}}")
    lines.append("\\f0\\fs22")

    def para(text: str, bold: bool = False, size: int = 22, font: int = 0) -> None:
        mark = "\\b " if bold else ""
        end = "\\b0" if bold else ""
        lines.append(f"\\f{font}\\fs{size} {mark}{_rtf_escape(text)}{end}\\par")

    para(report.title, bold=True, size=34)
    if report.subtitle:
        para(report.subtitle, size=22)
    para(f"Дата формирования: {report_timestamp(report)}")
    lines.append("\\par")

    def table_text(frame: pd.DataFrame) -> str:
        return frame.to_string(index=False, max_colwidth=40)

    if report.headline:
        para("Ключевые показатели", bold=True, size=26)
        frame = pd.DataFrame(report.headline)
        frame = frame[["label", "value", "unit", "source"]]
        frame.columns = ["Показатель", "Значение", "Ед.", "Источник"]
        lines.append(f"\\f1\\fs16 {_rtf_escape(table_text(frame))}\\f0\\par")

    if report.notes:
        para("Источник данных", bold=True, size=26)
        for item in report.notes:
            para("• " + item)

    if report.assumptions:
        para("Допущения", bold=True, size=26)
        for item in report.assumptions:
            para("• " + item)

    for name, frame, note in report.sections:
        para(name, bold=True, size=26)
        if note:
            para(note)
        if frame is None or frame.empty:
            para("Нет данных для этого раздела.")
            continue
        lines.append(f"\\f1\\fs16 {_rtf_escape(table_text(_table_for_output(frame)))}\\f0\\par")

    if report.warnings:
        para("Ограничения и предупреждения", bold=True, size=26)
        for item in report.warnings:
            para("• " + item)

    if report.quality is not None and not report.quality.empty:
        para("Контроль качества данных", bold=True, size=26)
        lines.append(f"\\f1\\fs16 {_rtf_escape(table_text(report.quality))}\\f0\\par")

    branding = report.meta.get("branding") or {}
    footer_text = branding.get("footer_text", "Financial Analyst Skill")
    para(f"{footer_text}  |  стр. {{PAGE}}", size=16, font=0)

    lines.append("}")
    Path(path).write_text("\n".join(lines), encoding="ascii", errors="replace")
    return path


# --------------------------------------------------------------------------
# Проверка текста
# --------------------------------------------------------------------------

ALLOWED_LATIN = {
    "ltv", "cac", "cpl", "arpu", "arpa", "nim", "roa", "roe", "par", "npl", "dpd",
    "ecl", "kpi", "yoy", "qoq", "mom", "tat", "cagr", "roi", "romi", "cogs",
    "churn", "retention", "tofu", "mofu", "bofu", "abc", "iqr", "mape", "mae",
    "rmse", "arima", "ets", "csv", "excel", "json", "pdf", "docx", "xlsx",
    "pptx", "rtf", "html", "python", "sql", "github", "mit", "api", "id",
    "k-means", "z-score", "b2b", "b2c", "p-value",
    "srm", "cuped", "did", "fdr", "pvm", "rfm", "mase", "smape", "arx",
    "hmac", "hc1", "cli", "sla", "nrr",
    # Финансовые и валютные аббревиатуры
    "rub", "usd", "eur", "opex", "capex", "ebitda", "pd", "lgd", "ead",
    "stage", "plotly", "all", "null", "nan", "nrr", "sla", "p50", "p75", "p90", "p95", "km",
}


_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_INLINE_CODE_RE = re.compile(r"`[^`]*`")


def _strip_code_and_urls(line: str) -> str:
    """Убрать inline-код, URL и fenced-блоки из строки перед проверкой латиницы."""
    line = _INLINE_CODE_RE.sub("", line)
    line = _URL_RE.sub("", line)
    return line


def lint_text(text: str) -> list[str]:
    """Проверить текст на смешение алфавитов, двойные пробелы и латиницу.

    Внутри fenced-блоков `` ``` ``, inline-кода `` `...` `` и URL латиница
    не считается ошибкой: там могут быть имена файлов, колонок, кода.
    """
    issues: list[str] = []
    in_code_block = False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        clean = _strip_code_and_urls(line)
        if re.search(r"[ \t]{2,}\S", clean) and not clean.lstrip().startswith("|"):
            issues.append(f"строка {number}: двойной пробел")
        if line.rstrip() != line:
            issues.append(f"строка {number}: пробел в конце строки")
        for match in re.finditer(r"[A-Za-z\u0410-\u042f\u0430-\u044f\u0401\u0451]+", clean):
            word = match.group()
            latin = any("LATIN" in unicodedata.name(ch, "") for ch in word)
            cyrillic = any("CYRILLIC" in unicodedata.name(ch, "") for ch in word)
            if latin and cyrillic:
                issues.append(f"строка {number}: смешение алфавитов в слове {word!r}")
        for match in re.finditer(r"\b[A-Za-z][A-Za-z0-9-]+\b", clean):
            word = match.group()
            if word.lower() not in ALLOWED_LATIN:
                issues.append(f"строка {number}: латиница вне терминов — {word!r}")
    return issues


# --------------------------------------------------------------------------
# Сборка
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# HTML (статический отчёт; интерактивный дашборд собирает visuals.py)
# --------------------------------------------------------------------------

def write_html(report: ReportData, path: Path) -> Path:
    import base64
    import html as html_lib

    def table_html(frame: pd.DataFrame) -> str:
        numeric = _numeric_positions(frame)
        view = _table_for_output(frame)

        def cell_class(index: int) -> str:
            return ' class="num"' if index in numeric else ""

        head = "".join(
            f"<th{cell_class(index)}>{html_lib.escape(str(column))}</th>"
            for index, column in enumerate(view.columns)
        )
        body = "".join(
            "<tr>" + "".join(
                f"<td{cell_class(index)}>{html_lib.escape(str(value))}</td>"
                for index, value in enumerate(row)
            ) + "</tr>"
            for row in view.values
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    parts: list[str] = []
    if report.headline:
        parts.append("<h2>Ключевые показатели</h2>")
        parts.append(table_html(pd.DataFrame(report.headline)[["label", "value", "unit", "source"]]))
    if report.notes:
        parts.append("<h2>Источник данных</h2><ul>")
        parts.extend(f"<li>{html_lib.escape(item)}</li>" for item in report.notes)
        parts.append("</ul>")
    if report.assumptions:
        parts.append("<h2>Допущения</h2><ul>")
        parts.extend(f"<li>{html_lib.escape(item)}</li>" for item in report.assumptions)
        parts.append("</ul>")
    for name, frame, note in report.sections:
        parts.append(f"<h2>{html_lib.escape(name)}</h2>")
        if note:
            parts.append(f"<p class='note'>{html_lib.escape(note)}</p>")
        if frame is None or frame.empty:
            parts.append("<p>Нет данных для этого раздела.</p>")
        else:
            parts.append(table_html(frame))
    if report.warnings:
        parts.append("<h2>Ограничения и предупреждения</h2><ul>")
        parts.extend(f"<li>{html_lib.escape(item)}</li>" for item in report.warnings)
        parts.append("</ul>")
    if report.quality is not None and not report.quality.empty:
        parts.append("<h2>Контроль качества данных</h2>")
        parts.append(table_html(report.quality))
    for name, chart in report.charts.items():
        if chart and Path(chart).exists():
            encoded = base64.b64encode(Path(chart).read_bytes()).decode("ascii")
            parts.append(f"<h2>{html_lib.escape(_chart_title(name))}</h2>"
                         f"<img alt='{html_lib.escape(name)}' src='data:image/png;base64,{encoded}'>")

    document = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html_lib.escape(report.title)}</title>
<style>
 body {{ margin:0; padding:24px; background:#f8f9fa; color:#1f2937;
         font-family:"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }}
 main {{ max-width:1200px; margin:0 auto; }}
 h1 {{ font-size:26px; margin:0 0 4px; }}
 h2 {{ font-size:17px; margin:26px 0 10px; color:#374151; }}
 .meta {{ color:#6b7280; font-size:13px; margin-bottom:18px; }}
 .note {{ color:#6b7280; font-size:13px; }}
 table {{ width:100%; border-collapse:collapse; background:#fff; font-size:13px; }}
 th {{ text-align:left; background:#f3f4f6; padding:9px; border-bottom:1px solid #e5e7eb; }}
 td {{ padding:8px 9px; border-bottom:1px solid #eef1f4; }}
 td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
 tr:hover td {{ background:#f9fafb; }}
 img {{ max-width:100%; height:auto; background:#fff; border:1px solid #e5e7eb; border-radius:8px; }}
 ul {{ background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:14px 14px 14px 30px; }}
 @media (max-width:640px) {{ body {{ padding:12px; }} table {{ font-size:12px; }} }}
</style></head>
<body><main>
<h1>{html_lib.escape(report.title)}</h1>
<div class="meta">{html_lib.escape(report.subtitle)} · сформировано {report_timestamp(report)}</div>
{''.join(parts)}
</main></body></html>"""
    path.write_text(document, encoding="utf-8")
    return path


def _chart_title(name: str) -> str:
    return f"График: {name}"


def report_timestamp(report: ReportData, fmt: str = "%d.%m.%Y %H:%M") -> str:
    """Единая дата формирования отчёта.

    Берётся из ``meta`` (её же пишет `metrics.json`), поэтому DOCX, PDF, XLSX,
    PPTX, RTF и HTML показывают одно и то же время, а не шесть разных секунд.
    """
    from datetime import datetime
    generated_at = report.meta.get("generated_at")
    if generated_at:
        try:
            # Parse ISO format: YYYY-MM-DDTHH:MM:SS
            dt = datetime.fromisoformat(str(generated_at).replace('Z', '+00:00'))
        except (ValueError, AttributeError):
            dt = datetime.now()
    else:
        dt = datetime.now()

    # Format without strftime to avoid locale issues
    if fmt == "%d.%m.%Y %H:%M":
        return f"{dt.day:02d}.{dt.month:02d}.{dt.year:04d} {dt.hour:02d}:{dt.minute:02d}"
    elif fmt == "%d.%m.%Y":
        return f"{dt.day:02d}.{dt.month:02d}.{dt.year:04d}"
    else:
        # Fallback to strftime for other formats
        return dt.strftime(fmt)


WRITERS = {
    "docx": write_docx,
    "pdf": write_pdf,
    "xlsx": write_xlsx,
    "pptx": write_pptx,
    "rtf": write_rtf,
}


def write_reports(report: ReportData, out_dir: Path, formats: list[str]) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    created: dict[str, Path] = {}
    unknown = sorted(set(formats) - set(WRITERS))
    if unknown:
        raise ValueError(f"Неизвестные форматы: {', '.join(unknown)}. Доступны: {', '.join(WRITERS)}")
    for name in formats:
        path = out_dir / f"financial_analyst_report.{name}"
        WRITERS[name](report, path)
        created[name] = path
    return created


STATUS_TITLES = {"pass": "пройдено", "warn": "предупреждение", "fail": "ошибка"}

CHECK_TITLES = {
    "unknown_tables": "Нераспознанные таблицы",
    "portfolio_pk_unique": "Уникальность account_id",
    "portfolio_balance_non_negative": "Отрицательные остатки портфеля",
    "portfolio_dpd_non_negative": "Отрицательная просрочка (dpd)",
    "portfolio_dpd_missing": "Пропуски dpd в портфеле",
    "portfolio_fk_clients": "Связь портфеля с clients",
    "portfolio_fk_products": "Связь портфеля с products",
    "portfolio_dpd_bucket_consistent": "Согласованность dpd и par_bucket",
    "clients_pk_unique": "Уникальность client_id",
    "products_pk_unique": "Уникальность product_code",
    "sales_pk_unique": "Уникальность application_id",
    "sales_amount_non_negative": "Отрицательные суммы в заявках",
    "finance_grain_unique": "Уникальность period + product_code",
    "finance_periods_parsed": "Разбор периодов finance",
    "macro_survey_rows": "Непустая выгрузка опросов",
    "macro_survey_periods": "Разбор периодов macro_survey",
    "macro_survey_values": "Числовые значения macro_survey",
}


def check_title(check_id: str) -> str:
    """Понятная подпись проверки; служебный код остаётся отдельной колонкой."""
    if check_id in CHECK_TITLES:
        return CHECK_TITLES[check_id]
    if check_id.endswith("_required_columns"):
        return f"Обязательные колонки: {check_id[:-len('_required_columns')]}"
    if check_id.endswith("_periods"):
        return f"Разбор периодов: {check_id[:-len('_periods')]}"
    return check_id


def quality_frame(report: QualityReport) -> pd.DataFrame:
    return pd.DataFrame([
        {"Проверка": check_title(check.check_id), "Код": check.check_id,
         "Статус": STATUS_TITLES.get(check.status, check.status), "Детали": check.detail}
        for check in report.checks
    ])
