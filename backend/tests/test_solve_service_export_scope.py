from pathlib import Path

import pytest

from app.services.solve_service import _persist_run_workbook

pytestmark = pytest.mark.no_db


def test_generic_solver_filters_sections_by_selected_year_and_shift():
    from types import SimpleNamespace
    from app.services.solve_service import _filter_sections_to_calendar_scope

    sections = [
        SimpleNamespace(id=1, academic_year_id=2027),
        SimpleNamespace(id=2, academic_year_id=2027),
        SimpleNamespace(id=3, academic_year_id=2028),
    ]
    profiles = [
        SimpleNamespace(section_id=1, shift_code="MORNING"),
        SimpleNamespace(section_id=2, shift_code="EVENING"),
        SimpleNamespace(section_id=3, shift_code="EVENING"),
    ]

    selected = _filter_sections_to_calendar_scope(sections, profiles, 2027, " evening ")
    assert [section.id for section in selected] == [2]


def test_generic_solver_treats_unprofiled_sections_as_regular():
    from types import SimpleNamespace
    from app.services.solve_service import _filter_sections_to_calendar_scope

    sections = [SimpleNamespace(id=1, academic_year_id=2027), SimpleNamespace(id=2, academic_year_id=2027)]
    profiles = [SimpleNamespace(section_id=2, shift_code="MORNING")]
    selected = _filter_sections_to_calendar_scope(sections, profiles, 2027, "REGULAR")
    assert [section.id for section in selected] == [1]


def test_solve_exports_are_scoped_by_tenant_and_run_and_avoid_shared_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    tenant_a_run_1 = _persist_run_workbook(11, "shared/run-id", b"tenant 11 run 1")
    tenant_b_run_1 = _persist_run_workbook(12, "shared/run-id", b"tenant 12 run 1")
    tenant_a_run_2 = _persist_run_workbook(11, "different-run", b"tenant 11 run 2")

    assert len({tenant_a_run_1, tenant_b_run_1, tenant_a_run_2}) == 3
    assert tenant_a_run_1.parent == Path("time_table/generated_exports/institution_11")
    assert tenant_b_run_1.parent == Path("time_table/generated_exports/institution_12")
    assert tenant_a_run_1.name != tenant_a_run_2.name
    assert all(path.exists() for path in (tenant_a_run_1, tenant_b_run_1, tenant_a_run_2))
    assert tenant_a_run_1.read_bytes() == b"tenant 11 run 1"
    assert tenant_b_run_1.read_bytes() == b"tenant 12 run 1"
    assert tenant_a_run_2.read_bytes() == b"tenant 11 run 2"
    assert not Path("time_table/VFSTR_ACSE_TIMETABLE_AI_WIZARD_GENERATED.xlsx").exists()
    assert not list(Path("time_table").glob("VFSTR_ACSE_TIMETABLE_GENERATED_*.xlsx"))
    assert not Path("data/test_outputs/VFSTR_ACSE_TIMETABLE_AI_WIZARD_GENERATED.xlsx").exists()


@pytest.mark.parametrize(
    ("institution_id", "run_id", "workbook"),
    [(0, "run", b"xlsx"), (1, "", b"xlsx"), (1, "run", b"")],
)
def test_solve_export_requires_valid_scope_and_payload(institution_id, run_id, workbook):
    with pytest.raises(ValueError):
        _persist_run_workbook(institution_id, run_id, workbook)
