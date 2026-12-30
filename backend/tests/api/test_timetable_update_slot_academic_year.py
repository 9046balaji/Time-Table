from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.timetable import update_timetable_slot
from app.services.advisory_lock_manager import AdvisoryLockManager


class _AsyncLock:
    async def __aenter__(self):
        return None

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _TwoLookupSession:
    def __init__(self, section, version):
        self.info = {"institution_id": 7}
        self._rows = [section, version]
        self.lookup_count = 0

    async def execute(self, _statement):
        value = self._rows[self.lookup_count]
        self.lookup_count += 1
        return _ScalarResult(value)

    async def rollback(self):
        return None


@pytest.mark.asyncio
async def test_update_slot_rejects_section_from_another_academic_year(monkeypatch):
    section = SimpleNamespace(id=31, academic_year_id=2025)
    version = SimpleNamespace(id=88, academic_year_id=2026, period_config_snapshot=None)
    db = _TwoLookupSession(section, version)

    monkeypatch.setattr(
        AdvisoryLockManager,
        "acquire_version_lock",
        classmethod(lambda cls, session, version_id: _AsyncLock()),
    )

    async def allow_legacy_mutation(_db, _version_id):
        return None

    async def lock_output(_db, *, institution_id, version_id):
        assert institution_id == 7
        assert version_id == 88

    monkeypatch.setattr(
        "app.services.session_compatibility_bridge.assert_legacy_mutation_supported",
        allow_legacy_mutation,
    )
    monkeypatch.setattr(
        "app.services.timetable_output_integrity.lock_timetable_output_version",
        lock_output,
    )

    with pytest.raises(HTTPException) as error:
        await update_timetable_slot(
            {"version_id": 88, "section_name": "III CSE-A", "subject_code": "DS", "day": "TUE", "period": 2},
            db,
        )

    assert error.value.status_code == 422
    assert isinstance(error.value.detail, dict)
    assert error.value.detail["code"] == "SECTION_ACADEMIC_YEAR_MISMATCH"
    assert db.lookup_count == 2


@pytest.mark.asyncio
async def test_update_slot_rejects_published_version_before_writing(monkeypatch):
    section = SimpleNamespace(id=31, academic_year_id=2026)
    version = SimpleNamespace(
        id=88, academic_year_id=2026, period_config_snapshot=None, is_current=True,
    )
    db = _TwoLookupSession(section, version)

    monkeypatch.setattr(
        AdvisoryLockManager,
        "acquire_version_lock",
        classmethod(lambda cls, session, version_id: _AsyncLock()),
    )

    async def allow_legacy_mutation(_db, _version_id):
        return None

    async def lock_output(_db, *, institution_id, version_id):
        assert institution_id == 7
        assert version_id == 88

    monkeypatch.setattr(
        "app.services.session_compatibility_bridge.assert_legacy_mutation_supported",
        allow_legacy_mutation,
    )
    monkeypatch.setattr(
        "app.services.timetable_output_integrity.lock_timetable_output_version",
        lock_output,
    )

    with pytest.raises(HTTPException) as error:
        await update_timetable_slot(
            {"version_id": 88, "section_name": "III CSE-A", "subject_code": "DS", "day": "TUE", "period": 2},
            db,
        )

    assert error.value.status_code == 409
    assert isinstance(error.value.detail, dict)
    assert error.value.detail["code"] == "PUBLISHED_TIMETABLE_OUTPUT_IMMUTABLE"
    assert db.lookup_count == 2
