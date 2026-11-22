"""Synthetic input-integrity checks for independent timetable acceptance."""
import pytest

from app.services.constraint_context_service import ConstraintContextService
from backend.solver.conflict_checker import ConflictChecker


@pytest.fixture
def no_custom_rules(monkeypatch):
    monkeypatch.setattr(ConstraintContextService, "get_compiled_custom_rules", staticmethod(lambda: []))


def candidate(**changes):
    row = {
        "id": "synthetic-entry",
        "day": "MON",
        "period": 3,
        "section": "SYNTH-A",
        "subject_code": "SYNTH101",
        "subject_type": "L",
        "faculty": "Synthetic Faculty",
        "room": "SYNTH-R1",
    }
    row.update(changes)
    return row


@pytest.mark.no_db
@pytest.mark.parametrize(
    "changes,expected_reason",
    [
        ({"period": None}, "missing_period"),
        ({"period": True}, "boolean_period"),
        ({"period": "bad"}, "invalid_period_type_or_value"),
        ({"period": 0}, "period_outside_supported_mon_sat_p1_p8_calendar"),
        ({"period": 9}, "period_outside_supported_mon_sat_p1_p8_calendar"),
        ({"day": None}, "missing_day"),
        ({"day": "SUN"}, "day_outside_supported_mon_sat_calendar"),
    ],
)
def test_invalid_candidate_coordinates_are_evidence_and_fail_closed(
    no_custom_rules, changes, expected_reason
):
    row = candidate(**changes)

    report = ConflictChecker().detect([row])

    assert report.candidate_coordinate_unevaluated_items == 1
    assert expected_reason in report.candidate_coordinate_details[0]["reasons"]
    assert report.is_valid is False


@pytest.mark.no_db
def test_coordinate_gap_blocks_matrix_without_inventing_a_clash(no_custom_rules):
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [candidate(day="UNKNOWN")]
    )

    assert matrix["is_valid"] is False
    assert matrix["total_hard_violations"] == 0
    assert matrix["total_slots"] == 1
    assert matrix["evaluated_candidate_slots"] == 0
    assert matrix["candidate_input_integrity"]["status"] == "PARTIAL"
    assert matrix["candidate_input_integrity"]["unevaluated_items_count"] == 1
    assert matrix["rules"]["HC-01"]["status"] == "PARTIAL"
    assert matrix["rules"]["HC-07"]["status"] == "PARTIAL"


@pytest.mark.no_db
def test_valid_full_day_name_and_integer_string_period_are_canonicalized(no_custom_rules):
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        [candidate(day="Monday", period="3")]
    )

    assert matrix["candidate_input_integrity"]["status"] == "PASS"
    assert matrix["candidate_input_integrity"]["unevaluated_items_count"] == 0
    assert matrix["evaluated_candidate_slots"] == 1


@pytest.mark.no_db
def test_coordinate_unknown_does_not_hide_independently_found_room_clash(no_custom_rules):
    rows = [
        candidate(id="entry-1", section="SYNTH-A"),
        candidate(id="entry-2", section="SYNTH-B"),
        candidate(id="entry-3", section="SYNTH-C", day=None),
    ]

    report = ConflictChecker().detect(rows)

    assert report.physical_room_clashes == 1
    assert report.candidate_coordinate_unevaluated_items == 1
    assert report.is_valid is False
