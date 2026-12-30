"""
Comprehensive Database Architecture, Concurrency, and Optimization Test Suite.
Tests ConcurrentWriteEngine, AdvisoryLockManager, FastBulkIngester, RedisCacheManager,
and Optimistic Concurrency Control (OCC) tokens.
"""

import pytest
import pytest_asyncio
import zlib
from unittest.mock import AsyncMock, patch, MagicMock
from types import SimpleNamespace

from app.core.redis_cache import RedisCacheManager
from app.services.advisory_lock_manager import AdvisoryLockManager
from app.services.fast_bulk_ingester import FastBulkIngester
from app.services.concurrent_write_engine import ConcurrentWriteEngine, OptimisticLockError
from app.models.timetable import TimetableEntry, TimetableVersion
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id


@pytest.mark.asyncio
async def test_redis_cache_manager_lifecycle():
    """Verify set, get, and invalidation lifecycle of RedisCacheManager."""
    RedisCacheManager.reset_in_memory()
    tenant_one_token = set_current_institution_id(1)
    try:
        test_version = 999
        payload = {
            "version_id": test_version,
            "count": 2,
            "entries": [
                {"id": 1, "section": "II AIML-A", "day": "MON", "period": 1, "room": "601", "subject": "DSA"},
                {"id": 2, "section": "II AIML-A", "day": "MON", "period": 2, "room": "601", "subject": "DSA"}
            ]
        }

        assert await RedisCacheManager.get_version_timetable(test_version) is None
        await RedisCacheManager.set_version_timetable(test_version, payload)
        assert await RedisCacheManager.get_version_timetable(test_version) == payload
        await RedisCacheManager.set_json("cache:tenant-scope-probe", {"tenant": 1})

        tenant_two_token = set_current_institution_id(2)
        try:
            assert await RedisCacheManager.get_version_timetable(test_version) is None
            assert await RedisCacheManager.get_json("cache:tenant-scope-probe") is None
            await RedisCacheManager.set_json("cache:tenant-scope-probe", {"tenant": 2})
            await RedisCacheManager.clear_all()
            assert await RedisCacheManager.get_json("cache:tenant-scope-probe") is None
        finally:
            reset_current_institution_id(tenant_two_token)

        assert await RedisCacheManager.get_version_timetable(test_version) == payload
        assert await RedisCacheManager.get_json("cache:tenant-scope-probe") == {"tenant": 1}
        await RedisCacheManager.invalidate_version_cache(test_version)
        assert await RedisCacheManager.get_version_timetable(test_version) is None
    finally:
        reset_current_institution_id(tenant_one_token)


def test_advisory_lock_manager_key_computation():
    """Verify stable 64-bit CRC32 hash key calculation for pg_advisory_xact_lock."""
    sec_key1 = AdvisoryLockManager._compute_lock_key("section", "II AIML-A")
    sec_key2 = AdvisoryLockManager._compute_lock_key("section", "II  aiml-a ")
    assert sec_key1 == sec_key2
    assert isinstance(sec_key1, int)
    assert sec_key1 >= 0
    
    room_key = AdvisoryLockManager._compute_lock_key("room", "601")
    assert room_key != sec_key1


@pytest.mark.asyncio
async def test_advisory_lock_manager_context_managers():
    """Verify acquire_section_lock and acquire_room_lock context managers execute cleanly."""
    mock_db = AsyncMock()
    mock_db.bind.dialect.name = "sqlite"  # Non-postgres fallback
    
    async with AdvisoryLockManager.acquire_section_lock(mock_db, "II AIML-A"):
        pass  # cleanly entered and exited
        
    async with AdvisoryLockManager.acquire_room_lock(mock_db, "601"):
        pass

    async with AdvisoryLockManager.acquire_faculty_lock(mock_db, "Dr. P. Kalpana"):
        pass


@pytest.mark.asyncio
async def test_advisory_lock_manager_postgresql_dialect():
    """Verify PostgreSQL statement execution for advisory locks."""
    mock_db = AsyncMock()
    mock_db.bind.dialect.name = "postgresql"
    mock_res = MagicMock()
    mock_res.scalar.return_value = True  # acquired = True
    mock_db.execute = AsyncMock(return_value=mock_res)
    
    async with AdvisoryLockManager.acquire_section_lock(mock_db, "II AIML-A"):
        assert mock_db.execute.called


