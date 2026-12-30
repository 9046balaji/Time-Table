"""Atomic, revision-checked availability changes and reversible response records."""
from sqlalchemy import select
from fastapi import HTTPException
from app.core.tenant_context import current_institution_id
from app.models.room import Room
from app.models.section import Section
from app.models.combined_cohort import CombinedCohort
from app.schemas.institutional_configure import BulkMasterStateRequest
from app.services.master_data_revision import normalized
from app.services.configure_service import ConfigureService


async def bulk_master_state(db, payload: BulkMasterStateRequest):
    model, field = {
        "rooms": (Room, "is_available"),
        "sections": (Section, "is_active"),
        "combined_cohorts": (CombinedCohort, "is_active"),
    }[payload.entity_type]
    by_id = {change.id: change for change in payload.changes}
    if len(by_id) != len(payload.changes):
        raise HTTPException(status_code=422, detail="Choose each master record only once.")
    inst_id = (getattr(db, "info", {}) or {}).get("institution_id") or current_institution_id()
    stmt = select(model).where(model.id.in_(sorted(by_id)))
    if type(inst_id) is int and inst_id > 0 and hasattr(model, "institution_id"):
        stmt = stmt.where(model.institution_id == inst_id)
    rows = list((await db.execute(stmt.order_by(model.id.asc()).with_for_update())).scalars().all())
    if len(rows) != len(by_id):
        raise HTTPException(status_code=409, detail="Some selected records no longer exist. Reload before applying this batch.")
    previous = {}
    for row in rows:
        try:
            matches = normalized(by_id[row.id].expected_updated_at) == normalized(row.updated_at)
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(status_code=422, detail=f"Invalid revision for record #{row.id}.")
        if not matches:
            raise HTTPException(status_code=409, detail=f"Record #{row.id} changed after selection. Nothing was saved; refresh and review the batch.")
        previous[row.id] = bool(getattr(row, field))

    db.info["master_data_reason"] = payload.reason.strip()
    try:
        for row in rows:
            setattr(row, field, by_id[row.id].value)

        if payload.entity_type == "rooms":
            from app.models.self_service import SelfServiceSubmission
            from app.models.audit_log import AuditLog
            if type(inst_id) is int and inst_id > 0:
                locked_subs = (await db.execute(
                    select(SelfServiceSubmission).where(
                        SelfServiceSubmission.institution_id == inst_id,
                        SelfServiceSubmission.entity_type == "ROOM",
                        SelfServiceSubmission.entity_id.in_([r.id for r in rows]),
                        SelfServiceSubmission.status.in_(("LOCKED", "UNLOCK_REQUESTED")),
                    )
                )).scalars().all()
                if locked_subs:
                    locked_ids = [s.entity_id for s in locked_subs]
                    raise HTTPException(
                        status_code=409,
                        detail=f"Bulk update blocked: room(s) {locked_ids} are locked by self-service approval. Unlock before modifying.",
                    )
            deactivated_ids = {row.id for row in rows if not row.is_available}
            deactivated_codes = {str(row.code or "").strip().upper() for row in rows if not row.is_available}
            if deactivated_ids:
                sec_stmt = select(Section).where(Section.is_active.is_(True), Section.anchor_room_id.in_(deactivated_ids))
                if type(inst_id) is int and inst_id > 0:
                    sec_stmt = sec_stmt.where(Section.institution_id == inst_id)
                anchored = (await db.execute(sec_stmt)).scalars().all()
                if anchored:
                    names = ", ".join(s.name for s in anchored[:3])
                    raise HTTPException(status_code=409, detail=f"Cannot deactivate venue while referenced by active section anchors ({names}).")
                cohort_stmt = select(CombinedCohort).where(CombinedCohort.is_active.is_(True))
                if type(inst_id) is int and inst_id > 0:
                    cohort_stmt = cohort_stmt.where(CombinedCohort.institution_id == inst_id)
                for cohort in (await db.execute(cohort_stmt)).scalars().all():
                    if cohort.designated_room_id in deactivated_ids or str(cohort.designated_room_code or "").strip().upper() in deactivated_codes:
                        raise HTTPException(status_code=409, detail=f"Cannot deactivate venue while designated for active combined cohort {cohort.code}.")

        if payload.entity_type == "sections":
            service = ConfigureService(db, actor_user_id=str(db.info.get("master_data_actor") or "") or None)
            for row in rows:
                if row.is_active:
                    await service._validated_section_anchor({}, row)
        if payload.entity_type == "combined_cohorts" and any(change.value for change in payload.changes):
            from app.services.institutional_configure_service import InstitutionalConfigureService
            from app.schemas.institutional_configure import CombinedCohortCreate
            await db.flush()
            service = InstitutionalConfigureService(db)
            for row in rows:
                if row.is_active:
                    original = {key: getattr(row, key) for key in CombinedCohortCreate.model_fields}
                    validated = await service._validate_cohort(dict(original), row_id=row.id)
                    norm_orig = {**original, "subject_code": str(original.get("subject_code") or "").strip().upper()}
                    norm_val = {**validated, "subject_code": str(validated.get("subject_code") or "").strip().upper()}
                    if norm_val != norm_orig:
                        raise HTTPException(status_code=409, detail=f"Cohort {row.code} has stale references. Review it in the cohort editor before activation.")
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    finally:
        db.info.pop("master_data_reason", None)

    for row in rows:
        await db.refresh(row)
    await ConfigureService._invalidate_entity_caches(payload.entity_type, institution_id=inst_id)
    return {
        "changed_count": len(rows),
        "entity_type": payload.entity_type,
        "undo_changes": [
            {"id": row.id, "value": previous[row.id], "expected_updated_at": row.updated_at.isoformat()}
            for row in rows
        ],
    }
