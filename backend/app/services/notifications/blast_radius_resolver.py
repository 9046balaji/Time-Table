"""
Blast Radius Resolver.

Maps a list of SlotChange objects to the precise set of stakeholders who need
to be notified. Avoids broadcasting to all 2,360 students — only affected parties.

Architecture Reference: Targeted_Notification_Agent §2.2 — "Blast Radius: Section → Stakeholder Scoping"

Stakeholder tiers (in priority order):
  1. HOD / Dean (HC-level changes with ripple risk)
  2. Faculty (direct instructor changes)
  3. Lab Technicians (room / lab changes)
  4. Students (via section-group WhatsApp)
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from .state_diff_engine import SlotChange

logger = logging.getLogger(__name__)


@dataclass
class NotificationTarget:
    """A single stakeholder notification payload."""
    stakeholder_type: str           # "FACULTY", "STUDENT_GROUP", "HOD", "LAB_TECH"
    stakeholder_id: str             # faculty name / section / phone / email
    stakeholder_name: str
    channel: str                    # "WHATSAPP", "EMAIL", "WEBSOCKET"
    contact: str                    # phone number / email / session_id
    message_body: str
    priority: int = 2               # 1=CRITICAL, 2=HIGH, 3=MEDIUM, 4=LOW
    changes: List[SlotChange] = field(default_factory=list)


class BlastRadiusResolver:
    """
    Maps timetable changes → minimal stakeholder notification targets.

    Strategy:
      - For each SlotChange, determine affected faculty names and sections.
      - Resolve faculty → WhatsApp/phone from faculty registry.
      - Resolve section → student group WhatsApp broadcast contact.
      - HOD is notified for: CANCELLED class or faculty_change simultaneously
        involving >= 5 affected sections.
    """

    HOD_THRESHOLD_SECTIONS = 3  # Notify HoD when >= 3 sections affected simultaneously

    @classmethod
    def resolve_targets(
        cls,
        changes: List[SlotChange],
        faculty_registry: List[Dict[str, Any]],
        section_contacts: Optional[Dict[str, str]] = None,
        hod_contact: Optional[str] = None,
    ) -> List[NotificationTarget]:
        """
        Resolves all notification targets from a list of SlotChange events.

        Args:
            changes: SlotChange events from TimetableStateDiffEngine.compute_diff()
            faculty_registry: List of faculty dicts (from ToolRegistry.get_faculty()).
            section_contacts: Map of section_name → WhatsApp group contact number.
            hod_contact: HOD WhatsApp number for department-wide escalations.

        Returns:
            List[NotificationTarget] deduplicated by (stakeholder_id, change).
        """
        targets: List[NotificationTarget] = []
        notified_faculty: Set[str] = set()
        notified_sections: Set[str] = set()
        affected_sections: Set[str] = set()

        # Build faculty name → contact index
        faculty_index: Dict[str, Dict[str, Any]] = {}
        for m in faculty_registry:
            name = str(m.get("name") or "").strip().lower()
            if name:
                faculty_index[name] = m

        section_contacts = section_contacts or {}

        for change in changes:
            # Track affected sections for HOD threshold check
            affected_sections.add(change.section)

            # ---- Faculty Notification ----
            for fac_raw in [change.old_faculty, change.new_faculty]:
                if not fac_raw:
                    continue
                for fac_name in [f.strip() for f in fac_raw.split(",") if f.strip()]:
                    fac_key = fac_name.lower()
                    if fac_key in notified_faculty:
                        continue
                    notified_faculty.add(fac_key)

                    member = faculty_index.get(fac_key, {})
                    phone = str(member.get("phone") or member.get("whatsapp") or "").strip()
                    email = str(member.get("email") or "").strip()

                    msg = cls._compose_faculty_message(fac_name, change)

                    if phone:
                        targets.append(NotificationTarget(
                            stakeholder_type="FACULTY",
                            stakeholder_id=fac_name,
                            stakeholder_name=fac_name,
                            channel="WHATSAPP",
                            contact=phone,
                            message_body=msg,
                            priority=1 if change.change_type == "CANCELLED" else 2,
                            changes=[change],
                        ))
                    if email:
                        targets.append(NotificationTarget(
                            stakeholder_type="FACULTY",
                            stakeholder_id=fac_name,
                            stakeholder_name=fac_name,
                            channel="EMAIL",
                            contact=email,
                            message_body=msg,
                            priority=2,
                            changes=[change],
                        ))

            # ---- Student Group Notification ----
            section = change.section
            if section not in notified_sections:
                notified_sections.add(section)
                group_contact = section_contacts.get(section, "")
                if group_contact:
                    msg = cls._compose_student_message(section, change)
                    targets.append(NotificationTarget(
                        stakeholder_type="STUDENT_GROUP",
                        stakeholder_id=section,
                        stakeholder_name=f"{section} WhatsApp Group",
                        channel="WHATSAPP",
                        contact=group_contact,
                        message_body=msg,
                        priority=2,
                        changes=[change],
                    ))

        # ---- HOD Escalation ----
        if len(affected_sections) >= cls.HOD_THRESHOLD_SECTIONS and hod_contact:
            cancelled_count = sum(1 for c in changes if c.change_type == "CANCELLED")
            hod_msg = (
                f"[VFSTR Timetable Alert]\n"
                f"⚠️ {len(changes)} timetable modifications detected across "
                f"{len(affected_sections)} sections.\n"
                f"Cancelled classes: {cancelled_count}\n"
                f"Affected sections: {', '.join(sorted(affected_sections)[:8])}\n"
                f"Action: Please review the updated schedule in the ACSE Timetable Portal."
            )
            targets.append(NotificationTarget(
                stakeholder_type="HOD",
                stakeholder_id="HOD",
                stakeholder_name="Head of Department",
                channel="WHATSAPP",
                contact=hod_contact,
                message_body=hod_msg,
                priority=1,
                changes=changes,
            ))

        logger.info(
            "BlastRadiusResolver: %d changes → %d notification targets "
            "(%d faculty, %d student groups).",
            len(changes), len(targets),
            sum(1 for t in targets if t.stakeholder_type == "FACULTY"),
            sum(1 for t in targets if t.stakeholder_type == "STUDENT_GROUP"),
        )
        return targets

    @staticmethod
    def _compose_faculty_message(faculty_name: str, change: SlotChange) -> str:
        lines = [
            f"[VFSTR Timetable Notice]",
            f"Dear {faculty_name},",
            "",
            change.human_summary,
        ]
        if change.is_room_change:
            lines.append(f"New Venue: {change.new_room or 'TBD'}")
        lines += ["", "Please acknowledge this change in the ACSE portal."]
        return "\n".join(lines)

    @staticmethod
    def _compose_student_message(section: str, change: SlotChange) -> str:
        lines = [
            f"[VFSTR Schedule Update — {section}]",
            "",
            change.human_summary,
        ]
        if change.is_room_change and change.new_room:
            lines.append(f"📍 New Venue: {change.new_room}")
        if change.change_type == "CANCELLED":
            lines.append("⚠️ This class has been CANCELLED. No attendance required.")
        return "\n".join(lines)
