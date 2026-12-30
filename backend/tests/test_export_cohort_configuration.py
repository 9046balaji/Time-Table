from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.services.export_service import ExportService
from parser.excel_exporter import ExcelTimetableExporter


def test_cohort_group_key_round_trips_custom_shift_and_rejects_display_names():
    key = ExportService._cohort_group_key(14, 205, 4, "evening-shift_ß")

    assert ExportService._parse_cohort_group_key(key) == (14, 205, 4, "EVENING-SHIFT_ß".upper())
    assert ExportService._parse_cohort_group_key("II_AIML") is None
    assert ExportService._parse_cohort_group_key("b0-y205-l4-code-RVZOT05J") is None


class _ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def all(self):
        return self.value


class _FakeDb:
    info = {"institution_id": 77}

    def __init__(self, results):
        self.results = list(results)

    async def execute(self, _statement):
        return _ScalarResult(self.results.pop(0))


@pytest.mark.anyio
async def test_cohort_list_uses_version_scoped_branch_and_section_ids():
    db = _FakeDb([
        202,
        [
            (1, "Same display name", 4, 10, "CS", "Computer Science", 202, 2026, 1, "2026–27 Sem 1", "REGULAR"),
            (2, "Same display name", 4, 11, "DS", "Data Science", 202, 2026, 1, "2026–27 Sem 1", "EVENING"),
        ],
    ])

    groups = await ExportService.list_cohort_groups(db, version_id=991)

    assert len(groups) == 2
    assert groups[0]["section_ids"] == [1]
    assert groups[1]["section_ids"] == [2]
    assert groups[0]["key"] != groups[1]["key"]
    assert groups[0]["shift_code"] == "REGULAR"
    assert groups[1]["shift_code"] == "EVENING"


def test_dynamic_cohort_export_uses_section_ids_and_never_reads_the_source_workbook():
    exporter = ExcelTimetableExporter(
        operating_days=["MON"],
        time_slots=[{"day": "MON", "period": 1, "start_time": "08:00", "end_time": "09:00"}],
        title_banner="Synthetic Institution Timetable",
    )
    data = {
        "slots": [
            {"section_id": 10, "section": "Shared Name", "day": "MON", "period": 1, "subject": "SELECTED_COURSE"},
            {"section_id": 11, "section": "Shared Name", "day": "MON", "period": 1, "subject": "OTHER_TENANT_COURSE"},
        ]
    }

    content = exporter.export_cohort_excel(
        "b10-y202-l4-code-UkVHVUxBUg",
        data,
        target_sections=[{"id": 10, "name": "Shared Name"}],
        cohort_label="CS · 2026–27 Sem 1 · Year 4 · REGULAR",
    )

    workbook = load_workbook(BytesIO(content), data_only=True)
    assert workbook.sheetnames[:2] == ["Cohort Stacked Master View", "Shared Name"]
    assert workbook["_TT_ROUNDTRIP"].sheet_state == "veryHidden"
    values = [cell.value for sheet in workbook.worksheets for row in sheet.iter_rows() for cell in row]
    assert "SELECTED_COURSE" in values
    assert "OTHER_TENANT_COURSE" not in values


def test_unknown_cohort_does_not_fall_back_to_college_a_template():
    exporter = ExcelTimetableExporter()

    with pytest.raises(ValueError, match="Unknown cohort export key"):
        exporter.export_cohort_excel("UNKNOWN_BRANCH", {"slots": []})


def test_generic_export_omits_vfstr_master_tabs_and_keeps_duplicate_names_by_section_id():
    exporter = ExcelTimetableExporter(
        operating_days=["MON"],
        time_slots=[{"day": "MON", "period": 1, "start_time": "08:00", "end_time": "09:00"}],
        title_banner="Tenant Export",
    )
    workbook_bytes = exporter.export_timetable({
        "sections": [
            {"id": 501, "name": "II AIML-A", "shift_code": "REGULAR"},
            {"id": 502, "name": "II AIML-A", "shift_code": "REGULAR"},
        ],
        "operating_days": ["MON"],
        "time_slots": [{"day": "MON", "period": 1, "start_time": "08:00", "end_time": "09:00"}],
        "slots": [
            {"section_id": 501, "section": "II AIML-A", "day": "MON", "period": 1, "subject": "TENANT_ONE"},
            {"section_id": 502, "section": "II AIML-A", "day": "MON", "period": 1, "subject": "TENANT_TWO"},
        ],
    })

    workbook = load_workbook(BytesIO(workbook_bytes), data_only=True)
    assert "2nd Year AIML Master" not in workbook.sheetnames
    first_sheet = workbook["II AIML-A (ID 501)"]
    second_sheet = workbook["II AIML-A (ID 502)"]
    first_values = {cell.value for row in first_sheet.iter_rows() for cell in row if cell.value is not None}
    second_values = {cell.value for row in second_sheet.iter_rows() for cell in row if cell.value is not None}
    assert any("TENANT_ONE" in str(value) for value in first_values)
    assert not any("TENANT_TWO" in str(value) for value in first_values)
    assert any("TENANT_TWO" in str(value) for value in second_values)
    assert not any("TENANT_ONE" in str(value) for value in second_values)
