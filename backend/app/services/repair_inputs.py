"""Build repair evidence from the authenticated timetable version, never its proposed edits."""
from collections import Counter
from datetime import date
import time

from sqlalchemy import select

from app.core.tenant_context import current_institution_id
from app.models.timetable import TimetableVersion
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.services.academic_policy_compiler import compile_approved_policy_snapshot, IncompleteAcademicPolicy
from app.services.version_calendar_scope import resolve_all_version_calendar_slots
from backend.solver.repair_pipeline import RepairInputs


def component_projection(requirements, subjects):
    from backend.solver.csat_solver import CPSATSolver
    from app.services.academic_policy_solver_bridge import build_credits_component_manifest
    expanded, demand = [], Counter()
    for r in requirements:
        code, slot, name = subjects[r.subject_id]
        slot = str(slot or "L").upper()
        kind = next((key for fn, key in (
            ("idp", "IDP"), ("library", "LIBRARY"), ("sl", "SL_EL"),
            ("counselling", "COUNSELLING"), ("minors", "MINORS"), ("oe", "OE"))
            if getattr(CPSATSolver, "is_"+fn+"_subject")(code, slot, name)),
            slot if slot in {"IIC","CRT","NPTEL","MOOC","COUNSELLING","MINORS","HONORS","M_H"} else "L")
        for activity, count in (("L", r.lecture_slots_needed), ("T", r.tutorial_slots_needed), ("P", r.lab_slots_needed)):
            if not count:
                continue
            component = kind if activity == "L" or kind == "IDP" else activity
            demand[str(r.section_id), str(r.subject_id), component] += count
            expanded.append(dict(section_id=r.section_id, subject_code=code, subject_type=component,
                                 activity_type=activity, total_slots_needed=count))
    return demand, build_credits_component_manifest(expanded, section_ids={r.section_id for r in requirements})


