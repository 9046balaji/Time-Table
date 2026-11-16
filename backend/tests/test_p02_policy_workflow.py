"""P02 contract tests. SQLite/service identities are not institutional approvals."""
from datetime import date
import pytest
import pytest_asyncio
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models.base import BaseModel
from app.models.institution import Institution
from app.models.academic_year import AcademicYear
from app.models.user import User
from app.models.academic_policy import AcademicPolicyVersion, AcademicPolicyEvent
from app.schemas.academic_policy import PolicyProposal, PolicyDecision, PolicyScope, PolicyTopic
from app.services.academic_policy_service import AcademicPolicyService, content_digest

pytestmark = [pytest.mark.no_db, pytest.mark.asyncio]


def proposal(**changes):
    value = dict(academic_year_id=1, topic="COUNSELLING", rule_version="synthetic-1",
        effective_from="2026-01-01", effective_to="2027-12-31", parameters={"day": "WED", "period": 5},
        source_authority="Synthetic test committee decision; not real ACSE policy", reason="Test policy lifecycle")
    value.update(changes)
    return PolicyProposal(**value)


def decision(action, sequence):
    return PolicyDecision(action=action, expected_sequence=sequence, reason="Synthetic lifecycle decision",
        source_evidence="Test-only authorized committee fixture")


@pytest_asyncio.fixture
async def policy_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.execute(text("PRAGMA foreign_keys=ON"))
        await conn.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with factory() as db:
        db.add_all([Institution(id=1, name="Synthetic A", short_name="P02A"), Institution(id=2, name="Synthetic B", short_name="P02B")])
        await db.commit()
        for tenant in (1, 2):
            db.info["institution_id"] = tenant
            db.add(AcademicYear(id=tenant, institution_id=tenant, year=2026, semester=1))
            for number, role in ((1, "DEPT_COORDINATOR"), (2, "ADMIN"), (3, "STUDENT")):
                db.add(User(id=tenant * 10 + number, institution_id=tenant,
                    email=f"u{number}@tenant{tenant}.test", password_hash="not-a-login-fixture", role=role))
            await db.commit()
        db.info["institution_id"] = 1
        yield db
    await engine.dispose()


def service(db, number=1, tenant=1, role=None):
    return AcademicPolicyService(db, {"sub": f"u{number}@tenant{tenant}.test", "institution_id": tenant,
        "role": role or {1: "DEPT_COORDINATOR", 2: "ADMIN", 3: "STUDENT"}[number]})


async def approved(db, payload=None):
    created = await service(db).propose(payload or proposal())
    await service(db, 2).decide(created["id"], decision("REVIEWED", 1))
    return await service(db, 2).decide(created["id"], decision("APPROVED", 2))


async def test_strict_payload_and_all_thirteen_topics():
    assert len(PolicyTopic) == 13
    for injected in ({"approved": True}, {"institution_id": 2}, {"proposer_user_id": 12}, {"status": "APPROVED"}):
        with pytest.raises(ValidationError):
            proposal(**injected)
    with pytest.raises(ValidationError):
        proposal(effective_to="2025-01-01")
    with pytest.raises(ValidationError):
        proposal(parameters={"value": float("nan")})


async def test_scope_normalization_has_stable_identity():
    first = PolicyScope(program_codes=["DS", "CS", "DS"], cohort_years=[3, 2])
    second = PolicyScope(program_codes=["CS", "DS"], cohort_years=[2, 3])
    assert content_digest(first.model_dump()) == content_digest(second.model_dump())
    with pytest.raises(ValidationError):
        PolicyScope(section_ids=[0])


async def test_proposal_snapshot_and_readiness_fail_closed(policy_db):
    created = await service(policy_db).propose(proposal())
    assert created["status"] == "PROPOSED" and created["event_sequence"] == 1
    assert created["proposer_user_id"] == 11
    assert created["content_hash"] == content_digest(proposal().model_dump(mode="json"))
    ready = await service(policy_db).readiness(1, PolicyScope(), date(2026, 6, 1))
    assert len(ready["missing_topics"]) == 13
    assert ready["publication_ready"] is False and ready["solver_effective"] is False


async def test_no_self_review_or_approval(policy_db):
    created = await service(policy_db, 2).propose(proposal())
    with pytest.raises(HTTPException) as denied:
        await service(policy_db, 2).decide(created["id"], decision("REVIEWED", 1))
    assert denied.value.status_code == 403
    await service(policy_db).decide(created["id"], decision("REVIEWED", 1))
    with pytest.raises(HTTPException) as denied:
        await service(policy_db, 2).decide(created["id"], decision("APPROVED", 2))
    assert denied.value.status_code == 403


async def test_approval_requires_review_admin_and_current_sequence(policy_db):
    created = await service(policy_db).propose(proposal())
    with pytest.raises(HTTPException) as invalid:
        await service(policy_db, 2).decide(created["id"], decision("APPROVED", 1))
    assert invalid.value.status_code == 409
    await service(policy_db, 2).decide(created["id"], decision("REVIEWED", 1))
    with pytest.raises(HTTPException) as stale:
        await service(policy_db, 2).decide(created["id"], decision("APPROVED", 1))
    assert stale.value.status_code == 409
    with pytest.raises(HTTPException) as denied:
        await service(policy_db).decide(created["id"], decision("APPROVED", 2))
    assert denied.value.status_code == 403
    result = await service(policy_db, 2).decide(created["id"], decision("APPROVED", 2))
    assert result["status"] == "APPROVED" and result["solver_effective"] is False
    assert [h["action"] for h in result["history"]] == ["PROPOSED", "REVIEWED", "APPROVED"]


