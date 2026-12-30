"""At-most-once scheduled analytics report delivery worker."""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
import hashlib, json, logging
import os

from backend.tasks.celery_app import celery_app
from backend.tasks.worker_runtime import run_worker_async

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=15)

async def _poll_due() -> dict:
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal
    from app.models.analytics_report_schedule import AnalyticsReportSchedule, AnalyticsReportDelivery
    now = datetime.now(timezone.utc)
    count = 0
    queued: list[tuple[int, int]] = []
    # Discover tenants first, then poll under each transaction-local RLS scope.
    from sqlalchemy import text
    async with AsyncSessionLocal() as db:
        # Security-definer function returns due tenant IDs only, avoiding broad
        # cross-tenant reads from the FORCE-RLS application role.
        tenant_ids = list((await db.execute(text("SELECT institution_id FROM poll_due_analytics_report_tenants()"))).scalars().all())
    from app.core.database import tenant_session
    for tenant in tenant_ids:
      if count >= 500:
        break
      async with tenant_session(int(tenant)) as db:
        rows = (await db.execute(select(AnalyticsReportSchedule).where(
            AnalyticsReportSchedule.institution_id == tenant,
            AnalyticsReportSchedule.status == "ACTIVE", AnalyticsReportSchedule.next_run_at <= now
        ).order_by(AnalyticsReportSchedule.next_run_at).limit(min(200, 500 - count)).with_for_update(skip_locked=True))).scalars().all()
        for row in rows:
            from app.services.analytics_report_schedule import next_occurrence, period_key
            due = row.next_run_at
            key = period_key(due, row.frequency, row.timezone)
            tenant = row.institution_id
            existing = await db.scalar(select(AnalyticsReportDelivery.id).where(
                AnalyticsReportDelivery.institution_id == tenant,
                AnalyticsReportDelivery.schedule_id == row.id,
                AnalyticsReportDelivery.period_key == key,
            ))
            if existing is None:
                delivery = AnalyticsReportDelivery(institution_id=tenant, schedule_id=row.id, period_key=key, status="PENDING")
                db.add(delivery)
                count += 1
            row.last_period_key = key
            row.next_run_at = next_occurrence(due, row.frequency, row.day_of_week, row.day_of_month, row.local_time, row.timezone)
        await db.flush()
        if len(queued) < 500:
            pending = (await db.execute(select(AnalyticsReportDelivery).where(
                AnalyticsReportDelivery.institution_id == tenant,
                AnalyticsReportDelivery.status == "PENDING",
                (AnalyticsReportDelivery.claimed_at.is_(None) | (AnalyticsReportDelivery.claimed_at < now - timedelta(minutes=2))),
            ).order_by(AnalyticsReportDelivery.created_at).limit(500 - len(queued)).with_for_update(skip_locked=True))).scalars().all()
            for delivery in pending:
                delivery.claimed_at = now
                queued.append((int(tenant), int(delivery.id)))
        await db.commit()
    for tenant, delivery_id in queued:
        dispatch_scheduled_analytics_report.delay(tenant, delivery_id)
    await _mark_expired_unknown()
    return {"created": count}

