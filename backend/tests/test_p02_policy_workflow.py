"""P02 contract tests. SQLite/service identities are not institutional approvals."""
from datetime import date
from types import SimpleNamespace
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
from app.models.department import Department
from app.models.branch import Branch
from app.models.section import Section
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
            for number, role in ((1, "DEPT_COORDINATOR"), (2, "ADMIN"), (3, "STUDENT"), (4, "HOD")):
                db.add(User(id=tenant * 10 + number, institution_id=tenant,
                    email=f"u{number}@tenant{tenant}.test", password_hash="not-a-login-fixture", role=role))
            await db.commit()
        db.info["institution_id"] = 1
        yield db
    await engine.dispose()


def service(db, number=1, tenant=1, role=None):
    return AcademicPolicyService(db, {"sub": f"u{number}@tenant{tenant}.test", "institution_id": tenant,
        "role": role or {1: "DEPT_COORDINATOR", 2: "ADMIN", 3: "STUDENT", 4: "HOD"}[number]})


async def approved(db, payload=None):
    created = await service(db).propose(payload or proposal())
    await service(db, 4).decide(created["id"], decision("REVIEWED", 1))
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


async def test_proposal_rejects_topic_parameters_before_entering_review_queue(policy_db):
    invalid = proposal(parameters={"day": "WED", "period": 17})
    with pytest.raises(HTTPException) as error:
        await service(policy_db).propose(invalid)
    assert error.value.status_code == 422
    assert "COUNSELLING period" in error.value.detail
    assert (await policy_db.execute(select(AcademicPolicyVersion))).scalars().all() == []


async def test_scope_normalization_has_stable_identity():
    first = PolicyScope(program_codes=["DS", "CS", "DS"], cohort_years=[3, 2])
    second = PolicyScope(program_codes=["CS", "DS"], cohort_years=[2, 3])
    assert content_digest(first.model_dump()) == content_digest(second.model_dump())
    with pytest.raises(ValidationError):
        PolicyScope(section_ids=[0])


async def test_postgres_policy_actor_uses_resolver_without_users_select():
    class FakeResult:
        def mappings(self):
            return self

        def all(self):
            return [{"id": 11, "institution_id": 1, "email": "user@tenant1.test",
                     "role": "DEPT_COORDINATOR", "is_active": True}]

    class FakeSession:
        bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def __init__(self):
            self.statements = []

        async def execute(self, statement, params=None):
            self.statements.append((str(statement), params))
            return FakeResult()

    db = FakeSession()
    actor = await AcademicPolicyService(db, {
        "sub": "USER@TENANT1.TEST", "institution_id": 1, "role": "DEPT_COORDINATOR",
    }).actor()
    assert (actor.id, actor.email, actor.role) == (11, "user@tenant1.test", "DEPT_COORDINATOR")
    assert len(db.statements) == 1
    assert "resolve_login_user" in db.statements[0][0]
    assert "users" not in db.statements[0][0].lower()
    assert "institution_id, email, role" in db.statements[0][0]


async def test_sqlite_policy_actor_uses_current_active_user_email(policy_db):
    actor = await service(policy_db).actor()

    assert actor.id == 11
    assert actor.email == "u1@tenant1.test"
    assert actor.role == "DEPT_COORDINATOR"


async def test_proposal_snapshot_and_readiness_fail_closed(policy_db):
    created = await service(policy_db).propose(proposal())
    assert created["status"] == "PROPOSED" and created["event_sequence"] == 1
    assert created["proposer_user_id"] == 11
    assert created["content_hash"] == content_digest(proposal().model_dump(mode="json"))
    ready = await service(policy_db).readiness(1, PolicyScope(), date(2026, 6, 1))
    assert len(ready["missing_topics"]) == 13
    assert ready["publication_ready"] is False and ready["solver_effective"] is False


async def test_listing_bulk_loads_and_validates_history_without_returning_it_when_not_requested(policy_db):
    created = await service(policy_db).propose(proposal())
    await service(policy_db, 2).decide(created["id"], decision("REVIEWED", 1))

    compact = await service(policy_db).listing(1, include_history=False)
    assert len(compact) == 1
    assert compact[0]["status"] == "REVIEWED"
    assert compact[0]["event_sequence"] == 2
    assert compact[0]["history"] == []

    detailed = await service(policy_db).listing(1)
    assert [event["action"] for event in detailed[0]["history"]] == ["PROPOSED", "REVIEWED"]

    closed = await service(policy_db).propose(proposal(reason="Second synthetic proposal for current-only listing"))
    await service(policy_db, 2).decide(closed["id"], decision("REJECTED", 1))
    current = await service(policy_db).listing(1, include_history=False, current_only=True)
    assert [item["id"] for item in current] == [created["id"]]
    assert current[0]["status"] == "REVIEWED"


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
    await service(policy_db, 4).decide(created["id"], decision("REVIEWED", 1))
    with pytest.raises(HTTPException) as stale:
        await service(policy_db, 2).decide(created["id"], decision("APPROVED", 1))
    assert stale.value.status_code == 409
    with pytest.raises(HTTPException) as denied:
        await service(policy_db).decide(created["id"], decision("APPROVED", 2))
    assert denied.value.status_code == 403
    # Distinct 3-party maker-checker: reviewer cannot also approve.
    with pytest.raises(HTTPException) as same_reviewer:
        reviewer_row = await policy_db.get(User, 14)
        reviewer_row.role = "ADMIN"
        await policy_db.flush()
        try:
            await service(policy_db, 4, role="ADMIN").decide(created["id"], decision("APPROVED", 2))
        finally:
            reviewer_row.role = "HOD"
            await policy_db.flush()
    assert same_reviewer.value.status_code == 403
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
    await service(policy_db, 4).decide(successor["id"], decision("REVIEWED", 1))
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
    await service(policy_db, 4).decide(successor["id"], decision("REVIEWED", 1))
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


