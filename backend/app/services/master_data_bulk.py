"""Atomic, revision-checked availability changes and reversible response records."""
from sqlalchemy import select
from fastapi import HTTPException
from app.models.room import Room
from app.models.section import Section
from app.models.combined_cohort import CombinedCohort
from app.schemas.institutional_configure import BulkMasterStateRequest
from app.services.master_data_revision import normalized
from app.services.configure_service import ConfigureService


async def bulk_master_state(db, payload: BulkMasterStateRequest):
    model, field = {"rooms": (Room, "is_available"), "sections": (Section, "is_active"), "combined_cohorts": (CombinedCohort, "is_active")}[payload.entity_type]
    by_id = {change.id: change for change in payload.changes}
    if len(by_id) != len(payload.changes):
        raise HTTPException(status_code=422, detail="Choose each master record only once.")
    rows = list((await db.execute(select(model).where(model.id.in_(sorted(by_id))).order_by(model.id.asc()).with_for_update())).scalars().all())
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
    for row in rows:
        setattr(row, field, by_id[row.id].value)
    if payload.entity_type == "sections":
        service = ConfigureService(db)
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
                if validated != original:
                    raise HTTPException(status_code=409, detail=f"Cohort {row.code} has stale references. Review it in the cohort editor before activation.")
    await db.commit()
    # Re-read database-normalized timestamps before returning OCC tokens.
    # In particular, SQLite can round DateTime precision during the commit;
    # returning the in-memory value can make an immediate undo look stale.
    for row in rows:
        await db.refresh(row)
    await ConfigureService._invalidate_entity_caches(payload.entity_type)
    return {"changed_count": len(rows), "entity_type": payload.entity_type, "undo_changes": [
        {"id": row.id, "value": previous[row.id], "expected_updated_at": row.updated_at.isoformat()} for row in rows
    ]}
