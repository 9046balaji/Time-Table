"""Calendar subscription routes.

Legacy unsigned routes (/faculty/{id}.ics, /section/{name}.ics) remain
fail-closed (HTTP 409) because they lack a trusted published-feed/token contract.

Signed calendar feeds (/feed-token, /feed-token/revoke, /signed/{token}.ics)
provide tenant-scoped, role-and-ownership-checked, time-bounded, revocable,
HMAC-SHA256 authenticated access backed strictly by a verified canonical session
snapshot and a dedicated CALENDAR_FEED_HMAC_KEY signing secret.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db, tenant_session
from app.core.redis_cache import RedisCacheManager
from app.models.faculty import Faculty
from app.models.timetable import TimetableVersion

router = APIRouter()
signed_router = APIRouter()

_ADMIN_FEED_ROLES = {"ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN", "DEPT_COORDINATOR", "HOD"}
_REVOKED_FEED_PREFIX = "calendar:feed-revoked:v1:"

_LEGACY_FEED_UNAVAILABLE = (
    "This calendar subscription route has no trusted published-feed/token contract. "
    "Use an authenticated version-specific /api/v1/export/ical route or mint a signed "
    "feed token via POST /api/v1/calendar/feed-token with a verified canonical session snapshot."
)


def _calendar_hmac_keyring() -> list[bytes]:
    """Return active + previous signing keys for zero-downtime rotation.

    Reads CALENDAR_FEED_HMAC_KEYS (comma-separated, first key signs) or
    CALENDAR_FEED_HMAC_KEY. Never falls back to JWT SECRET_KEY.
    """
    ring_raw = str(os.getenv("CALENDAR_FEED_HMAC_KEYS") or "").strip()
    if ring_raw:
        keys = [k.strip().encode("utf-8") for k in ring_raw.split(",") if len(k.strip()) >= 16]
        if keys:
            return keys
    secret = str(os.getenv("CALENDAR_FEED_HMAC_KEY") or "").strip()
    if len(secret) < 16:
        raise HTTPException(
            status_code=503,
            detail="Dedicated calendar feed signing key (CALENDAR_FEED_HMAC_KEY) is not configured.",
        )
    return [secret.encode("utf-8")]


def _calendar_hmac_secret() -> bytes:
    return _calendar_hmac_keyring()[0]


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def mint_calendar_feed_token(
    *,
    institution_id: int,
    version_id: int,
    scope_type: str,
    scope_id: str,
    ttl_seconds: int = 86400,
    jti: Optional[str] = None,
) -> tuple[str, int, str]:
    """Create an HMAC-SHA256 signed token bound to tenant, version, scope, jti, and expiry."""
    exp = int(time.time()) + int(ttl_seconds)
    token_jti = jti or secrets.token_hex(16)
    payload = {
        "v": 1,
        "iid": int(institution_id),
        "vid": int(version_id),
        "st": scope_type,
        "sid": scope_id,
        "jti": token_jti,
        "exp": exp,
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    sig = hmac.new(
        _calendar_hmac_secret(),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}", exp, token_jti


def verify_calendar_feed_token(token: str) -> Dict[str, Any]:
    """Verify HMAC signature, format, claims, and expiration of a signed calendar feed token."""
    if not token or "." not in token:
        raise HTTPException(status_code=401, detail="Invalid calendar feed token.")
    parts = token.split(".")
    if len(parts) != 2:
        raise HTTPException(status_code=401, detail="Invalid calendar feed token.")
    payload_b64, sig_b64 = parts
    valid_sig = False
    for key in _calendar_hmac_keyring():
        expected_sig = hmac.new(key, payload_b64.encode("ascii"), hashlib.sha256).digest()
        if hmac.compare_digest(_b64url_encode(expected_sig), sig_b64):
            valid_sig = True
            break
    if not valid_sig:
        raise HTTPException(status_code=401, detail="Invalid calendar feed token signature.")
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Malformed calendar feed token.") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise HTTPException(status_code=401, detail="Unsupported calendar feed token version.")
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        raise HTTPException(status_code=401, detail="Calendar feed token has expired.")
    if (
        not isinstance(payload.get("iid"), int)
        or payload["iid"] < 1
        or not isinstance(payload.get("vid"), int)
        or payload["vid"] < 1
        or payload.get("st") not in {"faculty", "section", "cohort", "master"}
        or not isinstance(payload.get("jti"), str)
        or not payload["jti"].strip()
    ):
        raise HTTPException(status_code=401, detail="Invalid calendar feed token claims.")
    return payload


async def _ensure_feed_not_revoked(jti: str) -> None:
    redis = RedisCacheManager.get_client()
    if redis is None:
        return
    try:
        revoked = await redis.get(f"{_REVOKED_FEED_PREFIX}{jti}")
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Calendar feed revocation store is temporarily unavailable.",
        ) from exc
    if revoked:
        raise HTTPException(status_code=401, detail="Calendar feed token has been revoked.")


async def _enforce_feed_scope_authorization(
    db: AsyncSession,
    *,
    current_user: Dict[str, Any],
    institution_id: int,
    scope_type: str,
    scope_id: str,
) -> None:
    """Enforce role and resource ownership before minting a signed feed token."""
    role = str(current_user.get("role") or "STUDENT").strip().upper()
    if role in _ADMIN_FEED_ROLES:
        return
    if role == "FACULTY":
        if scope_type != "faculty":
            raise HTTPException(
                status_code=403,
                detail="Faculty users may only mint signed calendar feeds for their own faculty schedule.",
            )
        try:
            requested_faculty_id = int(scope_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="faculty scope_id must be an integer ID.") from exc
        email = str(current_user.get("email") or current_user.get("sub") or "").strip().lower()
        owned = (
            await db.execute(
                select(Faculty.id).where(
                    Faculty.institution_id == institution_id,
                    Faculty.id == requested_faculty_id,
                    Faculty.email.is_not(None),
                )
            )
        ).scalar_one_or_none()
        if owned is None:
            raise HTTPException(
                status_code=403,
                detail="Access denied: faculty members may only subscribe to their own schedule.",
            )
        fac_email = (
            await db.execute(
                select(Faculty.email).where(
                    Faculty.institution_id == institution_id,
                    Faculty.id == requested_faculty_id,
                )
            )
        ).scalar_one_or_none()
        if not fac_email or fac_email.strip().lower() != email:
            raise HTTPException(
                status_code=403,
                detail="Access denied: faculty members may only subscribe to their own schedule.",
            )
        return
    if role == "STUDENT" and scope_type == "section":
        # Students may subscribe to published section feeds within their tenant.
        return
    raise HTTPException(
        status_code=403,
        detail=f"Role '{role}' is not authorized to mint a '{scope_type}' calendar feed.",
    )


async def _render_canonical_ical(
    db: AsyncSession,
    *,
    scope_type: str,
    scope_id: str,
    version_id: int,
) -> tuple[str, str]:
    from app.services.calendar_sync_service import CalendarSyncService
    from app.services.export_service import ExportService

    if scope_type == "faculty":
        try:
            faculty_id = int(scope_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="faculty scope_id must be an integer ID.") from exc
        ics_text = await ExportService.generate_ical_export(
            db, faculty_id=faculty_id, version_id=version_id
        )
        filename = f"Faculty_{faculty_id}_V{version_id}.ics"
    elif scope_type == "section":
        if not scope_id.strip():
            raise HTTPException(status_code=422, detail="section scope_id is required.")
        ics_text = await CalendarSyncService.generate_section_ical(
            db, section_identifier=scope_id, version_id=version_id
        )
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in scope_id)
        filename = f"Section_{safe}_V{version_id}.ics"
    elif scope_type == "cohort":
        if not scope_id.strip():
            raise HTTPException(status_code=422, detail="cohort scope_id is required.")
        ics_text = await CalendarSyncService.generate_cohort_ical(
            db, cohort_key=scope_id, version_id=version_id
        )
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in scope_id)
        filename = f"Cohort_{safe}_V{version_id}.ics"
    elif scope_type == "master":
        ics_text = await CalendarSyncService.generate_master_ical(
            db, version_id=version_id
        )
        filename = f"Master_V{version_id}.ics"
    else:
        raise HTTPException(status_code=422, detail="Unsupported calendar scope_type.")
    return ics_text, filename


class CalendarFeedTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: int = Field(..., gt=0)
    scope_type: Literal["faculty", "section", "cohort", "master"]
    scope_id: str = Field(default="all", max_length=120)
    ttl_seconds: int = Field(default=86400, ge=60, le=2_592_000)


class CalendarFeedRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=10, max_length=2048)


class CalendarFeedTokenResponse(BaseModel):
    token: str
    jti: str
    expires_at: str
    version_id: int
    scope_type: str
    scope_id: str
    feed_path: str


@router.post("/feed-token", response_model=CalendarFeedTokenResponse)
async def create_signed_calendar_feed_token(
    payload: CalendarFeedTokenRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Mint a time-bounded, revocable HMAC-signed calendar feed token for a verified canonical version."""
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context required.")

    scope_id = "all" if payload.scope_type == "master" else payload.scope_id.strip()
    await _enforce_feed_scope_authorization(
        db,
        current_user=current_user,
        institution_id=institution_id,
        scope_type=payload.scope_type,
        scope_id=scope_id,
    )

    version_row = (
        await db.execute(
            select(TimetableVersion.id, TimetableVersion.is_current).where(
                TimetableVersion.id == payload.version_id,
                TimetableVersion.institution_id == institution_id,
            )
        )
    ).first()
    if version_row is None:
        raise HTTPException(status_code=404, detail="Timetable version not found in this institution.")

    role = str(current_user.get("role") or "STUDENT").strip().upper()
    if not bool(version_row[1]) and role not in _ADMIN_FEED_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Signed calendar feeds for non-current versions require administrator access.",
        )

    try:
        await _render_canonical_ical(
            db,
            scope_type=payload.scope_type,
            scope_id=scope_id,
            version_id=payload.version_id,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    token, exp, jti = mint_calendar_feed_token(
        institution_id=institution_id,
        version_id=payload.version_id,
        scope_type=payload.scope_type,
        scope_id=scope_id,
        ttl_seconds=payload.ttl_seconds,
    )
    return CalendarFeedTokenResponse(
        token=token,
        jti=jti,
        expires_at=datetime.fromtimestamp(exp, tz=timezone.utc).isoformat(),
        version_id=payload.version_id,
        scope_type=payload.scope_type,
        scope_id=scope_id,
        feed_path=f"/api/v1/calendar/signed/{token}.ics",
    )


@router.post("/feed-token/revoke")
async def revoke_signed_calendar_feed_token(
    payload: CalendarFeedRevokeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Revoke an existing signed calendar feed token within the caller's tenant."""
    claims = verify_calendar_feed_token(payload.token)
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or int(claims["iid"]) != institution_id:
        raise HTTPException(status_code=403, detail="Cannot revoke a token belonging to another institution.")
    await _enforce_feed_scope_authorization(
        db,
        current_user=current_user,
        institution_id=institution_id,
        scope_type=str(claims["st"]),
        scope_id=str(claims.get("sid") or ""),
    )
    redis = RedisCacheManager.get_client()
    if redis is None:
        raise HTTPException(status_code=503, detail="Revocation store is unavailable.")
    ttl = max(1, int(claims["exp"]) - int(time.time()))
    await redis.set(f"{_REVOKED_FEED_PREFIX}{claims['jti']}", "1", ex=ttl)
    return {"status": "revoked", "jti": claims["jti"]}


@signed_router.get("/signed/{token}.ics")
async def get_signed_calendar_ical(token: str):
    """Serve a verified canonical RFC-5545 iCalendar feed authenticated by HMAC token."""
    claims = verify_calendar_feed_token(token)
    await _ensure_feed_not_revoked(str(claims["jti"]))
    institution_id = int(claims["iid"])
    version_id = int(claims["vid"])
    scope_type = str(claims["st"])
    scope_id = str(claims.get("sid") or "")

    async with tenant_session(institution_id) as db:
        from app.models.institution import Institution
        inst_active = (
            await db.execute(
                select(Institution.is_active).where(Institution.id == institution_id)
            )
        ).scalar_one_or_none()
        if inst_active is False:
            raise HTTPException(status_code=403, detail="Institution is suspended.")
        version = (
            await db.execute(
                select(TimetableVersion.id).where(
                    TimetableVersion.id == version_id,
                    TimetableVersion.institution_id == institution_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version no longer exists.")
        try:
            ics_text, filename = await _render_canonical_ical(
                db,
                scope_type=scope_type,
                scope_id=scope_id,
                version_id=version_id,
            )
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return Response(
        content=ics_text.encode("utf-8"),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get("/faculty/{faculty_identifier}.ics")
async def get_faculty_ical_feed(
    faculty_identifier: str,
    _db: AsyncSession = Depends(get_db),
):
    raise HTTPException(status_code=409, detail=_LEGACY_FEED_UNAVAILABLE)


@router.get("/section/{section_name}.ics")
async def get_section_ical_feed(
    section_name: str,
    _db: AsyncSession = Depends(get_db),
):
    raise HTTPException(status_code=409, detail=_LEGACY_FEED_UNAVAILABLE)
