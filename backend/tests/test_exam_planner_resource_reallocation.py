from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.services.exam_planner import plan_exams


@pytest.mark.no_db
def test_planner_staggers_papers_when_earliest_allocation_overbooks_invigilator():
    tasks = [
        {"section": section, "subject": "CS101", "component": "THEORY",
         "registered_students": 10, "course_teachers": []}
        for section in ("SECTION-A", "SECTION-B")
    ]
    rooms = [
        {"code": f"R-{index}", "room_type": "classroom", "capacity": 30,
         "is_available": True}
        for index in (1, 2)
    ]
    faculty = [{"id": 1, "name": "Available Invigilator"}]
    options = {
        "start_date": (date.today() + timedelta(days=1)).isoformat(),
        "num_days": 2,
        "spacing_factor": 0.5,
        "max_exams_per_day": 1,
    }

    result = plan_exams(tasks, rooms, faculty, options)

    assert result["status"] == "COMPLETED"
    assert result["total_exams_scheduled"] == 2
    assert len({(exam["date"], exam["session"]) for exam in result["scheduled_exams"]}) == 2
    assert result["audit_report"]["is_valid"] is True


@pytest.mark.no_db
def test_planner_reports_unknown_solver_status_without_claiming_infeasible(monkeypatch):
    from ortools.sat.python import cp_model
    from app.services import exam_planner

    class UnknownSolver:
        def __init__(self):
            self.parameters = SimpleNamespace(max_time_in_seconds=0, num_search_workers=0)

        def solve(self, _model):
            return cp_model.UNKNOWN

    monkeypatch.setattr(exam_planner.cp_model, "CpSolver", UnknownSolver)
    tasks = [{"section": "SECTION-A", "subject": "CS101", "component": "THEORY",
              "registered_students": 10, "course_teachers": []}]
    rooms = [{"code": "R-1", "room_type": "classroom", "capacity": 30,
              "is_available": True}]
    options = {
        "start_date": (date.today() + timedelta(days=1)).isoformat(),
        "num_days": 2,
        "spacing_factor": 0.5,
        "max_exams_per_day": 1,
    }

    result = plan_exams(tasks, rooms, [], options)

    assert result["status"] == "UNKNOWN"
    assert result["hard_violations"] is None
    assert result["metrics_status"] == "NOT_MEASURED"
