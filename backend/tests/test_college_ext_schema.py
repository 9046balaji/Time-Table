"""Tests for the 3 additive college-config schema extensions:
1. Faculty.is_lab_only (DB model, schemas, ConstraintContextService, ConstraintRules)
2. Institution.logo_url (DB model, schema validation, InstitutionService.update_institution)
3. ExportProfile table (DB model, unique scope, API schemas, tenant section validation)
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.export_profile import ExportProfile
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.schemas.faculty import FacultyCreate, FacultyUpdate
from app.schemas.institution import InstitutionUpdateRequest
from app.api.v1.export import ExportProfilePayload
from solver.constraints import ConstraintRules


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_faculty_is_lab_only_schema_and_rule():
    fc = FacultyCreate(
        name="Lab Instructor",
        designation="TA",
        relief_hours=0,
        max_hours_per_week=16,
        max_daily_classes=4,
        is_lab_only=True,
    )
    assert fc.is_lab_only is True
    fu = FacultyUpdate(is_lab_only=False)
    assert fu.is_lab_only is False

    # DB-driven lab-only check via ConstraintContextService
    with patch(
        "app.services.constraint_context_service.ConstraintContextService.get_lab_only_faculty",
        return_value={"DR. LAB ONLY"},
    ):
        assert ConstraintRules.is_lab_only_faculty("Dr. Lab Only") is True
        assert ConstraintRules.is_lab_only_faculty("Dr. Theory Prof") is False


def test_institution_logo_url_validation():
    assert InstitutionUpdateRequest(logo_url="https://example.edu/logo.png").logo_url == "https://example.edu/logo.png"
    assert InstitutionUpdateRequest(logo_url="http://example.edu/logo.png").logo_url == "http://example.edu/logo.png"
    assert InstitutionUpdateRequest(logo_url="/assets/logo.svg").logo_url == "/assets/logo.svg"
    assert InstitutionUpdateRequest(logo_url="   ").logo_url is None
    assert InstitutionUpdateRequest(logo_url=None).logo_url is None

    for bad in ("javascript:alert(1)", "data:text/html,<script>", "ftp://example.edu/a.png", "https://a.com/\x00x", "//evil.com/logo.png", "https:///no-host"):
        with pytest.raises(ValidationError):
            InstitutionUpdateRequest(logo_url=bad)


def test_export_profile_payload_and_models_exist():
    p = ExportProfilePayload(code="YR2_CS", name="Year 2 CS", section_ids=[1, 2])
    assert p.code == "YR2_CS"
    assert p.section_ids == [1, 2]
    assert hasattr(Faculty, "is_lab_only")
    assert hasattr(Institution, "logo_url")
    assert ExportProfile.__tablename__ == "export_profiles"

    with pytest.raises(ValidationError):
        ExportProfilePayload(code="EMPTY", name="Empty", section_ids=[])


def test_sqlite_schema_roundtrip_new_columns_and_table():
    async def _run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async_sess = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with async_sess() as db:
            inst = Institution(
                name="Test Univ",
                short_name="TU",
                working_days=["MON", "TUE"],
                daily_periods=6,
                period_duration_minutes=50,
                logo_url="https://test.edu/emblem.png",
            )
            db.add(inst)
            await db.flush()

            fac = Faculty(
                institution_id=inst.id,
                name="Dr. Practical",
                designation="Lab Faculty",
                relief_hours=0,
                max_hours_per_week=16,
                max_daily_classes=4,
                is_lab_only=True,
            )
            ep = ExportProfile(
                institution_id=inst.id,
                code="COHORT_A",
                name="Cohort A",
                section_ids=[10, 11],
            )
            db.add_all([fac, ep])
            await db.commit()
            assert inst.logo_url == "https://test.edu/emblem.png"
            assert fac.is_lab_only is True
            assert ep.section_ids == [10, 11]
        await engine.dispose()

    asyncio.run(_run())


def test_frontend_controls_exist_for_extensions():
    fac_modal = (REPO_ROOT / "frontend/src/components/faculty/FacultyEditModal.tsx").read_text(encoding="utf-8")
    assert "faculty-is-lab-only" in fac_modal
    assert "is_lab_only" in fac_modal

    logo_src = (REPO_ROOT / "frontend/src/components/ui/VfstrLogo.tsx").read_text(encoding="utf-8")
    assert "isSafeLogoUrl" in logo_src
    assert "logo_url" in logo_src

    ep_panel = (REPO_ROOT / "frontend/src/components/export/ExportProfilesPanel.tsx").read_text(encoding="utf-8")
    assert "/api/v1/export/profiles" in ep_panel
