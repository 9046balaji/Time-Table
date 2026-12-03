"""Non-wizard solver policy identity regressions."""

import pytest

from app.services.solve_service import (
    AmbiguousFacultyAvailability,
    InvalidFacultyAvailability,
    _compile_solver_faculty_availability,
)


@pytest.mark.no_db
def test_nonwizard_availability_rejects_conflicting_solver_equivalent_names():
    with pytest.raises(AmbiguousFacultyAvailability, match="availability is ambiguous"):
        _compile_solver_faculty_availability([
            (1, "Dr. Same Name", {"MON": {"1": "UNAVAILABLE"}}),
            (2, "Dr Same-Name", {"MON": {"1": "DISCOURAGED"}}),
        ])


@pytest.mark.no_db
def test_nonwizard_availability_accepts_equivalent_policies_and_duplicate_names():
    compiled = _compile_solver_faculty_availability([
        (1, "Dr. Same Name", {"MON": [1, 2]}),
        (2, "Dr Same-Name", {"MON": [2, 1]}),
    ])

    assert compiled["1"] == {"MON": [1, 2]}
    assert compiled["2"] == {"MON": [2, 1]}
    assert compiled["Dr. Same Name"] == {"MON": [1, 2]}
    assert compiled["Dr Same-Name"] == {"MON": [2, 1]}


@pytest.mark.no_db
def test_nonwizard_availability_rejects_malformed_persisted_policy():
    with pytest.raises(InvalidFacultyAvailability, match="Persisted faculty availability is invalid"):
        _compile_solver_faculty_availability([
            (1, "Dr. Invalid", {"MON": {"1": "NOT_A_STATE"}}),
        ])
