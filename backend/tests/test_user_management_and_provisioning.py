"""Comprehensive unit & integration tests for provisioning, RBAC, dept isolation, and user management."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.core.auth import (
    _revocation_keys,
    create_access_token,
)
from app.core.auth_database import get_auth_db
from app.core.database import get_db
from app.core.redis_cache import RedisCacheManager
from app.core.security import (
    generate_temporary_password,
    hash_password,
    validate_password_strength,
)
from app.models.audit_log import AuditLog
from app.models.base import BaseModel
from app.models.department import Department
from app.models.institution import Institution
from app.models.user import User
from app.services.provisioning_service import (
    ProvisionSpec,
    provision_bootstrap_accounts,
    provision_super_admin,
)

pytestmark = [pytest.mark.no_db]


class FakeRedis:
    """In-memory async Redis stub enforcing revocation lookups."""

    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None):
        self.store[key] = str(value)

    async def delete(self, key: str):
        self.store.pop(key, None)


def _strong_pw(tag: str) -> str:
    return f"Str0ng!Pass-{tag}#2026"


@pytest_asyncio.fixture
async def env(monkeypatch):
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.execute(text("PRAGMA foreign_keys=ON"))
        await conn.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False, class_=AsyncSession)
    redis = FakeRedis()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)

    async with factory() as db:
        inst_a = Institution(id=1, name="Alpha Institute", short_name="ALPHA", is_active=True)
        inst_b = Institution(id=2, name="Beta University", short_name="BETA", is_active=True)
        inst_inactive = Institution(id=3, name="Closed College", short_name="CLOSED", is_active=False)
        db.add_all([inst_a, inst_b, inst_inactive])
        await db.commit()

        db.info["institution_id"] = 1
        d_a1 = Department(id=10, institution_id=1, code="CSE", name="Computer Science")
        d_a2 = Department(id=11, institution_id=1, code="ECE", name="Electronics")
        db.add_all([d_a1, d_a2])
        await db.commit()
        db.info["institution_id"] = 2
        d_b1 = Department(id=20, institution_id=2, code="MECH", name="Mechanical")
        db.add(d_b1)
        await db.commit()

        # Seed minimal accounts across two distinct institutions (no hardcoded VFSTR names).
        db.info["institution_id"] = 1
        db.add_all([
            User(
                id=100, institution_id=1, dept_id=None,
                email="root@alpha.edu", full_name="Alpha Root",
                password_hash=hash_password(_strong_pw("root")),
                role="SUPER_ADMIN", is_active=True,
            ),
            User(
                id=101, institution_id=1, dept_id=None,
                email="admin@alpha.edu", full_name="Alpha Admin",
                password_hash=hash_password(_strong_pw("adminA")),
                role="INSTITUTION_ADMIN", is_active=True,
            ),
            User(
                id=102, institution_id=1, dept_id=10,
                email="hod.cse@alpha.edu", full_name="CSE HOD",
                password_hash=hash_password(_strong_pw("hodCse")),
                role="HOD", is_active=True,
            ),
            User(
                id=103, institution_id=1, dept_id=10,
                email="fac.cse@alpha.edu", full_name="CSE Faculty",
                password_hash=hash_password(_strong_pw("facCse")),
                role="FACULTY", is_active=True,
            ),
            User(
                id=104, institution_id=1, dept_id=11,
                email="fac.ece@alpha.edu", full_name="ECE Faculty",
                password_hash=hash_password(_strong_pw("facEce")),
                role="FACULTY", is_active=True,
            ),
        ])
        await db.commit()
        db.info["institution_id"] = 2
        db.add(
            User(
                id=201, institution_id=2, dept_id=20,
                email="admin@beta.edu", full_name="Beta Admin",
                password_hash=hash_password(_strong_pw("adminB")),
                role="INSTITUTION_ADMIN", is_active=True,
            )
        )
        await db.commit()

    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1/auth")
    app.include_router(users_router, prefix="/api/v1/users")

    async def _override_db(request: Request):
        from app.core.auth import decode_access_token
        auth_header = request.headers.get("Authorization", "")
        inst_id = None
        if auth_header.startswith("Bearer "):
            try:
                inst_id = decode_access_token(auth_header[7:])["institution_id"]
            except Exception:
                inst_id = None
        async with factory() as session:
            if inst_id is not None:
                session.info["institution_id"] = inst_id
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_auth_db] = _override_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield SimpleNamespace(client=client, factory=factory, redis=redis)

    await engine.dispose()


def _hdr(email: str, inst_id: int, role: str, dept_id: int | None = None, uid: int | None = None):
    token = create_access_token({
        "sub": email,
        "institution_id": inst_id,
        "role": role,
        "dept_id": dept_id,
        **({"uid": uid} if uid else {}),
    })
    return {"Authorization": f"Bearer {token}"}


def test_password_strength_and_generator():
    for bad in ("short", "alllowercase123!", "ALLUPPERCASE123!", "NoDigitsHere!!", "NoSpecial12345", "AAAAbcdef123!", " ValidPass123! "):
        with pytest.raises(ValueError):
            validate_password_strength(bad)
    for _ in range(5):
        pw = generate_temporary_password(20)
        assert len(pw) == 20
        assert validate_password_strength(pw) == pw


@pytest.mark.asyncio
async def test_super_admin_provisioning_is_idempotent_and_safe(env):
    async with env.factory() as db:
        first = await provision_super_admin(
            db,
            email="newroot@alpha.edu",
            password=_strong_pw("init"),
            institution_short_name="ALPHA",
            full_name="Initial Root",
        )
        await db.commit()
        assert first.status == "CREATED"
        assert first.role == "SUPER_ADMIN"

        # Second call is idempotent without password overwrite.
        second = await provision_super_admin(
            db,
            email="NEWROOT@alpha.edu",
            password=_strong_pw("other"),
            institution_short_name="ALPHA",
        )
        assert second.status == "EXISTS"
        assert second.user_id == first.user_id

        # Explicit rotation updates password and writes audit event.
        rotated = await provision_super_admin(
            db,
            email="newroot@alpha.edu",
            password=_strong_pw("rotated"),
            institution_short_name="ALPHA",
            force_reset_password=True,
        )
        await db.commit()
        assert rotated.status == "UPDATED_PASSWORD"

        # Refuses silent escalation of an existing non-SUPER_ADMIN account.
        with pytest.raises(ValueError, match="silently change role"):
            await provision_super_admin(
                db,
                email="fac.cse@alpha.edu",
                password=_strong_pw("escalate"),
                institution_short_name="ALPHA",
            )

        # Refuses inactive institution.
        with pytest.raises(ValueError, match="inactive"):
            await provision_super_admin(
                db,
                email="root@closed.edu",
                password=_strong_pw("closed"),
                institution_short_name="CLOSED",
            )

        audits = (
            await db.execute(select(AuditLog).where(AuditLog.entity_id == str(first.user_id)))
        ).scalars().all()
        assert {a.action for a in audits} == {"SUPER_ADMIN_PROVISIONED", "SUPER_ADMIN_PASSWORD_ROTATED"}
        # Never store passwords or hashes in audit log.
        for a in audits:
            blob = str(a.new_values) + str(a.old_values)
            assert "Str0ng!" not in blob
            assert "$argon2id$" not in blob


@pytest.mark.asyncio
async def test_bootstrap_accounts_persist_to_db_and_login(env):
    pw_coord = _strong_pw("coord")
    pw_hod = _strong_pw("hod")
    async with env.factory() as db:
        results = await provision_bootstrap_accounts(
            db,
            institution_short_name="ALPHA",
            accounts=[
                ProvisionSpec(email="coord.ece@alpha.edu", role="DEPT_COORDINATOR", password_hash=hash_password(pw_coord), dept_code="ECE"),
                ProvisionSpec(email="hod.ece@alpha.edu", role="HOD", password=pw_hod, dept_code="ECE"),
            ],
        )
        await db.commit()
        assert [r.status for r in results] == ["CREATED", "CREATED"]
        assert all(r.dept_id == 11 for r in results)

    # Real login returns dynamic dept_id (11, NOT hardcoded 1).
    resp = await env.client.post("/api/v1/auth/login", json={"username": "coord.ece@alpha.edu", "password": pw_coord})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["role"] == "DEPT_COORDINATOR"
    assert body["institution_id"] == 1
    assert body["dept_id"] == 11

    # Cross-tenant duplicate email rejected.
    async with env.factory() as db:
        with pytest.raises(ValueError, match="another institution"):
            await provision_bootstrap_accounts(
                db,
                institution_short_name="BETA",
                accounts=[ProvisionSpec(email="coord.ece@alpha.edu", role="FACULTY", password=_strong_pw("dup"))],
            )


@pytest.mark.asyncio
async def test_user_management_crud_dept_scope_escalation_and_revocation(env):
    sa_h = _hdr("root@alpha.edu", 1, "SUPER_ADMIN", None, 100)
    admin_a_h = _hdr("admin@alpha.edu", 1, "INSTITUTION_ADMIN", None, 101)
    hod_cse_h = _hdr("hod.cse@alpha.edu", 1, "HOD", 10, 102)
    fac_cse_h = _hdr("fac.cse@alpha.edu", 1, "FACULTY", 10, 103)
    admin_b_h = _hdr("admin@beta.edu", 2, "INSTITUTION_ADMIN", 20, 201)

    # 1. Assignable roles respect least privilege.
    sa_roles = {r["role"] for r in (await env.client.get("/api/v1/users/assignable-roles", headers=sa_h)).json()}
    admin_roles = {r["role"] for r in (await env.client.get("/api/v1/users/assignable-roles", headers=admin_a_h)).json()}
    assert "SUPER_ADMIN" in sa_roles
    assert "SUPER_ADMIN" not in admin_roles

    # 2. Privilege escalation blocked for INSTITUTION_ADMIN.
    assert (await env.client.post("/api/v1/users", headers=admin_a_h, json={
        "email": "evil@alpha.edu", "role": "SUPER_ADMIN", "generate_temporary_password": True,
    })).status_code == 403
    assert (await env.client.patch("/api/v1/users/100", headers=admin_a_h, json={"full_name": "Hacked"})).status_code == 403
    assert (await env.client.post("/api/v1/users/100/deactivate", headers=admin_a_h)).status_code == 403
    assert (await env.client.post("/api/v1/users/100/reset-password", headers=admin_a_h, json={"generate_temporary_password": True})).status_code == 403
    assert (await env.client.patch("/api/v1/users/103", headers=admin_a_h, json={"role": "SUPER_ADMIN"})).status_code == 403

    # 3. FACULTY forbidden from user management.
    assert (await env.client.get("/api/v1/users", headers=fac_cse_h)).status_code == 403
    assert (await env.client.post("/api/v1/users", headers=fac_cse_h, json={
        "email": "x@alpha.edu", "role": "STUDENT", "generate_temporary_password": True,
    })).status_code == 403

    # 4. HOD sees ONLY own department (CSE=10), denied ECE=11.
    hod_list = (await env.client.get("/api/v1/users", headers=hod_cse_h)).json()
    assert {u["email"] for u in hod_list["items"]} == {"hod.cse@alpha.edu", "fac.cse@alpha.edu"}
    assert (await env.client.get("/api/v1/users?dept_id=11", headers=hod_cse_h)).status_code == 403
    assert (await env.client.get("/api/v1/users/104", headers=hod_cse_h)).status_code == 403

    # 5. Cross-tenant isolation: Tenant B admin cannot read/edit/deactivate/reset Tenant A user.
    assert (await env.client.get("/api/v1/users/103", headers=admin_b_h)).status_code == 404
    assert (await env.client.patch("/api/v1/users/103", headers=admin_b_h, json={"full_name": "X"})).status_code == 404
    assert (await env.client.post("/api/v1/users/103/deactivate", headers=admin_b_h)).status_code == 404
    assert (await env.client.post("/api/v1/users/103/reset-password", headers=admin_b_h, json={"generate_temporary_password": True})).status_code == 404

    # 6. Department-scoped role requires same-tenant dept_id.
    assert (await env.client.post("/api/v1/users", headers=admin_a_h, json={
        "email": "nodept.hod@alpha.edu", "role": "HOD", "generate_temporary_password": True,
    })).status_code == 422
    assert (await env.client.post("/api/v1/users", headers=admin_a_h, json={
        "email": "wrongdept.hod@alpha.edu", "role": "HOD", "dept_id": 20, "generate_temporary_password": True,
    })).status_code == 422

    # 7. Create user with generated temporary password & login.
    created_res = await env.client.post("/api/v1/users", headers=admin_a_h, json={
        "email": "temp.user@alpha.edu",
        "full_name": "Temp User",
        "role": "DEPT_COORDINATOR",
        "dept_id": 10,
        "generate_temporary_password": True,
        "must_change_password": True,
    })
    assert created_res.status_code == 201, created_res.text
    created = created_res.json()
    temp_pw = created["temporary_password"]
    uid = created["user"]["id"]
    assert temp_pw and len(temp_pw) >= 16
    assert "password_hash" not in created["user"]

    login_res = await env.client.post("/api/v1/auth/login", json={"username": "temp.user@alpha.edu", "password": temp_pw})
    assert login_res.status_code == 200
    tok = login_res.json()["access_token"]
    assert login_res.json()["must_change_password"] is True
    assert login_res.json()["dept_id"] == 10

    # 8. Self-service password change clears must_change_password & revokes old token.
    new_pw = _strong_pw("changed")
    chg = await env.client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {tok}"},
        json={"current_password": temp_pw, "new_password": new_pw},
    )
    assert chg.status_code == 200, chg.text
    assert (await env.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401
    login2 = await env.client.post("/api/v1/auth/login", json={"username": "temp.user@alpha.edu", "password": new_pw})
    assert login2.status_code == 200
    assert login2.json()["must_change_password"] is False
    tok2 = login2.json()["access_token"]

    # 9. Role change revokes active session immediately.
    upd = await env.client.patch(f"/api/v1/users/{uid}", headers=admin_a_h, json={"role": "FACULTY"})
    assert upd.status_code == 200
    assert (await env.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok2}"})).status_code == 401

    # 10. Reset password revokes sessions & sets must_change_password=True.
    rst = await env.client.post(
        f"/api/v1/users/{uid}/reset-password",
        headers=admin_a_h,
        json={"generate_temporary_password": True, "must_change_password": True},
    )
    assert rst.status_code == 200
    assert rst.json()["sessions_revoked"] is True
    assert rst.json()["temporary_password"]

    # 11. Deactivate blocks login; self-deactivation and last-admin deactivation rejected.
    assert (await env.client.post("/api/v1/users/101/deactivate", headers=admin_a_h)).status_code == 409
    assert (await env.client.post("/api/v1/users/201/deactivate", headers=sa_h)).status_code == 404  # tenant-scoped to inst 1
    assert (await env.client.post("/api/v1/users/103/deactivate", headers=admin_a_h)).status_code == 200
    assert (await env.client.post("/api/v1/auth/login", json={"username": "fac.cse@alpha.edu", "password": _strong_pw("facCse")})).status_code == 401
    # Reactivate restores login.
    assert (await env.client.post("/api/v1/users/103/activate", headers=admin_a_h)).status_code == 200
    assert (await env.client.post("/api/v1/auth/login", json={"username": "fac.cse@alpha.edu", "password": _strong_pw("facCse")})).status_code == 200

    # 12. Last active admin in Beta cannot be demoted.
    assert (await env.client.patch("/api/v1/users/201", headers=admin_b_h, json={"role": "FACULTY"})).status_code == 409

    # 13. Audit logs record every action without leaking credentials.
    logs = (await env.client.get(f"/api/v1/users/{uid}/audit-logs", headers=admin_a_h)).json()
    actions = {entry["action"] for entry in logs}
    assert {"USER_CREATED", "USER_PASSWORD_CHANGED", "USER_ROLE_CHANGED", "USER_PASSWORD_RESET"}.issubset(actions)
    for entry in logs:
        text_blob = str(entry)
        assert temp_pw not in text_blob
        assert new_pw not in text_blob
        assert rst.json()["temporary_password"] not in text_blob
