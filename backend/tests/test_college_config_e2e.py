"""End-to-end regression tests for college-configurable settings (zero-migration pass)."""

from __future__ import annotations

import asyncio
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError

from backend.app.schemas.configure import SubjectCreate, SubjectUpdate
from backend.app.schemas.institution import BootstrapSubjectItem
from backend.app.schemas.multi_campus import AcademicRegulationCreate
from backend.app.services.notifications.calendar_sync_engine import CalendarSyncEngine
from backend.app.services.notifications.state_diff_engine import SlotChange
from backend.app.services.notifications.targeted_notification_agent import (
    TargetedTimetableNotificationAgent,
)
from backend.solver.campus_spatial_matrix import CampusSpatialMatrix


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_academic_regulation_max_lab_block_size_validation():
    reg = AcademicRegulationCreate(
        code="REG2026",
        name="B.Tech 2026",
        default_lab_block_size=2,
        max_lab_block_size=6,
    )
    assert reg.default_lab_block_size == 2
    assert reg.max_lab_block_size == 6

    reg_default_only = AcademicRegulationCreate(
        code="REG2026B",
        name="Default Only",
        default_lab_block_size=3,
    )
    assert reg_default_only.max_lab_block_size is None

    with pytest.raises(ValidationError):
        AcademicRegulationCreate(
            code="BAD",
            name="Max below default",
            default_lab_block_size=4,
            max_lab_block_size=2,
        )

    with pytest.raises(ValidationError):
        AcademicRegulationCreate(
            code="BAD13",
            name="Above ceiling",
            default_lab_block_size=2,
            max_lab_block_size=13,
        )


def test_subject_requires_consecutive_ceiling_is_12():
    sub = SubjectCreate(code="ML12", full_name="Studio", requires_consecutive=12)
    assert sub.requires_consecutive == 12
    upd = SubjectUpdate(requires_consecutive=6)
    assert upd.requires_consecutive == 6
    boot = BootstrapSubjectItem(
        code="ML12",
        full_name="Studio",
        lecture_hours=0,
        tutorial_hours=0,
        lab_hours=12,
        is_lab=True,
        gpu_required=False,
        slot_type="P",
        delivery_modality="PRACTICAL",
        lab_batch_required=False,
        requires_consecutive=12,
    )
    assert boot.requires_consecutive == 12

    with pytest.raises(ValidationError):
        SubjectCreate(code="ML13", full_name="Too long", requires_consecutive=13)
    with pytest.raises(ValidationError):
        SubjectUpdate(requires_consecutive=13)


def test_solve_service_and_wizard_forward_requires_consecutive():
    solve_src = (REPO_ROOT / "backend" / "app" / "services" / "solve_service.py").read_text(encoding="utf-8")
    wizard_src = (REPO_ROOT / "backend" / "app" / "api" / "v1" / "wizard_solve.py").read_text(encoding="utf-8")
    assert '"requires_consecutive": getattr(ss_item.subject, "requires_consecutive", None)' in solve_src
    assert '"prefer_double_period": bool(' in solve_src
    assert '"requires_consecutive": getattr(sub_row, "requires_consecutive", None)' in wizard_src
    assert '"prefer_double_period": bool(' in wizard_src


def test_campus_spatial_matrix_honors_tenant_block_transit_costs():
    # Case 1: Tenant has custom transit cost between ENG and SCI
    with (
        patch("app.core.tenant_context.current_institution_id", return_value=77),
        patch(
            "app.services.constraint_context_service.ConstraintContextService.get_room_to_block",
            return_value={"E101": "ENG", "S202": "SCI", "NB601": "NB", "AFTF-12": "AF"},
        ),
        patch(
            "app.services.constraint_context_service.ConstraintContextService.get_room_to_floor",
            return_value={"E101": 1, "S202": 2},
        ),
        patch(
            "app.services.constraint_context_service.ConstraintContextService.get_transit_costs",
            return_value={("ENG", "SCI"): 25},
        ),
    ):
        matrix = CampusSpatialMatrix()
        assert matrix.get_transit_cost("E101", "S202") == 25
        assert matrix.get_transit_cost("S202", "E101") == 25
        assert matrix.get_transit_cost("E101", "E101") == 0
        # Unconfigured NB <-> AF returns 0 for tenant 77, NOT VFSTR's hardcoded 40!
        assert matrix.get_transit_cost("NB601", "AFTF-12") == 0


def test_calendar_sync_and_notification_agent_use_academic_year_start_date():
    inst_res = MagicMock()
    inst_res.first.return_value = (12, "Europe/London", date(2026, 9, 14))
    slot_res = MagicMock()
    slot_res.all.return_value = [(1, time(9, 0), time(9, 50))]
    fake_db = SimpleNamespace(execute=AsyncMock(side_effect=[inst_res, slot_res]))
    tz, starts, durs, sem_start = asyncio.run(
        TargetedTimetableNotificationAgent._load_calendar_context(version_id=3, db=fake_db)
    )
    assert tz == "Europe/London"
    assert starts == {1: "0900"}
    assert durs == {1: 50}
    assert sem_start == "20260914"

    change = SlotChange(
        change_type="ADDED",
        section="ENG-1",
        day="MON",
        period=1,
        subject_code="CS101",
        subject_name="Intro CS",
        old_room=None,
        new_room="ENG-101",
        old_faculty=None,
        new_faculty="Dr. Taylor",
        old_time_slot=None,
        new_time_slot="MON P1",
    )
    ics = CalendarSyncEngine.generate_ics_for_changes(
        [change],
        timezone_name=tz,
        period_start_times=starts,
        period_duration_minutes=durs,
        semester_start_date=sem_start,
    )
    assert "TZID=Europe/London:20260914T090000" in ics
    assert "TZID=Europe/London:20260914T095000" in ics


def test_frontend_detail_modal_and_logo_are_institution_neutral():
    detail_src = (
        REPO_ROOT / "frontend" / "src" / "components" / "subjects" / "CurriculumDetailModal.tsx"
    ).read_text(encoding="utf-8")
    assert "AFTF-12" not in detail_src
    assert "601-619" not in detail_src
    assert "604-617" not in detail_src

    logo_src = (
        REPO_ROOT / "frontend" / "src" / "components" / "ui" / "VfstrLogo.tsx"
    ).read_text(encoding="utf-8")
    assert "#715498" not in logo_src
    assert "vfstrCircleClip" not in logo_src
    assert "getActiveInstitutionMeta" in logo_src
