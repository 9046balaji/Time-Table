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


@pytest.mark.asyncio
async def test_hierarchical_solver_resolves_omitted_version_without_v5_fallback(monkeypatch):
    async def get_timetable(_db, *, version_id, section_name):
        assert version_id is None
        assert section_name == "ALL"
        return {"version_id": None, "entries": []}

    monkeypatch.setattr(
        "app.services.timetable_service.TimetableService.get_version_timetable",
        staticmethod(get_timetable),
    )

    async def no_rooms(_db):
        return []

    monkeypatch.setattr(
        "app.services.tool_registry.ToolRegistry.get_rooms",
        staticmethod(no_rooms),
    )

    result = await HierarchicalDecomposer.solve_hierarchically(db=object())

    assert result["status"] == "EMPTY"
    assert result["total_slots"] == 0