async def load_repair_inputs(db, version_id, entries, rooms, *, deadline, unavailable_rooms=()):
    from app.services.tool_registry import ToolRegistry
    from app.services.constraint_context_service import ConstraintContextService as constraints

    tenant = getattr(db, "info", {}).get("institution_id")
    active = current_institution_id()
    if tenant is None:
        tenant = active
    if type(tenant) is not int or tenant <= 0 or active not in (None, tenant) or db is None:
        return None
    if not entries or not rooms or any(e.get("institution_id") != tenant for e in entries):
        return None
    year = (await db.execute(select(TimetableVersion.academic_year_id).where(
        TimetableVersion.id == version_id, TimetableVersion.institution_id == tenant
    ))).scalar_one_or_none()
    if not year:
        return None
    slots = await resolve_all_version_calendar_slots(db, institution_id=tenant, version_id=version_id)
    calendar = [dict(id=s.id, day=s.day, period=s.period, shift_id=s.shift_code,
                     start_time=str(s.start_time), end_time=str(s.end_time), is_blocked=s.is_blocked)
                for s in slots if s.period is not None]
    sections = (await db.execute(select(Section).where(
        Section.institution_id == tenant, Section.academic_year_id == year, Section.is_active.is_(True)
    ))).scalars().all()
    ids = {s.id for s in sections}
    if not calendar or not ids or any(e.get("section_id") not in ids for e in entries):
        return None
    demand = Counter()
    requirements = (await db.execute(select(SectionSubject).where(
        SectionSubject.institution_id == tenant, SectionSubject.section_id.in_(ids)
    ))).scalars().all()
    for r in requirements:
        for activity, count in (("L", r.lecture_slots_needed), ("T", r.tutorial_slots_needed), ("P", r.lab_slots_needed)):
            if count and count > 0:
                demand[str(r.section_id), str(r.subject_id), activity] += count
    if not demand:
        return None
    try:
        policy = await compile_approved_policy_snapshot(
            db, institution_id=tenant, academic_year_id=year, as_of=date.today(),
            section_ids=ids, year_levels={s.year_level for s in sections if s.year_level is not None},
        )
    except IncompleteAcademicPolicy:
        return None
    # A digest alone cannot establish per-component demand at resume. Rebuild
    # from tenant-owned requirements, never from a proposed schedule. Only
    # supply this projection when it matches the complete approved manifest.
    from sqlalchemy import text
    from app.services.academic_policy_solver_bridge import credits_manifest_sha256
    credits = (policy.get("CREDITS") or {}).get("parameters", {})
    manifest = []
    period_rows = {}
    source_components = {}
    virtual = {}
    relief = []
    caps, subject_codes = {}, {}
    if credits.get("component_manifest_sha256"):
        subjects = {sid: (code, slot, name) for sid,code,slot,name in (await db.execute(text(
            "SELECT id, code, slot_type, full_name FROM subjects WHERE institution_id=:tenant "
            "AND id = ANY(CAST(:ids AS integer[]))"
        ), {"tenant": tenant, "ids": sorted({r.subject_id for r in requirements})})).all()}
        if any(r.subject_id not in subjects for r in requirements):
            return None
        demand, manifest = component_projection(requirements, subjects)
        if (len(manifest) != credits.get("component_count")
                or credits_manifest_sha256(manifest).upper() != credits["component_manifest_sha256"].upper()):
            return None
        from backend.solver.activity_classification import is_self_directed_activity
        from app.api.v1.wizard_solve import _is_pseudo_or_section_faculty, _configured_daily_faculty_cap
        subject_codes = {sid: row[0] for sid, row in subjects.items()}
        from app.services.academic_policy_solver_bridge import build_relief_faculty_manifest
        names = {" ".join(s.name.strip().casefold().split()) for s in sections}
        staff = (await db.execute(text("""
            SELECT id,name,cadre,designation,relief_hours,max_daily_classes FROM faculty
            WHERE institution_id=:tenant AND name IS NOT NULL
        """), dict(tenant=tenant))).all()
        relief = build_relief_faculty_manifest({
            fid: dict(cadre=str(cadre or designation or "").strip(), relief_periods=max(0,int(hours or 0)))
            for fid,name,cadre,designation,hours,_ in staff
            if name.strip() and not _is_pseudo_or_section_faculty(name.strip(),names)
        })
        caps = {name.strip(): _configured_daily_faculty_cap(limit)
                for _,name,_,_,_,limit in staff
                if name.strip() and not _is_pseudo_or_section_faculty(name.strip(),names)}
        rows = (await db.execute(text("""
            SELECT e.id,e.section_id,e.subject_id,e.entry_type,e.span_periods,r.id,r.code,r.room_type
            FROM timetable_entries e LEFT JOIN rooms r ON r.id=e.room_id AND r.institution_id=e.institution_id
            WHERE e.institution_id=:tenant AND e.timetable_version_id=:version
        """), dict(tenant=tenant,version=version_id))).all()
        counts = Counter((str(sid),str(sub),typ) for _,sid,sub,typ,*_ in rows)
        for eid,sid,sub,typ,span,rid,room,rtype in rows:
            key = str(sid),str(sub),typ
            if typ == "IDP" and sub in subjects:
                kinds = {m["component_type"] for m in manifest if m["section_id"] == sid
                         and m["subject_code"] == subjects[sub][0].strip().upper()
                         and m["component_type"] in ("L","P")}
                if len(kinds) == 1:
                    source_components[str(eid)] = next(iter(kinds))
            if span and span > 1 and counts[key] == demand[key]:
                period_rows[str(eid)] = span
            if str(rtype).lower() == "virtual_room" and sub in subjects:
                code,slot,name = subjects[sub]
                if is_self_directed_activity(slot,code,name):
                    virtual[str(eid)] = (room,rid)
    await constraints.refresh_if_needed(db)
    faculty = await ToolRegistry.get_faculty(db)
    if time.monotonic() >= deadline or not faculty:
        return None
    years = {s.id: s.year_level for s in sections}
    minors = (policy.get("MINORS") or {}).get("parameters", {})
    participating = {sid for sid,_,kind in demand if kind in {"MINORS","HONORS","M_H"}}
    locks = constraints.get_slot_locks()
    frozen = set(virtual) | {str(e["id"]) for e in entries if e.get("locked") or e.get("is_locked")}
    for e in entries:
        if any(lock["day"] == e["day"] and
               lock["target_year_level"] in (None, years[e["section_id"]]) and
               e["period"] <= lock["period"] < e["period"] + (
                   1 if str(e["id"]) in period_rows else int(e.get("span_periods") or 1))
               for lock in locks):
            frozen.add(str(e["id"]))
    room_profiles = (
        constraints.get_room_profiles()
        if hasattr(constraints, "get_room_profiles")
        else {}
    ) or {}
    section_profiles = (
        constraints.get_section_profiles()
        if hasattr(constraints, "get_section_profiles")
        else {}
    ) or {}
    subject_profiles = (
        constraints.get_subject_profiles()
        if hasattr(constraints, "get_subject_profiles")
        else {}
    ) or {}
    enriched_rooms = []
    for _r in rooms:
        _r_copy = dict(_r)
        _rp = room_profiles.get(_r.get("id")) or room_profiles.get(str(_r.get("id"))) or {}
        if "is_ada_accessible" in _rp and "is_ada_accessible" not in _r_copy:
            _r_copy["is_ada_accessible"] = bool(_rp["is_ada_accessible"])
        enriched_rooms.append(_r_copy)
    context = dict(
        institution_id=tenant, academic_year_id=year, version_id=version_id,
        approved_policy_snapshot=policy, allow_dynamic_calendar=True,
        credits_source_manifest=manifest, relief_source_manifest=relief,
        period_rows=period_rows, virtual_assignments=virtual,
        source_components=source_components,
        subject_codes=subject_codes, faculty_daily_caps=caps,
        minors_honors_scope_mode=minors.get("scope_mode") or "section_enrollment",
        minors_honors_participating_sections=sorted(participating),
        sections=[dict(id=s.id, name=s.name, strength=s.strength, student_count=s.strength) for s in sections],
        section_years_by_id=years, slot_locks=locks,
        room_profiles=room_profiles, section_profiles=section_profiles, subject_profiles=subject_profiles,
        section_batches=constraints.get_section_batches(), combined_groups=constraints.get_combined_cohorts(),
        rooms=[*enriched_rooms, *(dict(id=rid, code=code, room_type="virtual_room", is_available=False)
                         for code,rid in sorted(set(virtual.values())) if not any(r.get("id")==rid for r in rooms))],
        unavailable_rooms=tuple(unavailable_rooms),
        faculty_availability={str(f["id"]):f.get("availability") for f in faculty},
        operating_days=sorted({s["day"] for s in calendar}), max_period=max(s["period"] for s in calendar),
        locked_entry_ids=frozen,
        deadline_monotonic=deadline, required_demand=dict(demand),
    )
    return RepairInputs(calendar, dict(demand), context)
