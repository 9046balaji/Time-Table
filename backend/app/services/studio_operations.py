from collections import Counter, defaultdict

from sqlalchemy import select
from app.models.faculty import Faculty
from app.models.institutional_slot_lock import InstitutionalSlotLock
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from backend.solver.constraints import ExamRules


async def operational_report(db, kind, version_id, scope=None, compare_id=None):
    from app.core.tenant_context import current_institution_id
    tenant_id = (getattr(db, "info", {}) or {}).get("institution_id") or current_institution_id()
    version_stmt = select(TimetableVersion).where(TimetableVersion.id == version_id)
    if tenant_id is not None:
        version_stmt = version_stmt.where(TimetableVersion.institution_id == tenant_id)
    version = (await db.execute(version_stmt)).scalar_one_or_none()
    if version is None:
        raise ValueError("The selected timetable version does not exist")
    tenant_id = int(version.institution_id)
    entries = (await db.execute(
        select(TimetableEntry, TimeSlot, Section, Subject, Room)
        .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
        .join(Section, TimetableEntry.section_id == Section.id)
        .outerjoin(Subject, TimetableEntry.subject_id == Subject.id)
        .outerjoin(Room, TimetableEntry.room_id == Room.id)
        .where(TimetableEntry.timetable_version_id == version_id, TimetableEntry.institution_id == tenant_id)
    )).all()
    from app.services.version_calendar_scope import resolve_all_version_calendar_slots
    version_slots = await resolve_all_version_calendar_slots(
        db, institution_id=tenant_id, version_id=int(version_id)
    )
    slots = {
        (str(getattr(s, "shift_code", None) or "").strip().upper(), s.day, s.period)
        for s in version_slots if s.period is not None and not s.is_blocked
    }
    scoped = [row for row in entries if not scope or row[2].name == scope]
    if kind == "protected":
        year = None
        if scope:
            year = await db.scalar(
                select(Section.year_level)
                .where(Section.institution_id == tenant_id, Section.name == scope)
                .limit(1)
            )
            if year is None:
                raise ValueError("The selected section does not exist")
        locks = (
            await db.scalars(
                select(InstitutionalSlotLock).where(
                    InstitutionalSlotLock.institution_id == tenant_id,
                    InstitutionalSlotLock.is_active.is_(True),
                )
            )
        ).all()
        return [{"Day": row.day, "Period": row.period, "Protection": row.lock_type.replace("_", " ").title(),
                 "Applies to": f"Year {row.target_year_level}" if row.target_year_level else "All sections",
                 "Reason": row.description or "Reserved by institutional policy"}
                for row in locks if year is None or row.target_year_level in (None, year)]
    if kind == "rooms":
        booked = defaultdict(set)
        for entry, slot, _, _, room in scoped:
            if room and slot.period:
                shift = str(getattr(slot, "shift_code", None) or "").strip().upper()
                booked[room.id].update(
                    (shift, slot.day, p)
                    for p in range(slot.period, slot.period + (entry.span_periods or 1))
                )
        return [{"Room": r.code, "Building": r.block, "Type": r.room_type, "Seats": r.capacity,
                 "Booked periods": len(booked[r.id] & slots), "Unbooked periods": len(slots - booked[r.id])}
                for r in (
                    await db.scalars(
                        select(Room).where(
                            Room.institution_id == tenant_id,
                            Room.is_available.is_(True),
                        )
                    )
                ).all()
                if "virtual" not in r.room_type.lower()]
    curriculum = (await db.execute(
        select(SectionSubject, Section, Subject)
        .join(Section, SectionSubject.section_id == Section.id)
        .join(Subject, SectionSubject.subject_id == Subject.id)
        .where(
            SectionSubject.institution_id == tenant_id,
            Section.institution_id == tenant_id,
            Subject.institution_id == tenant_id,
        )
    )).all()
    if kind == "curriculum":
        assigned = defaultdict(set)
        for e, slot, sec, subject, _ in scoped:
            if subject and slot.period:
                assigned[sec.id, subject.id, e.entry_type].update(
                    (str(getattr(slot, "shift_code", None) or "").strip().upper(), slot.day, p)
                    for p in range(slot.period, slot.period + (e.span_periods or 1)))
        return [{"Section": sec.name, "Course": subject.code, "Component": label,
                 "Required": required, "Assigned": actual, "Difference": actual - required}
                for row, sec, subject in curriculum if not scope or sec.name == scope
                for component, label, required in (
                    ("L", "Lecture", row.lecture_slots_needed),
                    ("T", "Tutorial", row.tutorial_slots_needed),
                    ("P", "Practical", row.lab_slots_needed))
                for actual in [len(assigned[sec.id, subject.id, component])] if required or actual]
    faculty = {
        f.id: f
        for f in (
            await db.scalars(select(Faculty).where(Faculty.institution_id == tenant_id))
        ).all()
    }
    if kind == "coverage":
        linked, courses = defaultdict(set), {}
        for row, sec, subject in curriculum:
            if (scope and sec.name != scope) or subject.slot_type in ExamRules.NON_ASSESSMENT_TYPES:
                continue
            courses[subject.id] = subject
            linked[subject.id].update(fid for fid in (row.lecture_faculty_id, row.tutorial_faculty_id,
                row.lab_lead_faculty_id, *(row.lab_co_faculty_ids or [])) if fid in faculty)
        return [{"Course": s.code, "Title": s.full_name, "Recorded instructors": len(linked[s.id]),
                 "Instructors": "; ".join(sorted(faculty[f].name for f in linked[s.id])),
                 "Coverage": "No instructor recorded" if not linked[s.id] else "Single instructor" if len(linked[s.id]) == 1 else "Multiple instructors"}
                for s in courses.values()]
    if kind == "faculty":
        by_entry = {e.id: (e, slot) for e, slot, *_ in entries}
        links = defaultdict(set)
        if by_entry:
            for entry_id, faculty_id in (await db.execute(select(
                TimetableEntryFaculty.timetable_entry_id, TimetableEntryFaculty.faculty_id
            ).join(TimetableEntry).where(
                TimetableEntry.timetable_version_id == version_id,
                TimetableEntry.institution_id == tenant_id,
            ))).all():
                links[entry_id].add(faculty_id)
        busy = defaultdict(set)
        for entry_id, (entry, slot) in by_entry.items():
            if slot.period:
                shift = str(getattr(slot, "shift_code", None) or "").strip().upper()
                for fid in links[entry_id] | set(entry.faculty_ids or []):
                    busy[fid].update(
                        (shift, slot.day, p)
                        for p in range(slot.period, slot.period + (entry.span_periods or 1))
                    )
        result = []
        for f in faculty.values():
            from app.services.faculty_availability import faculty_slots_available
            available = {
                (shift, d, p) for shift, d, p in slots
                if faculty_slots_available(
                    f.availability, d, [p],
                    academic_year_id=version.academic_year_id,
                    shift_code=shift,
                )
            }
            free = available - busy[f.id]
            cap = max(0, f.max_hours_per_week - (f.relief_hours or 0))
            booked_periods = len(busy[f.id] & slots)
            result.append({"Faculty": f.name, "Booked periods": booked_periods,
                           "Weekly limit": cap, "Remaining workload": cap - booked_periods,
                           "Free periods": "; ".join(
                               f"{shift} {d} P{p}"
                               for shift, d, p in sorted(
                                   free,
                                   key=lambda x: (("MON","TUE","WED","THU","FRI","SAT","SUN").index(x[1]), x[2], x[0]),
                               )
                           )})
        return result
    if kind == "comparison":
        compare_stmt = select(TimetableVersion).where(
            TimetableVersion.id == compare_id,
            TimetableVersion.institution_id == tenant_id,
        ) if compare_id is not None else None
        compare_version = (await db.execute(compare_stmt)).scalar_one_or_none() if compare_stmt is not None else None
        if compare_version is None:
            raise ValueError("Select an existing version to compare")
        def snapshot(rows):
            return Counter((sec.name, subject.code if subject else e.raw_subject_text or "",
                str(getattr(slot, "shift_code", None) or "").strip().upper(), slot.day,
                slot.period or 0, room.code if room else e.raw_room_text or "", e.entry_type,
                "; ".join(sorted(faculty[f].name for f in (e.faculty_ids or []) if f in faculty)))
                for e, slot, sec, subject, room in rows if not scope or sec.name == scope)
        other = (await db.execute(
            select(TimetableEntry, TimeSlot, Section, Subject, Room)
            .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
            .join(Section, TimetableEntry.section_id == Section.id)
            .outerjoin(Subject, TimetableEntry.subject_id == Subject.id)
            .outerjoin(Room, TimetableEntry.room_id == Room.id)
            .where(
                TimetableEntry.timetable_version_id == compare_id,
                TimetableEntry.institution_id == tenant_id,
            ))).all()
        before, after = snapshot(entries), snapshot(other)
        return [dict(zip(("Section", "Course", "Shift", "Day", "Period", "Room", "Type", "Faculty"), key),
                     Change=label, Count=count)
                for delta, label in [(before-after, "Removed"), (after-before, "Added")]
                for key, count in sorted(delta.items())]
    raise ValueError("Unknown report")