async def test_hash_valid_approval_cannot_skip_required_review_transition(policy_db):
    created = await service(policy_db).propose(proposal())
    version = await policy_db.get(AcademicPolicyVersion, created["id"])
    events = await service(policy_db)._events(version.id)
    approver = await service(policy_db, 2).actor()

    # Model a persisted, correctly hashed event inserted outside the guarded
    # transition API. Hash-chain validity alone must not make it an approval.
    service(policy_db, 2)._append(
        version, events, "APPROVED", approver,
        "Synthetic invalid direct approval", "Synthetic test evidence",
    )
    await policy_db.flush()

    from app.services.academic_policy_compiler import compile_approved_policy_snapshot

    with pytest.raises(HTTPException) as compiler_rejected:
        await compile_approved_policy_snapshot(
            policy_db,
            institution_id=1,
            academic_year_id=1,
            as_of=date(2026, 6, 1),
            section_ids={99},
            year_levels={2},
            program_codes=set(),
            components=set(),
        )
    assert compiler_rejected.value.status_code == 409

    with pytest.raises(HTTPException) as invalid_history:
        await service(policy_db).detail(version.id)
    assert invalid_history.value.status_code == 409
    assert "invalid state transition" in invalid_history.value.detail


async def test_all_topics_approved_remain_not_solver_or_publication_ready(policy_db):
    for topic in PolicyTopic:
        await approved(policy_db, proposal(topic=topic.value, parameters={
            "applicable": False, "not_applicable_reason": "Synthetic fixture",
        }))
    ready = await service(policy_db).readiness(1, PolicyScope(), date(2026, 6, 1))
    assert ready["approval_records_complete"] is True
    assert ready["missing_topics"] == [] and len(ready["approved_topics"]) == 13
    assert ready["publication_ready"] is False and ready["solver_effective"] is False
    assert ready["compiler_ready"] is False
    assert "POLICY_COMPILER_INTEGRATION_PENDING_P05" not in ready["blocking_reasons"]
    assert "POLICY_SNAPSHOT_NOT_COMPILABLE" in ready["blocking_reasons"]
    assert ready["execution_coverage_status"] == "NOT_EVALUATED"
    assert "POLICY_EXECUTION_COVERAGE_NOT_EVALUATED_P05" in ready["blocking_reasons"]


async def test_compilable_approved_snapshot_reports_compiler_ready_but_stays_gated(policy_db):
    policy_db.add(Department(id=1, institution_id=1, code="P02", name="Synthetic Department"))
    policy_db.add(Branch(id=1, institution_id=1, dept_id=1, code="P02", name="Synthetic Program"))
    policy_db.add(Section(
        id=1, institution_id=1, branch_id=1, year_level=2, label="A", name="II P02-A",
        strength=10, academic_year_id=1, is_active=True,
    ))
    await policy_db.flush()
    parameters = {
        "COUNSELLING": {"day": "MON", "period": 2},
        "YEAR3_SL": {"applicable": False, "not_applicable_reason": "Synthetic fixture"},
        "YEAR4_SL": {"applicable": False, "not_applicable_reason": "Synthetic fixture"},
        "CREDITS": {"unit": "weekly_periods", "coverage_scope": "all_selected_components",
                    "component_count": 1, "component_manifest_sha256": "A" * 64,
                    "source_ref": "synthetic://credits/manifest-v1"},
        "LIBRARY": {"required_periods_by_section": {"1": 0}, "allowed_days": ["MON"], "allowed_periods": [1]},
        "SAT_P8": {"blocked": True, "day": "SAT", "period": 8},
        "LAB_SPAN": {"max_continuous_periods": 2},
        "WEEKLY_QUOTAS": {"periods_by_section": {"1": 1}},
        "MINORS": {"applicable": False, "not_applicable_reason": "Synthetic fixture"},
        "GPU_ROOMS": {"applicable": False, "not_applicable_reason": "Synthetic fixture"},
        "TAS": {"required_joint_sessions": [], "not_applicable_reason": "Synthetic fixture"},
        "RELIEF": {"unit": "weekly_contact_periods", "coverage_scope": "all_solver_eligible_faculty",
                   "faculty_count": 1, "faculty_manifest_sha256": "B" * 64,
                   "limits_by_cadre": {"SYNTHETIC": {"weekly_limit": 1}},
                   "source_ref": "synthetic://relief/manifest-v1"},
        "BELL_TIMES": {
            "working_days": ["MON", "SAT"], "daily_periods": 8,
            "periods": [
                {"day": d, "period": p}
                for d in ("MON", "SAT")
                for p in range(1, 9)
            ],
        },
    }
    for topic in PolicyTopic:
        await approved(policy_db, proposal(topic=topic.value, parameters=parameters[topic.value]))

    ready = await service(policy_db).readiness(1, PolicyScope(), date(2026, 6, 1))
    assert ready["approval_records_complete"] is True
    assert ready["compiler_ready"] is True
    assert ready["compiler_error"] is None
    assert ready["solver_effective"] is False and ready["publication_ready"] is False
    assert "POLICY_SNAPSHOT_NOT_COMPILABLE" not in ready["blocking_reasons"]
    assert ready["execution_coverage_status"] == "NOT_EVALUATED"
    assert "POLICY_EXECUTION_COVERAGE_NOT_EVALUATED_P05" in ready["blocking_reasons"]
