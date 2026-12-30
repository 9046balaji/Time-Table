from types import SimpleNamespace

from app.services.wizard_defaults_service import WizardDefaultsService


def test_wizard_defaults_keep_persisted_section_identity_and_never_parse_display_name():
    section = SimpleNamespace(
        id=702,
        name="II CSE-A",
        label="A",
        branch_id=41,
        year_level=5,
        academic_year_id=909,
        strength=60,
        is_active=True,
    )

    record = WizardDefaultsService._section_identity_record(
        section, "CSE", "Computer Science", 2026, 1, "2026–27 Semester 1", True,
    )

    assert record == {
        "id": 702,
        "name": "II CSE-A",
        "label": "A",
        "branch_id": 41,
        "branch_code": "CSE",
        "branch_name": "Computer Science",
        "branch": "CSE",
        "year": 5,
        "year_level": 5,
        "academic_year_id": 909,
        "academic_year": 2026,
        "academic_semester": 1,
        "academic_year_label": "2026–27 Semester 1",
        "academic_year_is_current": True,
        "strength": 60,
        "is_active": True,
    }


def test_wizard_defaults_preserve_missing_branch_labels_without_fabricating_them():
    section = SimpleNamespace(
        id=703,
        name="Institution Specific Section",
        label="Custom Label",
        branch_id=42,
        year_level=None,
        academic_year_id=910,
        strength=48,
        is_active=True,
    )

    record = WizardDefaultsService._section_identity_record(section, None, None)

    assert record["id"] == 703
    assert record["branch_id"] == 42
    assert record["branch_code"] is None
    assert record["year_level"] is None
    assert record["academic_year_label"] is None
    assert record["academic_year_is_current"] is False
