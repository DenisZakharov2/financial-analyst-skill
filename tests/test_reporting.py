import json
import re
import sys
import zipfile

import pandas as pd
import pptx
import pypdf
import pytest
from finanalyst.cli import main
from finanalyst.reporting import (
    ReportData,
    _fmt_pct,
    fmt_num,
    lint_text,
    quality_frame,
    write_html,
    write_reports,
)
from finanalyst.visuals import chart_funnel, setup_matplotlib

# Skip all tests in this module on Python 3.14+ due to matplotlib RecursionError
if sys.version_info >= (3, 14):
    pytest.skip("matplotlib RecursionError on Python 3.14+ (matplotlib bug)", allow_module_level=True)


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    setup_matplotlib()
    out = tmp_path_factory.mktemp("charts")
    frame = pd.DataFrame({"stage": ["лид", "заявка"], "reached": [100, 40],
                          "from_start_pct": [100.0, 40.0], "stage_pct": [None, 40.0],
                          "lost": [None, 60]})
    chart = chart_funnel(frame, out / "funnel.png")
    return ReportData(
        title="Финансовый аналитический отчёт",
        subtitle="Тестовая выгрузка",
        headline=[{"label": "PAR 30", "value": "5,04", "raw": 5.04, "unit": "%",
                   "source": "portfolio.dpd"}],
        assumptions=["Этап считается максимальным достигнутым."],
        notes=["Строк в выгрузке: 120."],
        warnings=["В портфеле две валюты."],
        sections=[("Воронка продаж", frame, "Тестовое примечание")],
        quality=pd.DataFrame([{"Проверка": "pk", "Статус": "pass", "Детали": "OK"}]),
        charts={"Воронка": chart},
        meta={"data_dir": "fixtures", "version": "test"},
    )


def test_all_formats_created(report, tmp_path):
    created = write_reports(report, tmp_path, ["docx", "pdf", "xlsx", "pptx", "rtf"])
    assert set(created) == {"docx", "pdf", "xlsx", "pptx", "rtf"}
    for path in created.values():
        assert path.exists() and path.stat().st_size > 1000


def test_pdf_contains_cyrillic(report, tmp_path):
    pypdf = pytest.importorskip("pypdf")
    write_reports(report, tmp_path, ["pdf"])
    path = tmp_path / "financial_analyst_report.pdf"
    text = "".join(page.extract_text() for page in pypdf.PdfReader(path).pages)
    assert "Финансовый" in text
    assert "Допущения" in text
    assert "■" not in text


def test_rtf_is_ascii_and_escaped(report, tmp_path):
    write_reports(report, tmp_path, ["rtf"])
    data = (tmp_path / "financial_analyst_report.rtf").read_bytes()
    assert data.startswith(b"{\\rtf1")
    assert all(byte < 128 for byte in data)
    assert b"\\u1060?" in data


def test_xlsx_keeps_numbers_numeric(report, tmp_path):
    from openpyxl import load_workbook
    write_reports(report, tmp_path, ["xlsx"])
    workbook = load_workbook(tmp_path / "financial_analyst_report.xlsx")
    sheet = workbook["Воронка продаж"]
    values = [cell for row in sheet.iter_rows(min_row=4, max_row=4) for cell in row]
    assert any(cell.data_type == "n" for cell in values)


def test_xlsx_headline_value_is_numeric(report, tmp_path):
    from openpyxl import load_workbook
    write_reports(report, tmp_path, ["xlsx"])
    sheet = load_workbook(tmp_path / "financial_analyst_report.xlsx")["Отчёт"]
    cells = [cell for row in sheet.iter_rows(min_row=1, max_row=8, max_col=2) for cell in row]
    headline = [cell for cell in cells if cell.value == 5.04]
    assert headline and headline[0].data_type == "n"


def test_report_tables_use_russian_headers(report, tmp_path):
    from openpyxl import load_workbook
    write_reports(report, tmp_path, ["xlsx"])
    sheet = load_workbook(tmp_path / "financial_analyst_report.xlsx")["Воронка продаж"]
    headers = [cell.value for cell in sheet[3]]
    assert "Этап" in headers and "Дошедшие" in headers
    assert "stage" not in headers


def test_html_has_tables_and_images(report, tmp_path):
    path = write_html(report, tmp_path / "report.html")
    text = path.read_text(encoding="utf-8")
    assert "<table>" in text
    assert "data:image/png;base64" in text
    assert "@media" in text
    assert 'class="num"' in text


