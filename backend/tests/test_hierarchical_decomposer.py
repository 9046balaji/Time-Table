import pytest
from app.solver.hierarchical_decomposer import HierarchicalDecomposer


@pytest.mark.asyncio
async def test_hierarchical_decomposition(async_db_session):
    result = await HierarchicalDecomposer.solve_hierarchically(
        db=async_db_session,
        version_id=5,
        timeout_seconds=10
    )
    # This isolated tenant has no imported timetable. Empty input must remain
    # explicitly unmeasured instead of reporting a false successful solve.
    assert result["status"] == "EMPTY"
    assert result["total_slots"] == 0
    assert result["macro_locked_slots"] >= 0
    assert result["micro_solved_slots"] == 0
    assert result["is_feasible"] is None
    assert result["hard_violations"] is None
    assert result["entries"] == []
