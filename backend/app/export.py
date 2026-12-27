"""One report, three files."""

import csv
import io
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

TEAL = colors.HexColor("#0f766e")
PDF_ROWS = 2000
TYPES = {"csv": "text/csv", "pdf": "application/pdf",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def safe(value):
    """Keep a spreadsheet from running a vendor-supplied string as a formula."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def to_csv(report):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([safe(c) for c in report["columns"]])
    writer.writerows([[safe(v) for v in row] for row in report["rows"]])
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(report):
    book = Workbook()
    about = book.active
    about.title = "Summary"
    lines = [["BackupWrap", report["title"]], ["Organization", report["organization"]], ["Period", report["period"]],
             ["Generated", report["generated"]]]
    lines += [["Filter: " + k, v] for k, v in report["filters"].items()]
    lines += [[]] + [[m["label"], m["value"], m["definition"]] for m in report["summary"]]
    lines += [[]] + [["Data", f] for f in report["freshness"]] + [["Note", n] for n in report["notes"]]
    for line in lines:
        about.append([safe(v) for v in line])
    about.column_dimensions["A"].width, about.column_dimensions["B"].width = 30, 40
    data = book.create_sheet("Data")
    data.append(report["columns"])
    for row in report["rows"]:
        data.append([safe(v) for v in row])
    for cell in data[1]:
        cell.font = Font(bold=True)
    data.freeze_panes = "A2"
    for index, column in enumerate(data.columns):
        data.column_dimensions[column[0].column_letter].width = 48 if index == 0 else 20
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def to_pdf(report):
    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=7.5, leading=9)
    text = lambda value, style=small: Paragraph(escape(str(value)), style)
    out = io.BytesIO()
    page = landscape(A4)
    document = SimpleDocTemplate(out, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=18 * mm,
                                 bottomMargin=16 * mm, title=f"{report['title']} - {report['organization']}")
    width = page[0] - 28 * mm
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dce3e9")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                       ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf1f4"))])
    story = [text(report["title"], styles["Title"]),
             text(f"{report['organization']}  ·  {report['period']}  ·  generated {report['generated']}", styles["BodyText"])]
    if report["filters"]:
        story.append(text("Filters: " + ", ".join(f"{k} = {v}" for k, v in report["filters"].items())))
    if report["summary"]:
        story += [Spacer(1, 4 * mm), text("Summary", styles["Heading2"]),
                  LongTable([[text("Measure"), text("Value"), text("How it is calculated")]] +
                            [[text(m["label"]), text(m["value"]), text(m["definition"])] for m in report["summary"]],
                            colWidths=[width * 0.22, width * 0.12, width * 0.66], style=grid, repeatRows=1)]
    values = [(label, value) for label, value in report["chart"] if value is not None][-31:]
    if values:
        drawing, bars = Drawing(width, 55 * mm), VerticalBarChart()
        bars.x, bars.y, bars.width, bars.height = 28, 18, width - 40, 55 * mm - 26
        bars.data = [[v for _, v in values]]
        bars.categoryAxis.categoryNames = [label for label, _ in values]
        bars.categoryAxis.labels.fontSize = 6
        bars.valueAxis.valueMin, bars.valueAxis.valueMax, bars.valueAxis.valueStep = 0, 100, 25
        bars.bars[0].fillColor = TEAL
        drawing.add(bars)
        story += [Spacer(1, 4 * mm), text("RPO compliance by day (%)", styles["Heading2"]), drawing]
    story += [Spacer(1, 4 * mm), text("Detail", styles["Heading2"])]
    rows = report["rows"][:PDF_ROWS]
    if rows:
        count = len(report["columns"])
        story.append(LongTable([[text(c) for c in report["columns"]]] + [[text(v) for v in row] for row in rows],
                               colWidths=[width / count] * count, style=grid, repeatRows=1))
        if len(report["rows"]) > PDF_ROWS:
            story.append(text(f"The PDF holds the first {PDF_ROWS} rows. Export CSV or Excel for all of them."))
    else:
        story.append(text("Nothing to report for this period and these filters."))
    story += [Spacer(1, 4 * mm), text("Data freshness and limitations", styles["Heading2"])]
    story += [text(line) for line in report["freshness"] + report["notes"]]

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(TEAL)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(14 * mm, page[1] - 11 * mm, "BackupWrap")
        canvas.setFillColor(colors.HexColor("#526270"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawRightString(page[0] - 14 * mm, 9 * mm, f"Page {doc.page}")
        canvas.drawString(14 * mm, 9 * mm, f"{report['organization']} · {report['generated']}")
        canvas.restoreState()

    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return out.getvalue()


def render(report, format):
    return {"csv": to_csv, "xlsx": to_xlsx, "pdf": to_pdf}[format](report)
