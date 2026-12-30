"""Multi-tenant institution lifecycle, bootstrap, readiness scoring, and schedule provenance service."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timezone
import hashlib
import json
import time as time_module
from typing import Any, Dict, List, NoReturn, Optional, Tuple

import jwt
from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import (
    Building,
    Campus,
    RoomProfile,
    SectionProfile,
    SubjectProfile,
)
from app.models.constraint_definition import ConstraintDefinition
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.institution_config import (
    ElectiveBasket,
    ElectiveBasketSubject,
    InstitutionConstraintConfig,
    InstitutionPeriodConfig,
    SectionBatch,
)
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.core.config import settings
from app.schemas.institution import (
    InstitutionAdminUserCreate,
    InstitutionBootstrapRequest,
    InstitutionCreateRequest,
    InstitutionReadinessReport,
    InstitutionSummary,
    InstitutionUpdateRequest,
    ReadinessDimension,
    ScheduleCertificateResponse,
)
from app.schemas.multi_campus import BreakWindowInput, TimeGridPresetRequest
from app.services.multi_campus_timegrid_service import (
    MultiCampusTimeGridService,
    get_preset_catalog,
    resolve_preset_defaults,
)
from app.services.institution_source_revision_service import (
    get_institution_source_revision,
    lock_institution_source_revision,
)


def _parse_hhmm(raw: str) -> time:
    parts = [int(p) for p in raw.strip().split(":")]
    if len(parts) == 2:
        return time(parts[0], parts[1], 0)
    return time(parts[0], parts[1], parts[2])


_WEEKDAY_ORDER = {day: index for index, day in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"))}


def _ordered_weekdays(days: List[str]) -> List[str]:
    return sorted(
        {str(day).strip().upper()[:3] for day in days if str(day).strip()},
        key=lambda day: (_WEEKDAY_ORDER.get(day, len(_WEEKDAY_ORDER)), day),
    )


def _lab_batch_coverage_issues(
    sections: List[Any],
    section_subject_rows: List[Any],
    subject_profiles: Dict[int, Dict[str, Any]],
    batches_by_section: Dict[int, List[Dict[str, Any]]],
    subject_codes: Dict[int, str],
    max_lab_capacity: int,
) -> List[Dict[str, str]]:
    """Return blockers for required lab-batch coverage before generation can be queued."""
    sections_by_id = {int(section.id): section for section in sections}
    issues: List[Dict[str, str]] = []
    for assignment in section_subject_rows:
        if int(assignment.lab_slots_needed or 0) <= 0:
            continue
        section_id = int(assignment.section_id)
        section = sections_by_id.get(section_id)
        if section is None:
            continue
        strength = int(section.strength or 0)
        profile = subject_profiles.get(int(assignment.subject_id), {})
        split_required = bool(profile.get("lab_batch_required")) or (
            max_lab_capacity > 0 and strength > max_lab_capacity
        )
        if not split_required:
            continue

        subject_code = subject_codes.get(int(assignment.subject_id), str(assignment.subject_id))
        batches = batches_by_section.get(section_id, [])
        section_name = str(section.name)
        if not batches:
            issues.append({
                "code": "MISSING_LAB_BATCHES",
                "message": f"{section_name} · {subject_code} requires lab sub-batches, but none are configured.",
                "entity": "batches",
            })
            continue

        try:
            sizes = [int(batch.get("student_count")) for batch in batches]
        except (TypeError, ValueError, OverflowError):
            sizes = []
        names = [str(batch.get("batch_name") or "").strip() for batch in batches]
        invalid_reasons: List[str] = []
        if len(sizes) < 2:
            invalid_reasons.append("at least two sub-batches are required")
        if any(not name for name in names) or len({name.casefold() for name in names}) != len(names):
            invalid_reasons.append("sub-batch names must be present and unique")
        if not sizes or any(size <= 0 for size in sizes):
            invalid_reasons.append("each sub-batch must have a positive student count")
        if max_lab_capacity > 0 and sizes and max(sizes) > max_lab_capacity:
            invalid_reasons.append(f"largest sub-batch exceeds the largest LAB room capacity ({max_lab_capacity})")
        covered = sum(sizes)
        if covered > strength:
            invalid_reasons.append(f"sub-batches cover {covered} students, above section strength {strength}")
        if invalid_reasons:
            issues.append({
                "code": "INVALID_LAB_BATCHES",
                "message": f"{section_name} · {subject_code} has invalid lab sub-batches: {'; '.join(invalid_reasons)}.",
                "entity": "batches",
            })
        elif covered < strength:
            issues.append({
                "code": "INCOMPLETE_LAB_BATCH_COVERAGE",
                "message": f"{section_name} · {subject_code} sub-batches cover {covered} of {strength} students.",
                "entity": "batches",
            })
    return issues


def _elective_basket_coverage_issues(elective_baskets: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Flag active CBCS baskets that cannot synchronize at least two subjects."""
    issues: List[Dict[str, str]] = []
    for basket in elective_baskets:
        if basket.get("is_active", True) is False:
            continue
        subject_ids = basket.get("subject_ids") or []
        if len(subject_ids) >= 2:
            continue
        code = str(basket.get("code") or "(unnamed)")
        issues.append({
            "code": "INCOMPLETE_ELECTIVE_BASKET",
            "message": f"Active elective basket {code} must link at least two subjects to synchronize their timetable slots.",
            "entity": "baskets",
        })
    return issues


async def _activate_tenant_scope(db: AsyncSession, institution_id: int) -> None:
    """Bind session info and PostgreSQL transaction RLS setting cleanly to target institution_id."""
    db.info["institution_id"] = institution_id
    dialect = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect == "postgresql":
        await db.execute(
            text("SELECT set_config('app.current_institution_id', :tenant_id, true)"),
            {"tenant_id": str(institution_id)},
        )


async def _validate_solver_constraint_definitions(
    db: AsyncSession,
    institution_id: int,
) -> None:
    """Validate the tenant's active constraint rows through the solver compiler.

    This deliberately reads the selected tenant's rows from the caller's scoped
    session instead of consulting ``ConstraintContextService``'s worker cache.
    Readiness and solve therefore agree about malformed active parameters,
    duplicate identities, and unsupported custom-rule semantics without sharing
    mutable process cache state.
    """
    rows = (
        await db.execute(
            select(ConstraintDefinition).where(
                ConstraintDefinition.institution_id == institution_id,
            )
        )
    ).scalars().all()

    records: List[Dict[str, Any]] = []
    seen_codes = set()
    for row in rows:
        code = str(row.code or "").strip().upper()
        if not code or code in seen_codes:
            raise ValueError("Constraint definitions contain a missing or duplicate identity.")
        seen_codes.add(code)

        parameters: Any = {}
        raw_parameters = row.parameters
        if raw_parameters:
            try:
                parameters = json.loads(raw_parameters) if isinstance(raw_parameters, str) else raw_parameters
            except (TypeError, ValueError) as exc:
                if row.is_active:
                    raise ValueError(f"Active constraint {code} has malformed JSON parameters.") from exc
                parameters = {}
        if not isinstance(parameters, dict):
            if row.is_active:
                raise ValueError(f"Active constraint {code} requires an object parameter schema.")
            parameters = {}

        records.append({
            "code": code,
            "name": row.name,
            "type": row.type,
            "category": row.category,
            "weight": row.weight,
            "is_active": bool(row.is_active),
            "is_locked": bool(row.is_locked),
            "is_custom": bool(row.is_custom),
            "parameters": parameters,
        })

    from backend.solver.custom_rules import compile_active_custom_rules

    compile_active_custom_rules(records)


async def _resolve_calendar_scope(
    db: AsyncSession,
    institution_id: int,
    academic_year_id: Optional[int],
    shift_code: Optional[str],
    *,
    resolve_default: bool = True,
) -> Tuple[Optional[int], str]:
    """Resolve a tenant-owned academic period and one shift for calendar consumers."""
    stmt = select(AcademicYear).where(AcademicYear.institution_id == institution_id)
    academic_year = None
    if academic_year_id is not None:
        stmt = stmt.where(AcademicYear.id == academic_year_id)
        academic_year = (await db.execute(stmt)).scalar_one_or_none()
        if academic_year is None:
            raise HTTPException(status_code=404, detail="Academic period not found for this institution.")
    elif resolve_default:
        academic_year = (await db.execute(
            stmt.order_by(
                AcademicYear.is_current.desc(),
                AcademicYear.year.desc(),
                AcademicYear.semester.desc(),
            ).limit(1)
        )).scalar_one_or_none()

    normalized_shift = str(shift_code or "REGULAR").strip().upper()
    if not normalized_shift or len(normalized_shift) > 20:
        raise HTTPException(status_code=422, detail="Shift code must contain 1 to 20 characters.")
    return (int(academic_year.id) if academic_year is not None else None), normalized_shift


async def _load_scoped_period_configs(
    db: AsyncSession,
    institution_id: int,
    academic_year_id: Optional[int],
    shift_code: str,
) -> List[InstitutionPeriodConfig]:
    """Read one shift's selected-year rows overlaid on tenant-wide defaults by coordinate."""
    stmt = select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == institution_id,
        InstitutionPeriodConfig.shift_id == shift_code,
    )
    if academic_year_id is None:
        stmt = stmt.where(InstitutionPeriodConfig.academic_year_id.is_(None))
    else:
        stmt = stmt.where(
            (InstitutionPeriodConfig.academic_year_id == academic_year_id)
            | InstitutionPeriodConfig.academic_year_id.is_(None)
        )
    rows = (await db.execute(stmt.order_by(
        InstitutionPeriodConfig.day,
        InstitutionPeriodConfig.period,
        InstitutionPeriodConfig.id,
    ))).scalars().all()
    if academic_year_id is None:
        return list(rows)
    if any(row.academic_year_id == academic_year_id for row in rows):
        return [row for row in rows if row.academic_year_id == academic_year_id]
    return [row for row in rows if row.academic_year_id is None]


async def _load_scoped_time_slots(
    db: AsyncSession,
    institution_id: int,
    academic_year_id: Optional[int],
    shift_code: str,
) -> List[TimeSlot]:
    """Read one immutable calendar scope, falling back to legacy global REGULAR rows."""
    stmt = select(TimeSlot).where(
        TimeSlot.institution_id == institution_id,
        TimeSlot.academic_year_id == academic_year_id if academic_year_id is not None else TimeSlot.academic_year_id.is_(None),
        TimeSlot.shift_code == shift_code,
    )
    rows = (await db.execute(stmt.order_by(TimeSlot.day, TimeSlot.period, TimeSlot.id))).scalars().all()
    if rows or academic_year_id is None:
        return list(rows)

    legacy_stmt = select(TimeSlot).where(
        TimeSlot.institution_id == institution_id,
        TimeSlot.academic_year_id.is_(None),
        TimeSlot.shift_code == shift_code,
    )
    return list((await db.execute(legacy_stmt.order_by(TimeSlot.day, TimeSlot.period, TimeSlot.id))).scalars().all())


def ensure_institution_access(user: Dict[str, Any], target_institution_id: int) -> None:
    """Allow SUPER_ADMIN cross-tenant orchestration; enforce strict membership boundary for all other roles."""
    role = str(user.get("role") or "").upper()
    if role == "SUPER_ADMIN":
        return
    user_inst = user.get("institution_id")
    if isinstance(user_inst, bool) or not isinstance(user_inst, int) or user_inst != target_institution_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-tenant institution access is forbidden.",
        )


def _to_summary(inst: Institution) -> InstitutionSummary:
    m_start = getattr(inst, "morning_start", None)
    return InstitutionSummary(
        id=int(inst.id),
        name=str(inst.name),
        short_name=str(inst.short_name),
        domain=getattr(inst, "domain", None),
        country=getattr(inst, "country", None),
        timezone=getattr(inst, "timezone", None),
        academic_year_start_month=getattr(inst, "academic_year_start_month", 7),
        working_days=list(getattr(inst, "working_days", None) or []),
        daily_periods=int(getattr(inst, "daily_periods", 8) or 8),
        period_duration_minutes=int(getattr(inst, "period_duration_minutes", 50) or 50),
        morning_start=m_start.strftime("%H:%M") if m_start else None,
        logo_url=getattr(inst, "logo_url", None),
        is_active=bool(getattr(inst, "is_active", True)),
    )


