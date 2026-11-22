from io import BytesIO
from openpyxl import load_workbook
import pytest
from app.services.studio_report import render_report


def test_excel_preserves_filtered_values_and_blocks_formulas():
    stream, mime = render_report("Reviewed results", ["Paper", "Seats"], [["AI, practical", 30], ["=HYPERLINK(1)", 2]], "xlsx")
    sheet = load_workbook(stream).active
    assert sheet is not None
    assert sheet.max_row == 3
    assert sheet.cell(2, 1).value == "AI, practical"
    assert sheet.cell(2, 2).value == 30
    assert str(sheet.cell(3, 1).value).startswith("'=")
    assert sheet.freeze_panes == "A2"
    assert "spreadsheetml" in mime


def test_pdf_is_readable_and_contains_reviewed_values():
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    stream, mime = render_report("Reviewed seating", ["Room", "Students"], [["LAB-TEST", 30]], "pdf")
    pdf = fitz.open(stream=stream.getvalue(), filetype="pdf")
    assert "LAB-TEST" in pdf[0].get_text()
    assert mime == "application/pdf"


@pytest.mark.parametrize("headers,rows,format", [([],[],"xlsx"),(["A"],[[1,2]],"xlsx"),(["A"],[[1]],"exe")])
def test_export_rejects_invalid_shapes_and_formats(headers, rows, format):
    with pytest.raises(ValueError):
        render_report("Invalid", headers, rows, format)
