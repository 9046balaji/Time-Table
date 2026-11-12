"""Transactional history for requests entering the master configuration services."""

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from fastapi.encoders import jsonable_encoder

from app.models.audit_log import AuditLog

MASTER_TABLES = {
    "departments", "branches", "academic_years", "faculty", "rooms", "subjects",
    "sections", "section_subjects", "combined_cohorts", "institutional_slot_locks", "time_slots",
}


def snapshot(record):
    return jsonable_encoder({column.name: getattr(record, column.name) for column in record.__table__.columns})


@event.listens_for(Session, "before_flush")
def record_master_changes(session, flush_context, instances):
    actor = session.info.get("master_data_actor")
    if actor is None:
        return
    for record in list(session.new) + list(session.dirty) + list(session.deleted):
        table = getattr(record, "__tablename__", "")
        if table not in MASTER_TABLES:
            continue
        created, deleted = record in session.new, record in session.deleted
        if not created and not deleted and not session.is_modified(record, include_collections=False):
            continue
        current = snapshot(record)
        previous = dict(current)
        if not created:
            state = inspect(record)
            for column in record.__table__.columns:
                history = state.attrs[column.name].history
                if history.deleted:
                    previous[column.name] = jsonable_encoder(history.deleted[0])
        institution_id = session.info.get("institution_id")
        if not isinstance(institution_id, int) or institution_id < 1:
            raise RuntimeError("Master-data audit requires a tenant-scoped database session")
        log = AuditLog(
            institution_id=institution_id,
            user_id=str(actor)[:50],
            action="MASTER_CREATE" if created else "MASTER_DELETE" if deleted else "MASTER_UPDATE",
            entity_type=table,
            entity_id=str(record.id) if record.id is not None else None,
            old_values=None if created else previous,
            new_values=None if deleted else current,
        )
        session.add(log)
        reason = session.info.get("master_data_reason", "Master configuration change")
        if deleted:
            log.old_values = {**previous, "__reason": reason}
        if not deleted:
            session.info.setdefault("pending_master_audits", []).append((record, log))


@event.listens_for(Session, "after_flush_postexec")
def finalize_master_history(session, flush_context):
    # Commit flushes these changes again in the same transaction. This captures
    # generated primary keys, column defaults and the final updated_at value.
    for record, log in session.info.pop("pending_master_audits", []):
        log.entity_id = str(record.id)
        log.new_values = snapshot(record)
        log.new_values = {**log.new_values, "__reason": session.info.get("master_data_reason", "Master configuration change")}


@event.listens_for(Session, "after_rollback")
def clear_pending_master_history(session):
    session.info.pop("pending_master_audits", None)
