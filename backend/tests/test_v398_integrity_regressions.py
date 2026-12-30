"""V39.8 regression tests for credential redaction, Gemini header auth,
canonical XLSX roundtrip v3 (with v1/v2 compatibility and span-12 support),
Redis pool resilience, and flat-mode soft-quota retry safety.
"""
from __future__ import annotations

import io
import json
import logging
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import openpyxl
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.logging_config import _SensitiveDataRedactionFilter
from app.core.redis_cache import RedisCacheManager
from app.services.gemini_service import GeminiSystem2Service
from parser.excel_exporter import ExcelTimetableExporter
from parser.excel_parser import (
    ROUNDTRIP_METADATA_HEADERS,
    ROUNDTRIP_METADATA_HEADERS_V1,
    ROUNDTRIP_METADATA_HEADERS_V2,
    ROUNDTRIP_METADATA_MARKER,
    ROUNDTRIP_METADATA_SHEET,
    ROUNDTRIP_METADATA_VERSION,
    ExcelTimetableParser,
)


def test_logging_redacts_query_keys_and_goog_api_key_header():
    msg = (
        "POST https://generativelanguage.googleapis.com/v1beta/models/x:generateContent"
        "?key=AIzaFAKEKEY123456&api_key=ANOTHERSECRET | x-goog-api-key: HEADERSECRET999"
    )
    redacted = _SensitiveDataRedactionFilter.redact(msg)
    assert "AIzaFAKEKEY123456" not in redacted
    assert "ANOTHERSECRET" not in redacted
    assert "HEADERSECRET999" not in redacted
    assert "key=[REDACTED]" in redacted
    assert "api_key=[REDACTED]" in redacted
    assert "x-goog-api-key: [REDACTED]" in redacted

    filt = _SensitiveDataRedactionFilter()
    rec = logging.LogRecord("httpx", logging.INFO, __file__, 1, msg, None, None)
    assert filt.filter(rec) is True
    assert "AIzaFAKEKEY123456" not in rec.getMessage()