class InstitutionService:
    """Tenant lifecycle, readiness scoring, data-driven bootstrapping, and provenance verification."""

    @staticmethod
    async def list_institutions(db: AsyncSession, user: Dict[str, Any]) -> List[InstitutionSummary]:
        role = str(user.get("role") or "").upper()
        stmt = select(Institution).order_by(Institution.id.asc())
        if role != "SUPER_ADMIN":
            user_inst = user.get("institution_id")
            if isinstance(user_inst, bool) or not isinstance(user_inst, int) or user_inst < 1:
                raise HTTPException(status_code=403, detail="Authenticated institution membership required.")
            stmt = stmt.where(Institution.id == user_inst)
        rows = (await db.execute(stmt)).scalars().all()
        return [_to_summary(row) for row in rows]

    @staticmethod
    async def get_institution(db: AsyncSession, institution_id: int, user: Dict[str, Any]) -> InstitutionSummary:
        ensure_institution_access(user, institution_id)
        inst = (
            await db.execute(select(Institution).where(Institution.id == institution_id))
        ).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")
        return _to_summary(inst)

    @staticmethod
    def list_presets() -> List[Dict[str, Any]]:
        return get_preset_catalog()

    @staticmethod
    async def switch_session(db: AsyncSession, current_user: Dict[str, Any], institution_id: int) -> Dict[str, Any]:
        if str(current_user.get("role") or "").upper() != "SUPER_ADMIN":
            raise HTTPException(status_code=403, detail="Only SUPER_ADMIN may switch tenant sessions.")
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None or not bool(getattr(inst, "is_active", True)):
            raise HTTPException(status_code=404, detail="Active target institution not found.")

        from app.api.v1.auth import _issue_authenticated_token

        home_id = current_user.get("home_institution_id") or current_user.get("institution_id")
        token_resp = _issue_authenticated_token({
            "sub": current_user["sub"],
            "role": "SUPER_ADMIN",
            "dept_id": current_user.get("dept_id", 1),
            "institution_id": institution_id,
            "home_institution_id": int(home_id) if isinstance(home_id, int) else 1,
        })
        return {
            "access_token": token_resp.access_token,
            "token_type": token_resp.token_type,
            "role": token_resp.role,
            "username": token_resp.username,
            "institution_id": institution_id,
            "institution": _to_summary(inst).model_dump(),
        }

    @staticmethod
    async def update_institution(
        db: AsyncSession,
        institution_id: int,
        payload: InstitutionUpdateRequest,
        actor_user_id: str = "unknown",
    ) -> InstitutionSummary:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
        set_name = payload.name is not None
        new_name = payload.name.strip() if payload.name is not None else None
        set_domain = payload.domain is not None
        dom_norm = (payload.domain.strip().lower() or None) if payload.domain is not None else None
        if set_domain and dom_norm:
            dup = (
                await db.execute(
                    select(Institution).where(func.lower(Institution.domain) == dom_norm, Institution.id != institution_id)
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise HTTPException(status_code=409, detail=f"Institution domain '{dom_norm}' already exists.")
        set_country = payload.country is not None
        new_country = payload.country.strip() if payload.country is not None else None
        set_timezone = payload.timezone is not None
        new_timezone = payload.timezone.strip() if payload.timezone is not None else None
        set_ay_month = payload.academic_year_start_month is not None
        new_ay_month = payload.academic_year_start_month
        logo_url_provided = "logo_url" in getattr(payload, "model_fields_set", set())

        if is_pg:
            await _activate_tenant_scope(db, institution_id)
            if any((set_name, set_domain, set_country, set_timezone, set_ay_month)):
                from sqlalchemy.exc import DBAPIError
                try:
                    updated = (
                        await db.execute(
                            text(
                                """
                                SELECT public.update_institution_metadata(
                                    :inst_id,
                                    :set_name, :name,
                                    :set_domain, :domain,
                                    :set_country, :country,
                                    :set_timezone, :timezone,
                                    :set_ay_month, :ay_month,
                                    :actor
                                )
                                """
                            ),
                            {
                                "inst_id": institution_id,
                                "set_name": set_name,
                                "name": new_name,
                                "set_domain": set_domain,
                                "domain": dom_norm,
                                "set_country": set_country,
                                "country": new_country,
                                "set_timezone": set_timezone,
                                "timezone": new_timezone,
                                "set_ay_month": set_ay_month,
                                "ay_month": new_ay_month,
                                "actor": str(actor_user_id or "unknown")[:50],
                            },
                        )
                    ).scalar_one_or_none()
                except DBAPIError as exc:
                    sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
                    await db.rollback()
                    if sqlstate == "23505":
                        raise HTTPException(status_code=409, detail=f"Institution domain '{dom_norm}' already exists.") from exc
                    if sqlstate == "22023":
                        raise HTTPException(status_code=422, detail="Invalid institution metadata.") from exc
                    if sqlstate == "42501":
                        raise HTTPException(status_code=403, detail="Institution metadata update denied for current tenant context.") from exc
                    raise
                if not updated:
                    raise HTTPException(status_code=404, detail="Institution not found.")
            if logo_url_provided:
                await db.execute(
                    text("SELECT public.set_institution_logo_url(:inst_id, :logo_url)"),
                    {"inst_id": institution_id, "logo_url": payload.logo_url},
                )
        else:
            if set_name:
                inst.name = new_name
            if set_domain:
                inst.domain = dom_norm
            if set_country:
                inst.country = new_country
            if set_timezone:
                inst.timezone = new_timezone
            if set_ay_month:
                inst.academic_year_start_month = new_ay_month
            if logo_url_provided:
                inst.logo_url = payload.logo_url

        await db.commit()
        await db.refresh(inst)
        return _to_summary(inst)

    @staticmethod
    async def create_admin_user(
        db: AsyncSession,
        institution_id: int,
        payload: InstitutionAdminUserCreate,
    ) -> Dict[str, Any]:
        from app.core.security import hash_password
        from app.models.user import User

        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")
        email_norm = payload.email.strip().lower()
        if "@" not in email_norm or "." not in email_norm.split("@")[-1]:
            raise HTTPException(status_code=422, detail="Enter a valid admin email address.")
        existing_user = (
            await db.execute(select(User).where(func.lower(User.email) == email_norm))
        ).scalar_one_or_none()
        if existing_user is not None:
            raise HTTPException(status_code=409, detail=f"User email '{email_norm}' is already registered.")
        await _activate_tenant_scope(db, institution_id)
        user_row = User(
            institution_id=institution_id,
            email=email_norm,
            password_hash=hash_password(payload.password),
            role=payload.role,
            is_active=True,
        )
        db.add(user_row)
        await db.flush()
        from app.models.audit_log import AuditLog
        db.add(AuditLog(
            institution_id=institution_id,
            user_id="super-admin-provisioning",
            action="USER_CREATED",
            entity_type="USER",
            entity_id=str(user_row.id),
            old_values=None,
            new_values={"email": email_norm, "role": payload.role, "source": "admin-user-endpoint"},
        ))
        await db.commit()
        await db.refresh(user_row)
        return {
            "id": int(user_row.id),
            "institution_id": institution_id,
            "email": user_row.email,
            "role": user_row.role,
            "is_active": bool(user_row.is_active),
        }

    @staticmethod
    async def list_versions(db: AsyncSession, institution_id: int) -> List[Dict[str, Any]]:
        await _activate_tenant_scope(db, institution_id)
        rows = (
            await db.execute(
                select(TimetableVersion)
                .where(TimetableVersion.institution_id == institution_id)
                .order_by(TimetableVersion.id.desc())
            )
        ).scalars().all()
        return [
            {
                "id": int(v.id),
                "version_label": str(getattr(v, "version_label", None) or f"V{v.id}"),
                "source": str(getattr(v, "source", "SOLVER") or "SOLVER"),
                "is_current": bool(getattr(v, "is_current", False)),
                "created_at": v.created_at.isoformat() if getattr(v, "created_at", None) else None,
            }
            for v in rows
        ]

    @staticmethod
    async def list_constraints(db: AsyncSession, institution_id: int) -> List[Dict[str, Any]]:
        await _activate_tenant_scope(db, institution_id)
        defs = (
            await db.execute(
                select(ConstraintDefinition)
                .where(ConstraintDefinition.institution_id == institution_id)
                .order_by(ConstraintDefinition.id.asc())
            )
        ).scalars().all()
        cfgs = {
            str(c.constraint_code): c
            for c in (
                await db.execute(
                    select(InstitutionConstraintConfig).where(InstitutionConstraintConfig.institution_id == institution_id)
                )
            ).scalars().all()
        }
        items: List[Dict[str, Any]] = []
        for d in defs:
            cfg = cfgs.get(str(d.code))
            raw_params = cfg.parameters if cfg and cfg.parameters is not None else d.parameters
            if isinstance(raw_params, str):
                try:
                    params_dict = json.loads(raw_params)
                except Exception:
                    params_dict = {}
            elif isinstance(raw_params, dict):
                params_dict = dict(raw_params)
            else:
                params_dict = {}
            items.append({
                "id": int(d.id),
                "institution_id": int(d.institution_id),
                "constraint_code": str(d.code),
                "constraint_name": str(d.name),
                "category": str(d.category),
                "enforcement": str(d.type),
                "weight": int(cfg.weight if cfg and cfg.weight is not None else d.weight),
                "is_enabled": bool(cfg.is_active if cfg is not None else d.is_active),
                "params_json": params_dict,
                "description": d.description,
            })
        return items

    @staticmethod
    async def update_constraint(db: AsyncSession, institution_id: int, code: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        await _activate_tenant_scope(db, institution_id)
        defn = (
            await db.execute(
                select(ConstraintDefinition).where(
                    ConstraintDefinition.institution_id == institution_id,
                    ConstraintDefinition.code == code,
                )
            )
        ).scalar_one_or_none()
        if defn is None:
            raise HTTPException(status_code=404, detail=f"Constraint '{code}' not found for institution.")
        cfg = (
            await db.execute(
                select(InstitutionConstraintConfig).where(
                    InstitutionConstraintConfig.institution_id == institution_id,
                    InstitutionConstraintConfig.constraint_code == code,
                )
            )
        ).scalar_one_or_none()

        if "enforcement" in payload and payload["enforcement"] is not None:
            defn.type = str(payload["enforcement"]).upper()
        if "weight" in payload and payload["weight"] is not None:
            w = int(payload["weight"])
            defn.weight = w
            if cfg is not None:
                cfg.weight = w
        if "is_enabled" in payload and payload["is_enabled"] is not None:
            en = bool(payload["is_enabled"])
            defn.is_active = en
            if cfg is not None:
                cfg.is_active = en
        if "params_json" in payload and payload["params_json"] is not None:
            pdict = dict(payload["params_json"])
            defn.parameters = json.dumps(pdict)
            if cfg is not None:
                cfg.parameters = pdict

        await db.commit()
        await db.refresh(defn)
        if cfg is not None:
            await db.refresh(cfg)
        raw_params = cfg.parameters if cfg and cfg.parameters is not None else defn.parameters
        if isinstance(raw_params, str):
            try:
                params_dict = json.loads(raw_params)
            except Exception:
                params_dict = {}
        elif isinstance(raw_params, dict):
            params_dict = dict(raw_params)
        else:
            params_dict = {}
        return {
            "id": int(defn.id),
            "institution_id": int(defn.institution_id),
            "constraint_code": str(defn.code),
            "constraint_name": str(defn.name),
            "category": str(defn.category),
            "enforcement": str(defn.type),
            "weight": int(cfg.weight if cfg and cfg.weight is not None else defn.weight),
            "is_enabled": bool(cfg.is_active if cfg is not None else defn.is_active),
            "params_json": params_dict,
            "description": defn.description,
        }

    @staticmethod
    async def list_timegrid(db: AsyncSession, institution_id: int, shift_code: Optional[str] = None, academic_year_id: Optional[int] = None) -> List[Dict[str, Any]]:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")
        await _activate_tenant_scope(db, institution_id)
        svc = MultiCampusTimeGridService(db, institution_id=institution_id)
        rows = await svc.list_period_configs(
            shift_id=shift_code,
            academic_year_id=academic_year_id,
            institution_wide_only=academic_year_id is None,
        )
        return [r.model_dump(mode="json") for r in rows]

    @staticmethod
    async def list_academic_periods(db: AsyncSession, institution_id: int) -> List[AcademicYear]:
        await _activate_tenant_scope(db, institution_id)
        return list((await db.execute(
            select(AcademicYear)
            .where(AcademicYear.institution_id == institution_id)
            .order_by(AcademicYear.is_current.desc(), AcademicYear.year.desc(), AcademicYear.semester.desc(), AcademicYear.id.desc())
        )).scalars().all())

    @staticmethod
    async def create_institution(
        db: AsyncSession,
        payload: InstitutionCreateRequest,
        *,
        commit: bool = True,
    ) -> Dict[str, Any]:
        from app.core.security import hash_password
        from app.models.user import User

        short_norm = payload.short_name.strip().upper()
        existing_short = (
            await db.execute(select(Institution).where(func.upper(Institution.short_name) == short_norm))
        ).scalar_one_or_none()
        if existing_short is not None:
            raise HTTPException(status_code=409, detail=f"Institution short_name '{short_norm}' already exists.")

        if payload.domain:
            dom_norm = payload.domain.strip().lower()
            existing_dom = (
                await db.execute(select(Institution).where(func.lower(Institution.domain) == dom_norm))
            ).scalar_one_or_none()
            if existing_dom is not None:
                raise HTTPException(status_code=409, detail=f"Institution domain '{dom_norm}' already exists.")

        if payload.admin_email and not payload.admin_password:
            raise HTTPException(status_code=422, detail="admin_password (min 8 chars) is required when admin_email is supplied.")
        if payload.admin_email:
            email_norm = payload.admin_email.strip().lower()
            if "@" not in email_norm or "." not in email_norm.split("@")[-1]:
                raise HTTPException(status_code=422, detail="Enter a valid admin_email address.")
            dup_user = (await db.execute(select(User).where(func.lower(User.email) == email_norm))).scalar_one_or_none()
            if dup_user is not None:
                raise HTTPException(status_code=409, detail=f"Admin email '{email_norm}' is already registered.")

        preset_defaults = resolve_preset_defaults(payload.preset_key)
        selected_days = payload.working_days if payload.working_days is not None else preset_defaults["working_days"]
        working_days = [str(d).strip().upper()[:3] for d in selected_days]
        daily_periods = int(payload.daily_periods if payload.daily_periods is not None else preset_defaults["daily_periods"])
        period_duration = int(
            payload.period_duration_minutes
            if payload.period_duration_minutes is not None
            else preset_defaults["period_duration_minutes"]
        )
        morning_t = (
            _parse_hhmm(payload.morning_start)
            if payload.morning_start is not None
            else preset_defaults["morning_start"]
        )

        institution_values = {
            "name": payload.name.strip(),
            "short_name": short_norm,
            "domain": payload.domain.strip().lower() if payload.domain else None,
            "country": payload.country,
            "timezone": payload.timezone,
            "academic_year_start_month": payload.academic_year_start_month,
            "working_days": working_days,
            "daily_periods": daily_periods,
            "period_duration_minutes": period_duration,
            "morning_start": morning_t,
        }
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            # The runtime role intentionally cannot write the platform-wide
            # institutions table. A narrowly scoped SECURITY DEFINER routine
            # owns this insert while all tenant-scoped setup remains in this
            # transaction and under the authenticated institution context.
            from sqlalchemy import text
            from sqlalchemy.exc import DBAPIError
            from app.core.database import platform_admin_session
            import json

            try:
                async with platform_admin_session(fallback_db=db) as admin_db:
                    inst_id = int((await admin_db.execute(
                        text(
                            "SELECT public.provision_institution("
                            ":name, :short_name, :domain, :country, :timezone, "
                            ":academic_year_start_month, CAST(:working_days AS jsonb), "
                            ":daily_periods, :period_duration_minutes, :morning_start)"
                        ),
                        {**institution_values, "working_days": json.dumps(working_days)},
                    )).scalar_one())
                    if admin_db is not db:
                        await admin_db.commit()
            except DBAPIError as exc:
                if "42501" in str(exc) or "not authorized" in str(exc).lower():
                    raise HTTPException(
                        status_code=503,
                        detail="Database connection role lacks timetable_platform_admin privilege for institution provisioning.",
                    ) from exc
                raise
            inst = (await db.execute(
                select(Institution).where(Institution.id == inst_id)
            )).scalar_one()
        else:
            # SQLite is used only for development and isolated unit tests; the
            # production PostgreSQL path must use the restricted function.
            inst = Institution(**institution_values, is_active=True)
            db.add(inst)
            await db.flush()
            inst_id = int(inst.id)

        # Scope DB session to new tenant for RLS-protected child tables
        await _activate_tenant_scope(db, inst_id)

        tg_result: Dict[str, Any]
        if payload.defer_timegrid:
            # A tenant may need year/shift-specific calendars that cannot be
            # represented by the institution-wide creation preset. Leave both
            # calendar tables and legacy TimeSlot coordinates empty so the
            # first approved academic-year calendar can be configured without
            # colliding with generated defaults.
            tg_result = {"status": "DEFERRED", "reason": "Calendar setup is deferred until academic periods and shifts are configured."}
        else:
            breaks = payload.breaks
            if breaks is None and payload.preset_key == "CUSTOM":
                breaks = [
                    BreakWindowInput(
                        after_period=max(1, daily_periods // 2),
                        duration_minutes=45,
                        label="LUNCH",
                        interval_type="MEAL_INTERVAL",
                    )
                ]

            tg_svc = MultiCampusTimeGridService(db, institution_id=inst_id)
            tg_result = await tg_svc.generate_timegrid_from_preset(
                TimeGridPresetRequest(
                    preset_key=payload.preset_key,
                    shift_code="REGULAR",
                    working_days=working_days,
                    daily_periods=daily_periods,
                    period_duration_minutes=period_duration,
                    morning_start=morning_t,
                    breaks=breaks,
                    per_day_period_caps=payload.per_day_period_caps,
                    replace_existing_shift=True,
                    sync_legacy_time_slots=True,
                ),
                commit=False,
            )

            if payload.preset_key == "DUAL_SHIFT_MORNING_EVENING":
                evening_t = (
                    _parse_hhmm(payload.evening_start)
                    if payload.evening_start is not None
                    else morning_t
                )
                await tg_svc.generate_timegrid_from_preset(
                    TimeGridPresetRequest(
                        preset_key="DUAL_SHIFT_MORNING_EVENING",
                        shift_code="EVENING",
                        working_days=working_days,
                        daily_periods=daily_periods,
                        period_duration_minutes=period_duration,
                        morning_start=evening_t,
                        breaks=breaks,
                        per_day_period_caps=payload.per_day_period_caps,
                        replace_existing_shift=True,
                        sync_legacy_time_slots=False,
                    ),
                    commit=False,
                )

        # Keep institution, both shifts, constraints, and the optional admin in
        # one transaction so a failed second shift cannot leave a partial tenant.
        constraints_seeded = 0
        if payload.seed_default_constraints:
            default_defs = [
                ("HC-01", "Room Exclusivity", "Physical rooms cannot host concurrent unrelated classes.", "HARD", True),
                ("HC-02", "Faculty Exclusivity", "Faculty cannot teach concurrent classes.", "HARD", True),
                ("HC-03", "Section Exclusivity", "Sections cannot attend concurrent regular classes.", "HARD", True),
                ("HC-07", "Break & Meal Guard", "Blocked intervals cannot be scheduled.", "HARD", True),
                ("HC-08", "Lab Consecutiveness", "Practical blocks must remain contiguous without crossing breaks.", "HARD", True),
                ("HC-12", "Section Weekly Quotas", "Schedule sessions proportionally across active operating days.", "HARD", True),
            ]
            for code, name, desc, severity, is_hard in default_defs:
                existing_def = (
                    await db.execute(
                        select(ConstraintDefinition).where(
                            ConstraintDefinition.institution_id == inst_id,
                            ConstraintDefinition.code == code,
                        )
                    )
                ).scalar_one_or_none()
                if existing_def is None:
                    db.add(
                        ConstraintDefinition(
                            institution_id=inst_id,
                            code=code,
                            name=name,
                            description=desc,
                            type=severity,
                            category="HARD" if is_hard else "SOFT",
                            default_weight=10000 if is_hard else 50,
                            weight=10000 if is_hard else 50,
                            is_active=True,
                            is_locked=True,
                            is_custom=False,
                            parameters="{}",
                        )
                    )
                    constraints_seeded += 1
            await db.flush()
            for code, _, _, _, is_hard in default_defs:
                existing_cfg = (
                    await db.execute(
                        select(InstitutionConstraintConfig).where(
                            InstitutionConstraintConfig.institution_id == inst_id,
                            InstitutionConstraintConfig.constraint_code == code,
                        )
                    )
                ).scalar_one_or_none()
                if existing_cfg is None:
                    db.add(
                        InstitutionConstraintConfig(
                            institution_id=inst_id,
                            constraint_code=code,
                            is_active=True,
                            weight=10000 if is_hard else 50,
                            parameters={},
                        )
                    )
        admin_created = None
        if payload.admin_email and payload.admin_password:
            admin_role = payload.admin_role if payload.admin_role in {"ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR"} else "ADMIN"
            admin_row = User(
                institution_id=inst_id,
                email=payload.admin_email.strip().lower(),
                password_hash=hash_password(payload.admin_password),
                role=admin_role,
                is_active=True,
            )
            db.add(admin_row)
            admin_created = {"email": admin_row.email, "role": admin_row.role}

        if commit:
            await db.commit()
            inst_refreshed = (
                await db.execute(select(Institution).where(Institution.id == inst_id))
            ).scalar_one()
        else:
            await db.flush()
            inst_refreshed = inst
        return {
            "institution": _to_summary(inst_refreshed).model_dump(),
            "timegrid": tg_result,
            "constraints_seeded": constraints_seeded,
            "admin_user": admin_created,
        }

    @staticmethod
    def _bootstrap_payload_digest(payload: InstitutionBootstrapRequest) -> str:
        canonical = payload.model_dump(mode="json", exclude_none=False)
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @staticmethod
    async def _plan_bootstrap(
        db: AsyncSession,
        institution_id: int,
        payload: InstitutionBootstrapRequest,
    ) -> List[Dict[str, Any]]:
        """Build a read-only, natural-key plan matching bootstrap reconciliation semantics."""
        await _activate_tenant_scope(db, institution_id)
        operations: List[Dict[str, Any]] = []

        def stable(value: Any) -> Any:
            if isinstance(value, dict):
                return {str(key): stable(item) for key, item in value.items()}
            if isinstance(value, (list, tuple)):
                return [stable(item) for item in value]
            if hasattr(value, "isoformat"):
                return value.isoformat()
            if isinstance(value, (str, int, float, bool)) or value is None:
                return value
            return str(value)

        def ref(row: Any, entity: str, key: str) -> Any:
            return int(row.id) if row is not None else {"ref": f"{entity}:{key}"}

        def emit(entity: str, key: str, row: Any, desired: Dict[str, Any]) -> None:
            fields: Dict[str, Dict[str, Any]] = {}
            persisted: Dict[str, Any] = {}
            if row is None:
                fields = {name: {"before": None, "after": stable(value)} for name, value in desired.items()}
                action = "create"
            else:
                for name, value in desired.items():
                    old = getattr(row, name)
                    persisted[name] = stable(old)
                    if stable(old) != stable(value):
                        fields[name] = {"before": stable(old), "after": stable(value)}
                action = "update" if fields else "unchanged"
            operations.append({
                "entity": entity,
                "action": action,
                "key": key,
                "row_id": int(row.id) if row is not None else None,
                "fields": fields,
                "persisted": persisted,
            })

        def retained(entity: str, key: str, row: Any) -> None:
            operations.append({
                "entity": entity, "action": "retained", "key": key,
                "row_id": int(row.id), "fields": {},
            })

        def reject(code: str, entity: str, key: str, message: str, field: Optional[str] = None) -> None:
            natural_key_fields = {
                "academic_periods": "academic_year,semester",
                "departments": "department_code", "branches": "branch_code",
                "campuses": "campus_code", "buildings": "building_code",
                "rooms": "rooms.code", "faculty": "faculty.employee_id",
                "subjects": "subjects.code", "sections": "sections.name",
                "elective_baskets": "elective_baskets.code",
                "section_batches": "sections.batches.batch_name",
                "section_subject_assignments": "assignments.section_name,subject_code",
                "elective_basket_subjects": "elective_baskets.subject_codes",
            }
            operations.append({
                "entity": entity, "action": "rejected", "key": key,
                "row_id": None, "fields": {}, "code": code,
                "field": field or natural_key_fields.get(entity), "message": message,
            })

        def unique(entity: str, keys: List[str]) -> None:
            seen: set[str] = set()
            for key in keys:
                if key in seen:
                    reject("DUPLICATE_NATURAL_KEY", entity, key, f"Duplicate {entity} key '{key}'.")
                seen.add(key)

        def one_match(entity: str, key: str, rows: List[Any], predicate: Any) -> Any:
            matches = [row for row in rows if predicate(row)]
            if len(matches) > 1:
                reject("AMBIGUOUS_EXISTING_NATURAL_KEY", entity, key,
                       f"Multiple existing {entity} rows match natural key '{key}'.")
                return None
            return matches[0] if matches else None

        # Detect all duplicate payload keys before reading reconciliation data.
        unique("rooms", [item.code.strip().upper() for item in payload.rooms])
        unique("faculty", [item.employee_id.strip() for item in payload.faculty])
        unique("subjects", [item.code.strip().upper() for item in payload.subjects])
        unique("sections", [item.name.strip() for item in payload.sections])
        unique("elective_baskets", [item.code.strip().upper() for item in payload.elective_baskets])
        unique("section_batches", [f"{s.name.strip()}::{b.batch_name.strip()}" for s in payload.sections for b in s.batches])
        unique("section_subject_assignments", [f"{a.section_name.strip()}::{a.subject_code.strip().upper()}" for a in payload.assignments])

        async def tenant_rows(model: Any) -> List[Any]:
            return list((await db.execute(select(model).where(model.institution_id == institution_id))).scalars().all())

        years = await tenant_rows(AcademicYear)
        year = one_match("academic_periods", f"{payload.academic_year}/{payload.semester}", years,
                         lambda row: row.year == payload.academic_year and row.semester == payload.semester)
        for row in years:
            if row.is_current and (year is None or row.id != year.id):
                emit("academic_periods", f"{row.year}/{row.semester}", row, {"is_current": False})
            elif year is None or row.id != year.id:
                retained("academic_periods", f"{row.year}/{row.semester}", row)
        year_key = f"{payload.academic_year}/{payload.semester}"
        emit("academic_periods", year_key, year, {"label": payload.academic_label.strip(), "is_current": True})

        departments = await tenant_rows(Department)
        department_code = payload.department_code.strip().upper()
        # Natural keys are normalized to uppercase before matching. Legacy
        # tenants can still contain lowercase codes, so compare the stored
        # value case-insensitively instead of planning an accidental duplicate.
        department = one_match("departments", department_code, departments,
                               lambda row: row.code.strip().upper() == department_code)
        emit("departments", department_code, department, {"name": payload.department_name.strip()})
        for row in departments:
            if department is None or row.id != department.id:
                retained("departments", row.code, row)

        branches = await tenant_rows(Branch)
        branch_code = payload.branch_code.strip().upper()
        branch = one_match("branches", branch_code, branches,
                           lambda row: row.code.upper() == branch_code)
        emit("branches", branch_code, branch, {"dept_id": ref(department, "departments", department_code), "name": payload.branch_name.strip()})
        for row in branches:
            if branch is None or row.id != branch.id:
                retained("branches", row.code, row)

        campuses = await tenant_rows(Campus)
        campus_code = payload.campus_code.strip().upper()
        campus = one_match("campuses", campus_code, campuses,
                           lambda row: row.code.upper() == campus_code)
        emit("campuses", campus_code, campus, {"name": payload.campus_name.strip(), "is_active": True})
        for row in campuses:
            if campus is None or row.id != campus.id:
                retained("campuses", row.code, row)

        buildings = await tenant_rows(Building)
        building_code = payload.building_code.strip().upper()
        building = one_match("buildings", building_code, buildings,
                             lambda row: row.code.upper() == building_code)
        emit("buildings", building_code, building, {"campus_id": ref(campus, "campuses", campus_code), "name": payload.building_name.strip(), "is_active": True})
        for row in buildings:
            if building is None or row.id != building.id:
                retained("buildings", row.code, row)

        rooms = await tenant_rows(Room)
        room_profiles = await tenant_rows(RoomProfile)
        rooms_by_code = {row.code.upper(): row for row in rooms}
        room_profile_by_id = {row.room_id: row for row in room_profiles}
        submitted_room_codes = {item.code.strip().upper() for item in payload.rooms}
        for item in payload.rooms:
            key = item.code.strip().upper()
            row = one_match("rooms", key, rooms, lambda candidate: candidate.code.upper() == key)
            room_ref = ref(row, "rooms", key)
            emit("rooms", key, row, {
                "dept_id": ref(department, "departments", department_code),
                "room_type": item.room_type, "capacity": item.capacity, "block": item.block,
                "floor": item.floor, "gpu_capable": item.gpu_capable,
                **({"is_available": True} if row is None else {}),
            })
            profile = room_profile_by_id.get(row.id) if row is not None else None
            emit("room_profiles", key, profile, {
                "room_id": room_ref,
                "building_id": ref(building, "buildings", building_code),
                "equipment_tags": [tag.strip().upper() for tag in item.equipment_tags if tag.strip()],
                "allowed_shift_codes": (
                    [code.strip().upper() for code in item.allowed_shift_codes if code.strip()]
                    if item.allowed_shift_codes is not None else None
                ),
                "is_ada_accessible": item.is_ada_accessible,
            })
        for row in rooms:
            if row.code.upper() not in submitted_room_codes:
                retained("rooms", row.code.upper(), row)

        faculty = await tenant_rows(Faculty)
        faculty_by_emp = {str(row.employee_id).strip(): row for row in faculty if row.employee_id}
        submitted_faculty = {item.employee_id.strip() for item in payload.faculty}
        for item in payload.faculty:
            key = item.employee_id.strip()
            row = one_match("faculty", key, faculty, lambda candidate: candidate.employee_id == key)
            if row is None:
                faculty_by_emp.pop(key, None)
            else:
                faculty_by_emp[key] = row
            fields = {"dept_id": ref(department, "departments", department_code), "name": item.name.strip(),
                      "designation": item.designation, "max_hours_per_week": item.max_hours_per_week,
                      "max_daily_classes": item.max_daily_classes}
            if row is None or item.is_lab_only is not None:
                fields["is_lab_only"] = bool(item.is_lab_only) if item.is_lab_only is not None else False
            if row is None or item.email is not None:
                fields["email"] = item.email
            emit("faculty", key, row, fields)
        for row in faculty:
            key = str(row.employee_id).strip()
            if key not in submitted_faculty:
                retained("faculty", key, row)

        subjects = await tenant_rows(Subject)
        subject_profiles = await tenant_rows(SubjectProfile)
        subjects_by_code = {row.code.upper(): row for row in subjects if row.code}
        subject_profile_by_id = {row.subject_id: row for row in subject_profiles}
        submitted_subjects = {item.code.strip().upper() for item in payload.subjects}
        for item in payload.subjects:
            key = item.code.strip().upper()
            row = one_match("subjects", key, subjects, lambda candidate: candidate.code == key)
            if row is None:
                subjects_by_code.pop(key, None)
            else:
                subjects_by_code[key] = row
            is_lab = item.is_lab or item.lab_hours > 0
            consecutive = item.requires_consecutive if item.requires_consecutive is not None else (2 if is_lab else 1)
            fields = {"dept_id": ref(department, "departments", department_code), "full_name": item.full_name.strip(),
                      "lecture_hours": item.lecture_hours, "tutorial_hours": item.tutorial_hours,
                      "lab_hours": item.lab_hours, "is_lab": is_lab, "gpu_required": item.gpu_required,
                      "slot_type": item.slot_type.upper()}
            if row is None or item.requires_consecutive is not None:
                fields["requires_consecutive"] = consecutive
            emit("subjects", key, row, fields)
            profile = subject_profile_by_id.get(row.id) if row is not None else None
            emit("subject_profiles", key, profile, {
                "subject_id": ref(row, "subjects", key), "delivery_modality": item.delivery_modality,
                "required_equipment_tags": [tag.strip().upper() for tag in item.required_equipment_tags if tag.strip()],
                "lab_batch_required": item.lab_batch_required,
            })
        for row in subjects:
            if row.code.upper() not in submitted_subjects:
                retained("subjects", row.code.upper(), row)

        sections = await tenant_rows(Section)
        target_year_id = year.id if year is not None else None
        target_sections = [row for row in sections if target_year_id is not None and row.academic_year_id == target_year_id]
        section_profiles = await tenant_rows(SectionProfile)
        batches = await tenant_rows(SectionBatch)
        sections_by_key = {row.name.strip(): row for row in target_sections}
        section_profile_by_id = {row.section_id: row for row in section_profiles}
        section_by_id = {row.id: row for row in target_sections}
        batches_by_key = {(section_by_id[row.section_id].name.strip(), row.batch_name.strip()): row
                          for row in batches if row.section_id in section_by_id}
        submitted_section_names = {item.name.strip() for item in payload.sections}
        for item in payload.sections:
            key = item.name.strip()
            row = one_match("sections", f"{year_key}:{key}", target_sections, lambda candidate: candidate.name == key)
            section_ref = ref(row, "sections", f"{year_key}:{key}")
            emit("sections", f"{year_key}:{key}", row, {
                "branch_id": ref(branch, "branches", branch_code), "year_level": item.year_level,
                "label": item.label.strip(), "strength": item.strength,
            })
            profile = section_profile_by_id.get(row.id) if row is not None else None
            emit("section_profiles", f"{year_key}:{key}", profile, {
                "section_id": section_ref, "campus_id": ref(campus, "campuses", campus_code),
                "shift_code": item.shift_code.strip().upper(),
            })
            submitted_batches = {batch.batch_name.strip() for batch in item.batches}
            for batch in item.batches:
                batch_key = f"{year_key}:{key}::{batch.batch_name.strip()}"
                b_row = batches_by_key.get((key, batch.batch_name.strip())) if row is not None else None
                emit("section_batches", batch_key, b_row, {
                    "section_id": section_ref, "batch_name": batch.batch_name.strip(), "student_count": batch.student_count,
                })
            if row is not None:
                for (section_name, batch_name), b_row in batches_by_key.items():
                    if section_name == key and batch_name not in submitted_batches:
                        retained("section_batches", f"{year_key}:{key}::{batch_name}", b_row)
        for row in target_sections:
            if row.name.strip() not in submitted_section_names:
                retained("sections", f"{year_key}:{row.name.strip()}", row)
        for row in sections:
            if row.academic_year_id != target_year_id:
                year_row = next((candidate for candidate in years if candidate.id == row.academic_year_id), None)
                retained("sections", f"{year_row.year}/{year_row.semester}:{row.name.strip()}" if year_row else f"year#{row.academic_year_id}:{row.name.strip()}", row)

        baskets = await tenant_rows(ElectiveBasket)
        baskets_by_code = {row.code.upper(): row for row in baskets if row.academic_year_id == target_year_id and row.code}
        basket_links = await tenant_rows(ElectiveBasketSubject)
        basket_link_by_key = {(row.basket_id, row.subject_id): row for row in basket_links}
        basket_by_id = {row.id: row for row in baskets}
        subject_by_id = {row.id: row for row in subjects}
        submitted_baskets = {item.code.strip().upper() for item in payload.elective_baskets}
        submitted_basket_subjects: Dict[str, set[str]] = {}
        for item in payload.elective_baskets:
            key = item.code.strip().upper()
            row = one_match("elective_baskets", f"{year_key}:{key}", baskets,
                            lambda candidate: candidate.academic_year_id == target_year_id and candidate.code == key)
            basket_ref = ref(row, "elective_baskets", f"{year_key}:{key}")
            emit("elective_baskets", f"{year_key}:{key}", row, {
                "name": item.name.strip(), "year_level": item.year_level, "slots_per_week": item.slots_per_week,
                **({"is_active": True} if row is None else {}),
            })
            codes = [code.strip().upper() for code in item.subject_codes]
            unique("elective_basket_subjects", codes)
            submitted_basket_subjects[key] = set(codes)
            for code in codes:
                subj = subjects_by_code.get(code)
                if subj is None and code not in submitted_subjects:
                    reject("UNKNOWN_BASKET_SUBJECT", "elective_basket_subjects", key,
                           f"ElectiveBasket '{key}' references unknown subject_code '{code}'.", "elective_baskets.subject_codes")
                    continue
                subj_ref = ref(subj, "subjects", code)
                link = basket_link_by_key.get((row.id, subj.id)) if row is not None and subj is not None else None
                emit("elective_basket_subjects", f"{year_key}:{key}::{code}", link, {
                    "basket_id": basket_ref, "subject_id": subj_ref,
                })
            if row is not None:
                for (basket_id, subject_id), link in basket_link_by_key.items():
                    if basket_id != row.id:
                        continue
                    old_subject = subject_by_id.get(subject_id)
                    old_code = str(getattr(old_subject, "code", "#" + str(subject_id))).upper()
                    if old_code not in codes:
                        retained("elective_basket_subjects", f"{year_key}:{key}::{old_code}", link)
        for key, row in baskets_by_code.items():
            if key not in submitted_baskets:
                retained("elective_baskets", f"{year_key}:{key}", row)
        for row in baskets:
            if row.academic_year_id != target_year_id:
                retained("elective_baskets", f"year#{row.academic_year_id}:{row.code}", row)

        assignments = await tenant_rows(SectionSubject)
        assignment_by_key = {(row.section_id, row.subject_id): row for row in assignments}
        submitted_assignment_keys: set[Tuple[int, int]] = set()
        submitted_section_names = {item.name.strip() for item in payload.sections} | {row.name.strip() for row in target_sections}
        for item in payload.assignments:
            section_name = item.section_name.strip()
            subject_code = item.subject_code.strip().upper()
            sec = sections_by_key.get(section_name)
            subj = subjects_by_code.get(subject_code)
            if sec is None and section_name not in submitted_section_names:
                reject("UNKNOWN_SECTION", "section_subject_assignments", section_name,
                       f"Unknown section_name '{section_name}' in academic period {year_key}.", "assignments.section_name")
            if subj is None and subject_code not in submitted_subjects:
                reject("UNKNOWN_SUBJECT", "section_subject_assignments", subject_code,
                       f"Unknown subject_code '{subject_code}'.", "assignments.subject_code")
            invalid_reference = (
                (sec is None and section_name not in submitted_section_names)
                or (subj is None and subject_code not in submitted_subjects)
            )
            unknown_faculty = False
            for attr, field_name in (
                (item.lecture_faculty_emp_id, "assignments.lecture_faculty_emp_id"),
                (item.tutorial_faculty_emp_id, "assignments.tutorial_faculty_emp_id"),
                (item.lab_faculty_emp_id, "assignments.lab_faculty_emp_id"),
            ):
                if attr and attr.strip() not in {str(row.employee_id).strip() for row in faculty} | submitted_faculty:
                    reject("UNKNOWN_FACULTY", "section_subject_assignments", f"{section_name}/{subject_code}",
                           f"Assignment references unknown faculty employee id '{attr}'.", field_name)
                    unknown_faculty = True
            if unknown_faculty or invalid_reference:
                continue
            key = f"{year_key}:{section_name}::{subject_code}"
            sec_ref = ref(sec, "sections", f"{year_key}:{section_name}")
            subj_ref = ref(subj, "subjects", subject_code)
            existing = assignment_by_key.get((sec.id, subj.id)) if sec is not None and subj is not None else None
            if sec is not None and subj is not None:
                submitted_assignment_keys.add((sec.id, subj.id))
            def assignment_faculty_ref(employee_id: Optional[str]) -> Any:
                if not employee_id:
                    return None
                employee_key = employee_id.strip()
                faculty_row = one_match("faculty", employee_key, faculty,
                                        lambda candidate: candidate.employee_id == employee_key)
                return ref(faculty_row, "faculty", employee_key)

            values = {"section_id": sec_ref, "subject_id": subj_ref,
                      "lecture_slots_needed": item.lecture_slots, "tutorial_slots_needed": item.tutorial_slots,
                      "lab_slots_needed": item.lab_slots,
                      "lecture_faculty_id": assignment_faculty_ref(item.lecture_faculty_emp_id),
                      "tutorial_faculty_id": assignment_faculty_ref(item.tutorial_faculty_emp_id),
                      "lab_lead_faculty_id": assignment_faculty_ref(item.lab_faculty_emp_id),
                      "lab_consecutive_override": item.lab_consecutive_override}
            emit("section_subject_assignments", key, existing, values)

        # Existing associations not specified by the bootstrap payload are not deleted.
        section_id_to_name = {row.id: row.name.strip() for row in sections}
        for row in assignments:
            section_name = section_id_to_name.get(row.section_id)
            subject = subject_by_id.get(row.subject_id)
            if section_name is None or subject is None or (row.section_id, row.subject_id) in submitted_assignment_keys:
                continue
            section_row = next((candidate for candidate in sections if candidate.id == row.section_id), None)
            year_row = next((candidate for candidate in years if section_row and candidate.id == section_row.academic_year_id), None)
            scope_key = f"{year_row.year}/{year_row.semester}" if year_row else f"year#{section_row.academic_year_id if section_row else 0}"
            retained("section_subject_assignments", f"{scope_key}:{section_name}::{subject.code.upper()}", row)

        return sorted(operations, key=lambda op: (op["entity"], op["key"], op["action"]))

    @staticmethod
    async def preview_bootstrap_institution(
        db: AsyncSession, institution_id: int, payload: InstitutionBootstrapRequest,
    ) -> Dict[str, Any]:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")
        operations = await InstitutionService._plan_bootstrap(db, institution_id, payload)
        from app.services.institution_source_revision_service import get_institution_source_revision
        revision = await get_institution_source_revision(db, institution_id)
        payload_digest = InstitutionService._bootstrap_payload_digest(payload)
        plan_digest = hashlib.sha256(json.dumps(operations, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
        now = int(time_module.time())
        token = jwt.encode({
            "sub": "institution-bootstrap-preview", "institution_id": institution_id,
            "source_revision": revision, "payload_digest": payload_digest,
            "plan_digest": plan_digest, "iat": now, "exp": now + 600,
        }, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
        summary: Dict[str, int] = {key: 0 for key in ("create", "update", "unchanged", "retained", "rejected")}
        for operation in operations:
            summary[operation["action"]] += 1
        return {
            "status": "PREVIEW", "institution_id": institution_id,
            "academic_year": payload.academic_year, "semester": payload.semester,
            "source_revision": revision, "payload_digest": payload_digest,
            "preview_token": token, "expires_in_seconds": 600,
            "operations": operations, "summary": summary,
        }

    @staticmethod
    async def confirm_bootstrap_institution(
        db: AsyncSession,
        institution_id: int,
        payload: InstitutionBootstrapRequest,
        preview_token: str,
    ) -> Dict[str, Any]:
        try:
            claims = jwt.decode(preview_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        except jwt.PyJWTError as exc:
            raise HTTPException(status_code=409, detail="Bootstrap preview token is invalid or expired.") from exc
        payload_digest = InstitutionService._bootstrap_payload_digest(payload)
        if claims.get("sub") != "institution-bootstrap-preview" or claims.get("institution_id") != institution_id:
            raise HTTPException(status_code=409, detail="Bootstrap preview is bound to a different institution.")
        if claims.get("payload_digest") != payload_digest:
            raise HTTPException(status_code=409, detail="Bootstrap payload changed after preview; preview it again.")

        # PostgreSQL source triggers take this same transaction advisory lock.
        # Hold it through replanning and the existing single-commit apply path.
        await lock_institution_source_revision(db, institution_id)
        await _activate_tenant_scope(db, institution_id)
        current_revision = await get_institution_source_revision(db, institution_id)
        if claims.get("source_revision") != current_revision:
            raise HTTPException(status_code=409, detail="Institution data changed after preview; preview it again.")
        operations = await InstitutionService._plan_bootstrap(db, institution_id, payload)
        plan_digest = hashlib.sha256(json.dumps(operations, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
        if claims.get("plan_digest") != plan_digest:
            raise HTTPException(status_code=409, detail="Bootstrap reconciliation changed after preview; preview it again.")
        rejected = [item for item in operations if item["action"] == "rejected"]
        if rejected:
            raise HTTPException(status_code=422, detail={"code": "BOOTSTRAP_PREVIEW_REJECTED", "operations": rejected})
        result = await InstitutionService._apply_bootstrap_institution(db, institution_id, payload)
        result["saved"] = True
        result["preview_revision"] = current_revision
        try:
            result["readback"] = await InstitutionService._readback_bootstrap(db, institution_id, payload, result)
        except Exception:
            # Apply already committed. Report that fact without exposing SQL or
            # driver diagnostics that might contain tenant data.
            result["readback"] = {
                "verified": False,
                "message": "Bootstrap was saved, but the server could not verify it afterward. Refresh before continuing.",
                "persisted": [],
                "unresolved": [],
            }
        return result

    @staticmethod
    async def _readback_bootstrap(
        db: AsyncSession, institution_id: int, payload: InstitutionBootstrapRequest, result: Dict[str, Any],
    ) -> Dict[str, Any]:
        # The same read-only planner is also the authoritative post-commit read-back.
        operations = await InstitutionService._plan_bootstrap(db, institution_id, payload)
        unresolved = [op for op in operations if op["action"] in {"create", "update", "rejected"}]
        persisted = [
            {"entity": op["entity"], "key": op["key"], "row_id": op["row_id"], "values": op["persisted"]}
            for op in operations if op["row_id"] is not None and op["action"] != "retained"
        ]
        return {
            "verified": not unresolved,
            "persisted": persisted,
            "unresolved": unresolved,
        }

    @staticmethod
    async def _apply_bootstrap_institution(
        db: AsyncSession,
        institution_id: int,
        payload: InstitutionBootstrapRequest,
    ) -> Dict[str, Any]:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        await _activate_tenant_scope(db, institution_id)
        reconciliation: Dict[str, Any] = {
            "created": {},
            "updated": {},
            "unchanged": {},
            "rejected": [],
        }

        def record_reconciliation(entity: str, state: str) -> None:
            bucket = reconciliation[state]
            bucket[entity] = int(bucket.get(entity, 0)) + 1

        def update_existing(entity: str, row: Any, values: Dict[str, Any]) -> bool:
            changed = False
            for field_name, value in values.items():
                if getattr(row, field_name) != value:
                    setattr(row, field_name, value)
                    changed = True
            record_reconciliation(entity, "updated" if changed else "unchanged")
            return changed

        def reject_bootstrap(code: str, entity: str, key: str, message: str) -> NoReturn:
            detail = {"code": code, "entity": entity, "key": key, "message": message}
            reconciliation["rejected"].append(detail)
            raise HTTPException(status_code=422, detail=detail)

        def reject_duplicate_keys(entity: str, keys: List[str]) -> None:
            seen: set[str] = set()
            for key in keys:
                if key in seen:
                    reject_bootstrap(
                        "DUPLICATE_NATURAL_KEY",
                        entity,
                        key,
                        f"Bootstrap payload contains duplicate {entity} key '{key}'.",
                    )
                seen.add(key)

        # Fail before mutating any rows when the payload repeats natural keys.
        # This avoids duplicate pending ORM rows and keeps the transaction atomic.
        reject_duplicate_keys("rooms", [item.code.strip().upper() for item in payload.rooms])
        reject_duplicate_keys("faculty", [item.employee_id.strip() for item in payload.faculty])
        reject_duplicate_keys("subjects", [item.code.strip().upper() for item in payload.subjects])
        reject_duplicate_keys("sections", [item.name.strip() for item in payload.sections])
        reject_duplicate_keys("elective_baskets", [item.code.strip().upper() for item in payload.elective_baskets])
        reject_duplicate_keys(
            "section_batches",
            [
                f"{section.name.strip()}::{batch.batch_name.strip()}"
                for section in payload.sections
                for batch in section.batches
            ],
        )
        reject_duplicate_keys(
            "section_subject_assignments",
            [
                f"{item.section_name.strip()}::{item.subject_code.strip().upper()}"
                for item in payload.assignments
            ],
        )

        # 1. Academic Year
        ay = (
            await db.execute(
                select(AcademicYear).where(
                    AcademicYear.institution_id == institution_id,
                    AcademicYear.year == payload.academic_year,
                    AcademicYear.semester == payload.semester,
                )
            )
        ).scalar_one_or_none()
        if ay is None:
            current_rows = (await db.execute(select(AcademicYear).where(
                AcademicYear.institution_id == institution_id,
                AcademicYear.is_current.is_(True),
            ))).scalars().all()
            for current_row in current_rows:
                current_row.is_current = False
                record_reconciliation("academic_periods", "updated")
            ay = AcademicYear(
                institution_id=institution_id,
                year=payload.academic_year,
                semester=payload.semester,
                label=payload.academic_label,
                is_current=True,
            )
            db.add(ay)
            await db.flush()
            record_reconciliation("academic_periods", "created")
        else:
            current_rows = (await db.execute(select(AcademicYear).where(
                AcademicYear.institution_id == institution_id,
                AcademicYear.is_current.is_(True),
                AcademicYear.id != int(ay.id),
            ))).scalars().all()
            for current_row in current_rows:
                current_row.is_current = False
                record_reconciliation("academic_periods", "updated")
            update_existing("academic_periods", ay, {
                "label": payload.academic_label,
                "is_current": True,
            })

        # 2. Department & Branch
        dept_code = payload.department_code.strip().upper()
        dept = (
            await db.execute(
                select(Department).where(
                    Department.institution_id == institution_id,
                    func.upper(Department.code) == dept_code,
                )
            )
        ).scalar_one_or_none()
        if dept is None:
            dept = Department(
                institution_id=institution_id,
                code=dept_code,
                name=payload.department_name.strip(),
            )
            db.add(dept)
            await db.flush()
            record_reconciliation("departments", "created")
        else:
            update_existing("departments", dept, {"name": payload.department_name.strip()})

        branch_code = payload.branch_code.strip().upper()
        branch = (
            await db.execute(
                select(Branch).where(
                    Branch.institution_id == institution_id,
                    func.upper(Branch.code) == branch_code,
                )
            )
        ).scalar_one_or_none()
        if branch is None:
            branch = Branch(
                institution_id=institution_id,
                dept_id=int(dept.id),
                code=branch_code,
                name=payload.branch_name.strip(),
            )
            db.add(branch)
            await db.flush()
            record_reconciliation("branches", "created")
        else:
            update_existing("branches", branch, {
                "dept_id": int(dept.id),
                "name": payload.branch_name.strip(),
            })

        # 3. Campus & Building
        campus_code = payload.campus_code.strip().upper()
        campus = (
            await db.execute(
                select(Campus).where(
                    Campus.institution_id == institution_id,
                    func.upper(Campus.code) == campus_code,
                )
            )
        ).scalar_one_or_none()
        if campus is None:
            campus = Campus(
                institution_id=institution_id,
                code=campus_code,
                name=payload.campus_name.strip(),
                is_active=True,
            )
            db.add(campus)
            await db.flush()
            record_reconciliation("campuses", "created")
        else:
            update_existing("campuses", campus, {
                "name": payload.campus_name.strip(),
                "is_active": True,
            })

        bldg_code = payload.building_code.strip().upper()
        bldg = (
            await db.execute(
                select(Building).where(
                    Building.institution_id == institution_id,
                    func.upper(Building.code) == bldg_code,
                )
            )
        ).scalar_one_or_none()
        if bldg is None:
            bldg = Building(
                institution_id=institution_id,
                campus_id=int(campus.id),
                code=bldg_code,
                name=payload.building_name.strip(),
                is_active=True,
            )
            db.add(bldg)
            await db.flush()
            record_reconciliation("buildings", "created")
        else:
            update_existing("buildings", bldg, {
                "campus_id": int(campus.id),
                "name": payload.building_name.strip(),
                "is_active": True,
            })

        # 4. Rooms + RoomProfile
        rooms_by_code: Dict[str, Room] = {}
        for r_item in payload.rooms:
            rc = r_item.code.strip().upper()
            room = (
                await db.execute(
                    select(Room).where(
                        Room.institution_id == institution_id,
                        func.upper(Room.code) == rc,
                    )
                )
            ).scalar_one_or_none()
            if room is None:
                room = Room(
                    institution_id=institution_id,
                    dept_id=int(dept.id),
                    code=rc,
                    room_type=r_item.room_type,
                    capacity=r_item.capacity,
                    block=r_item.block,
                    floor=r_item.floor,
                    gpu_capable=r_item.gpu_capable,
                    is_available=True,
                )
                db.add(room)
                await db.flush()
                record_reconciliation("rooms", "created")
            else:
                from app.services.self_service_service import SelfServiceService
                await SelfServiceService.ensure_not_locked(
                    db, institution_id, "ROOM", int(room.id), for_update=True
                )
                update_existing("rooms", room, {
                    "dept_id": int(dept.id),
                    "room_type": r_item.room_type,
                    "capacity": r_item.capacity,
                    "block": r_item.block,
                    "floor": r_item.floor,
                    "gpu_capable": r_item.gpu_capable,
                })
            rooms_by_code[rc] = room

            rp = (
                await db.execute(
                    select(RoomProfile).where(
                        RoomProfile.institution_id == institution_id,
                        RoomProfile.room_id == int(room.id),
                    )
                )
            ).scalar_one_or_none()
            clean_tags = [t.strip().upper() for t in r_item.equipment_tags if t.strip()]
            clean_shifts = (
                [code.strip().upper() for code in r_item.allowed_shift_codes if code.strip()]
                if r_item.allowed_shift_codes is not None else None
            )
            if rp is None:
                db.add(
                    RoomProfile(
                        institution_id=institution_id,
                        room_id=int(room.id),
                        building_id=int(bldg.id),
                        equipment_tags=clean_tags,
                        allowed_shift_codes=clean_shifts,
                        is_ada_accessible=r_item.is_ada_accessible,
                    )
                )
                record_reconciliation("room_profiles", "created")
            else:
                update_existing("room_profiles", rp, {
                    "building_id": int(bldg.id),
                    "equipment_tags": clean_tags,
                    "allowed_shift_codes": clean_shifts,
                    "is_ada_accessible": r_item.is_ada_accessible,
                })

        # 5. Faculty (pre-load existing tenant faculty so incremental bootstrap works)
        existing_fac_rows = (
            await db.execute(select(Faculty).where(Faculty.institution_id == institution_id))
        ).scalars().all()
        fac_by_emp: Dict[str, Faculty] = {
            str(f.employee_id).strip(): f for f in existing_fac_rows if getattr(f, "employee_id", None)
        }
        for f_item in payload.faculty:
            emp = f_item.employee_id.strip()
            fac = (
                await db.execute(
                    select(Faculty).where(
                        Faculty.institution_id == institution_id,
                        Faculty.employee_id == emp,
                    )
                )
            ).scalar_one_or_none()
            if fac is None:
                fac = Faculty(
                    institution_id=institution_id,
                    dept_id=int(dept.id),
                    employee_id=emp,
                    name=f_item.name.strip(),
                    designation=f_item.designation,
                    max_hours_per_week=f_item.max_hours_per_week,
                    max_daily_classes=f_item.max_daily_classes,
                    is_lab_only=bool(f_item.is_lab_only) if f_item.is_lab_only is not None else False,
                    email=f_item.email,
                )
                db.add(fac)
                await db.flush()
                record_reconciliation("faculty", "created")
            else:
                from app.services.self_service_service import SelfServiceService
                await SelfServiceService.ensure_not_locked(
                    db, institution_id, "FACULTY", int(fac.id), for_update=True
                )
                values = {
                    "dept_id": int(dept.id),
                    "name": f_item.name.strip(),
                    "designation": f_item.designation,
                    "max_hours_per_week": f_item.max_hours_per_week,
                    "max_daily_classes": f_item.max_daily_classes,
                }
                if f_item.is_lab_only is not None:
                    values["is_lab_only"] = bool(f_item.is_lab_only)
                if f_item.email is not None:
                    values["email"] = f_item.email
                update_existing("faculty", fac, values)
            fac_by_emp[emp] = fac

        # 6. Subjects + SubjectProfile (pre-load existing tenant subjects)
        existing_subj_rows = (
            await db.execute(select(Subject).where(Subject.institution_id == institution_id))
        ).scalars().all()
        subj_by_code: Dict[str, Subject] = {
            str(s.code).strip().upper(): s for s in existing_subj_rows if getattr(s, "code", None)
        }
        for s_item in payload.subjects:
            sc = s_item.code.strip().upper()
            subj = (
                await db.execute(
                    select(Subject).where(
                        Subject.institution_id == institution_id,
                        Subject.code == sc,
                    )
                )
            ).scalar_one_or_none()
            is_lab_val = s_item.is_lab or s_item.lab_hours > 0
            req_consec = s_item.requires_consecutive if s_item.requires_consecutive is not None else (2 if is_lab_val else 1)
            if subj is None:
                subj = Subject(
                    institution_id=institution_id,
                    dept_id=int(dept.id),
                    code=sc,
                    full_name=s_item.full_name.strip(),
                    lecture_hours=s_item.lecture_hours,
                    tutorial_hours=s_item.tutorial_hours,
                    lab_hours=s_item.lab_hours,
                    requires_consecutive=req_consec,
                    is_lab=is_lab_val,
                    gpu_required=s_item.gpu_required,
                    slot_type=s_item.slot_type.upper(),
                )
                db.add(subj)
                await db.flush()
                record_reconciliation("subjects", "created")
            else:
                values = {
                    "dept_id": int(dept.id),
                    "full_name": s_item.full_name.strip(),
                    "lecture_hours": s_item.lecture_hours,
                    "tutorial_hours": s_item.tutorial_hours,
                    "lab_hours": s_item.lab_hours,
                    "is_lab": is_lab_val,
                    "gpu_required": s_item.gpu_required,
                    "slot_type": s_item.slot_type.upper(),
                }
                if s_item.requires_consecutive is not None:
                    values["requires_consecutive"] = s_item.requires_consecutive
                update_existing("subjects", subj, values)
            subj_by_code[sc] = subj

            sp = (
                await db.execute(
                    select(SubjectProfile).where(
                        SubjectProfile.institution_id == institution_id,
                        SubjectProfile.subject_id == int(subj.id),
                    )
                )
            ).scalar_one_or_none()
            req_tags = [t.strip().upper() for t in s_item.required_equipment_tags if t.strip()]
            if sp is None:
                db.add(
                    SubjectProfile(
                        institution_id=institution_id,
                        subject_id=int(subj.id),
                        delivery_modality=s_item.delivery_modality,
                        required_equipment_tags=req_tags,
                        lab_batch_required=s_item.lab_batch_required,
                    )
                )
                record_reconciliation("subject_profiles", "created")
            else:
                update_existing("subject_profiles", sp, {
                    "delivery_modality": s_item.delivery_modality,
                    "required_equipment_tags": req_tags,
                    "lab_batch_required": s_item.lab_batch_required,
                })

        # 7. Sections + SectionProfile + SectionBatches (pre-load existing tenant sections)
        existing_sec_rows = (
            await db.execute(select(Section).where(
                Section.institution_id == institution_id,
                Section.academic_year_id == int(ay.id),
            ))
        ).scalars().all()
        sec_by_name: Dict[str, Section] = {
            str(sec.name).strip(): sec for sec in existing_sec_rows if getattr(sec, "name", None)
        }
        batches_created = 0
        for sec_item in payload.sections:
            sec = (
                await db.execute(
                    select(Section).where(
                        Section.institution_id == institution_id,
                        Section.name == sec_item.name.strip(),
                        Section.academic_year_id == int(ay.id),
                    )
                )
            ).scalar_one_or_none()
            if sec is None:
                sec = Section(
                    institution_id=institution_id,
                    branch_id=int(branch.id),
                    academic_year_id=int(ay.id),
                    year_level=sec_item.year_level,
                    label=sec_item.label.strip(),
                    name=sec_item.name.strip(),
                    strength=sec_item.strength,
                    is_active=True,
                )
                db.add(sec)
                await db.flush()
                record_reconciliation("sections", "created")
            else:
                update_existing("sections", sec, {
                    "branch_id": int(branch.id),
                    "year_level": sec_item.year_level,
                    "label": sec_item.label.strip(),
                    "strength": sec_item.strength,
                })
            sec_by_name[str(sec.name)] = sec

            sec_prof = (
                await db.execute(
                    select(SectionProfile).where(
                        SectionProfile.institution_id == institution_id,
                        SectionProfile.section_id == int(sec.id),
                    )
                )
            ).scalar_one_or_none()
            if sec_prof is None:
                db.add(
                    SectionProfile(
                        institution_id=institution_id,
                        section_id=int(sec.id),
                        campus_id=int(campus.id),
                        shift_code=sec_item.shift_code.strip().upper(),
                    )
                )
                record_reconciliation("section_profiles", "created")
            else:
                update_existing("section_profiles", sec_prof, {
                    "campus_id": int(campus.id),
                    "shift_code": sec_item.shift_code.strip().upper(),
                })

            for b_item in sec_item.batches:
                existing_batch = (
                    await db.execute(
                        select(SectionBatch).where(
                            SectionBatch.institution_id == institution_id,
                            SectionBatch.section_id == int(sec.id),
                            SectionBatch.batch_name == b_item.batch_name.strip(),
                        )
                    )
                ).scalar_one_or_none()
                if existing_batch is None:
                    db.add(
                        SectionBatch(
                            institution_id=institution_id,
                            section_id=int(sec.id),
                            batch_name=b_item.batch_name.strip(),
                            student_count=b_item.student_count,
                        )
                    )
                    batches_created += 1
                    record_reconciliation("section_batches", "created")
                else:
                    update_existing("section_batches", existing_batch, {
                        "student_count": b_item.student_count,
                    })

        await db.flush()

        # 8. Elective Baskets
        baskets_created = 0
        for eb_item in payload.elective_baskets:
            eb_code = eb_item.code.strip().upper()
            eb = (
                await db.execute(
                    select(ElectiveBasket).where(
                        ElectiveBasket.institution_id == institution_id,
                        ElectiveBasket.academic_year_id == int(ay.id),
                        ElectiveBasket.code == eb_code,
                    )
                )
            ).scalar_one_or_none()
            if eb is None:
                eb = ElectiveBasket(
                    institution_id=institution_id,
                    academic_year_id=int(ay.id),
                    code=eb_code,
                    name=eb_item.name.strip(),
                    year_level=eb_item.year_level,
                    slots_per_week=eb_item.slots_per_week,
                    is_active=True,
                )
                db.add(eb)
                await db.flush()
                baskets_created += 1
                record_reconciliation("elective_baskets", "created")
            else:
                update_existing("elective_baskets", eb, {
                    "name": eb_item.name.strip(),
                    "year_level": eb_item.year_level,
                    "slots_per_week": eb_item.slots_per_week,
                })

            submitted_subject_codes = [str(code).strip().upper() for code in eb_item.subject_codes]
            if len(set(submitted_subject_codes)) != len(submitted_subject_codes):
                reject_bootstrap(
                    "DUPLICATE_BASKET_SUBJECT",
                    "elective_basket_subjects",
                    eb_code,
                    f"ElectiveBasket '{eb_code}' contains a subject more than once.",
                )
            for sub_code in submitted_subject_codes:
                sub_obj = subj_by_code.get(sub_code)
                if sub_obj is None:
                    reject_bootstrap(
                        "UNKNOWN_BASKET_SUBJECT",
                        "elective_basket_subjects",
                        eb_code,
                        f"ElectiveBasket '{eb_code}' references unknown subject_code '{sub_code}'.",
                    )
                existing_ebs = (
                    await db.execute(
                        select(ElectiveBasketSubject).where(
                            ElectiveBasketSubject.institution_id == institution_id,
                            ElectiveBasketSubject.basket_id == int(eb.id),
                            ElectiveBasketSubject.subject_id == int(sub_obj.id),
                        )
                    )
                ).scalar_one_or_none()
                if existing_ebs is None:
                    db.add(
                        ElectiveBasketSubject(
                            institution_id=institution_id,
                            basket_id=int(eb.id),
                            subject_id=int(sub_obj.id),
                        )
                    )
                    record_reconciliation("elective_basket_subjects", "created")
                else:
                    # Links have no mutable payload fields. Existing links are
                    # reported unchanged; omitted links are deliberately retained.
                    record_reconciliation("elective_basket_subjects", "unchanged")

        # 9. SectionSubject Curriculum Mappings
        assignments_created = 0
        for a_item in payload.assignments:
            sec_obj = sec_by_name.get(a_item.section_name.strip())
            if sec_obj is None:
                reject_bootstrap(
                    "UNKNOWN_SECTION",
                    "section_subject_assignments",
                    a_item.section_name.strip(),
                    f"Unknown section_name '{a_item.section_name}' in academic period #{int(ay.id)}.",
                )
            sub_obj = subj_by_code.get(a_item.subject_code.strip().upper())
            if sub_obj is None:
                reject_bootstrap(
                    "UNKNOWN_SUBJECT",
                    "section_subject_assignments",
                    a_item.subject_code.strip().upper(),
                    f"Unknown subject_code '{a_item.subject_code}'.",
                )

            for emp_key, field_name in (
                (a_item.lecture_faculty_emp_id, "lecture_faculty_emp_id"),
                (a_item.tutorial_faculty_emp_id, "tutorial_faculty_emp_id"),
                (a_item.lab_faculty_emp_id, "lab_faculty_emp_id"),
            ):
                if emp_key and emp_key.strip() not in fac_by_emp:
                    reject_bootstrap(
                        "UNKNOWN_FACULTY",
                        "section_subject_assignments",
                        f"{a_item.section_name}/{a_item.subject_code}",
                        f"Assignment references unknown {field_name} '{emp_key}'.",
                    )

            lec_fid = int(fac_by_emp[a_item.lecture_faculty_emp_id.strip()].id) if a_item.lecture_faculty_emp_id else None
            tut_fid = int(fac_by_emp[a_item.tutorial_faculty_emp_id.strip()].id) if a_item.tutorial_faculty_emp_id else None
            lab_fid = int(fac_by_emp[a_item.lab_faculty_emp_id.strip()].id) if a_item.lab_faculty_emp_id else None

            existing_ss = (
                await db.execute(
                    select(SectionSubject).where(
                        SectionSubject.institution_id == institution_id,
                        SectionSubject.section_id == int(sec_obj.id),
                        SectionSubject.subject_id == int(sub_obj.id),
                    )
                )
            ).scalar_one_or_none()
            if existing_ss is None:
                db.add(
                    SectionSubject(
                        institution_id=institution_id,
                        section_id=int(sec_obj.id),
                        subject_id=int(sub_obj.id),
                        lecture_slots_needed=a_item.lecture_slots,
                        tutorial_slots_needed=a_item.tutorial_slots,
                        lab_slots_needed=a_item.lab_slots,
                        lecture_faculty_id=lec_fid,
                        tutorial_faculty_id=tut_fid,
                        lab_lead_faculty_id=lab_fid,
                        lab_consecutive_override=a_item.lab_consecutive_override,
                    )
                )
                assignments_created += 1
                record_reconciliation("section_subject_assignments", "created")
            else:
                update_existing("section_subject_assignments", existing_ss, {
                    "lecture_slots_needed": a_item.lecture_slots,
                    "tutorial_slots_needed": a_item.tutorial_slots,
                    "lab_slots_needed": a_item.lab_slots,
                    "lecture_faculty_id": lec_fid,
                    "tutorial_faculty_id": tut_fid,
                    "lab_lead_faculty_id": lab_fid,
                    "lab_consecutive_override": a_item.lab_consecutive_override,
                })

        await db.commit()
        return {
            "status": "BOOTSTRAPPED",
            "institution_id": institution_id,
            "academic_year_id": int(ay.id),
            "department_id": int(dept.id),
            "branch_id": int(branch.id),
            "campus_id": int(campus.id),
            "building_id": int(bldg.id),
            "counts": {
                "rooms": len(rooms_by_code),
                "faculty": len(fac_by_emp),
                "subjects": len(subj_by_code),
                "sections": len(sec_by_name),
                "batches_created": batches_created,
                "elective_baskets_created": baskets_created,
                "assignments_created": assignments_created,
            },
            "reconciliation": reconciliation,
        }

    @staticmethod
    async def evaluate_readiness(
        db: AsyncSession,
        institution_id: int,
        academic_year_id: Optional[int] = None,
        shift_code: Optional[str] = None,
        institution_wide_calendar: bool = False,
    ) -> InstitutionReadinessReport:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        await _activate_tenant_scope(db, institution_id)
        if institution_wide_calendar:
            academic_year_id, shift_code = await _resolve_calendar_scope(
                db,
                institution_id,
                academic_year_id,
                shift_code,
                resolve_default=False,
            )
        else:
            academic_year_id, shift_code = await _resolve_calendar_scope(
                db, institution_id, academic_year_id, shift_code,
            )
        pc_rows = await _load_scoped_period_configs(db, institution_id, academic_year_id, shift_code)
        ts_rows = await _load_scoped_time_slots(
            db, institution_id, academic_year_id, shift_code,
        )

        slot_dicts: List[Dict[str, Any]] = []
        if pc_rows:
            for row in pc_rows:
                slot_dicts.append({
                    "id": f"{row.day}_{row.period}_{row.shift_id}",
                    "day": str(row.day),
                    "period": int(row.period),
                    "shift_id": str(row.shift_id or "REGULAR"),
                    "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                    "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                    "is_blocked": bool(row.is_blocked),
                    "slot_label": row.slot_label or f"P{row.period}",
                })
        elif ts_rows:
            for row in ts_rows:
                row_shift = str(getattr(row, "shift_code", "") or "").strip().upper()
                if shift_code != "REGULAR" and row_shift != shift_code:
                    continue
                slot_dicts.append({
                    "id": int(row.id),
                    "day": str(row.day),
                    "period": int(row.period) if row.period is not None else None,
                    "shift_id": row_shift or shift_code,
                    "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                    "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                    "is_blocked": bool(row.is_blocked),
                    "slot_label": row.slot_label or "",
                })

        usable_slots = [s for s in slot_dicts if not s.get("is_blocked") and (s.get("period") or 0) > 0]
        configured_days = [str(s["day"]).strip().upper()[:3] for s in slot_dicts]
        operating_days = _ordered_weekdays(configured_days or list(getattr(inst, "working_days", None) or []))
        configured_periods = [int(s["period"]) for s in usable_slots if s.get("period")]
        daily_periods = max(configured_periods, default=int(getattr(inst, "daily_periods", 8) or 8))

        rooms = (
            await db.execute(
                select(Room).where(Room.institution_id == institution_id, Room.is_available.is_(True))
            )
        ).scalars().all()
        faculty = (await db.execute(select(Faculty).where(Faculty.institution_id == institution_id))).scalars().all()
        subjects = (await db.execute(select(Subject).where(Subject.institution_id == institution_id))).scalars().all()
        sections_all = (
            await db.execute(select(Section).where(Section.institution_id == institution_id, Section.is_active.is_(True)))
        ).scalars().all()
        all_section_profile_rows = (
            await db.execute(select(SectionProfile).where(SectionProfile.institution_id == institution_id))
        ).scalars().all()
        section_profiles_all = {
            int(sp.section_id): {"shift_code": str(sp.shift_code or "REGULAR").strip().upper()}
            for sp in all_section_profile_rows
        }
        sections = [
            section for section in sections_all
            if (academic_year_id is None or section.academic_year_id == academic_year_id)
            and section_profiles_all.get(int(section.id), {}).get("shift_code", "REGULAR") == shift_code
        ]
        scoped_section_ids = [int(section.id) for section in sections]
        ss_rows = (
            await db.execute(select(SectionSubject).where(
                SectionSubject.institution_id == institution_id,
                SectionSubject.section_id.in_(scoped_section_ids),
            ))
        ).scalars().all()

        room_profiles = {
            int(rp.room_id): {
                "equipment_tags": list(rp.equipment_tags or []),
                "allowed_shift_codes": (
                    list(rp.allowed_shift_codes) if rp.allowed_shift_codes is not None else None
                ),
            }
            for rp in (
                await db.execute(select(RoomProfile).where(RoomProfile.institution_id == institution_id))
            ).scalars().all()
        }
        section_profiles = {
            section_id: section_profiles_all.get(section_id, {"shift_code": "REGULAR"})
            for section_id in scoped_section_ids
        }
        subject_profiles = {
            int(sp.subject_id): {
                "required_equipment_tags": list(sp.required_equipment_tags or []),
                "lab_batch_required": bool(sp.lab_batch_required),
            }
            for sp in (
                await db.execute(select(SubjectProfile).where(SubjectProfile.institution_id == institution_id))
            ).scalars().all()
        }
        batches_by_sec: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for sb in (
            await db.execute(select(SectionBatch).where(
                SectionBatch.institution_id == institution_id,
                SectionBatch.section_id.in_(scoped_section_ids),
            ))
        ).scalars().all():
            batches_by_sec[int(sb.section_id)].append({"batch_name": sb.batch_name, "student_count": int(sb.student_count)})

        basket_stmt = select(ElectiveBasket).where(ElectiveBasket.institution_id == institution_id)
        if academic_year_id is not None:
            basket_stmt = basket_stmt.where(ElectiveBasket.academic_year_id == academic_year_id)
        eb_rows = (await db.execute(basket_stmt)).scalars().all()
        ebs_rows = (
            await db.execute(select(ElectiveBasketSubject).where(
                ElectiveBasketSubject.institution_id == institution_id,
                ElectiveBasketSubject.basket_id.in_([int(row.id) for row in eb_rows]),
            ))
        ).scalars().all()
        eb_subs: Dict[int, List[int]] = defaultdict(list)
        for link in ebs_rows:
            eb_subs[int(link.basket_id)].append(int(link.subject_id))
        elective_baskets = [
            {
                "id": int(eb.id),
                "code": str(eb.code),
                "year_level": int(eb.year_level),
                "slots_per_week": int(eb.slots_per_week),
                "subject_ids": eb_subs.get(int(eb.id), []),
                "is_active": bool(eb.is_active),
            }
            for eb in eb_rows
        ]

        # Build normalized solver structures for mathematical preflight & clique checks
        fac_name_by_id = {int(f.id): str(f.name) for f in faculty}
        sub_by_id = {int(s.id): s for s in subjects}
        sec_dicts = [
            {"id": int(s.id), "name": str(s.name), "student_count": int(s.strength), "year_level": int(s.year_level)}
            for s in sections
        ]
        room_dicts = [
            {"id": int(r.id), "code": str(r.code), "capacity": int(r.capacity), "room_type": str(r.room_type), "gpu_capable": bool(r.gpu_capable)}
            for r in rooms
        ]
        ss_dicts: List[Dict[str, Any]] = []
        for ss in ss_rows:
            sub = sub_by_id.get(int(ss.subject_id))
            if sub is None:
                continue
            for stype, needed, fid in (
                ("L", int(ss.lecture_slots_needed or 0), ss.lecture_faculty_id),
                ("T", int(ss.tutorial_slots_needed or 0), ss.tutorial_faculty_id),
                ("P", int(ss.lab_slots_needed or 0), ss.lab_lead_faculty_id),
            ):
                if needed <= 0:
                    continue
                ss_dicts.append({
                    "section_id": int(ss.section_id),
                    "subject_id": int(ss.subject_id),
                    "subject_code": str(sub.code),
                    "subject_type": stype,
                    "total_slots_needed": needed,
                    "faculty_name": fac_name_by_id.get(int(fid), "") if fid else "",
                })

        from backend.solver.dynamic_constraint_compiler import TimeGridTopology, preflight_pigeonhole_audit
        from backend.solver.graph_feasibility import TimetableConflictGraph

        blockers: List[str] = []
        warnings: List[str] = []
        master_data_issues: List[Dict[str, Any]] = []

        def _add_issue(code: str, message: str, entity: str, severity: str = "error", target: Optional[str] = None) -> None:
            master_data_issues.append({
                "code": code,
                "message": message,
                "entity": entity,
                "severity": severity,
                "target": target,
            })

        topology = TimeGridTopology.from_time_slots(slot_dicts, working_days=operating_days) if slot_dicts else None
        preflight: Dict[str, Any] = {"feasible": True, "blockers": []}
        graph_audit: Dict[str, Any] = {"is_feasible": True, "max_clique_size": 0, "max_available_slots": len(usable_slots)}

        if topology and sec_dicts and ss_dicts and room_dicts:
            preflight = preflight_pigeonhole_audit(
                sections=sec_dicts,
                section_subjects=ss_dicts,
                rooms=room_dicts,
                time_slots=slot_dicts,
                room_profiles=room_profiles,
                section_profiles=section_profiles,
                subject_profiles=subject_profiles,
                section_batches=batches_by_sec,
            )
            graph_audit = TimetableConflictGraph(
                sections=sec_dicts,
                section_subjects=ss_dicts,
                time_slots=slot_dicts,
                elective_baskets=elective_baskets,
            ).audit_feasibility()

        # Tenant-scoped master data cross-checks
        break_slots = [s for s in slot_dicts if s.get("is_blocked")]
        try:
            await _validate_solver_constraint_definitions(db, institution_id)
        except Exception as exc:
            # A solver run will reject this same tenant configuration. Reflect
            # that fact before the UI reports READY or queues a generation job.
            message = f"Active solver constraint definitions cannot be compiled: {exc}"
            blockers.append(message)
            _add_issue("CONSTRAINT_COMPILER_ERROR", message, "constraints", "error", "/constraints")

        constraint_defs = (
            await db.execute(
                select(ConstraintDefinition).where(ConstraintDefinition.institution_id == institution_id)
            )
        ).scalars().all()
        constraint_rows = (
            await db.execute(
                select(InstitutionConstraintConfig).where(InstitutionConstraintConfig.institution_id == institution_id)
            )
        ).scalars().all()
        # Use the same effective enabled semantics as list_constraints (Stage 6):
        # tenant override row wins when present; otherwise fall back to the
        # tenant's ConstraintDefinition.is_active flag.
        override_by_code = {str(c.constraint_code): c for c in constraint_rows}
        if constraint_defs:
            enabled_constraints = [
                d
                for d in constraint_defs
                if bool(
                    override_by_code[str(d.code)].is_active
                    if str(d.code) in override_by_code
                    else d.is_active
                )
            ]
        else:
            enabled_constraints = [c for c in constraint_rows if c.is_active]
        if not enabled_constraints:
            warnings.append("No institutional constraint policies are currently enabled.")

        # Check D1: TimeGrid & Intervals
        if len(usable_slots) >= 10 and len(operating_days) >= 1:
            if daily_periods > 4 and not break_slots:
                d1_score = 16
                warnings.append("No break or lunch intervals are configured in the daily TimeGrid.")
            else:
                d1_score = 20
        elif usable_slots:
            d1_score = 10
        else:
            d1_score = 0
            blockers.append("No active teaching time slots configured for institution.")

        # Check D2: Rooms, capacity fit & lab venues
        max_sec_strength = max((int(s.strength or 0) for s in sections), default=0)
        theory_caps = [int(r.capacity or 0) for r in rooms if "LAB" not in str(r.room_type).upper()]
        all_caps = [int(r.capacity or 0) for r in rooms]
        lab_rooms = [r for r in rooms if "LAB" in str(r.room_type).upper()]
        max_room_cap = max(theory_caps or all_caps or [0])
        needs_lab_room = any(int(ss.lab_slots_needed or 0) > 0 for ss in ss_rows)

        d2_penalty = 0
        if not rooms:
            d2_score = 0
            blockers.append("No active physical or virtual rooms registered.")
        else:
            if sections and max_room_cap < max_sec_strength:
                d2_penalty += 10
                msg = f"Largest classroom capacity ({max_room_cap}) is smaller than largest section strength ({max_sec_strength})."
                blockers.append(msg)
                _add_issue("ROOMS_INSUFFICIENT_CAPACITY", msg, "rooms", "error")
            if needs_lab_room and not lab_rooms:
                d2_penalty += 8
                msg = "Curriculum requires Practical/Lab slots, but no active LAB venue is registered."
                blockers.append(msg)
                _add_issue("NO_LAB_ROOM_FOR_PRACTICAL", msg, "rooms", "error")
            if sections and not room_profiles:
                warnings.append("Room shift/equipment profiles have not been configured; defaults will be used.")
            d2_score = max(0, 20 - d2_penalty)

        # Check D3: Faculty registry, component assignment & weekly hour quotas
        from app.services.config_package_service import load_faculty_exempt_activity_codes
        from solver.activity_classification import is_self_directed_activity

        faculty_exempt_codes = await load_faculty_exempt_activity_codes(db, institution_id)
        unassigned_components: List[str] = []
        faculty_load: Dict[int, int] = defaultdict(int)
        sec_name_by_id = {int(s.id): str(s.name) for s in sections}
        for ss in ss_rows:
            sub = sub_by_id.get(int(ss.subject_id))
            sec_label = sec_name_by_id.get(int(ss.section_id), f"Section#{ss.section_id}")
            sub_label = str(sub.code) if sub else f"Subject#{ss.subject_id}"
            slot_type_key = str(getattr(sub, "slot_type", "") or "").strip().upper().replace(" ", "_")
            faculty_exempt = sub is not None and (
                is_self_directed_activity(
                    getattr(sub, "slot_type", ""),
                    getattr(sub, "code", ""),
                    getattr(sub, "full_name", ""),
                )
                or slot_type_key in faculty_exempt_codes
            )
            if int(ss.lecture_slots_needed or 0) > 0:
                if ss.lecture_faculty_id:
                    faculty_load[int(ss.lecture_faculty_id)] += int(ss.lecture_slots_needed)
                elif not faculty_exempt:
                    unassigned_components.append(f"{sec_label}/{sub_label} (Lecture)")
            if int(ss.tutorial_slots_needed or 0) > 0:
                if ss.tutorial_faculty_id:
                    faculty_load[int(ss.tutorial_faculty_id)] += int(ss.tutorial_slots_needed)
                elif not faculty_exempt:
                    unassigned_components.append(f"{sec_label}/{sub_label} (Tutorial)")
            if int(ss.lab_slots_needed or 0) > 0:
                if ss.lab_lead_faculty_id:
                    faculty_load[int(ss.lab_lead_faculty_id)] += int(ss.lab_slots_needed)
                elif not faculty_exempt:
                    unassigned_components.append(f"{sec_label}/{sub_label} (Lab)")
                # Note: lab_co_faculty_ids represent supporting/side lab faculty.
                # Per empirical institutional practice (verified against ACSE_TIMETABLE_V7),
                # they are enforced for time-exclusivity (HC-02) during solving, NOT counted
                # at full weight against the primary weekly teaching cap (max_hours_per_week).

        overloaded_faculty: List[str] = []
        for fac in faculty:
            assigned_hrs = faculty_load.get(int(fac.id), 0)
            raw_max_hrs = getattr(fac, "max_hours_per_week", None)
            if raw_max_hrs is None:
                continue
            max_hrs = int(raw_max_hrs)
            if assigned_hrs > max_hrs:
                overloaded_faculty.append(f"{fac.name} ({assigned_hrs}h > {max_hrs}h)")

        if not faculty:
            d3_score = 0
            blockers.append("Faculty registry is empty.")
        else:
            d3_penalty = 0
            if unassigned_components:
                d3_penalty += 5
                sample = ", ".join(unassigned_components[:3])
                msg = f"{len(unassigned_components)} scheduled component(s) have no assigned faculty ({sample})."
                blockers.append(msg)
                _add_issue("MISSING_INSTRUCTOR", msg, "assignments", "error")
            if overloaded_faculty:
                d3_penalty += 5
                msg = f"Faculty weekly hour quota exceeded: {', '.join(overloaded_faculty[:3])}."
                blockers.append(msg)
                _add_issue("OVER_QUOTA", msg, "faculty", "error")
            d3_score = max(0, 15 - d3_penalty)

        # Check D4: Curriculum coverage, CBCS baskets, lab batches
        sec_ids_with_demands = {
            int(ss.section_id)
            for ss in ss_rows
            if (int(ss.lecture_slots_needed or 0) + int(ss.tutorial_slots_needed or 0) + int(ss.lab_slots_needed or 0)) > 0
        }
        empty_sections = [str(s.name) for s in sections if int(s.id) not in sec_ids_with_demands]
        basket_coverage_issues = _elective_basket_coverage_issues(elective_baskets)
        max_lab_cap = max([int(r.capacity or 0) for r in lab_rooms], default=0)
        lab_batch_issues = _lab_batch_coverage_issues(
            sections=sections,
            section_subject_rows=ss_rows,
            subject_profiles=subject_profiles,
            batches_by_section=batches_by_sec,
            subject_codes={int(subject.id): str(subject.code) for subject in subjects},
            max_lab_capacity=max_lab_cap,
        )

        if not (len(sections) >= 1 and len(subjects) >= 1 and len(ss_dicts) >= 1):
            d4_score = 10 if (sections or subjects) else 0
            if not ss_dicts:
                blockers.append("Section-subject curriculum demands are empty.")
        else:
            d4_penalty = 0
            if empty_sections:
                d4_penalty += 10
                msg = f"Sections have zero assigned curriculum demands: {', '.join(empty_sections[:4])}."
                blockers.append(msg)
                _add_issue("EMPTY_CURRICULUM", msg, "sections", "error")
            if basket_coverage_issues:
                d4_penalty += 5
                for issue in basket_coverage_issues:
                    blockers.append(issue["message"])
                    _add_issue(issue["code"], issue["message"], issue["entity"], "error", "/institutional-config?tab=baskets")
            if lab_batch_issues:
                d4_penalty += 5
                for issue in lab_batch_issues:
                    blockers.append(issue["message"])
                    _add_issue(issue["code"], issue["message"], issue["entity"], "error", "/institutional-config?tab=batches")
            d4_score = max(0, 25 - d4_penalty)

        preflight_ok = bool(preflight.get("feasible", True))
        graph_ok = bool(graph_audit.get("is_feasible", True))
        if not preflight_ok:
            blockers.extend(
                str(b.get("message") or b) for b in (preflight.get("blockers") or [])
            )
        if not graph_ok:
            blockers.append(str(graph_audit.get("explanation") or "Graph clique exceeds usable weekly slots."))
        d5_score = 20 if (preflight_ok and graph_ok and ss_dicts and usable_slots) else 0

        dimensions = [
            ReadinessDimension(key="timegrid", label="TimeGrid & Intervals", score=d1_score, max_score=20, status="PASS" if d1_score == 20 else ("WARN" if d1_score >= 16 else "INCOMPLETE"), detail=f"{len(usable_slots)} usable slots ({len(break_slots)} breaks) across {operating_days}"),
            ReadinessDimension(key="infrastructure", label="Rooms & Hardware Profiles", score=d2_score, max_score=20, status="PASS" if d2_score == 20 else "INCOMPLETE", detail=f"{len(rooms)} active rooms, {len(room_profiles)} profiles"),
            ReadinessDimension(key="faculty", label="Faculty Registry & Caps", score=d3_score, max_score=15, status="PASS" if d3_score == 15 else "INCOMPLETE", detail=f"{len(faculty)} faculty members ({len(unassigned_components)} unassigned components)"),
            ReadinessDimension(key="curriculum", label="Curriculum & CBCS Baskets", score=d4_score, max_score=25, status="PASS" if d4_score == 25 else "INCOMPLETE", detail=f"{len(sections)} sections, {len(ss_dicts)} components, {len(elective_baskets)} baskets"),
            ReadinessDimension(key="feasibility", label="Mathematical Pre-Flight & Clique Gate", score=d5_score, max_score=20, status="PASS" if d5_score == 20 else "BLOCKED", detail=f"omega(G)={graph_audit.get('max_clique_size', 0)}/{graph_audit.get('max_available_slots', len(usable_slots))}"),
        ]
        total_score = sum(d.score for d in dimensions)

        if not preflight_ok or not graph_ok:
            gate_status = "BLOCKED_UNSAT"
        elif total_score >= 80 and not blockers:
            gate_status = "READY"
        else:
            gate_status = "NEEDS_CONFIGURATION"

        return InstitutionReadinessReport(
            institution_id=institution_id,
            institution_name=str(inst.name),
            short_name=str(inst.short_name),
            academic_year_id=academic_year_id,
            shift_code=shift_code,
            readiness_score=total_score,
            gate_status=gate_status,
            operating_days=operating_days,
            daily_periods=daily_periods,
            usable_weekly_slots=len(usable_slots),
            counts={
                "rooms": len(rooms),
                "faculty": len(faculty),
                "subjects": len(subjects),
                "sections": len(sections),
                "curriculum_components": len(ss_dicts),
                "elective_baskets": len(elective_baskets),
                "break_slots": len(break_slots),
                "constraints_enabled": len(enabled_constraints),
                "constraint_overrides_saved": len(constraint_rows),
            },
            dimensions=dimensions,
            preflight_diagnostics=preflight,
            graph_audit=graph_audit,
            blockers=blockers,
            warnings=warnings,
            master_data_issues_count=len(master_data_issues),
            master_data_issues=master_data_issues,
        )

    @staticmethod
    async def evaluate_active_section_shifts(
        db: AsyncSession,
        institution_id: int,
        academic_year_id: Optional[int] = None,
        institution_wide_calendar: bool = False,
    ) -> InstitutionReadinessReport:
        """Evaluate every shift used by active sections in one tenant/year and aggregate fail-closed."""
        await _activate_tenant_scope(db, institution_id)
        if institution_wide_calendar:
            resolved_year_id, _ = await _resolve_calendar_scope(
                db,
                institution_id,
                academic_year_id,
                None,
                resolve_default=False,
            )
        else:
            resolved_year_id, _ = await _resolve_calendar_scope(
                db, institution_id, academic_year_id, None,
            )
        section_stmt = select(Section).where(
            Section.institution_id == institution_id,
            Section.is_active.is_(True),
        )
        if resolved_year_id is not None:
            section_stmt = section_stmt.where(Section.academic_year_id == resolved_year_id)
        elif not institution_wide_calendar:
            section_stmt = section_stmt.where(Section.academic_year_id.is_(None))
        sections = (await db.execute(section_stmt)).scalars().all()
        section_ids = [int(section.id) for section in sections]
        profile_rows = []
        if section_ids:
            profile_rows = (await db.execute(
                select(SectionProfile).where(
                    SectionProfile.institution_id == institution_id,
                    SectionProfile.section_id.in_(section_ids),
                )
            )).scalars().all()
        profiles = {int(row.section_id): row for row in profile_rows}
        # Resolve unprofiled sections against actual configured CalendarShift rows:
        # - 1 active shift -> unambiguous single-shift institution default
        # - >1 active shifts -> never silently guess "REGULAR"; block unprofiled sections
        # - 0 active shifts -> legacy "REGULAR" check reports missing timegrid
        from app.models.campus import CalendarShift
        shift_stmt = select(CalendarShift).where(
            CalendarShift.institution_id == institution_id,
            CalendarShift.is_active.is_(True),
        )
        if resolved_year_id is not None and not institution_wide_calendar:
            shift_stmt = shift_stmt.where(
                (CalendarShift.academic_year_id == resolved_year_id)
                | (CalendarShift.academic_year_id.is_(None))
            )
        active_shifts = (await db.execute(shift_stmt)).scalars().all()
        active_shift_codes = sorted({str(s.code).strip().upper() for s in active_shifts if str(s.code).strip()})

        unprofiled_section_ids = [sid for sid in section_ids if sid not in profiles or not getattr(profiles[sid], "shift_code", None)]
        if unprofiled_section_ids and len(active_shift_codes) > 1:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SECTION_SHIFT_PROFILE_REQUIRED",
                    "message": "Multi-shift institution requires explicit SectionProfile shift assignments for all active sections.",
                    "institution_id": institution_id,
                    "academic_year_id": resolved_year_id,
                    "unprofiled_section_ids": unprofiled_section_ids[:20],
                    "available_shift_codes": active_shift_codes,
                },
            )
        fallback_shift = active_shift_codes[0] if len(active_shift_codes) == 1 else "REGULAR"
        shift_codes = sorted({
            str(getattr(profiles.get(section_id), "shift_code", None) or fallback_shift).strip().upper()
            for section_id in section_ids
        }) or [fallback_shift]

        reports = []
        for shift_code in shift_codes:
            try:
                reports.append(await InstitutionService.evaluate_readiness(
                    db,
                    institution_id,
                    academic_year_id=resolved_year_id,
                    shift_code=shift_code,
                    institution_wide_calendar=institution_wide_calendar,
                ))
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(status_code=503, detail={
                    "code": "INSTITUTION_READINESS_UNAVAILABLE",
                    "message": "Readiness could not be verified for every active-section shift.",
                    "institution_id": institution_id,
                    "academic_year_id": resolved_year_id,
                    "shift_code": shift_code,
                }) from exc
        summary_by_shift: Dict[str, Dict[str, Any]] = {
            str(report.shift_code or "REGULAR").strip().upper(): {
                "shift_code": str(report.shift_code or "REGULAR").strip().upper(),
                "gate_status": str(report.gate_status or "UNKNOWN").upper(),
                "readiness_score": int(report.readiness_score),
                "usable_weekly_slots": int(report.usable_weekly_slots),
                "blockers": list(report.blockers or []),
                "warnings": list(report.warnings or []),
            }
            for report in reports
        }
        ordered_summaries = [summary_by_shift[code] for code in shift_codes]
        blockers = [
            f"[{shift}] {message}"
            for shift, summary in summary_by_shift.items()
            for message in summary["blockers"]
        ]
        warnings = [
            f"[{shift}] {message}"
            for shift, summary in summary_by_shift.items()
            for message in summary["warnings"]
        ]
        if any(row["gate_status"] == "BLOCKED_UNSAT" for row in ordered_summaries):
            gate_status = "BLOCKED_UNSAT"
        elif any(row["gate_status"] != "READY" for row in ordered_summaries):
            gate_status = "NEEDS_CONFIGURATION"
        else:
            gate_status = "READY"

        base = reports[0]
        dimension_keys = {dimension.key for report in reports for dimension in report.dimensions}
        aggregate_dimensions = []
        for key in sorted(dimension_keys):
            values = [
                dimension
                for report in reports
                for dimension in report.dimensions
                if dimension.key == key
            ]
            template = values[0]
            minimum_score = min(dimension.score for dimension in values)
            status = (
                "PASS" if minimum_score >= template.max_score
                else "BLOCKED" if any(dimension.status == "BLOCKED" for dimension in values)
                else "INCOMPLETE"
            )
            aggregate_dimensions.append(ReadinessDimension(
                key=key,
                label=template.label,
                score=minimum_score,
                max_score=template.max_score,
                status=status,
                detail=f"Lowest score across {len(reports)} active-section shift(s).",
            ))
        return InstitutionReadinessReport.model_validate({
            **base.model_dump(),
            "academic_year_id": resolved_year_id,
            "shift_code": None,
            "aggregate_active_shifts": True,
            "shift_codes": shift_codes,
            "readiness_by_shift": ordered_summaries,
            "readiness_score": min(row["readiness_score"] for row in ordered_summaries),
            "dimensions": aggregate_dimensions,
            "gate_status": gate_status,
            "blockers": blockers,
            "warnings": warnings,
        })

    @staticmethod
    async def generate_schedule_certificate(
        db: AsyncSession,
        institution_id: int,
        version_id: int,
        academic_year_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> ScheduleCertificateResponse:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        await _activate_tenant_scope(db, institution_id)

        version = (
            await db.execute(
                select(TimetableVersion).where(
                    TimetableVersion.institution_id == institution_id,
                    TimetableVersion.id == version_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")
        version_academic_year_id = int(version.academic_year_id)
        if academic_year_id is not None and academic_year_id != version_academic_year_id:
            raise HTTPException(status_code=422, detail="Certificate academic period must match the selected timetable version.")
        calendar_snapshot = getattr(version, "period_config_snapshot", None)
        snapshot_shift: Optional[str] = None
        snapshot_calendars: Dict[str, Dict[str, Any]] = {}
        if isinstance(calendar_snapshot, dict) and (
            "snapshot_sha256" in calendar_snapshot or calendar_snapshot.get("schema_version") in {1, 2}
        ):
            from app.services.wizard_generation_provenance import verify_period_config_snapshot

            if not verify_period_config_snapshot(calendar_snapshot):
                raise HTTPException(status_code=409, detail="Certificate calendar snapshot is missing or has an invalid digest.")
            if calendar_snapshot.get("schema_version", 1) not in {1, 2}:
                raise HTTPException(status_code=409, detail="Certificate calendar snapshot uses an unsupported schema version.")
            try:
                snapshot_institution_id = int(calendar_snapshot.get("institution_id") or 0)
                snapshot_year_id = int(calendar_snapshot.get("academic_year_id") or 0)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(status_code=409, detail="Certificate calendar snapshot has an invalid institution or academic period.") from exc
            if snapshot_institution_id != int(institution_id):
                raise HTTPException(status_code=409, detail="Certificate calendar snapshot belongs to a different institution.")
            if snapshot_year_id != version_academic_year_id:
                raise HTTPException(status_code=409, detail="Certificate calendar snapshot does not match the timetable version's academic period.")
            if calendar_snapshot.get("schema_version") == 2:
                raw_calendars = calendar_snapshot.get("shift_calendars")
                if not isinstance(raw_calendars, dict) or not raw_calendars:
                    raise HTTPException(status_code=409, detail="Certificate multi-shift snapshot has no shift calendars.")
                for raw_code, calendar in raw_calendars.items():
                    code = str(raw_code or "").strip().upper()
                    if not code or code != raw_code or code in snapshot_calendars or not isinstance(calendar, dict):
                        raise HTTPException(status_code=409, detail="Certificate multi-shift snapshot has invalid shift mappings.")
                    snapshot_calendars[code] = calendar
                if shift_code is not None and str(shift_code).strip().upper() not in snapshot_calendars:
                    raise HTTPException(status_code=422, detail="Certificate shift is not present in the version's saved calendar snapshot.")
            else:
                snapshot_shift = str(calendar_snapshot.get("shift_code") or "").strip().upper()
                if not snapshot_shift:
                    raise HTTPException(status_code=409, detail="Certificate calendar snapshot has no shift code.")
                if shift_code is not None and str(shift_code).strip().upper() != snapshot_shift:
                    raise HTTPException(status_code=422, detail="Certificate shift must match the timetable version's saved calendar snapshot.")
        academic_year_id, requested_shift = await _resolve_calendar_scope(
            db, institution_id, version_academic_year_id, snapshot_shift or shift_code,
        )

        entries = (
            await db.execute(
                select(TimetableEntry).where(
                    TimetableEntry.institution_id == institution_id,
                    TimetableEntry.timetable_version_id == version_id,
                )
            )
        ).scalars().all()

        secs = {
            int(s.id): s
            for s in (await db.execute(select(Section).where(Section.institution_id == institution_id))).scalars().all()
        }
        subs = {
            int(s.id): s
            for s in (await db.execute(select(Subject).where(Subject.institution_id == institution_id))).scalars().all()
        }
        rms = {
            int(r.id): r
            for r in (await db.execute(select(Room).where(Room.institution_id == institution_id))).scalars().all()
        }
        time_slot_stmt = select(TimeSlot).where(
            TimeSlot.institution_id == institution_id,
            (TimeSlot.academic_year_id == version_academic_year_id)
            | TimeSlot.academic_year_id.is_(None),
        )
        if snapshot_shift:
            time_slot_stmt = select(TimeSlot).where(
                TimeSlot.institution_id == institution_id,
                TimeSlot.academic_year_id == version_academic_year_id,
                TimeSlot.shift_code == snapshot_shift,
            )
        elif snapshot_calendars:
            time_slot_stmt = select(TimeSlot).where(
                TimeSlot.institution_id == institution_id,
                TimeSlot.academic_year_id == version_academic_year_id,
                TimeSlot.shift_code.in_(sorted(snapshot_calendars)),
            )
        ts_map = {
            int(t.id): t
            for t in (await db.execute(time_slot_stmt)).scalars().all()
        }
        facs = {
            int(f.id): f
            for f in (await db.execute(select(Faculty).where(Faculty.institution_id == institution_id))).scalars().all()
        }

        entry_section_ids = sorted({int(entry.section_id) for entry in entries})
        version_sections = {
            int(section.id): section
            for section in (await db.execute(select(Section).where(
                Section.institution_id == institution_id,
                Section.id.in_(entry_section_ids),
            ))).scalars().all()
        }
        entry_shift_by_id: Dict[int, str] = {}
        for entry in entries:
            section = version_sections.get(int(entry.section_id))
            if section is None or section.academic_year_id is None or int(section.academic_year_id) != version_academic_year_id:
                raise HTTPException(status_code=409, detail="Certificate entry references a section outside the timetable version's academic period.")
            slot = ts_map.get(int(entry.time_slot_id))
            if slot is None:
                raise HTTPException(status_code=409, detail=f"Certificate entry {entry.id} references a time slot outside the version's academic calendar scope.")
            if slot.academic_year_id not in (None, version_academic_year_id):
                raise HTTPException(status_code=409, detail=f"Certificate entry {entry.id} references a time slot from a different academic period.")
            entry_shift_by_id[int(entry.id)] = str(slot.shift_code or "REGULAR").strip().upper()
        used_shifts = sorted(set(entry_shift_by_id.values()))
        if shift_code is not None and any(code != requested_shift for code in used_shifts):
            raise HTTPException(status_code=422, detail="Requested shift does not cover every section in this timetable version.")
        if not used_shifts:
            used_shifts = [requested_shift]

        calendars_by_shift: Dict[str, List[Dict[str, Any]]] = {}
        period_rows_by_shift: Dict[str, Dict[Tuple[str, int], Any]] = {}
        if snapshot_shift or snapshot_calendars:
            if snapshot_shift:
                if not isinstance(calendar_snapshot, dict):
                    raise HTTPException(status_code=409, detail="Certificate calendar snapshot is unavailable for its saved shift.")
                calendars_to_validate = {
                    snapshot_shift: {
                        "teaching_slots": calendar_snapshot.get("teaching_slots"),
                        "blocked_intervals": calendar_snapshot.get("blocked_intervals"),
                    }
                }
            else:
                calendars_to_validate = snapshot_calendars
            for calendar_shift, shift_calendar in calendars_to_validate.items():
                teaching_slots = shift_calendar.get("teaching_slots")
                blocked_intervals = shift_calendar.get("blocked_intervals")
                if not isinstance(teaching_slots, list) or not teaching_slots or not isinstance(blocked_intervals, list):
                    raise HTTPException(status_code=409, detail=f"Certificate calendar snapshot is incomplete for shift {calendar_shift}.")
                snapshot_rows = [*teaching_slots, *blocked_intervals]
                if any(
                    not isinstance(row, dict)
                    or str(row.get("shift_id") or "").strip().upper() != calendar_shift
                    or str(row.get("day") or "").strip().upper()[:3] not in _WEEKDAY_ORDER
                    or row.get("start_time") is None
                    or row.get("end_time") is None
                    for row in snapshot_rows
                ):
                    raise HTTPException(status_code=409, detail=f"Certificate calendar snapshot contains an invalid row for shift {calendar_shift}.")
                try:
                    for row in snapshot_rows:
                        if _parse_hhmm(str(row["end_time"])) <= _parse_hhmm(str(row["start_time"])):
                            raise ValueError("non-increasing interval")
                except (TypeError, ValueError, OverflowError) as exc:
                    raise HTTPException(status_code=409, detail=f"Certificate calendar snapshot contains an invalid clock interval for shift {calendar_shift}.") from exc
                snapshot_coordinates: set[Tuple[str, int]] = set()
                for row in teaching_slots:
                    period = row.get("period") if isinstance(row, dict) else None
                    if type(period) is not int or period < 1:
                        raise HTTPException(status_code=409, detail=f"Certificate calendar snapshot contains an invalid teaching period for shift {calendar_shift}.")
                    coord = (str(row.get("day") or "").strip().upper()[:3], period)
                    if coord in snapshot_coordinates:
                        raise HTTPException(status_code=409, detail=f"Certificate calendar snapshot contains duplicate teaching coordinates for shift {calendar_shift}.")
                    snapshot_coordinates.add(coord)
                calendars_by_shift[calendar_shift] = [
                    {
                        "day": str(row.get("day") or "").strip().upper()[:3],
                        "period": int(row["period"]) if row.get("period") is not None else None,
                        "is_blocked": bool(row.get("is_blocked", row.get("period") is None)),
                        "slot_label": row.get("slot_name") or row.get("slot_label") or "",
                        "start_time": str(row.get("start_time") or "")[:5] or None,
                        "end_time": str(row.get("end_time") or "")[:5] or None,
                    }
                    for row in snapshot_rows
                ]
                period_rows_by_shift[calendar_shift] = {
                    (str(row.get("day") or "").strip().upper()[:3], int(row["period"])): row
                    for row in teaching_slots
                    if row.get("period") is not None
                }
                if len(period_rows_by_shift[calendar_shift]) != len(teaching_slots):
                    raise HTTPException(status_code=409, detail=f"Certificate calendar snapshot contains duplicate teaching coordinates for shift {calendar_shift}.")

            mapped_entry_shifts = set(entry_shift_by_id.values())
            snapshot_shift_set = set(calendars_to_validate)
            if mapped_entry_shifts != snapshot_shift_set:
                raise HTTPException(
                    status_code=409,
                    detail="Certificate entries and saved shift calendars do not have matching shift mappings.",
                )
            if set(used_shifts) - snapshot_shift_set:
                raise HTTPException(status_code=409, detail="Certificate entries reference shifts outside their saved calendar snapshot.")
            if not used_shifts:
                used_shifts = sorted(snapshot_shift_set)
            if snapshot_shift:
                used_shifts = [snapshot_shift]
        else:
            for current_shift in used_shifts:
                scoped_rows = await _load_scoped_period_configs(
                    db, institution_id, version_academic_year_id, current_shift,
                )
                if scoped_rows:
                    period_rows_by_shift[current_shift] = {
                        (str(row.day).strip().upper()[:3], int(row.period)): row
                        for row in scoped_rows
                    }
                    calendars_by_shift[current_shift] = [
                        {
                            "day": str(row.day).strip().upper()[:3],
                            "period": int(row.period),
                            "is_blocked": bool(row.is_blocked),
                            "slot_label": row.slot_label or f"P{row.period}",
                            "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                            "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                        }
                        for row in scoped_rows
                    ]
                elif current_shift == "REGULAR" and ts_map:
                    # Overlay year-scoped slots over tenant-wide default (academic_year_id IS NULL)
                    # slots for this shift so duplicate logical coordinates do not crash ConflictChecker.
                    overlay_by_coord: Dict[Tuple[str, Optional[int]], Any] = {}
                    for row in sorted(
                        ts_map.values(),
                        key=lambda r: (
                            0 if getattr(r, "academic_year_id", None) is None else 1,
                            int(getattr(r, "id", 0) or 0),
                        ),
                    ):
                        row_shift = str(getattr(row, "shift_code", None) or "REGULAR").strip().upper()
                        if row_shift != current_shift:
                            continue
                        row_ay = getattr(row, "academic_year_id", None)
                        if version_academic_year_id is not None and row_ay not in (None, version_academic_year_id):
                            continue
                        day_norm = str(row.day).strip().upper()[:3]
                        period_norm = int(row.period) if row.period is not None else None
                        overlay_by_coord[(day_norm, period_norm)] = row
                    calendars_by_shift[current_shift] = [
                        {
                            "day": day_norm,
                            "period": period_norm,
                            "is_blocked": bool(row.is_blocked),
                            "slot_label": row.slot_label or "",
                            "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                            "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                        }
                        for (day_norm, period_norm), row in overlay_by_coord.items()
                    ]
                    period_rows_by_shift[current_shift] = {}
                else:
                    raise HTTPException(
                        status_code=409,
                        detail=f"No persisted calendar can be resolved for academic period #{version_academic_year_id}, shift {current_shift}.",
                    )

        raw_operating_days = [
            str(row["day"]) for calendar in calendars_by_shift.values() for row in calendar
        ] or list(getattr(inst, "working_days", None) or [])
        if not raw_operating_days:
            raise HTTPException(
                status_code=409,
                detail="Cannot issue certificate: no operating days are configured for this institution or calendar snapshot.",
            )
        operating_days = _ordered_weekdays(raw_operating_days)
        period_numbers = [
            int(row["period"]) for calendar in calendars_by_shift.values() for row in calendar
            if row.get("period") is not None and int(row["period"]) > 0
        ]
        if period_numbers:
            max_period = max(period_numbers)
        elif getattr(inst, "daily_periods", None):
            max_period = int(inst.daily_periods)
        else:
            raise HTTPException(
                status_code=409,
                detail="Cannot issue certificate: no teaching period count is configured for this institution or calendar snapshot.",
            )

        canonical_entries: List[Dict[str, Any]] = []
        for entry in entries:
            sec = secs.get(int(entry.section_id))
            sub = subs.get(int(entry.subject_id))
            room = rms.get(int(entry.room_id)) if entry.room_id else None
            ts = ts_map.get(int(entry.time_slot_id))
            if ts is None:
                raise HTTPException(status_code=409, detail="Certificate entry references a missing legacy time-slot row.")
            entry_shift = entry_shift_by_id[int(entry.id)]
            day_key = str(ts.day).strip().upper()[:3]
            raw_period = getattr(ts, "period", None)
            if raw_period is None or int(raw_period) <= 0 or bool(getattr(ts, "is_blocked", False)):
                raise HTTPException(status_code=409, detail="Certificate entry resolves to a blocked or unnumbered legacy time slot.")
            period_key = int(raw_period)
            configured_period_row = period_rows_by_shift[entry_shift].get((day_key, period_key))
            if period_rows_by_shift[entry_shift]:
                if isinstance(configured_period_row, dict):
                    snapshot_is_blocked = bool(configured_period_row.get("is_blocked", False))
                    snapshot_start = configured_period_row.get("start_time")
                    snapshot_end = configured_period_row.get("end_time")
                else:
                    snapshot_is_blocked = bool(configured_period_row.is_blocked) if configured_period_row is not None else False
                    snapshot_start = configured_period_row.start_time if configured_period_row is not None else None
                    snapshot_end = configured_period_row.end_time if configured_period_row is not None else None
                if configured_period_row is None or snapshot_is_blocked:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Certificate entry {entry.id} is outside the saved {entry_shift} calendar for academic period #{version_academic_year_id}.",
                    )
                legacy_start = ts.start_time.strftime("%H:%M") if ts.start_time else None
                legacy_end = ts.end_time.strftime("%H:%M") if ts.end_time else None
                calendar_start = snapshot_start.strftime("%H:%M") if snapshot_start is not None and hasattr(snapshot_start, "strftime") else str(snapshot_start or "")[:5] or None
                calendar_end = snapshot_end.strftime("%H:%M") if snapshot_end is not None and hasattr(snapshot_end, "strftime") else str(snapshot_end or "")[:5] or None
                if legacy_start != calendar_start or legacy_end != calendar_end:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Certificate entry {entry.id} time bounds do not match its saved {entry_shift} calendar coordinate.",
                    )
            else:
                legacy_coords = {
                    (str(row["day"]).strip().upper()[:3], int(row["period"]))
                    for row in calendars_by_shift[entry_shift]
                    if row.get("period") is not None and int(row["period"]) > 0 and not row.get("is_blocked")
                }
                if (day_key, period_key) not in legacy_coords:
                    raise HTTPException(status_code=409, detail=f"Certificate entry {entry.id} is outside the legacy REGULAR calendar.")
            fac_ids = list(getattr(entry, "faculty_ids", None) or [])
            fac_names = [str(facs[int(fid)].name) for fid in fac_ids if int(fid) in facs]
            canonical_entries.append({
                "section": str(sec.name) if sec else str(entry.section_id),
                "section_id": int(entry.section_id),
                "shift_code": entry_shift,
                "section_strength": int(sec.strength) if sec is not None and sec.strength is not None else None,
                "day": day_key,
                "period": period_key,
                "span_periods": int(getattr(entry, "span_periods", 1) or 1),
                "subject": str(sub.code) if sub else str(entry.subject_id),
                "subject_id": int(entry.subject_id) if entry.subject_id else None,
                "subject_type": str(getattr(entry, "entry_type", "L") or "L"),
                "room": str(room.code) if room else "",
                "room_type": str(room.room_type) if room is not None and room.room_type else None,
                "room_capacity": int(room.capacity) if room is not None and room.capacity is not None else None,
                "faculty_list": fac_names,
                "faculty": ", ".join(fac_names),
                "clock_start_minutes": ts.start_time.hour * 60 + ts.start_time.minute if ts.start_time else None,
                "clock_end_minutes": ts.end_time.hour * 60 + ts.end_time.minute if ts.end_time else None,
            })

        canonical_entries.sort(key=lambda r: (r["section"], r["day"], r["period"], r["subject"], r["room"]))

        sub_profs_map = {
            int(sp.subject_id): {
                "required_equipment_tags": list(sp.required_equipment_tags or []),
                "lab_batch_required": bool(sp.lab_batch_required),
            }
            for sp in (
                await db.execute(select(SubjectProfile).where(SubjectProfile.institution_id == institution_id))
            ).scalars().all()
        }
        sec_batches_map: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for sb in (
            await db.execute(select(SectionBatch).where(SectionBatch.institution_id == institution_id))
        ).scalars().all():
            sec_batches_map[int(sb.section_id)].append({"batch_name": sb.batch_name, "student_count": int(sb.student_count)})

        from backend.solver.conflict_checker import ConflictChecker

        reports = []
        for current_shift in used_shifts:
            shift_days = sorted({str(row["day"]) for row in calendars_by_shift[current_shift]})
            shift_max_period = max(
                [int(row["period"]) for row in calendars_by_shift[current_shift]
                 if row.get("period") is not None and int(row["period"]) > 0]
                or [1]
            )
            checker = ConflictChecker(
                operating_days=shift_days,
                max_period=shift_max_period,
                time_slots=calendars_by_shift[current_shift],
                allow_dynamic_calendar=True,
            )
            reports.append(checker.detect(
                [row for row in canonical_entries if row["shift_code"] == current_shift],
                context={"subject_profiles": sub_profs_map, "section_batches": sec_batches_map},
            ))

        cross_shift_room_clashes = 0
        cross_shift_faculty_clashes = 0
        for index, left in enumerate(canonical_entries):
            for right in canonical_entries[index + 1:]:
                if left["shift_code"] == right["shift_code"] or left["day"] != right["day"]:
                    continue
                left_start, left_end = left.get("clock_start_minutes"), left.get("clock_end_minutes")
                right_start, right_end = right.get("clock_start_minutes"), right.get("clock_end_minutes")
                if any(value is None for value in (left_start, left_end, right_start, right_end)):
                    continue
                assert left_start is not None and left_end is not None and right_start is not None and right_end is not None
                if max(left_start, right_start) >= min(left_end, right_end):
                    continue
                if left.get("room") and left["room"] == right.get("room"):
                    cross_shift_room_clashes += 1
                if set(left.get("faculty_list") or []).intersection(right.get("faculty_list") or []):
                    cross_shift_faculty_clashes += 1

        hard_violations = (
            sum(int(report.total_hard_violations) for report in reports)
            + cross_shift_room_clashes
            + cross_shift_faculty_clashes
        )
        is_report_valid = all(bool(report.is_valid) for report in reports)
        conflict_breakdown = {
            "room_clashes": sum(int(report.physical_room_clashes) for report in reports),
            "faculty_clashes": sum(int(report.faculty_clashes) for report in reports),
            "section_clashes": sum(int(report.student_clashes) for report in reports),
            "span_clashes": sum(int(getattr(report, "span_clashes", 0)) for report in reports),
            "cross_shift_room_clashes": cross_shift_room_clashes,
            "cross_shift_faculty_clashes": cross_shift_faculty_clashes,
        }

        digest_payload = {
            "institution_id": institution_id,
            "short_name": str(inst.short_name),
            "version_id": int(version.id),
            "version_label": str(getattr(version, "version_label", None) or f"V{version.id}"),
            "academic_year_id": version_academic_year_id,
            "shift_codes": used_shifts,
            "operating_days": operating_days,
            "max_period": max_period,
            "calendar_by_shift": calendars_by_shift,
            "hard_violations": hard_violations,
            "entries": canonical_entries,
        }
        cert_sha = hashlib.sha256(
            json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        return ScheduleCertificateResponse(
            institution_id=institution_id,
            institution_name=str(inst.name),
            short_name=str(inst.short_name),
            version_id=int(version.id),
            academic_year_id=version_academic_year_id,
            shift_codes=used_shifts,
            version_label=str(getattr(version, "version_label", None) or f"V{version.id}"),
            publication_status=("PUBLISHED" if bool(getattr(version, "is_current", False)) else "DRAFT"),
            entries_count=len(canonical_entries),
            operating_days=operating_days,
            max_period=max_period,
            hard_violations=hard_violations,
            soft_violations=sum(int(getattr(report, "soft_violations", 0) or 0) for report in reports),
            is_verified_conflict_free=bool(is_report_valid and hard_violations == 0 and len(canonical_entries) > 0),
            conflict_breakdown=conflict_breakdown,
            certificate_sha256=cert_sha,
            verified_at=datetime.now(timezone.utc),
        )

    @staticmethod
    async def rollback_config_from_version(
        db: AsyncSession,
        institution_id: int,
        version_id: int,
    ) -> Dict[str, Any]:
        """Restore active institution constraint flags from a version's saved constraint_config_snapshot."""
        version = (
            await db.execute(
                select(TimetableVersion).where(
                    TimetableVersion.id == version_id,
                    TimetableVersion.institution_id == institution_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found")

        snap = version.constraint_config_snapshot
        if not isinstance(snap, dict) or not isinstance(snap.get("active_rule_codes"), list):
            raise HTTPException(
                status_code=409,
                detail="SNAPSHOT_MISSING: Target version has no restorable active_rule_codes constraint snapshot.",
            )

        target_active = {str(code).strip() for code in snap["active_rule_codes"] if str(code).strip()}
        rows = (
            await db.execute(
                select(InstitutionConstraintConfig).where(
                    InstitutionConstraintConfig.institution_id == institution_id
                )
            )
        ).scalars().all()
        updated = 0
        for row in rows:
            desired = row.constraint_code in target_active
            if bool(row.is_active) != desired:
                row.is_active = desired
                updated += 1
        await db.commit()
        return {
            "institution_id": institution_id,
            "version_id": version_id,
            "restored_active_rule_count": len(target_active),
            "constraints_updated": updated,
            "status": "ROLLED_BACK",
        }
