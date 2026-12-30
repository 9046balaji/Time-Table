"""Comprehensive isolated tests for the Faculty & Resource-Manager self-service lifecycle."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.audit_log import AuditLog
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.room import Room
from app.models.self_service import ResourceManagerAssignment, SelfServiceSubmission
from app.models.subject import Subject
from app.services.self_service_service import SelfServiceService


@pytest.fixture
async def ss_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as session:
        inst_a = Institution(id=1, name="College Alpha", short_name="ALPHA", timezone="UTC")
        inst_b = Institution(id=2, name="College Beta", short_name="BETA", timezone="UTC")
        session.add_all([inst_a, inst_b])
        await session.commit()

        session.info["institution_id"] = 1
        sub1 = Subject(institution_id=1, code="CS101", name="Algorithms")
        sub2 = Subject(institution_id=1, code="CS102", name="Databases")
        fac_a = Faculty(
            institution_id=1,
            employee_id="FA1",
            name="Dr. Alice",
            email="alice@alpha.edu",
            designation="Professor",
            max_hours_per_week=16,
            max_daily_classes=4,
            relief_hours=0,
        )
        room1 = Room(institution_id=1, code="R-101", room_type="classroom", capacity=60, block="A")
        room2 = Room(institution_id=1, code="R-102", room_type="computer_lab", capacity=40, block="B")
        session.add_all([sub1, sub2, fac_a, room1, room2])
        await session.commit()

        session.info["institution_id"] = 2
        sub_b = Subject(institution_id=2, code="BIO101", name="Biology")
        fac_b = Faculty(
            institution_id=2,
            employee_id="FB1",
            name="Dr. Bob",
            email="bob@beta.edu",
            designation="Professor",
            max_hours_per_week=14,
            max_daily_classes=4,
            relief_hours=0,
        )
        session.add_all([sub_b, fac_b])
        await session.commit()
        session.info["institution_id"] = 1
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_faculty_full_lifecycle_lock_unlock_approval_and_audit(ss_db: AsyncSession):
    alice = {"email": "alice@alpha.edu", "role": "FACULTY", "id": "u-alice"}
    admin = {"email": "admin@alpha.edu", "role": "INSTITUTION_ADMIN", "id": "u-admin"}

    # 1. Update draft preferences, availability, and workload
    res = await SelfServiceService.update_faculty_self_service(
        ss_db,
        1,
        alice,
        {
            "availability": {"MON": [1, 2, 3], "wed": [2, 4, 2]},
            "subject_preferences": ["cs101", "CS102", "CS101"],
            "max_hours_per_week": 18,
            "max_daily_classes": 5,
            "relief_hours": 2,
        },
    )
    assert res["profile"]["subject_preferences"] == ["CS101", "CS102"]
    assert res["profile"]["availability"] == {"MON": [1, 2, 3], "WED": [2, 4]}
    assert res["profile"]["max_hours_per_week"] == 18
    assert res["submission"]["status"] == "DRAFT"

    # Reject unknown cross-tenant subject code
    with pytest.raises(HTTPException) as exc:
        await SelfServiceService.update_faculty_self_service(
            ss_db, 1, alice, {"subject_preferences": ["BIO101"]}
        )
    assert exc.value.status_code == 422

    # 2. Submit -> Confirm & Lock
    fac = await SelfServiceService.get_owned_faculty(ss_db, 1, alice)
    sub = await SelfServiceService._transition_submit(
        ss_db, 1, alice, "FACULTY", int(fac.id), res["profile"], confirm_and_lock=False
    )
    assert sub.status == "SUBMITTED"
    locked = await SelfServiceService._transition_confirm_lock(
        ss_db, 1, alice, "FACULTY", int(fac.id), res["profile"]
    )
    assert locked.status == "LOCKED"

    # 3. Locked edits must be rejected (409)
    with pytest.raises(HTTPException) as exc_lock:
        await SelfServiceService.update_faculty_self_service(
            ss_db, 1, alice, {"max_hours_per_week": 12}
        )
    assert exc_lock.value.status_code == 409

    # 4. Request unlock -> Reject preserves LOCKED
    unlock_req = await SelfServiceService._transition_request_unlock(
        ss_db, 1, alice, "FACULTY", int(fac.id), "Need to add research relief"
    )
    assert unlock_req.status == "UNLOCK_REQUESTED"
    rejected = await SelfServiceService.review_submission(
        ss_db, 1, int(unlock_req.id), "REJECT_UNLOCK", "Freeze window", admin
    )
    assert rejected["status"] == "LOCKED"

    # 5. Re-request unlock -> Approve enables editing
    await SelfServiceService._transition_request_unlock(
        ss_db, 1, alice, "FACULTY", int(fac.id), "Dean approved relief"
    )
    approved = await SelfServiceService.review_submission(
        ss_db, 1, int(unlock_req.id), "APPROVE_UNLOCK", "Approved by dean", admin
    )
    assert approved["status"] == "APPROVED_FOR_EDIT"

    edited = await SelfServiceService.update_faculty_self_service(
        ss_db, 1, alice, {"relief_hours": 4}
    )
    assert edited["profile"]["relief_hours"] == 4
    assert edited["submission"]["status"] == "DRAFT"

    # 6. Audit history captures every transition
    history = await SelfServiceService.get_history(ss_db, 1, entity_type="FACULTY", entity_id=int(fac.id))
    actions = {h["action"] for h in history}
    assert {
        "SELF_SERVICE_DRAFT_SAVED",
        "SELF_SERVICE_SUBMITTED",
        "SELF_SERVICE_CONFIRMED_LOCKED",
        "SELF_SERVICE_UNLOCK_REQUESTED",
        "SELF_SERVICE_UNLOCK_REJECTED",
        "SELF_SERVICE_UNLOCK_APPROVED",
    }.issubset(actions)


@pytest.mark.asyncio
async def test_resource_manager_ownership_isolation_and_locking(ss_db: AsyncSession):
    admin = {"email": "admin@alpha.edu", "role": "INSTITUTION_ADMIN", "id": "u-admin"}
    rm1 = {"email": "rm1@alpha.edu", "role": "RESOURCE_MANAGER", "id": "u-rm1"}
    rm2 = {"email": "rm2@alpha.edu", "role": "RESOURCE_MANAGER", "id": "u-rm2"}

    rooms = (await ss_db.execute(select(Room).where(Room.institution_id == 1).order_by(Room.code))).scalars().all()
    r1, r2 = rooms[0], rooms[1]

    await SelfServiceService.assign_room_owner(ss_db, 1, int(r1.id), "rm1@alpha.edu", admin)
    await SelfServiceService.assign_room_owner(ss_db, 1, int(r2.id), "rm2@alpha.edu", admin)

    # RM1 sees only R1, cannot access R2
    rm1_rooms = await SelfServiceService.list_my_rooms(ss_db, 1, rm1)
    assert [x["room"]["code"] for x in rm1_rooms] == [r1.code]

    with pytest.raises(HTTPException) as exc:
        await SelfServiceService.verify_room_access(ss_db, 1, int(r2.id), rm1)
    assert exc.value.status_code == 403

    # RM1 locks R1 -> locked check rejects subsequent edits
    locked = await SelfServiceService._transition_confirm_lock(
        ss_db, 1, rm1, "ROOM", int(r1.id), rm1_rooms[0]["room"]
    )
    assert locked.status == "LOCKED"
    with pytest.raises(HTTPException) as exc_lock:
        await SelfServiceService.ensure_not_locked(ss_db, 1, "ROOM", int(r1.id))
    assert exc_lock.value.status_code == 409

    # Cross-tenant isolation: Institution 2 admin cannot review Institution 1 submission
    admin_b = {"email": "admin@beta.edu", "role": "INSTITUTION_ADMIN", "id": "u-admin-b"}
    with pytest.raises(HTTPException) as exc_ct:
        await SelfServiceService.review_submission(
            ss_db, 2, int(locked.id), "FORCE_LOCK", "hack", admin_b
        )
    assert exc_ct.value.status_code == 404


def test_approved_faculty_data_propagates_to_solver_inputs():
    from app.api.v1.wizard_solve import (
        _compile_faculty_subject_preferences,
        _configured_daily_faculty_cap,
        _configured_effective_faculty_cap,
    )

    prefs = _compile_faculty_subject_preferences([(1, "Dr. Alice", ["CS101", "CS102"])])
    assert prefs["Dr. Alice"] == ["CS101", "CS102"]
    assert _configured_effective_faculty_cap(18, 4) == 14
    assert _configured_daily_faculty_cap(5) == 5
