"""Public timetable-solve request contracts."""

from typing import Optional

from pydantic import Field, field_validator

from backend.solver.csat_solver import SolverConfig


class ScopedSolverRequest(SolverConfig):
    """Public solve contract; internal SolverConfig remains reusable and optional."""

    academic_year_id: Optional[int] = Field(..., gt=0)
    shift_code: Optional[str] = Field(..., min_length=1, max_length=20)

    @field_validator("academic_year_id", "shift_code")
    @classmethod
    def _require_non_null_scope(cls, value: object) -> object:
        if value is None:
            raise ValueError("Field cannot be null")
        return value