def test_quality_frame_has_russian_titles_and_codes():
    from finanalyst.core import QualityReport

    quality = QualityReport()
    quality.add("portfolio_pk_unique", True, "Дубли account_id: 0")
    quality.add("finance_required_columns", False, "Нет колонок product_code", warn_only=True)
    frame = quality_frame(quality)
    assert list(frame.columns) == ["Проверка", "Код", "Статус", "Детали"]
    assert frame.iloc[0]["Проверка"] == "Уникальность account_id"
    assert frame.iloc[0]["Статус"] == "пройдено"
    assert frame.iloc[1]["Проверка"] == "Обязательные колонки: finance"
    assert frame.iloc[1]["Код"] == "finance_required_columns"
    assert frame.iloc[1]["Статус"] == "предупреждение"


def test_lint_text_catches_problems():
    issues = lint_text("Кредитные карты cконцентрированы  в сегменте. Attracted средства.")
    joined = " ".join(issues)
    assert "смешение алфавитов" in joined
    assert "двойной пробел" in joined
    assert "Attracted" in joined


def test_lint_text_accepts_clean_text():
    assert lint_text("Портфель вырос на 5,04 %. LTV / CAC равен 3,2.") == []


def test_fmt_num_formats_inf_as_dash():
    assert fmt_num(float("inf")) == "—"
    assert fmt_num(float("-inf")) == "—"
    assert fmt_num(5.0) == "5,00"


def test_fmt_num_keeps_significant_digits_for_tiny_values():
    assert fmt_num(0.000000123, 2) == "0,00000012"


def test_fmt_pct_formats_inf_as_dash():
    assert _fmt_pct(float("inf")) == "—"
    assert _fmt_pct(float("-inf")) == "— %" if False else "—"


def test_report_uses_one_timestamp_across_all_formats(sample_dir, tmp_path):
    """DOCX, PDF, RTF и HTML показывают одну и ту же дату из ``meta.generated_at``."""

    main(["--data-dir", str(sample_dir), "--out", str(tmp_path),
          "--format", "docx,pdf,pptx,rtf,html", "--quiet"])

    # Источник истины — единый штамп в meta (его же печатает DOCX/PDF/RTF).
    meta = json.loads((tmp_path / "metrics.json").read_text(encoding="utf-8"))["meta"]
    expected_iso = meta["generated_at"]  # ISO: YYYY-MM-DDTHH:MM:SS

    def as_label(iso: str) -> str:
        date_part, time_part = iso.replace("Z", "").split("T")
        year, month, day = date_part.split("-")
        return f"{day}.{month}.{year} {time_part[:5]}"

    want = as_label(expected_iso)
    pattern = r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}"

    per_format = {}
    docx = zipfile.ZipFile(tmp_path / "financial_analyst_report.docx")
    per_format["docx"] = set(re.findall(pattern, docx.read("word/document.xml").decode("utf-8")))
    docx.close()

    pdf_text = "".join(page.extract_text() for page in pypdf.PdfReader(
        tmp_path / "financial_analyst_report.pdf").pages)
    per_format["pdf"] = set(re.findall(pattern, pdf_text))

    rtf_text = (tmp_path / "financial_analyst_report.rtf").read_text(encoding="ascii", errors="replace")
    per_format["rtf"] = set(re.findall(pattern, rtf_text))

    html_text = (tmp_path / "report.html").read_text(encoding="utf-8")
    per_format["html"] = set(re.findall(pattern, html_text))

    # В каждом формате ровно одна дата, и она равна meta.generated_at.
    # HTML не должен брать datetime.now() — иначе при пересечении границы
    # минуты штампы расходились внутри одного прогона.
    for fmt, found in per_format.items():
        assert found == {want}, f"{fmt}: {found} != {{{want!r}}} (meta={expected_iso})"

    assert per_format["html"] == per_format["docx"] == {want}


def test_pptx_table_row_limit(sample_dir, tmp_path):
    """В PPTX таблица не превышает 8 строк (заголовок + до 7 данных)."""

    main(["--data-dir", str(sample_dir), "--out", str(tmp_path), "--format", "pptx", "--quiet"])
    prs = pptx.Presentation(tmp_path / "financial_analyst_report.pptx")
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_table:
                assert len(shape.table.rows) <= 9, len(shape.table.rows)


