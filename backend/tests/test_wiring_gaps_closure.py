"""Regression tests for the 7 source/caller wiring gaps closed after V39.8."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.services.notifications.calendar_sync_engine import CalendarSyncEngine
from backend.app.services.notifications.state_diff_engine import SlotChange
from backend.app.services.notifications.targeted_notification_agent import (
    TargetedTimetableNotificationAgent,
)
from backend.parser.normalizer import _load_master_subject_catalog
from backend.solver.csat_solver import CPSATSolver, SolverConfig


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"


def _run_clean_import(script: str, env_overrides: dict[str, str] | None = None) -> str:
    env = os.environ.copy()
    env.pop("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", None)
    env.pop("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{BACKEND_ROOT}"
    if env_overrides:
        env.update(env_overrides)
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return proc.stdout.strip()


def test_import_time_seeds_empty_by_default():
    script = (
        "from backend.solver import constraints, course_typologies, campus_spatial_matrix\n"
        "from backend.parser import normalizer\n"
        "assert constraints._PHYSICAL_VENUES_SEED == {}\n"
        "assert constraints._DYNAMIC_ROOM_ALIASES == {}\n"
        "assert constraints._DYNAMIC_LEADERSHIP_NAMES == set()\n"
        "assert constraints._DYNAMIC_LAB_ONLY_NAMES == set()\n"
        "assert constraints._DYNAMIC_3RD_YEAR_LIB_EXCEPTIONS == set()\n"
        "assert constraints._DYNAMIC_GPU_PRIORITY_SUBJECTS == set()\n"
        "assert 'DAA(P)' not in constraints._DYNAMIC_LAB_SUBJECTS\n"
        "assert 'LAB' in constraints._DYNAMIC_LAB_SUBJECTS\n"
        "assert course_typologies.PHYSICAL_VENUES_39 == {}\n"
        "assert course_typologies._CATALOG_BY_CODE == {}\n"
        "assert campus_spatial_matrix._DEFAULT_ROOM_TO_BLOCK == {}\n"
        "assert normalizer.MASTER_ALIAS_TO_CODE == {}\n"
        "assert normalizer.SUBJECT_TITLE_TO_CODE == {}\n"
        "assert normalizer.SUBJECT_CODE_TO_FULL_TITLE == {}\n"
        "print('DEFAULT_EMPTY_OK')\n"
    )
    assert _run_clean_import(script) == "DEFAULT_EMPTY_OK"


def test_import_time_seeds_load_only_when_opted_in():
    script = (
        "from backend.solver import constraints, course_typologies, campus_spatial_matrix\n"
        "from backend.parser import normalizer\n"
        "assert len(constraints._PHYSICAL_VENUES_SEED) > 0\n"
        "assert len(course_typologies.PHYSICAL_VENUES_39) > 0\n"
        "assert len(campus_spatial_matrix._DEFAULT_ROOM_TO_BLOCK) > 0\n"
        "assert len(normalizer.MASTER_ALIAS_TO_CODE) > 0\n"
        "assert 'DAA(P)' in constraints._DYNAMIC_LAB_SUBJECTS\n"
        "print('OPT_IN_OK')\n"
    )
    assert (
        _run_clean_import(
            script,
            {
                "ENABLE_LEGACY_VFSTR_ROOM_ALIASES": "true",
                "ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES": "true",
            },
        )
        == "OPT_IN_OK"
    )


def test_normalizer_explicit_legacy_helper_keeps_seed_service_working():
    alias_map, title_map, full_map = _load_master_subject_catalog(allow_legacy_aliases=True)
    assert isinstance(alias_map, dict) and isinstance(title_map, dict) and isinstance(full_map, dict)
    assert len(alias_map) > 0
    off_alias, off_title, off_full = _load_master_subject_catalog(allow_legacy_aliases=False)
    assert off_alias == {} and off_title == {} and off_full == {}


def test_solve_service_source_forwards_gpu_required_on_all_components():
    src = (BACKEND_ROOT / "app" / "services" / "solve_service.py").read_text(encoding="utf-8")
    assert src.count('"gpu_required": bool(getattr(ss_item.subject, "gpu_required", False))') == 4


def test_csat_solver_emits_gpu_required_on_output_entry():
    sections = [{"id": 1, "name": "SEC-1", "student_count": 30, "shift_code": "REGULAR"}]
    rooms = [
        {
            "id": 10,
            "code": "GPU-101",
            "room_type": "gpu_lab",
            "capacity": 40,
            "gpu_capable": True,
        }
    ]
    time_slots = [
        {
            "id": 101,
            "day": "MON",
            "period": 1,
            "start_time": "09:00",
            "end_time": "10:00",
            "shift_id": "REGULAR",
            "is_blocked": False,
        }
    ]
    section_subjects = [
        {
            "section_id": 1,
            "section_name": "SEC-1",
            "subject_id": 50,
            "subject_code": "DLX101",
            "subject_name": "Deep Learning Studio",
            "subject_type": "P",
            "activity_type": "P",
            "slots_needed": 1,
            "total_slots_needed": 1,
            "continuous_slots": 1,
            "faculty_id": 7,
            "faculty_name": "Dr. Synth",
            "gpu_required": True,
        }
    ]
    solver = CPSATSolver(
        SolverConfig(
            allow_dynamic_calendar=True,
            max_time_seconds=5,
        )
    )
    res = solver.solve(
        sections=sections,
        rooms=rooms,
        time_slots=time_slots,
        section_subjects=section_subjects,
    )
    entries = res.get("timetable_entries") or res.get("entries") or res.get("slots") or []
    assert len(entries) == 1
    assert entries[0]["gpu_required"] is True


def test_calendar_sync_wrappers_forward_tenant_timezone_and_timings():
    change = SlotChange(
        change_type="MOVED",
        section="CS-A",
        day="SUN",
        period=1,
        subject_code="ALG101",
        subject_name="Algorithms",
        old_room="R1",
        new_room="R2",
        old_faculty="Dr. A",
        new_faculty="Dr. A",
        old_time_slot="SUN P1",
        new_time_slot="SUN P1",
    )
    fac_ics = CalendarSyncEngine.generate_faculty_ics(
        [change],
        "Dr. A",
        timezone_name="Asia/Dubai",
        period_start_times={1: "1000"},
        period_duration_minutes={1: 45},
    )
    assert "X-WR-TIMEZONE:Asia/Dubai" in fac_ics
    assert "TZID=Asia/Dubai:20260101T100000" in fac_ics
    assert "TZID=Asia/Dubai:20260101T104500" in fac_ics
    assert "BYDAY=SU" in fac_ics

    sec_ics = CalendarSyncEngine.generate_section_ics(
        [change],
        "CS-A",
        timezone_name="America/New_York",
        period_start_times={1: "0930"},
        period_duration_minutes={1: 50},
    )
    assert "X-WR-TIMEZONE:America/New_York" in sec_ics
    assert "TZID=America/New_York:20260101T093000" in sec_ics
    assert "TZID=America/New_York:20260101T102000" in sec_ics


def test_targeted_notification_agent_loads_db_calendar_context():
    inst_res = MagicMock()
    inst_res.first.return_value = (42, "America/New_York", None)
    slot_res = MagicMock()
    slot_res.all.return_value = [
        (1, time(9, 30), time(10, 20)),
        (2, time(10, 30), time(11, 15)),
    ]
    fake_db = SimpleNamespace(execute=AsyncMock(side_effect=[inst_res, slot_res]))
    tz_name, starts, durs, sem_start = asyncio.run(
        TargetedTimetableNotificationAgent._load_calendar_context(version_id=7, db=fake_db)
    )
    assert tz_name == "America/New_York"
    assert starts == {1: "0930", 2: "1030"}
    assert durs == {1: 50, 2: 45}
    assert sem_start is None
