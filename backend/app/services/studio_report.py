"""Exports the exact reviewed/filtered rows, including unsaved draft results."""
from io import BytesIO
from xml.sax.saxutils import escape  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml -- string escaping only for ReportLab Paragraph markup; no XML parsing occurs
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, PatternFill, Alignment, Color
from reportlab.lib import colors  # type: ignore
from app.core.security_mitigations import apply_pillow_imagemath_mitigation as _apply_pillow_mitigation
_apply_pillow_mitigation()
from reportlab.lib.pagesizes import A3, landscape  # type: ignore
from reportlab.lib.styles import getSampleStyleSheet  # type: ignore
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer  # type: ignore


def safe_cell(value):
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def render_report(title, headers, rows, format):
    if not headers or len(headers) > 20 or len(rows) > 5000 or any(len(row) != len(headers) for row in rows):
        raise ValueError("Report requires 1–20 columns, at most 5000 rows and consistent row widths")
    if any(len(str(cell)) > 4000 for row in [headers, *rows] for cell in row):
        raise ValueError("Report cells must be at most 4000 characters")
    output = BytesIO()
    if format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        if sheet is None:
            sheet = workbook.create_sheet("Results")
        sheet.title = "Results"
        sheet.append([safe_cell(c) for c in headers])
        for row in rows:
            sheet.append([safe_cell(c) for c in row])
        for cell in sheet[1]:
            cell.font = Font(bold=True, color=Color(theme=0))
            cell.fill = PatternFill("solid", fgColor=Color(theme=4))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for idx, column in enumerate(sheet.columns, start=1):
            letter = get_column_letter(idx)
            sheet.column_dimensions[letter].width = min(55, max(14, max(len(str(c.value or "")) for c in column) + 2))
            for cell in column:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        workbook.save(output)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format == "pdf":
        if len(rows) > 1000:
            raise ValueError("PDF supports up to 1000 filtered rows; use Excel for larger reports")
        styles = getSampleStyleSheet()
        style = styles["BodyText"]
        style.fontSize, style.leading = 7, 10
        document = SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
        data = [[Paragraph(escape(str(c)), style) for c in row] for row in [headers, *rows]]
        table = Table(data, colWidths=[(landscape(A3)[0] - 48) / len(headers)] * len(headers), repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.whitesmoke),
            ("VALIGN", (0,0), (-1,-1), "TOP"), ("LINEBELOW", (0,0), (-1,-1), .3, colors.lightgrey),
            ("LEFTPADDING", (0,0), (-1,-1), 6), ("RIGHTPADDING", (0,0), (-1,-1), 6),
            ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6)]))
        document.build([Paragraph(escape(title), styles["Title"]), Paragraph(f"{len(rows)} records · Filtered report", styles["Normal"]), Spacer(1,12), table])
        mime = "application/pdf"
    else:
        raise ValueError("Unsupported report format")
    output.seek(0)
    return output, mime
