"""Focused tests for dynamic-calendar repair filters and institution timezone formatting."""

from __future__ import annotations

from datetime import datetime, timezone

from app.core.datetime_utils import format_institution_12h
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def test_format_institution_12h_respects_tenant_timezone_across_midnight():
    utc_dt = datetime(2026, 12, 21, 22, 30, 0, tzinfo=timezone.utc)
    # 22:30 UTC == 2026-12-22 04:00:00 AM IST (+05:30)
    assert format_institution_12h(utc_dt, "Asia/Kolkata", include_tz=True) == "22-12-2026, 04:00:00 AM Asia/Kolkata"
    # 22:30 UTC == 2026-12-21 05:30:00 PM America/New_York (EST -05:00)
    assert format_institution_12h(utc_dt, "America/New_York", include_tz=True) == "21-12-2026, 05:30:00 PM America/New_York"
    # 22:30 UTC == 2026-12-21 10:30:00 PM UTC
    assert format_institution_12h(utc_dt, "UTC", include_tz=True) == "21-12-2026, 10:30:00 PM UTC"
    # Invalid timezone safely falls back to UTC, never silently shifts to IST
    assert format_institution_12h(utc_dt, "Invalid/Zone", include_tz=True) == "21-12-2026, 10:30:00 PM UTC"


def test_dynamic_calendar_local_repair_allows_wed_p5_and_year4_p1():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False, allow_dynamic_calendar=True))
    res = solver.solve_local_repair(
        current_entries=[
            {
                "section": "IV BIO-A",
                "day": "WED",
                "period": 5,
                "subject": "BIO401",
                "subject_type": "L",
                "room": "R101",
                "student_count": 30,
                "faculty": ["Dr. Rao"],
            }
        ],
        available_rooms=[
            {"code": "R202", "room_type": "classroom", "capacity": 60},
        ],
        disrupted_room_code="R101",
    )
    assert isinstance(res, dict)
    repaired = res.get("repaired_entries") or res.get("entries") or []
    assert len(repaired) == 1
    assert repaired[0]["room"] == "R202"
    assert repaired[0]["day"] == "WED"
    assert repaired[0]["period"] == 5

    # Also verify Year 4 regular course on P1 stays allowed under dynamic calendar
    res_p1 = solver.solve_local_repair(
        current_entries=[
            {
                "section": "IV BIO-A",
                "day": "MON",
                "period": 1,
                "subject": "BIO402",
                "subject_type": "L",
                "room": "R101",
                "student_count": 30,
                "faculty": ["Dr. Rao"],
            }
        ],
        available_rooms=[
            {"code": "R202", "room_type": "classroom", "capacity": 60},
        ],
        disrupted_room_code="R101",
    )
    repaired_p1 = res_p1.get("repaired_entries") or res_p1.get("entries") or []
    assert len(repaired_p1) == 1
    assert repaired_p1[0]["room"] == "R202"
    assert repaired_p1[0]["day"] == "MON"
    assert repaired_p1[0]["period"] == 1


def test_dynamic_calendar_local_repair_respects_sunday_and_sparse_calendar():
    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False, allow_dynamic_calendar=True))
    # Sparse calendar: ONLY SUN P10 and MON P1 are bookable (MON P2 is occupied by another section in R202)
    solver.time_slots = [
        {"day": "MON", "period": 1, "is_blocked": False},
        {"day": "SUN", "period": 10, "is_blocked": False},
        {"day": "TUE", "period": 3, "is_blocked": True},
    ]
    res = solver.solve_local_repair(
        current_entries=[
            {
                "section": "I BIO-A",
                "day": "MON",
                "period": 1,
                "subject": "BIO101",
                "subject_type": "L",
                "room": "R101",
                "student_count": 30,
                "faculty": ["Dr. Lee"],
            },
            {
                "section": "I BIO-B",
                "day": "MON",
                "period": 1,
                "subject": "BIO102",
                "subject_type": "L",
                "room": "R202",
                "student_count": 30,
                "faculty": ["Dr. Kim"],
            },
        ],
        available_rooms=[
            {"code": "R202", "room_type": "classroom", "capacity": 60},
        ],
        disrupted_room_code="R101",
    )
    repaired = res.get("repaired_entries") or res.get("entries") or []
    moved = [e for e in repaired if e["section"] == "I BIO-A"]
    assert len(moved) == 1
    assert moved[0]["room"] == "R202"
    assert moved[0]["day"] == "SUN"
    assert moved[0]["period"] == 10
    assert moved[0]["repair_stage"] == "STAGE_3_CROSS_DAY"