async def _deliver(institution_id: int, delivery_id: int) -> dict:
    from sqlalchemy import select
    from app.core.database import tenant_session
    from app.models.analytics_report_schedule import AnalyticsReportSchedule, AnalyticsReportDelivery
    from app.models.analytics_audit_run import AnalyticsAuditRun
    from app.models.timetable import TimetableVersion
    from app.models.user import User
    from app.models.notification import NotificationDispatch, NotificationRecipient, NotificationChannel, NotificationStatus
    from app.services.notifications.blast_radius_resolver import NotificationTarget
    from app.services.notifications.omnichannel_dispatcher import OmnichannelDispatcher
    from app.services.analytics_report_schedule import (
        period_key, delivery_skip_reason, dispatch_report_targets, recipient_ids_are_eligible,
    )

    async with tenant_session(institution_id) as db:
        delivery = await db.scalar(select(AnalyticsReportDelivery).where(
            AnalyticsReportDelivery.id == delivery_id,
            AnalyticsReportDelivery.institution_id == institution_id,
        ).with_for_update())
        if delivery is None or delivery.status != "PENDING":
            return {"status": "NOT_ELIGIBLE"}
        schedule = await db.scalar(select(AnalyticsReportSchedule).where(
            AnalyticsReportSchedule.id == delivery.schedule_id,
            AnalyticsReportSchedule.institution_id == institution_id,
        ))
        if schedule is None or schedule.status != "ACTIVE":
            delivery.status = "SKIPPED"
            delivery.failure_code = delivery_skip_reason(schedule_active=False, version_available=True, audit_status="complete", recipients_eligible=True)
            delivery.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return {"status": "SKIPPED"}
        if schedule.follow_current_version:
            version = await db.scalar(select(TimetableVersion).where(TimetableVersion.institution_id == institution_id, TimetableVersion.is_current.is_(True)))
            version_id = version.id if version else None
        else:
            version_id = schedule.version_id
        if version_id is None:
            delivery.status = "SKIPPED"
            delivery.failure_code = delivery_skip_reason(schedule_active=True, version_available=False, audit_status="complete", recipients_eligible=True)
            delivery.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return {"status": "SKIPPED"}
        audit = await db.scalar(select(AnalyticsAuditRun).where(
            AnalyticsAuditRun.institution_id == institution_id,
            AnalyticsAuditRun.timetable_version_id == version_id,
            AnalyticsAuditRun.status == "complete",
        ).order_by(AnalyticsAuditRun.completed_at.desc()).limit(1))
        if audit is None:
            delivery.status = "SKIPPED"
            delivery.failure_code = delivery_skip_reason(schedule_active=True, version_available=True, audit_status=None, recipients_eligible=True)
            delivery.timetable_version_id = version_id
            delivery.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return {"status": "SKIPPED"}
        users = (await db.execute(select(User).where(User.institution_id == institution_id, User.is_active.is_(True), User.id.in_(schedule.recipient_user_ids)))).scalars().all()
        if not recipient_ids_are_eligible(schedule.recipient_user_ids, [u.id for u in users]) or any(not u.email for u in users):
            delivery.status = "SKIPPED"
            delivery.failure_code = delivery_skip_reason(schedule_active=True, version_available=True, audit_status=audit.status, recipients_eligible=False)
            delivery.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return {"status": "SKIPPED"}
        # Only carry aggregate audit fields into email, never row-level evidence.
        summary = {"version_id": version_id, "audit_run_key": audit.audit_run_key, "audit_status": audit.status,
                   "completed_at": audit.completed_at.isoformat(), "evidence_sha256": audit.evidence_sha256,
                   "policy_sha256": audit.policy_sha256, "source_sha256": audit.source_sha256,
                   "summary": {key: audit.summary.get(key) for key in (
                       "entry_count", "hard_violations", "room_clashes", "faculty_clashes", "validator_status", "zero_clash_gate"
                   )}}
        app_base = os.getenv("FRONTEND_BASE_URL", "").rstrip("/")
        app_link = f"{app_base}/analytics" if app_base else "Open the authenticated analytics observatory at your institution's approved application URL."
        body = "Institutional Analytics audit is complete.\n" + json.dumps(summary, sort_keys=True, default=str) + f"\nReview the evidence in the authenticated analytics observatory: {app_link}"
        digest = hashlib.sha256(body.encode()).hexdigest()
        dispatch = NotificationDispatch(institution_id=institution_id, version_id=version_id, trigger_source="scheduled_analytics_report",
            change_summary=f"Scheduled analytics evidence report {delivery.period_key}", total_recipients=len(users), metadata_json={"delivery_id": delivery.id, "period_key": delivery.period_key, "evidence_sha256": audit.evidence_sha256})
        db.add(dispatch)
        await db.flush()
        targets = []
        recipient_rows = []
        for user in users:
            row = NotificationRecipient(institution_id=institution_id, dispatch_id=dispatch.id, stakeholder_type="USER",
                stakeholder_id=str(user.id), stakeholder_name=user.email, channel=NotificationChannel.EMAIL,
                status=NotificationStatus.PENDING, message_body=body)
            db.add(row)
            recipient_rows.append(row)
            targets.append(NotificationTarget("USER", str(user.id), user.email, "EMAIL", user.email, body))
        delivery.timetable_version_id = version_id
        delivery.audit_run_id = audit.id
        delivery.notification_dispatch_id = dispatch.id
        delivery.status = "SENDING"
        delivery.claimed_at = datetime.now(timezone.utc)
        delivery.attempt_count += 1
        delivery.recipient_count = len(users)
        delivery.payload_sha256 = digest
        await db.commit()
        # External side effect is after a committed SENDING claim. A crashed claim
        # is UNKNOWN and never automatically resent (at-most-once semantics).
        results = await dispatch_report_targets(OmnichannelDispatcher, targets, os.getenv("SENDGRID_API_KEY"))
        if results is None:
            for recipient in recipient_rows:
                recipient.status = NotificationStatus.FAILED
                recipient.error_detail = "provider_not_configured"
            dispatch.failed_count = len(users)
            dispatch.dispatch_completed_at = datetime.now(timezone.utc)
            delivery.failed_count = len(users)
            delivery.status = "SKIPPED"
            delivery.failure_code = "PROVIDER_UNAVAILABLE"
            delivery.completed_at = datetime.now(timezone.utc)
            schedule.last_delivery_status = "SKIPPED"
            schedule.last_failure_code = "PROVIDER_UNAVAILABLE"
            await db.commit()
            return {"status": "SKIPPED", "reason": "PROVIDER_UNAVAILABLE"}
        delivered = failed = 0
        for recipient, result in zip(recipient_rows, results):
            status = result.get("status")
            if status == "delivered":
                recipient.status = NotificationStatus.DELIVERED
                delivered += 1
            elif status == "simulated":
                # A missing SendGrid provider is not proof of delivery.
                recipient.status = NotificationStatus.FAILED
                recipient.error_detail = "provider_not_configured"
                failed += 1
            else:
                recipient.status = NotificationStatus.FAILED
                recipient.error_detail = str(result.get("error") or status)[:500]
                failed += 1
        dispatch.delivered_count = delivered
        dispatch.failed_count = failed
        dispatch.dispatch_completed_at = datetime.now(timezone.utc)
        delivery.delivered_count = delivered
        delivery.failed_count = failed
        delivery.status = "SENT" if delivered == len(users) else "PARTIAL" if delivered else "FAILED"
        delivery.completed_at = datetime.now(timezone.utc)
        schedule.last_delivery_status = delivery.status
        if failed: delivery.failure_code = "PROVIDER_DELIVERY_FAILED"
        await db.commit()
        return {"status": delivery.status, "delivery_id": delivery.id, "delivered": delivered, "failed": failed}

