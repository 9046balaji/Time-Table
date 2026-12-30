"""Teaching course codes must not imply an instructor-free activity."""
import pytest

from backend.solver.csat_solver import CPSATSolver
from backend.solver.constraints import ConstraintRules


@pytest.mark.parametrize("code", ["22TP202", "22TP203", "22TP302", "22AM303", "22IK101", "22CT201", "22BD102"])
def test_teaching_course_code_is_not_self_directed(code):
    assert not CPSATSolver.is_self_directed_subject("L", code)


@pytest.mark.parametrize("code", ["22SL401", "22LB001"])
def test_explicit_self_study_and_library_remain_roomless_activities(code):
    assert CPSATSolver.is_self_directed_subject("L", code)
    assert ConstraintRules.is_self_directed_subject("L", code)


@pytest.mark.parametrize(("subject_type", "code", "name"), [
    ("MINORS", "22MH301", "Global Minors / Honours Slot"),
    ("HONORS", "22MH301", "Global Minors / Honours Slot"),
    ("OE", "22OE301", "Open Elective (NPTEL / MOOCs)"),
    ("L", "22CN001", "Student Mentoring & Counselling"),
    ("IIC", "IIC101", "Institute Innovation Council"),
    ("L", "22TP303", "CRT: Full Stack Development"),
    ("NPTEL", "CC&CL", "Cloud Computing and Cloud Lab (NPTEL)"),
    ("EL", "22EL101", "Experiential Learning"),
])
def test_other_special_courses_are_regular_resource_using_classes(subject_type, code, name):
    assert not CPSATSolver.is_self_directed_subject(subject_type, code)
    assert not ConstraintRules.is_self_directed_subject(subject_type, code)


@pytest.mark.parametrize(("subject_type", "code", "name"), [
    ("LIBRARY", "22LB001", "Departmental Library Reading Slot"),
    ("SL_EL", "22SL401", "Self Learning / Experiential Learning"),
    ("SL", "SELF-LEARNING", "Self Learning"),
])
def test_only_library_and_sl_variants_are_resource_exceptions(subject_type, code, name):
    from backend.solver.activity_classification import is_self_directed_activity

    assert is_self_directed_activity(subject_type, code, name)

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
