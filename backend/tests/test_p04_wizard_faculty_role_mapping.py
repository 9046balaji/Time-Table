from app.api.v1.wizard_solve import _entry_faculty_role


def test_wizard_persistence_uses_canonical_lead_and_co_instructor_roles():
    assert [_entry_faculty_role(i) for i in range(3)] == [
        "LEAD",
        "CO_INSTRUCTOR",
        "CO_INSTRUCTOR",
    ]
