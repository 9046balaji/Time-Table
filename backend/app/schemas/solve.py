"""Public timetable-solve request contracts."""

from pydantic import Field

from backend.solver.csat_solver import SolverConfig


class ScopedSolverRequest(SolverConfig):
    """Public solve contract; internal SolverConfig remains reusable and optional."""

    academic_year_id: int = Field(..., gt=0)
    shift_code: str = Field(..., min_length=1, max_length=20)