@pytest.mark.asyncio
async def test_gemini_service_uses_header_not_url_query_key():
    svc = GeminiSystem2Service()
    svc.api_key = "TEST_FAKE_KEY_FOR_HEADER_CHECK"
    captured = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {
                "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                "usageMetadata": {"totalTokenCount": 5, "promptTokenCount": 3, "candidatesTokenCount": 2},
            }

    async def _fake_post(url, json=None, headers=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        return _FakeResp()

    fake_client = MagicMock()
    fake_client.post = AsyncMock(side_effect=_fake_post)
    fake_cm = MagicMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
    fake_cm.__aexit__ = AsyncMock(return_value=False)

    with patch("app.services.gemini_service.httpx.AsyncClient", return_value=fake_cm):
        res = await svc.generate_content("hello world")

    assert res.get("status") == "SUCCESS"
    assert "key=" not in captured["url"]
    assert "TEST_FAKE_KEY_FOR_HEADER_CHECK" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == "TEST_FAKE_KEY_FOR_HEADER_CHECK"


def test_roundtrip_v3_canonical_identities_and_span_12():
    exporter = ExcelTimetableExporter(
        operating_days=["SUN", "MON", "TUE", "WED", "THU"],
        time_slots=[
            {"day": "MON", "period": p, "start_time": f"{7 + p:02d}:00:00", "end_time": f"{8 + p:02d}:00:00"}
            for p in range(1, 13)
        ],
        title_banner="V39.8 Span-12 Export",
    )
    wb_bytes = exporter.export_timetable({
        "sections": [{"id": 1, "name": "STUDIO-1", "shift_code": "STUDIO_A"}],
        "slots": [
            {
                "section": "STUDIO-1",
                "shift_code": "STUDIO_A",
                "day": "MON",
                "period": 1,
                "start_time": "08:00:00",
                "end_time": "09:00:00",
                "subject": "Capstone Studio(P)",
                "subject_code": "CAP-499",
                "canonical_subject_code": "CAP-499",
                "subject_type": "P",
                "entry_type": "P",
                "room": "NB219",
                "faculty": ["Dr. Ada"],
                "faculty_ids": [42, 43],
                "span_periods": 12,
                "spanPeriods": 12,
                "session_id": "sess-cap-1",
            }
        ],
    })
    wb = openpyxl.load_workbook(io.BytesIO(wb_bytes))
    meta = wb[ROUNDTRIP_METADATA_SHEET]
    assert meta.cell(1, 1).value == ROUNDTRIP_METADATA_MARKER
    assert meta.cell(1, 2).value == ROUNDTRIP_METADATA_VERSION == 3
    headers = tuple(meta.cell(3, col).value for col in range(1, len(ROUNDTRIP_METADATA_HEADERS) + 1))
    assert headers == ROUNDTRIP_METADATA_HEADERS

    with tempfile.TemporaryDirectory(prefix=".pytest-rtv3-") as tmp:
        p = Path(tmp) / "v3.xlsx"
        p.write_bytes(wb_bytes)
        parsed = ExcelTimetableParser().parse_file(str(p))

    assert parsed.roundtrip_metadata_present is True
    assert len(parsed.raw_entries) == 12
    first = parsed.raw_entries[0]
    assert first.canonical_subject_code == "CAP-499"
    assert first.faculty_ids == [42, 43]
    assert first.start_time == "08:00:00"
    assert first.end_time == "09:00:00"
    assert first.shift_code == "STUDIO_A"
    assert first.room == "NB219"
    assert first.session_span_periods == 12
    assert first.teaching_session_id == "sess-cap-1"


@pytest.mark.parametrize("legacy_version,legacy_headers", [(1, ROUNDTRIP_METADATA_HEADERS_V1), (2, ROUNDTRIP_METADATA_HEADERS_V2)])
def test_roundtrip_parser_preserves_v1_and_v2_compatibility(legacy_version, legacy_headers):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = ROUNDTRIP_METADATA_SHEET
    ws.cell(1, 1, ROUNDTRIP_METADATA_MARKER)
    ws.cell(1, 2, legacy_version)
    for col, hdr in enumerate(legacy_headers, start=1):
        ws.cell(3, col, hdr)
    row_vals = [
        "SEC-A", "CS101", "Intro CS", "L", "R-101", json.dumps(["Prof. Z"]),
        "MON", 1, 2, "L", "s-1",
    ]
    if legacy_version == 2:
        row_vals.append("EVENING")
    for col, val in enumerate(row_vals, start=1):
        ws.cell(4, col, val)

    buf = io.BytesIO()
    wb.save(buf)
    with tempfile.TemporaryDirectory(prefix=".pytest-rtlegacy-") as tmp:
        p = Path(tmp) / f"v{legacy_version}.xlsx"
        p.write_bytes(buf.getvalue())
        parsed = ExcelTimetableParser().parse_file(str(p))

    assert parsed.roundtrip_metadata_present is True
    assert len(parsed.raw_entries) == 2
    assert parsed.raw_entries[0].canonical_subject_code == "CS101"
    assert parsed.raw_entries[0].faculty_ids == []
    assert parsed.raw_entries[0].shift_code == ("EVENING" if legacy_version == 2 else "")


def test_redis_cache_manager_client_pool_resilience_settings():
    captured = {}

    def _fake_from_url(url, **kwargs):
        captured.update(kwargs)
        return object()

    orig_redis = RedisCacheManager._redis
    orig_avail = RedisCacheManager._redis_available
    orig_err = RedisCacheManager._last_error_time
    try:
        RedisCacheManager._redis = None
        RedisCacheManager._redis_available = True
        RedisCacheManager._last_error_time = 0.0
        with patch("app.core.redis_cache.aioredis.from_url", side_effect=_fake_from_url):
            assert RedisCacheManager.get_client() is not None
    finally:
        RedisCacheManager._redis = orig_redis
        RedisCacheManager._redis_available = orig_avail
        RedisCacheManager._last_error_time = orig_err

    assert captured["max_connections"] >= 50
    assert captured["socket_connect_timeout"] >= 2.0
    assert captured["socket_timeout"] >= 2.0
    assert captured["retry_on_timeout"] is True
    assert captured["health_check_interval"] >= 15


def test_roundtrip_v3_per_period_rows_do_not_multiply_by_span_squared():
    exporter = ExcelTimetableExporter(
        operating_days=["MON", "TUE", "WED"],
        time_slots=[
            {"day": "WED", "period": p, "start_time": f"{7 + p:02d}:00:00", "end_time": f"{8 + p:02d}:00:00"}
            for p in range(1, 11)
        ],
        title_banner="Per-Period Export",
    )
    lab_slots = [
        {
            "section": "SEC-A",
            "shift_code": "DAY",
            "day": "WED",
            "period": p,
            "start_time": f"{7 + p:02d}:00:00",
            "end_time": f"{8 + p:02d}:00:00",
            "subject": "Studio Lab(P)",
            "subject_code": "ST102L",
            "canonical_subject_code": "ST102L",
            "subject_type": "P",
            "entry_type": "P",
            "room": "A-LAB-1",
            "faculty": ["Dr A"],
            "faculty_ids": [1],
            "span_periods": 5,
            "spanPeriods": 5,
            "session_id": f"row-{p}",
        }
        for p in range(3, 8)
    ]
    wb_bytes = exporter.export_timetable({"sections": [{"id": 1, "name": "SEC-A", "shift_code": "DAY"}], "slots": lab_slots})
    with tempfile.TemporaryDirectory(prefix=".pytest-perperiod-") as tmp:
        p = Path(tmp) / "perperiod.xlsx"
        p.write_bytes(wb_bytes)
        parsed = ExcelTimetableParser().parse_file(str(p))

    assert len(parsed.raw_entries) == 5
    assert [s.period for s in parsed.raw_entries] == [3, 4, 5, 6, 7]
    assert all(s.canonical_subject_code == "ST102L" and s.room == "A-LAB-1" for s in parsed.raw_entries)


def test_no_implicit_vfstr_cohort_or_subject_aliases_in_universal_mode(monkeypatch):
    from parser.excel_exporter import COHORT_GROUPS, LEGACY_VFSTR_COHORT_GROUPS
    from solver.combined_cohorts import _subject_synonyms_for

    monkeypatch.delenv("ENABLE_LEGACY_VFSTR_COHORT_PRESETS", raising=False)
    monkeypatch.delenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", raising=False)

    assert COHORT_GROUPS == {}
    assert "II_AIML" in LEGACY_VFSTR_COHORT_GROUPS
    exp = ExcelTimetableExporter()
    with pytest.raises(ValueError, match="Unknown cohort export key"):
        exp.export_cohort_excel("II_AIML", {"slots": []})

    assert _subject_synonyms_for("22CS201") == {"22CS201"}
    assert "DBMS" in _subject_synonyms_for("22CS201", allow_legacy_aliases=True)


def test_calendar_sync_supports_sunday_and_custom_period_timings():
    from app.services.notifications.calendar_sync_engine import CalendarSyncEngine
    from app.services.notifications.state_diff_engine import SlotChange

    chg = SlotChange(
        change_type="ADDED",
        section="SEC-GULF",
        day="SUN",
        period=1,
        subject_code="ENG101",
        subject_name="English",
        new_room="G-1",
        new_faculty="Dr. Noor",
        old_room=None,
        old_faculty=None,
        old_time_slot=None,
        new_time_slot="SUN P1",
    )
    ics = CalendarSyncEngine.generate_ics_for_changes(
        [chg],
        timezone_name="Asia/Dubai",
        period_start_times={1: "0930"},
        period_duration_minutes={1: 45},
    )
    assert "X-WR-TIMEZONE:Asia/Dubai" in ics
    assert "BYDAY=SU" in ics or "T093000" in ics
    assert "T101500" in ics


def test_institution_summary_preserves_unconfigured_morning_start():
    from types import SimpleNamespace
    from app.services.institution_service import _to_summary

    inst = SimpleNamespace(
        id=99,
        name="Fresh Univ",
        short_name="FRESH",
        domain="fresh.example.edu",
        country="US",
        timezone="America/New_York",
        academic_year_start_month=9,
        working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=8,
        period_duration_minutes=50,
        morning_start=None,
        is_active=True,
    )
    summary = _to_summary(inst)
    assert summary.morning_start is None


def test_interval_tree_custom_break_boundaries_and_max_period():
    from solver.interval_tree import IntervalTree

    ok = IntervalTree.validate_lab_span(2, 2, max_period=10, break_boundaries=[(4, 5)])
    assert ok["is_valid"] is True
    bad = IntervalTree.validate_lab_span(3, 3, max_period=10, break_boundaries=[(4, 5)])
    assert bad["is_valid"] is False


def test_no_implicit_vfstr_room_gpu_or_domain_hardcoding(monkeypatch):
    from app.core.config import Settings
    from solver.constraints import ConstraintRules

    monkeypatch.delenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", raising=False)
    monkeypatch.delenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", raising=False)

    # Without DB context or legacy opt-in, numeric VFSTR codes are NOT assumed to be labs/GPU rooms.
    with patch("app.services.constraint_context_service.ConstraintContextService.get_lab_rooms", return_value=set()):
        assert ConstraintRules.is_practical_eligible_room("604") is False
        assert ConstraintRules.is_practical_eligible_room("AFTF-12") is False
        assert ConstraintRules.is_practical_eligible_room("CS-LAB-1") is True

    with patch("app.services.constraint_context_service.ConstraintContextService.get_gpu_lab_rooms", return_value=set()):
        assert ConstraintRules.get_gpu_lab_rooms() == set()

    # Legacy room aliases activate only when explicitly opted in.
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "true")
    with patch("app.services.constraint_context_service.ConstraintContextService.get_gpu_lab_rooms", return_value=set()):
        assert "AFTF-12" in ConstraintRules.get_gpu_lab_rooms()

    # Default CORS origins contain no hardcoded college domain.
    fresh_settings = Settings(_env_file=None, SECRET_KEY="x" * 40)
    assert all("vignan.ac.in" not in origin for origin in fresh_settings.ALLOWED_ORIGINS)