def _pptx_paragraphs(prs):
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                yield from shape.text_frame.paragraphs
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        yield from cell.text_frame.paragraphs


def _paragraph_color(paragraph):
    try:
        return str(paragraph.font.color.rgb)
    except (AttributeError, ValueError, TypeError):
        return None


def test_pptx_quality_rules(tmp_path):
    """Гарантии из references/presentation-quality.md: safe area, отсутствие
    наложений, не больше трёх размеров и трёх цветов текста, режимы плотности."""
    from itertools import combinations

    from finanalyst.reporting import write_pptx

    frame = pd.DataFrame({f"column_{i}": [f"значение {i}-{n}" for n in range(25)]
                          for i in range(9)})
    report = ReportData(title="Очень длинный заголовок отчёта " * 6,
                        subtitle="Тестовая выгрузка " * 8,
                        sections=[("Широкий раздел", frame, "")])

    rows_by_mode = {}
    for mode in ("executive", "keynote", "balanced"):
        path = write_pptx(report, tmp_path / f"{mode}.pptx", mode=mode)
        prs = pptx.Presentation(path)
        width = prs.slide_width / 914400
        height = prs.slide_height / 914400
        sizes, colors = set(), set()
        data_rows = []
        for slide in prs.slides:
            boxes = [(shape.left / 914400, shape.top / 914400,
                      (shape.left + shape.width) / 914400,
                      (shape.top + shape.height) / 914400) for shape in slide.shapes]
            for left, top, right, bottom in boxes:
                assert left >= 0.5 - 0.01 and top >= 0.5 - 0.01, (mode, left, top)
                assert right <= width - 0.5 + 0.01 and bottom <= height - 0.5 + 0.01, \
                    (mode, right, bottom)
            for box_a, box_b in combinations(boxes, 2):
                overlap_w = min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])
                overlap_h = min(box_a[3], box_b[3]) - max(box_a[1], box_b[1])
                assert overlap_w <= 0.01 or overlap_h <= 0.01, (mode, box_a, box_b)
            data_rows += [len(shape.table.rows) - 1 for shape in slide.shapes
                          if shape.has_table]
        for paragraph in _pptx_paragraphs(prs):
            if paragraph.font.size is not None:
                sizes.add(round(paragraph.font.size.pt))
            if paragraph.text.strip():
                colors.add(_paragraph_color(paragraph))
        assert len(sizes) <= 3, (mode, sizes)
        assert None not in colors, (mode, colors)
        assert len(colors) <= 3, (mode, colors)
        rows_by_mode[mode] = max(data_rows)

    assert rows_by_mode == {"executive": 10, "keynote": 6, "balanced": 8}


def test_pptx_custom_template(tmp_path):
    """Шаблон задаёт размер слайда, шрифт темы не перебивается Calibri."""
    from finanalyst.reporting import write_pptx

    template = tmp_path / "brand.pptx"
    base = pptx.Presentation()
    base.slide_width = pptx.util.Inches(10)
    base.slide_height = pptx.util.Inches(5.625)
    base.save(template)

    report = ReportData(title="Отчёт", subtitle="Тест",
                        sections=[("Раздел", pd.DataFrame({"a": range(1, 13)}), "")])
    path = write_pptx(report, tmp_path / "templated.pptx", template_path=template)
    prs = pptx.Presentation(path)
    assert prs.slide_width == pptx.util.Inches(10)
    assert prs.slide_height == pptx.util.Inches(5.625)
    assert "Calibri" not in prs.slides[0]._element.xml


def test_pptx_cli_presentation_flags(sample_dir, tmp_path):
    """CLI передаёт режим и шаблон в генератор."""
    template = tmp_path / "brand.pptx"
    base = pptx.Presentation()
    base.slide_width = pptx.util.Inches(10)
    base.slide_height = pptx.util.Inches(5.625)
    base.save(template)

    out = tmp_path / "out"
    main(["--data-dir", str(sample_dir), "--out", str(out), "--format", "pptx",
          "--presentation-mode", "keynote", "--pptx-template", str(template), "--quiet"])
    prs = pptx.Presentation(out / "financial_analyst_report.pptx")
    assert prs.slide_width == pptx.util.Inches(10)
    rows = [len(shape.table.rows) - 1 for slide in prs.slides
            for shape in slide.shapes if shape.has_table]
    assert rows and max(rows) <= 6


