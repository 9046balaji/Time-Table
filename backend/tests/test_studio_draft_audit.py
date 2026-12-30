"""Unsaved studio drafts must be checked rather than the saved source version."""
import pytest
from fastapi import HTTPException
from app.api.v1 import agent as agent_api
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
    votes_list = result.get("votes")
    assert isinstance(votes_list, list)
    validator = next(vote for vote in votes_list if isinstance(vote, dict) and vote.get("agent") == "ValidatorAgent")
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


@pytest.mark.asyncio
async def test_publish_rechecks_complete_candidate_and_blocks_unanimous_failure(monkeypatch):
    called: bool = False

    def reject(_entries):
        return {"unanimous": False, "status": "REJECTED", "votes": [], "hard_violations": 1}

    async def should_not_publish(**_kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(agent_api, "_evaluate_multi_agent_entries", reject)
    monkeypatch.setattr(agent_api, "_validate_builder_candidate_coverage", _allow_coverage)
    monkeypatch.setattr(agent_api, "_require_timetable_version", _allow_version)
    monkeypatch.setattr("app.services.write_tools.publish_schedule", should_not_publish)
    with pytest.raises(HTTPException) as error:
        await agent_api.publish_multi_agent_timetable(
            {"version_label": "TEST", "entries": [{"section": "II AIML-A"}]}, db=None
        )
    assert error.value.status_code == 409
    assert not called


@pytest.mark.asyncio
async def test_publish_passes_selected_source_version_after_server_approval(monkeypatch):
    async def publish_schedule(**kwargs):
        return {"version_id": 99, "source_version_id": kwargs["source_version_id"]}

    monkeypatch.setattr(
        agent_api,
        "_evaluate_multi_agent_entries",
        lambda _entries: {"unanimous": True, "status": "APPROVED", "votes": [], "hard_violations": 0},
    )
    monkeypatch.setattr(agent_api, "_validate_builder_candidate_coverage", _allow_coverage)
    monkeypatch.setattr(agent_api, "_require_timetable_version", _allow_version)
    monkeypatch.setattr("app.services.write_tools.publish_schedule", publish_schedule)
    result = await agent_api.publish_multi_agent_timetable(
        {"version_label": "TEST", "source_version_id": 42, "session_id": 7, "entries": [{"section": "II AIML-A"}]},
        db=None,
    )
    assert result["version_id"] == 99
    assert result["source_version_id"] == 42


async def _allow_coverage(*_args, **_kwargs):
    return None


async def _allow_version(*_args, **_kwargs):
    return 42


@pytest.mark.asyncio
async def test_builder_coverage_rejects_missing_section_slots(monkeypatch):
    async def source_timetable(*_args, **_kwargs):
        return {"entries": [
            {"section": "II AIML-A", "period": 1},
            {"section": "II AIML-A", "period": 2},
            {"section": "II AIML-B", "period": 1},
        ]}

    monkeypatch.setattr(TimetableService, "get_version_timetable", source_timetable)
    with pytest.raises(HTTPException) as error:
        await agent_api._validate_builder_candidate_coverage(
            db=None,
            source_version_id=42,
            candidate_entries=[
                {"section": "II AIML-A", "period": 1},
                {"section": "II AIML-B", "period": 1},
            ],
        )
    assert error.value.status_code == 409
    detail_dict = error.value.detail
    assert isinstance(detail_dict, dict)
    assert detail_dict["missing_slots_by_section"] == {"II AIML-A": 1}
