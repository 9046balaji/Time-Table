"""Unsaved studio drafts must be checked rather than the saved source version."""
import pytest
from fastapi import HTTPException
from app.api.v1.agent import run_multi_agent_audit
from app.services.timetable_service import TimetableService


@pytest.fixture
def stub_source(monkeypatch):
    async def resolve(*args, **kwargs):
        return 42

    async def timetable(*args, **kwargs):
        return {"entries": [{"section": "II AIML-A", "day": "MON", "period": 3, "subject": "AI", "room": "601", "faculty": "Teacher A"}]}

    monkeypatch.setattr(TimetableService, "_resolve_version_id", resolve)
    monkeypatch.setattr(TimetableService, "get_version_timetable", timetable)


@pytest.mark.asyncio
async def test_candidate_clash_is_checked_instead_of_saved_source(stub_source):
    entries = [
        {"section": "II AIML-A", "day": "MON", "period": 3, "subject": "AI", "room": "601", "faculty": "Teacher A"},
        {"section": "II AIML-B", "day": "MON", "period": 3, "subject": "DBMS", "room": "601", "faculty": "Teacher B"},
    ]
    result = await run_multi_agent_audit(version_id=42, payload={"entries": entries}, db=None)
    validator = next(vote for vote in result["votes"] if vote["agent"] == "ValidatorAgent")
    assert result["total_slots"] == 2
    assert validator["vote"] == "REJECT"
    assert validator["metrics"]["room_clashes"] > 0
    assert result["unanimous"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("entries", [[], "invalid"])
async def test_empty_or_malformed_draft_cannot_fall_back_to_source(stub_source, entries):
    with pytest.raises(HTTPException) as error:
        await run_multi_agent_audit(version_id=42, payload={"entries": entries}, db=None)
    assert error.value.status_code == 400


@pytest.mark.asyncio
async def test_saved_version_get_behavior_remains_available(stub_source):
    result = await run_multi_agent_audit(version_id=42, payload=None, db=None)
    assert result["total_slots"] == 1
    assert len(result["votes"]) == 7
