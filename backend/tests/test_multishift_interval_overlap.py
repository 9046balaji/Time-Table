"""Regression tests proving multi-shift conflict detection uses actual overlapping intervals."""

from __future__ import annotations

from app.services.multi_agent_scheduler import FacultyWorkloadAgent


def test_different_shift_codes_non_overlapping_intervals_allowed():
    slots = [
        {"section": "SEC-M", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "shift_code": "MORNING", "start_time": "08:00", "end_time": "08:50", "room": "R-1", "faculty": ["Dr. Overlap"]},
        {"section": "SEC-E", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 1, "shift_code": "EVENING", "start_time": "14:00", "end_time": "14:50", "room": "R-2", "faculty": ["Dr. Overlap"]},
    ]
    vote = FacultyWorkloadAgent.cast_vote(slots)
    assert vote.vote == "APPROVE", vote.rationale


def test_different_shift_codes_overlapping_intervals_rejected():
    slots = [
        {"section": "SEC-D", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "shift_code": "DAY", "start_time": "09:00", "end_time": "10:00", "room": "R-1", "faculty": ["Dr. Overlap"]},
        {"section": "SEC-A", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 2, "shift_code": "ALT", "start_time": "09:30", "end_time": "10:30", "room": "R-2", "faculty": ["Dr. Overlap"]},
    ]
    vote = FacultyWorkloadAgent.cast_vote(slots)
    assert vote.vote == "REJECT"
    assert vote.has_veto_power is True
    assert int((vote.metrics or {}).get("hard_vetoes", 0)) >= 1
    assert "rejected" in vote.rationale.lower()
    assert any("double-booked" in str(i).lower() for i in (vote.metrics or {}).get("sample_issues", []))
