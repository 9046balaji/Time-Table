"""Targeted regression tests for 2026-12-26 audit remediation fixes."""

from __future__ import annotations

import pytest

from backend.solver.activity_classification import is_library_activity, is_self_learning_activity
from backend.solver.bitset_engine import BitsetTimetable, FastScheduleRegistry
from backend.solver.campus_spatial_matrix import CampusSpatialMatrix
from app.services.ephemeral_branch_engine import EphemeralBranchEngine
from app.services.episodic_memory import EpisodicMemoryBuffer, EpisodicMemoryRecord, get_episodic_memory_buffer


def test_bitset_supports_sun_and_extended_periods_without_collision():
    assert BitsetTimetable.slot_to_bit("MON", 1) == 0
    assert BitsetTimetable.slot_to_bit("SAT", 8) == 47
    sun_p1 = BitsetTimetable.slot_to_bit("SUN", 1)
    mon_p1 = BitsetTimetable.slot_to_bit("MON", 1)
    mon_p8 = BitsetTimetable.slot_to_bit("MON", 8)
    mon_p9 = BitsetTimetable.slot_to_bit("MON", 9)
    sun_p16 = BitsetTimetable.slot_to_bit("SUN", 16)
    bits = {sun_p1, mon_p1, mon_p8, mon_p9, sun_p16}
    assert len(bits) == 5
    for day in BitsetTimetable.ALL_DAYS:
        for period in range(1, 17):
            b = BitsetTimetable.slot_to_bit(day, period)
            assert BitsetTimetable.bit_to_slot(b) == (day, period)


def test_bitset_rejects_invalid_day_and_period():
    with pytest.raises(ValueError):
        BitsetTimetable.slot_to_bit("INVALID", 1)
    with pytest.raises(ValueError):
        BitsetTimetable.slot_to_bit("MON", 0)
    with pytest.raises(ValueError):
        BitsetTimetable.slot_to_bit("MON", -3)


def test_fast_schedule_registry_detects_cross_shift_clock_overlap():
    reg = FastScheduleRegistry()
    assert reg.add_assignment(
        "SEC-A", "Dr. Shared", "R101", "MON", 3,
        shift="MORNING", start_time="10:00", end_time="11:00",
    ) is True
    # Different shift AND different period number, overlapping 10:30-11:00!
    assert reg.can_assign(
        "SEC-B", "Dr. Shared", "R102", "MON", 1,
        shift="GENERAL", start_time="10:30", end_time="11:30",
    ) is False
    # Adjacent non-overlapping interval is allowed.
    assert reg.add_assignment(
        "SEC-B", "Dr. Shared", "R102", "MON", 2,
        shift="GENERAL", start_time="11:00", end_time="12:00",
    ) is True


def test_activity_classification_gates_legacy_codes(monkeypatch):
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false")
    assert is_library_activity("L", "22LB001", "Applied Module") is False
    assert is_self_learning_activity("L", "22SL401", "Applied Seminar") is False
    assert is_library_activity("LIB", "MOD-001", "Study Hour") is True

    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "true")
    assert is_library_activity("L", "22LB001", "Applied Module") is True
    assert is_self_learning_activity("L", "22SL401", "Applied Seminar") is True


def test_campus_spatial_matrix_no_unguarded_vfstr_prefixes(monkeypatch):
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false")
    csm = CampusSpatialMatrix()
    assert csm.get_block("NB604") == "UNKNOWN"
    assert csm.get_block("AFTF-12") == "UNKNOWN"
    assert csm.get_block("604") == "UNKNOWN"
    csm.register_room("EAST-101", "EAST")
    csm.register_room("WEST-201", "WEST")
    assert csm.get_block("EAST-101") == "EAST"
    assert csm.get_block("WEST-201") == "WEST"


@pytest.mark.asyncio
async def test_ephemeral_branch_engine_tenant_isolated_and_no_bypass(async_db_session):
    EphemeralBranchEngine.clear_branches()
    async_db_session.info["institution_id"] = 1
    created = await EphemeralBranchEngine.create_ephemeral_branch(
        db=async_db_session, master_version_id=1, branch_name="iso_test",
    )
    bid = created["branch_id"]
    assert EphemeralBranchEngine.get_branch(bid, institution_id=1) is not None
    assert EphemeralBranchEngine.get_branch(bid, institution_id=2) is None
    with pytest.raises(ValueError, match="not found"):
        EphemeralBranchEngine.mutate_branch_entry(bid, 999, {"room": "R2"}, institution_id=2)
    with pytest.raises(TypeError):
        await EphemeralBranchEngine.commit_branch_to_master(
            db=async_db_session, branch_id=bid, skip_clash_gate=True,  # type: ignore[call-arg]
        )


def test_episodic_memory_is_neutral_and_tenant_isolated():
    buf = EpisodicMemoryBuffer()
    text = buf.synthesize_guidance_prompt("HC-01_ROOM", {"room": "R1"})
    assert "NB607" not in text
    assert "12:40-13:40" not in text
    b1 = get_episodic_memory_buffer(institution_id=101)
    b2 = get_episodic_memory_buffer(institution_id=202)
    assert b1 is not b2
    b1.record_experience(EpisodicMemoryRecord(
        conflict_type="CUSTOM_TENANT_101",
        signature="SECRET_TENANT_101_RULE",
        attempted_action="MOVE_ROOM",
        success=True,
        verbal_critique="Only for tenant 101",
        generalized_rule="Tenant 101 internal rule",
        context_tags=["custom101"],
    ))
    assert "SECRET_TENANT_101_RULE" not in b2.synthesize_guidance_prompt("CUSTOM_TENANT_101", {"tag": "custom101"})


@pytest.mark.asyncio
async def test_gemini_spend_governor_fails_closed(monkeypatch):
    from app.services import token_governor as tg_mod
    from app.services.gemini_service import GeminiSystem2Service

    def _boom(*args, **kwargs):
        raise RuntimeError("governor failure")

    monkeypatch.setattr(tg_mod.token_governor, "check_can_execute", _boom)
    svc = GeminiSystem2Service(api_key="dummy-key-for-unit-test-only")
    res = await svc.generate_content("hello")
    assert res["status"] == "CIRCUIT_BREAKER_UNAVAILABLE"