async def test_membership_revocation_role_change_and_read_authority(policy_db):
    created = await service(policy_db).propose(proposal())
    actor = await policy_db.get(User, 12)
    actor.is_active = False
    await policy_db.flush()
    with pytest.raises(HTTPException) as inactive:
        await service(policy_db, 2).decide(created["id"], decision("REVIEWED", 1))
    assert inactive.value.status_code == 403
    actor.is_active = True
    actor.role = "HOD"
    await policy_db.flush()
    with pytest.raises(HTTPException):
        await service(policy_db, 2).detail(created["id"])
    with pytest.raises(HTTPException):
        await service(policy_db, 3).detail(created["id"])


async def test_cross_tenant_period_and_proposal_not_found(policy_db):
    with pytest.raises(HTTPException) as missing:
        await service(policy_db).propose(proposal(academic_year_id=2))
    assert missing.value.status_code == 404
    created = await service(policy_db).propose(proposal())
    with pytest.raises(HTTPException) as hidden:
        await service(policy_db, tenant=2).detail(created["id"])
    assert hidden.value.status_code == 404


async def test_effective_dates_and_exact_scope_only(policy_db):
    created = await approved(policy_db, proposal(scope={"cohort_years": [2]}))
    assert created["status"] == "APPROVED"
    for scope, when in ((PolicyScope(), date(2026, 6, 1)), (PolicyScope(cohort_years=[2]), date(2028, 1, 1))):
        ready = await service(policy_db).readiness(1, scope, when)
        assert "COUNSELLING" in ready["missing_topics"]
    ready = await service(policy_db).readiness(1, PolicyScope(cohort_years=[2]), date(2026, 6, 1))
    assert ready["approved_topics"]["COUNSELLING"]["version_id"] == created["id"]


async def test_revision_requires_explicit_supersession_and_preserves_coverage(policy_db):
    original = await approved(policy_db)
    successor = await service(policy_db).propose(proposal(effective_from="2027-01-01", supersedes_id=original["id"]))
    await service(policy_db, 2).decide(successor["id"], decision("REVIEWED", 1))
    await service(policy_db, 2).decide(successor["id"], decision("APPROVED", 2))
    assert (await service(policy_db).detail(original["id"]))["status"] == "SUPERSEDED"
    assert successor["revision"] == 2
    for when, expected in ((date(2026, 6, 1), original["id"]), (date(2027, 6, 1), successor["id"])):
        ready = await service(policy_db).readiness(1, PolicyScope(), when)
        assert ready["approved_topics"]["COUNSELLING"]["version_id"] == expected
    await service(policy_db, 2).decide(successor["id"], decision("REVOKED", 3))
    ready = await service(policy_db).readiness(1, PolicyScope(), date(2027, 6, 1))
    assert "COUNSELLING" in ready["missing_topics"]


async def test_ambiguous_successor_rejected(policy_db):
    await approved(policy_db)
    successor = await service(policy_db).propose(proposal())
    await service(policy_db, 2).decide(successor["id"], decision("REVIEWED", 1))
    with pytest.raises(HTTPException) as conflict:
        await service(policy_db, 2).decide(successor["id"], decision("APPROVED", 2))
    assert conflict.value.status_code == 409


async def test_rejection_is_terminal_and_rollback_leaves_no_history(policy_db):
    created = await service(policy_db).propose(proposal())
    result = await service(policy_db, 2).decide(created["id"], decision("REJECTED", 1))
    assert result["status"] == "REJECTED"
    with pytest.raises(HTTPException):
        await service(policy_db, 2).decide(created["id"], decision("REVIEWED", 2))
    await policy_db.rollback()
    assert (await policy_db.execute(select(AcademicPolicyVersion))).scalars().all() == []
    assert (await policy_db.execute(select(AcademicPolicyEvent))).scalars().all() == []


async def test_tampered_content_or_history_fails_closed(policy_db):
    created = await approved(policy_db)
    version = await policy_db.get(AcademicPolicyVersion, created["id"])
    version.parameters = {"forged": True}
    await policy_db.flush()
    with pytest.raises(HTTPException) as corrupt:
        await service(policy_db).detail(created["id"])
    assert corrupt.value.status_code == 409
    version.parameters = proposal().parameters
    await policy_db.flush()
    event = (await policy_db.execute(select(AcademicPolicyEvent).where(AcademicPolicyEvent.policy_version_id == version.id))).scalars().first()
    event.reason = "Forged"
    await policy_db.flush()
    with pytest.raises(HTTPException):
        await service(policy_db).detail(created["id"])


async def test_all_topics_approved_remain_not_solver_or_publication_ready(policy_db):
    for topic in PolicyTopic:
        await approved(policy_db, proposal(topic=topic.value))
    ready = await service(policy_db).readiness(1, PolicyScope(), date(2026, 6, 1))
    assert ready["approval_records_complete"] is True
    assert ready["missing_topics"] == [] and len(ready["approved_topics"]) == 13
    assert ready["publication_ready"] is False and ready["solver_effective"] is False
    assert ready["blocking_reasons"] == ["POLICY_COMPILER_INTEGRATION_PENDING_P05"]