async def _mark_expired_unknown() -> int:
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal, tenant_session
    from app.models.analytics_report_schedule import AnalyticsReportDelivery
    cutoff = datetime.now(timezone.utc) - LEASE
    from sqlalchemy import text
    async with AsyncSessionLocal() as db:
        tenant_ids = list((await db.execute(text("SELECT institution_id FROM poll_due_analytics_report_tenants()"))).scalars().all())
    changed = 0
    for tenant in tenant_ids:
      async with tenant_session(int(tenant)) as db:
        stale = (await db.execute(select(AnalyticsReportDelivery).where(
            AnalyticsReportDelivery.institution_id == tenant,
            AnalyticsReportDelivery.status == "SENDING", AnalyticsReportDelivery.claimed_at < cutoff
        ).limit(500).with_for_update(skip_locked=True))).scalars().all()
        for row in stale:
            row.status = "UNKNOWN"
            row.failure_code = "WORKER_LOST_AFTER_SEND_CLAIM"
            row.completed_at = datetime.now(timezone.utc)
        changed += len(stale)
        await db.commit()
    return changed

@celery_app.task(name="analytics_reports.poll_due", ignore_result=True)
def poll_due_scheduled_analytics_reports():
    return run_worker_async(_poll_due)

@celery_app.task(name="analytics_reports.dispatch_delivery", ignore_result=True, acks_late=True, reject_on_worker_lost=True)
def dispatch_scheduled_analytics_report(institution_id: int, delivery_id: int):
    if type(institution_id) is not int or institution_id < 1 or type(delivery_id) is not int or delivery_id < 1:
        raise ValueError("Tenant and delivery IDs must be positive integers")
    return run_worker_async(lambda: _deliver(institution_id, delivery_id))
