"""
Targeted Timetable Notification Agent (Agent 10 — SubstituteDispatcher Hook).

Orchestrates the full notification pipeline for timetable mutations:
  State Diff → Blast Radius → Calendar ICS → Omnichannel Dispatch → DB Audit

Architecture Reference: Targeted_Notification_Agent §1, §5

Hook Integration Points:
  - write_tools.apply_timetable_change(): after db.commit() (GAP 11a)
  - timetable_service.*():                after version publish (GAP 11b)

Usage:
    # In write_tools.py, after await db.commit():
    asyncio.create_task(
        TargetedTimetableNotificationAgent.process_timetable_change(
            version_id=version_id,
            before_entries=before_entries,
            after_entries=verify.get("entries", []),
            trigger_source="apply_timetable_change",
        )
    )
"""

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .state_diff_engine import TimetableStateDiffEngine, SlotChange
from .blast_radius_resolver import BlastRadiusResolver
from .calendar_sync_engine import CalendarSyncEngine
from .omnichannel_dispatcher import OmnichannelDispatcher

logger = logging.getLogger(__name__)


class TargetedTimetableNotificationAgent:
    """
    End-to-end timetable change notification orchestrator.

    Pipeline:
        1. TimetableStateDiffEngine.compute_diff()    — O(N) change detection
        2. BlastRadiusResolver.resolve_targets()      — minimal stakeholder set
        3. CalendarSyncEngine.generate_ics_for_changes() — RFC 5545 ICS
        4. OmnichannelDispatcher.dispatch_all()       — WhatsApp/Email/WS
        5. DB Audit Log                               — notification_dispatches table
    """

    @classmethod
    async def process_timetable_change(
        cls,
        version_id: int,
        before_entries: List[Dict[str, Any]],
        after_entries: List[Dict[str, Any]],
        trigger_source: str = "unknown",
        faculty_registry: Optional[List[Dict[str, Any]]] = None,
        section_contacts: Optional[Dict[str, str]] = None,
        hod_contact: Optional[str] = None,
        db: Any = None,
    ) -> Dict[str, Any]:
        """
        Full pipeline: diff → resolve → dispatch → audit.

        This method is designed to be called as an asyncio.create_task()
        background coroutine after a DB commit completes, so it never
        blocks the critical path of write_tools.apply_timetable_change().

        Args:
            version_id:      ID of the timetable version that was modified.
            before_entries:  Snapshot before the change (from pre_apply snapshot).
            after_entries:   Snapshot after the change (from post-commit read).
            trigger_source:  "apply_timetable_change" | "publish_schedule" | "solver"
            faculty_registry: Optional; fetched from DB if not provided.
            section_contacts: Optional dict mapping section_name → WhatsApp contact.
            hod_contact:     Optional HOD WhatsApp number.
            db:              Optional AsyncSession; used to persist audit records.

        Returns:
            Summary dict with dispatch statistics.
        """
        start_t = time.time()
        logger.info(
            "TargetedTimetableNotificationAgent: Processing change for version %d (trigger=%s).",
            version_id, trigger_source,
        )

        # Step 1: Compute diff
        try:
            changes: List[SlotChange] = TimetableStateDiffEngine.compute_diff(
                before_entries=before_entries,
                after_entries=after_entries,
            )
        except Exception as exc:
            logger.error("State diff failed: %s", exc)
            changes = []

        if not changes:
            logger.info(
                "TargetedTimetableNotificationAgent: No changes detected — skipping notifications."
            )
            return {"status": "no_changes", "version_id": version_id, "changes_count": 0}

        # Step 2: Load faculty registry if not provided
        if faculty_registry is None:
            try:
                from app.core.database import AsyncSessionLocal
                from app.services.tool_registry import ToolRegistry
                async with AsyncSessionLocal() as session:
                    faculty_registry = await ToolRegistry.get_faculty(session)
            except Exception as exc:
                logger.warning("Could not load faculty registry: %s", exc)
                faculty_registry = []

        # Step 3: Resolve blast radius
        try:
            targets = BlastRadiusResolver.resolve_targets(
                changes=changes,
                faculty_registry=faculty_registry or [],
                section_contacts=section_contacts or {},
                hod_contact=hod_contact or "",
            )
        except Exception as exc:
            logger.error("Blast radius resolution failed: %s", exc)
            targets = []

        # Step 4: Generate ICS calendar blob (logged but not dispatched in this pass)
        try:
            ics_blob = CalendarSyncEngine.generate_ics_for_changes(changes)
        except Exception as exc:
            logger.warning("ICS generation failed: %s", exc)
            ics_blob = ""

        # Step 5: Dispatch via omnichannel
        delivery_results: List[Dict[str, Any]] = []
        try:
            delivery_results = await OmnichannelDispatcher.dispatch_all(targets)
        except Exception as exc:
            logger.error("Omnichannel dispatch failed: %s", exc)

        delivered_count = sum(1 for r in delivery_results if r.get("status") in ("delivered", "simulated"))
        failed_count = len(delivery_results) - delivered_count

        # Step 6: Persist audit record to notification_dispatches table
        dispatch_id = None
        if db is not None:
            try:
                from app.models.notification import NotificationDispatch, NotificationRecipient
                dispatch = NotificationDispatch(
                    version_id=version_id,
                    trigger_source=trigger_source,
                    change_summary=f"{len(changes)} slot changes detected",
                    diff_json=[{"type": c.change_type, "section": c.section, "day": c.day, "period": c.period} for c in changes[:50]],
                    affected_sections_json=list({c.section for c in changes}),
                    total_recipients=len(targets),
                    delivered_count=delivered_count,
                    failed_count=failed_count,
                    dispatch_completed_at=datetime.now(timezone.utc),
                )
                db.add(dispatch)
                await db.flush()
                dispatch_id = dispatch.id

                # Persist per-recipient records
                for t, r in zip(targets, delivery_results):
                    recipient = NotificationRecipient(
                        dispatch_id=dispatch_id,
                        stakeholder_type=t.stakeholder_type,
                        stakeholder_id=t.stakeholder_id,
                        stakeholder_name=t.stakeholder_name,
                        channel=t.channel,
                        status="DELIVERED" if r.get("status") in ("delivered", "simulated") else "FAILED",
                        message_body=t.message_body[:2000],
                        delivery_proof=r,
                        error_detail=r.get("error"),
                        sent_at=datetime.now(timezone.utc),
                    )
                    db.add(recipient)

                await db.commit()
                logger.info("Notification audit persisted: dispatch_id=%s.", dispatch_id)
            except Exception as exc:
                logger.error("Notification audit DB persist failed: %s", exc)
                try:
                    await db.rollback()
                except Exception:
                    pass

        elapsed_ms = round((time.time() - start_t) * 1000)
        summary = {
            "status": "completed",
            "version_id": version_id,
            "trigger_source": trigger_source,
            "changes_count": len(changes),
            "targets_count": len(targets),
            "delivered_count": delivered_count,
            "failed_count": failed_count,
            "dispatch_id": dispatch_id,
            "ics_generated": bool(ics_blob),
            "elapsed_ms": elapsed_ms,
        }
        logger.info("TargetedTimetableNotificationAgent: %s", summary)
        return summary

    @classmethod
    def spawn_background_task(
        cls,
        version_id: int,
        before_entries: List[Dict[str, Any]],
        after_entries: List[Dict[str, Any]],
        trigger_source: str = "unknown",
        db: Optional[Any] = None,
        trigger: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """
        Fire-and-forget helper — creates an asyncio.Task and returns immediately.
        Call this from write_tools.py and timetable_service.py after commit.

        Does not propagate exceptions (logs them) to preserve the primary commit path.
        """
        effective_trigger = trigger or trigger_source

        async def _safe_run():
            try:
                await cls.process_timetable_change(
                    version_id=version_id,
                    before_entries=before_entries,
                    after_entries=after_entries,
                    trigger_source=effective_trigger,
                    db=db,
                )
            except Exception as exc:
                logger.error(
                    "TargetedTimetableNotificationAgent background task failed: %s", exc
                )

        try:
            asyncio.get_event_loop().create_task(_safe_run())
        except RuntimeError:
            # No running loop (e.g., during tests) — run synchronously
            asyncio.run(_safe_run())

    @classmethod
    async def dispatch_faculty_schedule_pdfs(
        cls,
        db: Any,
        version_id: int,
        before_entries: Optional[List[Dict[str, Any]]] = None,
        after_entries: Optional[List[Dict[str, Any]]] = None,
        test_phone_override: Optional[str] = None,
        max_faculty: Optional[int] = None,
        export_format: str = "pdf",
    ) -> Dict[str, Any]:
        """
        Dispatches personalized single-page schedule PDFs or Excel spreadsheets via WhatsApp.
        - If before_entries is None or empty: Treated as NEW TIMETABLE -> sends schedule to ALL scheduled faculty.
        - If before_entries is provided: Diff engine determines affected faculty -> sends schedule ONLY to modified faculty with exact change diff bullets.
        - If test_phone_override is provided: Safely routes all messages and files exclusively to the override number (e.g. user's WhatsApp).
        - export_format: "pdf", "xlsx", or "both".
        """
        from app.services.export_service import ExportService
        from app.services.timetable_service import TimetableService
        from app.services.notification_gateway import get_notification_gateway
        from app.models.faculty import Faculty
        from sqlalchemy import select

        # 1. Fetch after_entries from DB if not passed
        if after_entries is None:
            v_data = await TimetableService.get_version_timetable(db, version_id=version_id)
            after_entries = v_data.get("entries", []) if v_data else []

        is_new_timetable = not before_entries

        # 2. Map affected faculty -> list of change bullet points
        faculty_changes_map: Dict[str, List[str]] = {}

        if is_new_timetable:
            for e in after_entries:
                fac = e.get("faculty") or e.get("faculty_name") or ""
                if isinstance(fac, list):
                    for f in fac:
                        if str(f).strip():
                            faculty_changes_map.setdefault(str(f).strip(), []).append("Initial academic schedule published.")
                elif str(fac).strip():
                    for f in str(fac).split(","):
                        if f.strip():
                            faculty_changes_map.setdefault(f.strip(), []).append("Initial academic schedule published.")
        else:
            changes = TimetableStateDiffEngine.compute_diff(
                before_entries=before_entries,
                after_entries=after_entries
            )
            if not changes:
                return {
                    "status": "NO_CHANGES",
                    "version_id": version_id,
                    "message": "No slot changes detected between the provided timetable snapshots.",
                    "dispatched_count": 0
                }

            for c in changes:
                fac_names = set()
                for f_raw in [c.old_faculty, c.new_faculty]:
                    if f_raw:
                        for fn in f_raw.split(","):
                            if fn.strip():
                                fac_names.add(fn.strip())
                for fn in fac_names:
                    faculty_changes_map.setdefault(fn, []).append(c.human_summary)

        # 3. Load faculty registry from DB for ID and contact resolution
        res = await db.execute(select(Faculty))
        all_faculty_objs = res.scalars().all()
        fac_db_map = {f.name.strip().lower(): f for f in all_faculty_objs}

        # 4. Limit if max_faculty specified
        targets = list(faculty_changes_map.items())
        if max_faculty and max_faculty > 0:
            targets = targets[:max_faculty]

        gw = get_notification_gateway()
        results: List[Dict[str, Any]] = []

        fmt_lower = (export_format or "pdf").lower()

        for fac_name, change_list in targets:
            f_obj = fac_db_map.get(fac_name.lower())
            if not f_obj:
                # Substring matching fallback
                for db_name, candidate in fac_db_map.items():
                    if fac_name.lower() in db_name or db_name in fac_name.lower():
                        f_obj = candidate
                        break

            fac_id = f_obj.id if f_obj else 1
            official_name = f_obj.name if f_obj else fac_name

            # Deduplicate bullet summaries
            unique_changes = list(dict.fromkeys(change_list))
            bullets = "\n".join(f"• {b}" for b in unique_changes[:5])
            if len(unique_changes) > 5:
                bullets += f"\n• ... and {len(unique_changes) - 5} additional schedule adjustments."

            fmt_desc = "printable A4 PDF format" if fmt_lower == "pdf" else ("Excel spreadsheet (.xlsx) format" if fmt_lower == "xlsx" else "PDF and Excel formats")

            if is_new_timetable:
                body = (
                    f"⚡ *VFSTR ACSE Timetable Notification*\n\n"
                    f"Dear Prof. *{official_name}*,\n\n"
                    f"The new semester academic timetable (Version {version_id}) has been officially released.\n\n"
                    f"Please find your individual teaching schedule attached in the official {fmt_desc}."
                )
            else:
                body = (
                    f"⚡ *VFSTR ACSE Timetable Revision Notice*\n\n"
                    f"Dear Prof. *{official_name}*,\n\n"
                    f"Your weekly teaching assignments have been updated in Version {version_id}.\n\n"
                    f"*Summary of Changes:*\n{bullets}\n\n"
                    f"Please find your revised personal schedule attached in the official {fmt_desc}."
                )

            if test_phone_override:
                caption = f"🧪 *[TEST DISPATCH — Intended for: Prof. {official_name}]*\n\n" + body
                target_phone = test_phone_override
            else:
                caption = body
                target_phone = getattr(f_obj, "phone", None) if f_obj else None
                if not target_phone or str(target_phone).strip().upper() == "N/A":
                    results.append({"faculty": official_name, "faculty_id": fac_id, "status": "SKIPPED_NO_WHATSAPP_CONTACT"})
                    continue

            files_to_send: List[tuple[bytes, str]] = []

            # Generate PDF if requested
            if fmt_lower in ("pdf", "both"):
                try:
                    pdf_bytes = await ExportService.generate_single_faculty_pdf(
                        db, faculty_id=fac_id, version_id=version_id
                    )
                    pdf_filename = f"Schedule_{official_name.replace(' ', '_')}_V{version_id}.pdf"
                    files_to_send.append((pdf_bytes, pdf_filename))
                except Exception as ex:
                    logger.error("Failed to generate PDF for %s: %s", official_name, ex)
                    results.append({"faculty": official_name, "status": "PDF_GEN_FAILED", "error": str(ex)})

            # Generate Excel if requested
            if fmt_lower in ("xlsx", "both"):
                try:
                    xlsx_bytes = await ExportService.generate_single_faculty_excel(
                        db, faculty_id=fac_id, version_id=version_id
                    )
                    xlsx_filename = f"Schedule_{official_name.replace(' ', '_')}_V{version_id}.xlsx"
                    files_to_send.append((xlsx_bytes, xlsx_filename))
                except Exception as ex:
                    logger.error("Failed to generate Excel for %s: %s", official_name, ex)
                    results.append({"faculty": official_name, "status": "XLSX_GEN_FAILED", "error": str(ex)})

            for file_bytes, filename in files_to_send:
                dispatch_res = await gw.send_document(
                    to_phone=target_phone,
                    file_bytes=file_bytes,
                    filename=filename,
                    caption=caption
                )
                results.append({
                    "faculty": official_name,
                    "faculty_id": fac_id,
                    "target_phone": target_phone,
                    "filename": filename,
                    "status": dispatch_res.get("status"),
                    "message_id": dispatch_res.get("message_id"),
                    "changes_count": len(unique_changes)
                })

        return {
            "status": "COMPLETED",
            "version_id": version_id,
            "mode": "NEW_TIMETABLE_BROADCAST" if is_new_timetable else "TARGETED_MODIFIED_DISPATCH",
            "test_mode": bool(test_phone_override),
            "total_targeted": len(faculty_changes_map),
            "dispatched_count": len(results),
            "dispatches": results
        }

    @classmethod
    async def dispatch_change_set(cls, db: Any, change_set: Any) -> Dict[str, Any]:
        """Send only changed section and affected-faculty schedules for a saved edit."""
        from sqlalchemy import select
        from app.models.faculty import Faculty
        from app.models.section import Section
        from app.models.notification import NotificationDispatch, NotificationRecipient
        from app.services.export_service import ExportService
        from app.services.notification_gateway import get_notification_gateway

        changes = TimetableStateDiffEngine.compute_diff(
            change_set.before_entries or [], change_set.after_entries or []
        )
        if not changes:
            return {"status": "NO_CHANGES", "dispatched_count": 0, "dispatches": []}

        section_names = sorted({change.section for change in changes})
        faculty_names = sorted({
            name.strip()
            for change in changes
            for raw in (change.old_faculty, change.new_faculty)
            for name in (raw or "").split(",")
            if name.strip()
        })
        faculty_result = await db.execute(select(Faculty))
        faculty_by_name = {faculty.name.strip().casefold(): faculty for faculty in faculty_result.scalars().all()}
        section_result = await db.execute(select(Section).where(Section.name.in_(section_names)))
        sections_by_name = {section.name.strip().upper(): section for section in section_result.scalars().all()}
        gateway = get_notification_gateway()
        dispatches: List[Dict[str, Any]] = []

        def summaries_for(name: str, is_section: bool) -> List[str]:
            output = []
            for change in changes:
                if is_section and change.section.upper() == name.upper():
                    output.append(change.human_summary)
                elif not is_section and name.casefold() in {
                    value.strip().casefold()
                    for raw in (change.old_faculty, change.new_faculty)
                    for value in (raw or "").split(",")
                }:
                    output.append(change.human_summary)
            return list(dict.fromkeys(output))

        for section_name in section_names:
            section = sections_by_name.get(section_name.upper())
            phone = getattr(section, "whatsapp_chat_id", None) if section else None
            if not phone or not str(phone).strip().endswith("@g.us"):
                dispatches.append({"recipient_type": "SECTION", "recipient": section_name, "status": "SKIPPED_NO_VALID_WHATSAPP_GROUP_ID"})
                continue
            section_id = next((row.get("section_id") for row in change_set.after_entries + change_set.before_entries if str(row.get("section", "")).upper() == section_name.upper()), None)
            if not section_id:
                dispatches.append({"recipient_type": "SECTION", "recipient": section_name, "status": "FAILED_NO_SECTION_ID"})
                continue
            try:
                content = await ExportService.generate_single_section_pdf(
                    db, section_id=int(section_id), version_id=change_set.version_id
                )
                body = "Timetable update for your section:\n" + "\n".join(summaries_for(section_name, True))
                result = await gateway.send_document(
                    to_phone=phone, file_bytes=content,
                    filename=f"Timetable_{section_name.replace(' ', '_')}_V{change_set.version_id}.pdf",
                    caption=body,
                )
                dispatches.append({"recipient_type": "SECTION", "recipient": section_name, "phone": phone, "status": result.get("status"), "message_id": result.get("message_id"), "filename": f"Timetable_{section_name.replace(' ', '_')}_V{change_set.version_id}.pdf", "message": body})
            except Exception as exc:
                logger.exception("Section timetable notification failed for %s", section_name)
                dispatches.append({"recipient_type": "SECTION", "recipient": section_name, "status": "FAILED", "error": str(exc)})

        for faculty_name in faculty_names:
            faculty = faculty_by_name.get(faculty_name.casefold())
            if faculty is None:
                dispatches.append({"recipient_type": "FACULTY", "recipient": faculty_name, "status": "SKIPPED_NO_FACULTY_RECORD"})
                continue
            phone = getattr(faculty, "phone", None)
            if not phone or str(phone).strip().upper() == "N/A":
                dispatches.append({"recipient_type": "FACULTY", "recipient": faculty_name, "status": "SKIPPED_NO_WHATSAPP_CONTACT"})
                continue
            try:
                content = await ExportService.generate_single_faculty_pdf(
                    db, faculty_id=faculty.id, version_id=change_set.version_id
                )
                body = "Your teaching timetable has changed:\n" + "\n".join(summaries_for(faculty_name, False))
                filename = f"Timetable_{faculty.name.replace(' ', '_')}_V{change_set.version_id}.pdf"
                result = await gateway.send_document(to_phone=phone, file_bytes=content, filename=filename, caption=body)
                dispatches.append({"recipient_type": "FACULTY", "recipient": faculty.name, "phone": phone, "status": result.get("status"), "message_id": result.get("message_id"), "filename": filename, "message": body})
            except Exception as exc:
                logger.exception("Faculty timetable notification failed for %s", faculty_name)
                dispatches.append({"recipient_type": "FACULTY", "recipient": faculty_name, "status": "FAILED", "error": str(exc)})

        accepted = {"DISPATCHED_WAHA", "SIMULATED", "DELIVERED"}
        delivered = sum(1 for item in dispatches if item.get("status") in accepted)
        failed = len(dispatches) - delivered
        audit = NotificationDispatch(
            version_id=change_set.version_id,
            trigger_source=change_set.trigger_source,
            change_summary=f"{len(changes)} slot changes; sections: {', '.join(section_names)}; faculty: {', '.join(faculty_names)}",
            diff_json=[{"type": change.change_type, "section": change.section, "day": change.day, "period": change.period, "summary": change.human_summary} for change in changes],
            affected_sections_json=section_names,
            total_recipients=len(dispatches),
            delivered_count=delivered,
            failed_count=failed,
            dispatch_completed_at=datetime.now(timezone.utc),
            metadata_json={"change_set_id": change_set.id, "dispatches": dispatches},
        )
        db.add(audit)
        await db.flush()
        for item in dispatches:
            result = NotificationRecipient(
                dispatch_id=audit.id,
                stakeholder_type=item.get("recipient_type", "UNKNOWN"),
                stakeholder_id=str(item.get("recipient", "")),
                stakeholder_name=str(item.get("recipient", "")),
                channel="WHATSAPP",
                status="DELIVERED" if item.get("status") in accepted else "FAILED",
                message_body=str(item.get("message") or "")[:2000],
                delivery_proof={key: item.get(key) for key in ("status", "message_id", "filename", "phone") if item.get(key)},
                error_detail=item.get("error") or (item.get("status") if item.get("status", "").startswith("SKIPPED") else None),
                sent_at=datetime.now(timezone.utc) if item.get("status") in accepted else None,
            )
            db.add(result)
        change_set.dispatch_id = audit.id
        change_set.status = "SENT" if delivered and not failed else ("PARTIAL" if delivered else "FAILED")
        await db.commit()
        return {
            "status": change_set.status,
            "version_id": change_set.version_id,
            "change_set_id": change_set.id,
            "dispatch_id": audit.id,
            "changes_count": len(changes),
            "sections": section_names,
            "faculty": faculty_names,
            "delivered_count": delivered,
            "failed_count": failed,
            "dispatches": dispatches,
        }