@pytest.mark.asyncio
async def test_fast_bulk_ingester_fallback():
    """Verify FastBulkIngester successfully falls back to session batch insert."""
    import datetime as dt
    from types import SimpleNamespace
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    mock_db = AsyncMock()
    mock_db.info = {"institution_id": 1}
    mock_db.add_all = MagicMock()
    mock_db.flush = AsyncMock()
    snap = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=[
            {"id": 101, "day": "MON", "period": 1, "slot_name": "P1", "start_time": "08:00", "end_time": "08:50", "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False},
            {"id": 102, "day": "MON", "period": 2, "slot_name": "P2", "start_time": "08:50", "end_time": "09:40", "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False},
        ],
        blocked_intervals=[],
    )
    fake_ver = SimpleNamespace(id=5, institution_id=1, is_current=False, period_config_snapshot=snap, session_contract_snapshot=None, academic_year_id=1)
    fake_slots = [
        SimpleNamespace(id=101, institution_id=1, academic_year_id=1, shift_code="REGULAR", day="MON", period=1, slot_label="P1", start_time=dt.time(8, 0), end_time=dt.time(8, 50), coordinate_span=1, is_blocked=False),
        SimpleNamespace(id=102, institution_id=1, academic_year_id=1, shift_code="REGULAR", day="MON", period=2, slot_label="P2", start_time=dt.time(8, 50), end_time=dt.time(9, 40), coordinate_span=1, is_blocked=False),
    ]
    fake_sections = [
        SimpleNamespace(id=1, institution_id=1, shift_profile_id=None, academic_year_id=1),
        SimpleNamespace(id=2, institution_id=1, shift_profile_id=None, academic_year_id=1),
    ]
    fake_profiles = [
        SimpleNamespace(section_id=1, shift_code="REGULAR", academic_year_id=1),
        SimpleNamespace(section_id=2, shift_code="REGULAR", academic_year_id=1),
    ]

    async def _fake_execute(stmt, *args, **kwargs):
        s = str(stmt)
        if "FROM section_profiles" in s:
            rows, scalar = fake_profiles, fake_profiles[0]
        elif "FROM sections" in s:
            rows, scalar = fake_sections, fake_sections[0]
        elif "FROM time_slots" in s:
            rows, scalar = fake_slots, fake_slots[0]
        else:
            rows, scalar = [fake_ver], fake_ver
        return SimpleNamespace(scalar_one_or_none=lambda: scalar, all=lambda: rows, scalars=lambda: SimpleNamespace(all=lambda: rows))

    mock_db.execute = _fake_execute
    
    entries = [
        {"section": "II AIML-A", "day": "MON", "period": 1, "room": "601", "subject": "DSA", "span_periods": 1},
        {"section": "II AIML-B", "day": "MON", "period": 2, "room": "602", "subject": "OOP", "span_periods": 1}
    ]
    sec_map = {"IIAIMLA": 1, "IIAIMLB": 2}
    room_map = {"601": 10, "602": 20}
    slot_map = {("MON", 1): 101, ("MON", 2): 102}
    subj_map = {"DSA": 201, "OOP": 202}
    
    with patch("asyncpg.connect", side_effect=Exception("No postgres")):
        count = await FastBulkIngester.bulk_publish_timetable(
            version_id=5,
            entries=entries,
            section_map=sec_map,
            room_map=room_map,
            slot_map=slot_map,
            subject_map=subj_map,
            db=mock_db
        )
        assert count == 2
        assert mock_db.add_all.called
        assert mock_db.flush.called


@pytest.mark.asyncio
async def test_concurrent_write_engine_occ_conflict():
    """Verify ConcurrentWriteEngine raises OptimisticLockError on version token mismatch."""
    mock_db = AsyncMock()
    mock_db.info = {"institution_id": 1}
    
    # Mock row with version_token = 2
    mock_row = MagicMock()
    mock_row.id = 42
    mock_row.version_token = 2
    mock_row.time_slot = MagicMock(day="MON", period=1)
    
    version = SimpleNamespace(id=5, is_current=False)
    mock_version_exists = MagicMock()
    mock_version_exists.scalar_one_or_none.return_value = 5
    mock_version_row = MagicMock()
    mock_version_row.scalar_one_or_none.return_value = version
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = [mock_row]
    mock_db.execute = AsyncMock(side_effect=[mock_version_exists, mock_version_row, mock_res])
    
    with patch("app.services.timetable_service.TimetableService.get_version_timetable", return_value={"entries": []}):
        with patch("app.services.write_tools.resolve_lookup_maps", return_value={"slots": {}, "rooms": {}, "faculty_by_name": {}, "faculty_by_key": {}}):
            mutations = [
                {"id": 42, "day": "TUE", "period": 2, "expected_version": 1}  # Mismatch: expects 1, but row has 2
            ]
            with pytest.raises(OptimisticLockError) as exc_info:
                await ConcurrentWriteEngine.apply_batch_changes_safe(
                    db=mock_db,
                    version_id=5,
                    mutations=mutations
                )
            assert "expected version 1 but found 2" in str(exc_info.value)


@pytest.mark.asyncio
async def test_concurrent_write_engine_success():
    """Verify ConcurrentWriteEngine succeeds, increments version_token, and invalidates cache."""
    mock_db = AsyncMock()
    mock_db.info = {"institution_id": 1}
    
    mock_row = MagicMock()
    mock_row.id = 100
    mock_row.version_token = 1
    mock_row.time_slot = MagicMock(day="MON", period=1)
    mock_row.time_slot_id = 1
    mock_row.room_id = 10
    
    version = SimpleNamespace(id=5, is_current=False)
    mock_version_exists = MagicMock()
    mock_version_exists.scalar_one_or_none.return_value = 5
    mock_version_row = MagicMock()
    mock_version_row.scalar_one_or_none.return_value = version
    mock_res2 = MagicMock()
    mock_res2.scalars.return_value.all.return_value = [mock_row]
    mock_db.execute = AsyncMock(side_effect=[mock_version_exists, mock_version_row, mock_res2])
    
    with patch("app.services.timetable_service.TimetableService.get_version_timetable", return_value={"entries": []}):
        with patch("app.services.write_tools.resolve_lookup_maps", return_value={
            "slots": {("TUE", 3): 55},
            "rooms": {"603": 15},
            "faculty_by_name": {},
            "faculty_by_key": {}
        }):
            with patch("app.core.redis_cache.RedisCacheManager.invalidate_version_cache", new_callable=AsyncMock) as mock_inv:
                mutations = [
                    {"id": 100, "day": "TUE", "period": 3, "room": "603", "expected_version": 1}
                ]
                res = await ConcurrentWriteEngine.apply_batch_changes_safe(
                    db=mock_db,
                    version_id=5,
                    mutations=mutations
                )
                assert res["status"] == "COMMITTED"
                assert res["updated_count"] == 1
                assert mock_row.version_token == 2  # incremented OCC token
                assert mock_row.time_slot_id == 55
                assert mock_row.room_id == 15
                assert mock_db.commit.called
                assert mock_inv.called


@pytest.mark.asyncio
async def test_concurrent_write_engine_rejects_published_versions_before_entry_locks():
    mock_db = AsyncMock()
    mock_db.info = {"institution_id": 1}
    version_exists = MagicMock()
    version_exists.scalar_one_or_none.return_value = 5
    current_version = MagicMock()
    current_version.is_current = True
    version_row = MagicMock()
    version_row.scalar_one_or_none.return_value = current_version
    mock_db.execute = AsyncMock(side_effect=[version_exists, version_row])

    with pytest.raises(ValueError, match="Published timetable output is immutable"):
        await ConcurrentWriteEngine.apply_batch_changes_safe(
            db=mock_db,
            version_id=5,
            mutations=[{"id": 100, "day": "TUE", "period": 3}],
        )

    # Tenant lookup and locked version recheck happen; entry rows are untouched.
    assert mock_db.execute.await_count == 2


def test_timetable_entry_model_has_version_token_and_indexes():
    """Verify TimetableEntry has version_token column and composite covering indexes."""
    columns = {c.name: c for c in TimetableEntry.__table__.columns}
    assert "version_token" in columns
    assert columns["version_token"].default.arg == 1
    
    index_names = {idx.name for idx in TimetableEntry.__table__.indexes}
    assert "idx_tt_entries_covering" in index_names
    assert "idx_tt_entries_room_version" in index_names
    assert "idx_tt_entries_faculty_ids_gin" in index_names


@pytest.mark.asyncio
async def test_advisory_lock_manager_extended_locks():
    """Verify generation lock, version lock, and sorted multi-section lock."""
    mock_db = AsyncMock()
    mock_db.bind.dialect.name = "postgresql"
    mock_res = MagicMock()
    mock_res.scalar.return_value = True
    mock_db.execute = AsyncMock(return_value=mock_res)

    async with AdvisoryLockManager.acquire_timetable_generation_lock(mock_db, academic_year_id=1):
        assert mock_db.execute.called

    mock_db.execute.reset_mock()
    async with AdvisoryLockManager.acquire_version_lock(mock_db, version_id=46):
        assert mock_db.execute.called

    mock_db.execute.reset_mock()
    # Sections should be locked in sorted alphabetical order
    sections = ["II CS-B", "II AIML-A", "II CSBS"]
    async with AdvisoryLockManager.acquire_multi_section_lock(mock_db, sections):
        assert mock_db.execute.call_count == 3

