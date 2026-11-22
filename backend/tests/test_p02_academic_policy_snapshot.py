"""Test suite for academic policy snapshot engine (Phase P02 Stream A)."""
import pytest
import pytest_asyncio
from datetime import date, time
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.models.base import BaseModel
from app.models.institution import Institution
from app.models.academic_year import AcademicYear
from app.models.user import User
from app.models.department import Department
from app.models.branch import Branch
from app.models.section import Section
from app.schemas.academic_policy import PolicyTopic
from app.services.academic_policy_snapshot_service import (
    get_acse_13_policy_definitions,
    build_acse_policy_proposals,
    create_in_memory_policy_snapshot,
    seed_authoritative_policies_to_db,
)

pytestmark = pytest.mark.no_db


def test_get_acse_13_policy_definitions():
    defs = get_acse_13_policy_definitions()
    assert len(defs) == 13
    for topic in PolicyTopic:
        assert topic.value in defs
        assert "parameters" in defs[topic.value]
        assert "source_authority" in defs[topic.value]
        assert "reason" in defs[topic.value]


def test_build_acse_policy_proposals():
    proposals = build_acse_policy_proposals(
        academic_year_id=1,
        effective_from=date(2026, 6, 1),
        effective_to=date(2026, 12, 31),
    )
    assert len(proposals) == 13
    topics = {p.topic.value for p in proposals}
    assert topics == {t.value for t in PolicyTopic}


def test_create_in_memory_policy_snapshot():
    snapshot = create_in_memory_policy_snapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date(2026, 6, 1),
    )
    assert snapshot.institution_id == 1
    assert snapshot.academic_year_id == 1
    assert len(snapshot.policies) == 13
    assert len(snapshot.policy_sha256) == 64
    assert snapshot.get("COUNSELLING") is not None
    minors = snapshot.get("MINORS")
    assert minors is not None
    assert minors["parameters"]["weekdays"] in (["THU", "WED"], ["WED", "THU"])


@pytest_asyncio.fixture
async def policy_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.execute(text("PRAGMA foreign_keys=ON"))
        await conn.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with factory() as db:
        inst = Institution(
            id=1, name="VFSTR ACSE", short_name="VFSTR",
            working_days='["MON","TUE","WED","THU","FRI","SAT"]',
            daily_periods=8, period_duration_minutes=50,
            morning_start=time(8, 15), is_active=True,
        )
        db.add(inst)
        await db.commit()
        db.info["institution_id"] = 1
        db.add(AcademicYear(id=1, institution_id=1, year=2026, semester=1, is_current=True))
        dept = Department(id=1, institution_id=1, code="ACSE", name="School of Computing")
        db.add(dept)
        branch = Branch(id=1, institution_id=1, dept_id=1, code="AIML", name="CSE (AI & ML)")
        db.add(branch)

        # Add sample sections matching demand IDs
        for sid, yl, lbl in [(681, 2, "A"), (682, 2, "B"), (697, 3, "E")]:
            db.add(Section(
                id=sid, institution_id=1, branch_id=1, year_level=yl,
                label=lbl, name=f"SEC-{sid}", strength=60, academic_year_id=1, is_active=True,
            ))

        # Add users
        proposer = User(
            id=101, institution_id=1, email="coord@vfstr.ac.in",
            password_hash="not-a-login-hash", role="DEPT_COORDINATOR", is_active=True,
        )
        approver = User(
            id=102, institution_id=1, email="hod@vfstr.ac.in",
            password_hash="not-a-login-hash", role="ADMIN", is_active=True,
        )
        db.add_all([proposer, approver])
        await db.commit()
        yield db
    await engine.dispose()


@pytest.mark.asyncio
async def test_seed_authoritative_policies_to_db(policy_db):
    proposer = {"sub": "coord@vfstr.ac.in", "institution_id": 1, "role": "DEPT_COORDINATOR"}
    approver = {"sub": "hod@vfstr.ac.in", "institution_id": 1, "role": "ADMIN"}

    sample_demand = {"681": 36, "682": 36, "697": 45}
    result = await seed_authoritative_policies_to_db(
        db=policy_db,
        institution_id=1,
        academic_year_id=1,
        proposer_user=proposer,
        approver_user=approver,
        effective_from=date(2026, 6, 1),
        effective_to=date(2026, 12, 31),
        section_demand=sample_demand,
        year2_section_ids={"681", "682"},
    )

    assert result["policies_approved_count"] == 13
    readiness = result["readiness"]
    assert readiness["approval_records_complete"] is True
    assert readiness["missing_topics"] == []
    assert len(readiness["approved_topics"]) == 13
    assert readiness["compiler_ready"] is True
    assert readiness["compiler_error"] is None