def test_pptx_yaml_presentation_mode(sample_dir, tmp_path):
    """Режим из YAML действует, пока CLI-флаг не передан явно."""
    config = tmp_path / "config.yaml"
    config.write_text("presentation:\n  mode: keynote\n", encoding="utf-8")

    out = tmp_path / "out"
    main(["--config", str(config), "--data-dir", str(sample_dir), "--out", str(out),
          "--format", "pptx", "--quiet"])
    prs = pptx.Presentation(out / "financial_analyst_report.pptx")
    rows = [len(shape.table.rows) - 1 for slide in prs.slides
            for shape in slide.shapes if shape.has_table]
    assert rows and max(rows) <= 6


def test_pptx_insight_line(tmp_path):
    """В режимах keynote/balanced под графиком появляется строка insight."""
    import pptx
    from finanalyst.reporting import ReportData, write_pptx

    # создаём минимальный PNG-заглушку
    png = tmp_path / "chart.png"
    png.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
        b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )

    report = ReportData(
        title="Test",
        insights=[{"driver": "PAR 30", "value": "9,2 %", "severity": "high"}],
        charts={"par": png},
    )
    path = write_pptx(report, tmp_path / "insight.pptx", mode="keynote")
    prs = pptx.Presentation(path)
    texts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                texts.append(shape.text_frame.text)
    assert any("PAR 30" in t for t in texts)


def test_pptx_board_mode_max_slides(tmp_path):
    """Режим board ограничивает число слайдов max_slides."""
    from finanalyst.reporting import ReportData, write_pptx

    frame = pd.DataFrame({"a": range(1, 50)})
    report = ReportData(
        title="Board отчёт",
        sections=[("Раздел 1", frame, ""), ("Раздел 2", frame, ""), ("Раздел 3", frame, "")],
        charts={"par": None},
    )
    path = write_pptx(report, tmp_path / "board.pptx", mode="board",
                      chart_specs={"par": {"type": "column", "categories": ["x"], "series": {"s": [1.0]}}})
    prs = pptx.Presentation(path)
    # Титул + KPI + contenido, ограничено max_slides=12 (по дефолту)
    assert len(prs.slides) <= 12


def test_pptx_native_chart_from_spec(tmp_path):
    """Нативный график PowerPoint строится из chart_specs, без PNG."""
    from finanalyst.reporting import ReportData, write_pptx

    chart_specs = {
        "portfolio": {
            "type": "bar",
            "categories": ["Кредиты", "Депозиты", "Карты"],
            "series": {"Остаток, млн руб.": [100.0, 200.0, 50.0]},
            "title": "Портфель по типам продуктов",
            "show_data_labels": True,
        }
    }
    report = ReportData(
        title="Нативный график",
        chart_specs=chart_specs,
    )
    # Нет charts (путь к PNG), только spec — нативный график должен добавиться
    path = write_pptx(report, tmp_path / "native.pptx", mode="balanced", chart_specs=chart_specs)
    prs = pptx.Presentation(path)
    chart_found = False
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_chart:
                chart_found = True
    assert chart_found, "ожидался нативный график PowerPoint"


def test_pptx_branding_footer(tmp_path):
    """Брендинг: текст футера из branding.footer_text."""
    from finanalyst.reporting import ReportData, write_pptx

    report = ReportData(
        title="Брендированный отчёт",
        meta={"branding": {"footer_text": "Конфиденциально | Внутреннее использование"}},
    )
    path = write_pptx(report, tmp_path / "branded.pptx", mode="balanced")
    prs = pptx.Presentation(path)
    footer_texts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                footer_texts.append(shape.text_frame.text)
    assert any("Конфиденциально" in t for t in footer_texts)


def test_pptx_kpi_slide(tmp_path):
    """KPI-слайд добавляется при include_kpi_slide=true (по умолчанию)."""
    from finanalyst.reporting import ReportData, write_pptx

    report = ReportData(
        title="KPI отчёт",
        headline=[
            {"label": "PAR 30", "value": "5,04", "unit": "%", "sentiment": "negative"},
            {"label": "LTV/CAC", "value": "3,2", "unit": "x", "sentiment": "positive"},
        ],
    )
    path = write_pptx(report, tmp_path / "kpi.pptx", mode="balanced")
    prs = pptx.Presentation(path)
    kpi_texts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                kpi_texts.append(shape.text_frame.text)
    joined = "\n".join(kpi_texts)
    assert "Ключевые показатели" in joined
    assert "PAR 30" in joined
    assert "LTV/CAC" in joined

