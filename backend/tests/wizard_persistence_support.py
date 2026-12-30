"""Synthetic institutional-policy boundary for wizard persistence tests only.

This is NOT an implementation of academic approval. The production matrix keeps
unknown policies blocked. These integration fixtures isolate persistence after
a policy decision, while retaining real demand, clash, capacity and span checks.
"""
import pytest_asyncio
from sqlalchemy import select


async def ensure_synthetic_calendar(
    db, *, institution_id: int, academic_year_id: int,
    working_days: tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT"),
    daily_periods: int = 8,
) -> None:
    """Persist a complete, internally consistent calendar for a test tenant."""
    from datetime import date, time
    from app.models.institution import Institution
    from app.models.academic_year import AcademicYear
    from app.models.campus import CalendarShift
    from app.models.time_slot import TimeSlot

    institution = await db.get(Institution, institution_id)
    if institution is None:
        institution = Institution(
            id=institution_id, name=f"Synthetic Institution {institution_id}",
            short_name=f"SYNTH-{institution_id}", working_days=list(working_days),
            daily_periods=daily_periods, period_duration_minutes=50,
        )
        db.add(institution)
    else:
        institution.working_days = list(working_days)
        institution.daily_periods = daily_periods
    year = await db.get(AcademicYear, academic_year_id)
    if year is None:
        db.add(AcademicYear(
            id=academic_year_id, institution_id=institution_id, year=2026,
            semester=1, label="Synthetic test year", is_current=True,
            start_date=date(2026, 7, 1), end_date=date(2027, 6, 30),
        ))
    else:
        year.institution_id = institution_id
    shift = (await db.execute(select(CalendarShift).where(
        CalendarShift.institution_id == institution_id,
        CalendarShift.academic_year_id == academic_year_id,
        CalendarShift.code == "REGULAR",
    ))).scalar_one_or_none()
    if shift is None:
        db.add(CalendarShift(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            code="REGULAR",
            name="Synthetic Regular",
            start_time=time(8, 15),
            end_time=time(16, 5),
            expected_working_days=list(working_days),
            expected_periods_by_day={day: list(range(1, daily_periods + 1)) for day in working_days},
            is_default=True,
            is_active=True,
        ))
    existing = (await db.execute(select(TimeSlot).where(
        TimeSlot.institution_id == institution_id,
    ))).scalars().all()
    period_times = [((8, 15), (9, 5)), ((9, 5), (9, 55)), ((10, 10), (11, 0)),
                    ((11, 0), (11, 50)), ((11, 50), (12, 40)), ((13, 40), (14, 30)),
                    ((14, 30), (15, 20)), ((15, 20), (16, 5))]
    coordinates = {}
    for row in existing:
        if row.period is None:
            continue
        coordinate = (str(row.day).upper()[:3], int(row.period))
        coordinates.setdefault(coordinate, row)
    for (day, period), row in coordinates.items():
        if day not in working_days or period > daily_periods:
            continue
        start, end = period_times[period - 1]
        row.start_time, row.end_time = time(*start), time(*end)
        row.institution_id = institution_id
    for day in working_days:
        for period in range(1, daily_periods + 1):
            if (day, period) in coordinates:
                continue
            start, end = period_times[period - 1]
            db.add(TimeSlot(
                institution_id=institution_id, day=day, period=period,
                slot_label=f"P{period}",
                start_time=time(*start), end_time=time(*end), is_blocked=False,
            ))
    await db.flush()


async def seed_approved_policy_bundle(
    db,
    *,
    institution_id: int,
    academic_year_id: int,
    section_ids: set[int],
    year_levels: set[int],
    quota_by_section: dict[int, int],
    working_days: tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT"),
    daily_periods: int = 8,
    policy_overrides: dict[str, dict] | None = None,
    program_codes: list[str] | None = None,
    components: list[str] | None = None,
) -> None:
    """Create test policy authority through the persisted P02 decision service.

    This helper is for synthetic test institutions only. Every proposal is
    recorded, reviewed by an editor, and approved by a different admin through
    the same service path used by the API; runtime code never consumes a
    caller-supplied trust flag or policy ID.
    """
    from datetime import date, timedelta
    from app.models.campus import AcademicRegulation
    from app.models.user import User
    from app.schemas.academic_policy import PolicyProposal, PolicyScope, PolicyTopic, PolicyDecision
    from app.services.academic_policy_service import AcademicPolicyService

    db.info["institution_id"] = institution_id
    existing_reg = (await db.execute(
        select(AcademicRegulation).where(
            AcademicRegulation.institution_id == institution_id,
            AcademicRegulation.is_active.is_(True),
        )
    )).scalars().first()
    if existing_reg is None:
        db.add(AcademicRegulation(
            institution_id=institution_id,
            code=f"SYNTH-REG-{institution_id}",
            name="Synthetic Test Regulation",
            min_weekly_periods=1,
            max_weekly_periods=168,
            default_lab_block_size=2,
            max_lab_block_size=2,
            is_active=True,
        ))
        await db.flush()
    proposer_email = f"synthetic-policy-proposer-{institution_id}@test.invalid"
    reviewer_email = f"synthetic-policy-reviewer-{institution_id}@test.invalid"
    approver_email = f"synthetic-policy-approver-{institution_id}@test.invalid"
    for email, role in (
        (proposer_email, "DEPT_COORDINATOR"),
        (reviewer_email, "HOD"),
        (approver_email, "ADMIN"),
    ):
        exists = (await db.execute(
            select(User).where(User.institution_id == institution_id, User.email == email)
        )).scalar_one_or_none()
        if exists is None:
            db.add(User(institution_id=institution_id, email=email, password_hash="test-only",
                        role=role, is_active=True))
    await db.flush()
    proposer_claims = {"sub": proposer_email, "institution_id": institution_id, "role": "DEPT_COORDINATOR"}
    reviewer_claims = {"sub": reviewer_email, "institution_id": institution_id, "role": "HOD"}
    approver_claims = {"sub": approver_email, "institution_id": institution_id, "role": "ADMIN"}
    params = {
        "COUNSELLING": {"applicable": False,
                         "not_applicable_reason": "Synthetic fixture has no counselling component demand."},
        "YEAR3_SL": {"applicable": False, "not_applicable_reason": "Synthetic fixture scope contains no year III sections."},
        "YEAR4_SL": {"applicable": False, "not_applicable_reason": "Synthetic fixture scope contains no year IV sections."},
        "CREDITS": {"applicable": False, "not_applicable_reason": "Synthetic fixture supplies explicit scheduled period demand and contains no credit-bearing curriculum fields."},
        "LIBRARY": {"required_periods_by_section": {str(sid): 0 for sid in section_ids},
                    "allowed_days": list(working_days), "allowed_periods": list(range(1, daily_periods + 1))},
        # Current CP-SAT hard-codes Saturday P8 as blocked, so the fixture
        # approves only the semantics that solver and independent checker share.
        "SAT_P8": {"blocked": True, "day": "SAT", "period": 8},
        "LAB_SPAN": {"max_continuous_periods": 2},
        "WEEKLY_QUOTAS": {"periods_by_section": {str(sid): quota_by_section[sid] for sid in section_ids}},
        "MINORS": {"applicable": False, "not_applicable_reason": "Synthetic fixture has no minors/honors cohorts."},
        "GPU_ROOMS": {"applicable": False, "not_applicable_reason": "GPU-room policy is outside this synthetic test scope."},
        "TAS": {"required_joint_sessions": [], "not_applicable_reason": "Synthetic test sections have no joint cohorts."},
        "RELIEF": {"applicable": False, "not_applicable_reason": "Synthetic fixture has no administrative relief appointments or workload policy authority."},
        "BELL_TIMES": {"working_days": list(working_days), "daily_periods": daily_periods,
                        "periods": [{"day": day, "period": period}
                                    for day in working_days for period in range(1, daily_periods + 1)]},
    }
    for topic, override in (policy_overrides or {}).items():
        if topic not in params or not isinstance(override, dict):
            raise ValueError(f"Invalid synthetic policy override for {topic}")
        params[topic] = dict(override)
    scope = PolicyScope(section_ids=sorted(section_ids), cohort_years=sorted(year_levels),
                        program_codes=program_codes or [], components=components or [])
    for topic in PolicyTopic:
        proposer = AcademicPolicyService(db, proposer_claims)
        reviewer = AcademicPolicyService(db, reviewer_claims)
        approved_by = AcademicPolicyService(db, approver_claims)
        version = await proposer.propose(PolicyProposal(
            academic_year_id=academic_year_id,
            topic=topic,
            scope=scope,
            rule_version="synthetic-test-v1",
            effective_from=date.today(),
            effective_to=date.today() + timedelta(days=365),
            parameters=params[topic.value],
            source_authority="Synthetic test authority; not institutional policy",
            reason="Isolated acceptance fixture requiring persisted P02 approval evidence",
        ))
        await db.commit()
        await reviewer.decide(version["id"], PolicyDecision(
            action="REVIEWED", expected_sequence=1,
            reason="Synthetic test review by an independent editor",
            source_evidence="Synthetic isolated fixture",
        ))
        await db.commit()
        await approved_by.decide(version["id"], PolicyDecision(
            action="APPROVED", expected_sequence=2,
            reason="Synthetic test approval by a separate authorized administrator",
            source_evidence="Synthetic isolated fixture",
        ))
        await db.commit()


async def configure_wizard_source_demand(
    *, section_names: list[str], assignments: list[dict],
    institution_id: int = 1, academic_year_id: int = 1,
    policy_overrides: dict[str, dict] | None = None,
) -> None:
    """Seed canonical L/T/P source rows and matching synthetic quota authority.

    Wizard integration tests use this to make their deliberately small request
    curriculum agree with persisted SectionSubject rows. The production route
    remains responsible for rejecting any disagreement.
    """
    from sqlalchemy import delete, select
    from app.core.database import async_session_factory
    from app.models.faculty import Faculty
    from app.models.section import Section
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject

    async with async_session_factory() as db:
        sections = (await db.execute(select(Section).where(Section.name.in_(section_names)))).scalars().all()
        if {row.name for row in sections} != set(section_names):
            raise AssertionError("Wizard fixture sections must exist before source demand is configured")
        await db.execute(delete(SectionSubject).where(SectionSubject.section_id.in_([row.id for row in sections])))
        grouped: dict[tuple[int, int], dict] = {}
        year_two = [row for row in sections if int(row.year_level or 0) == 2]
        if year_two and not any(
            str(item.get("subject_type", "")).upper() in {"LIB", "LIBRARY"}
            or "LIBRARY" in str(item.get("subject_code", "")).upper()
            for item in assignments
        ):
            # P02 requires one library period for each Year-II section. Keep
            # this self-directed synthetic demand explicit in both the request
            # and the canonical source rows.
            assignments.append({
                "subject_code": "LIBRARY", "subject_name": "Library",
                "subject_type": "LIBRARY", "weekly_hours": 1, "faculty_name": "",
            })
        for section in sections:
            for assignment in assignments:
                kind = str(assignment.get("subject_type", "")).upper()
                code = str(assignment.get("subject_code", "")).strip()
                if kind in {"LIB", "LIBRARY"} or "LIBRARY" in code.upper():
                    if int(section.year_level or 0) != 2:
                        continue
                    subject = await db.scalar(select(Subject).where(
                        Subject.institution_id == institution_id, Subject.code == "LIBRARY",
                    ))
                    if subject is None:
                        subject = Subject(institution_id=institution_id, code="LIBRARY",
                                          full_name="Library", slot_type="LIBRARY", is_lab=False)
                        db.add(subject)
                        await db.flush()
                    key = (int(section.id), int(subject.id))
                    grouped[key] = {
                        "institution_id": institution_id, "section_id": section.id,
                        "subject_id": subject.id, "lecture_slots_needed": 1,
                        "tutorial_slots_needed": 0, "lab_slots_needed": 0,
                        "lecture_faculty_id": None, "tutorial_faculty_id": None,
                        "lab_lead_faculty_id": None,
                    }
                    continue
                if kind not in {"L", "T", "P"}:
                    continue
                raw_code = code
                canonical_code = raw_code.split("(", 1)[0].strip() if "(" in raw_code else raw_code
                subject = await db.scalar(select(Subject).where(
                    Subject.institution_id == institution_id, Subject.code == canonical_code,
                ))
                if subject is None:
                    subject = Subject(
                        institution_id=institution_id, code=canonical_code,
                        full_name=str(assignment.get("subject_name") or raw_code),
                        slot_type=kind, is_lab=kind == "P",
                    )
                    db.add(subject)
                    await db.flush()
                key = (int(section.id), int(subject.id))
                row = grouped.setdefault(key, {
                    "institution_id": institution_id, "section_id": section.id,
                    "subject_id": subject.id, "lecture_slots_needed": 0,
                    "tutorial_slots_needed": 0, "lab_slots_needed": 0,
                    "lecture_faculty_id": None, "tutorial_faculty_id": None,
                    "lab_lead_faculty_id": None,
                    "lab_co_faculty_ids": [],
                })
                field = {"L": "lecture_slots_needed", "T": "tutorial_slots_needed", "P": "lab_slots_needed"}[kind]
                row[field] += int(assignment.get("weekly_hours", 0))
                faculty_name = assignment.get("faculty_name")
                if faculty_name:
                    faculty = await db.scalar(select(Faculty).where(Faculty.name == faculty_name))
                    if faculty is not None:
                        faculty_field = {"L": "lecture_faculty_id", "T": "tutorial_faculty_id", "P": "lab_lead_faculty_id"}[kind]
                        row[faculty_field] = faculty.id
                if kind == "P":
                    co_ids = []
                    for name in assignment.get("co_faculty", []) or []:
                        co_faculty = await db.scalar(select(Faculty).where(Faculty.name == name))
                        if co_faculty is not None and co_faculty.id not in co_ids:
                            co_ids.append(co_faculty.id)
                    row["lab_co_faculty_ids"] = co_ids
        for values in grouped.values():
            db.add(SectionSubject(**values))
        await db.flush()
        quotas = {int(section.id): sum(
            values[field] for values in grouped.values() if values["section_id"] == section.id
            for field in ("lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed")
        ) for section in sections}
        years = {int(row.year_level) for row in sections if row.year_level is not None}
        overrides = dict(policy_overrides or {})
        if year_two:
            overrides.setdefault("LIBRARY", {
                "required_periods_by_section": {
                    str(section.id): (1 if int(section.year_level or 0) == 2 else 0)
                    for section in sections
                },
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            })
        if 3 in years and any("MINORHONOR" in str(item.get("subject_code", "")).upper() for item in assignments):
            overrides.setdefault("MINORS", {"applicable": True, "weekdays": ["WED", "THU"], "periods": [7, 8]})
        await ensure_synthetic_calendar(db, institution_id=institution_id, academic_year_id=academic_year_id)
        await seed_approved_policy_bundle(
            db, institution_id=institution_id, academic_year_id=academic_year_id,
            section_ids=set(quotas), year_levels=years, quota_by_section=quotas,
            policy_overrides=overrides,
        )
        await db.commit()


@pytest_asyncio.fixture
async def wizard_persistence_prerequisites(monkeypatch):
    from app.core.database import async_session_factory
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.room import Room
    from app.models.section import Section
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot
    from datetime import time
    from backend.solver.conflict_checker import ConflictChecker

    async with async_session_factory() as session:
        department = Department(code="ACSE", name="Synthetic persistence test department")
        year = AcademicYear(year=2026, semester=1, label="Synthetic test semester", is_current=True)
        session.add_all([department, year])
        await session.flush()
        branch = Branch(code="AIML", name="Synthetic AIML", dept_id=department.id)
        session.add(branch)
        await session.flush()
        session.add_all([
            Section(name=f"{roman} AIML-{label}", label=label, year_level=level,
                    branch_id=branch.id, academic_year_id=year.id, strength=60)
            for roman, level in [("II", 2), ("III", 3)] for label in ["A", "B"]
        ])
        session.add_all([
            Room(code=code, room_type=kind, capacity=70, block="Block-VI", gpu_capable=kind == "gpu_lab")
            for code, kind in [("601", "classroom"), ("602", "classroom"),
                               ("AFTF-12", "gpu_lab"), ("AFTF-13", "gpu_lab")]
        ])
        session.add_all([
            Faculty(name=name, designation="Assistant Professor", dept_id=department.id)
            for name in ["Dr. S. Srikantha Reddy", "Dr. B. Sudha Rani", "P. Girija",
                         "K. Nikhitha", "Mr. Mahendra Varma", "Dr. Eva Patel",
                         "V. Amarnath", "A. Hruday Raj", "Dr. Faculty A", "Dr. Faculty B"]
        ])
        session.add_all([
            Subject(code=code, full_name=name, slot_type=kind, is_lab=kind == "P", dept_id=department.id)
            for code, name, kind in [
                ("DS", "Data Structures", "L"), ("AI", "Artificial Intelligence", "P"),
                ("DBMS", "Database Management Systems", "L"), ("DL", "Deep Learning", "P"),
                ("MINORHONOR", "Synthetic Minors Honors", "P"), ("SFCDS", "Statistical Foundations", "L"),
            ]
        ])
        periods = [((8, 15), (9, 5)), ((9, 5), (9, 55)), ((10, 10), (11, 0)),
                   ((11, 0), (11, 50)), ((11, 50), (12, 40)), ((13, 40), (14, 30)),
                   ((14, 30), (15, 20)), ((15, 20), (16, 5))]
        session.add_all([
            TimeSlot(day=day, period=number, slot_label=f"P{number}",
                     start_time=time(*start), end_time=time(*end), is_blocked=False)
            for day in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
            for number, (start, end) in enumerate(periods, 1)
        ])
        await session.commit()

        from wizard_persistence_support import ensure_synthetic_calendar
        await ensure_synthetic_calendar(session, institution_id=1, academic_year_id=year.id)

    original_matrix = ConflictChecker.generate_constraint_satisfaction_matrix
    observed = []

    def matrix_with_synthetic_policy_decision(checker, slots, demand_ledger=None, context=None):
        matrix = original_matrix(checker, slots, demand_ledger=demand_ledger, context=context)
        # Mock ONLY the external academic-policy decision boundary. Do not turn
        # physical/demand failures or missing recorded capacity into acceptance.
        policy_rule_codes = (
            "HC-09", "HC-12", "HC-13", "HC-14", "HC-15",
            "P02-SAT-P8", "P02-LAB-SPAN", "P02-GPU-ROOMS", "P02-BELL-TIMES",
        )
        for code in policy_rule_codes:
            rule = matrix["rules"][code]
            rule["status"] = "PASS"
            rule["violations_count"] = 0
            rule["details"] = []
            rule["evidence"] = "MOCK POLICY DECISION: synthetic persistence fixture only"
        hard = [rule for rule in matrix["rules"].values() if rule["category"] == "HARD"]
        matrix["is_valid"] = all(rule["status"] in {"PASS", "NOT_APPLICABLE"} for rule in hard)
        matrix["hard_rules_summary"].update(
            passed=sum(rule["status"] == "PASS" for rule in hard),
            not_evaluated=sum(rule["status"] == "NOT_EVALUATED" for rule in hard),
            partial=sum(rule["status"] == "PARTIAL" for rule in hard),
        )
        observed.append(matrix)
        return matrix

    monkeypatch.setattr(ConflictChecker, "generate_constraint_satisfaction_matrix", matrix_with_synthetic_policy_decision)
    yield observed


async def seed_published_timetable(
    db,
    *,
    version_id: int = 1,
    section_name: str = "II AIML-A",
    room_code: str = "604",
    extra_room_code: str = "605",
    faculty_name: str = "Dr. S. Srikantha Reddy",
    subject_code: str = "DS",
    year_level: int = 2,
    room_type: str = "CLASSROOM",
) -> int:
    """Seed a minimal valid tenant-owned published timetable version with a 6x8 calendar."""
    from datetime import date, time
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    if await db.get(Institution, 1) is None:
        db.add(Institution(
            id=1, name="Test Synthetic Inst", code="TSI",
            working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
            daily_periods=8,
        ))
        await db.flush()
    ay = AcademicYear(id=1, institution_id=1, year=2025, semester=1, label="2025-26", is_current=True)
    dept = Department(id=1, institution_id=1, code="CSE", name="CSE")
    branch = Branch(id=1, institution_id=1, dept_id=1, code="AIML", name="AIML")
    sec = Section(id=1, institution_id=1, branch_id=1, year_level=year_level, label="A", name=section_name, strength=60, academic_year_id=1)
    sub = Subject(id=1, institution_id=1, dept_id=1, code=subject_code, full_name="Data Structures", slot_type="L")
    fac = Faculty(id=1, institution_id=1, dept_id=1, employee_id="SYN01", name=faculty_name, designation="Professor", cadre="PROFESSOR", max_hours_per_week=16)
    fac2 = Faculty(id=2, institution_id=1, dept_id=1, employee_id="SYN02", name="Dr. Backup Faculty", designation="Assistant Professor", cadre="ASSISTANT_PROFESSOR", max_hours_per_week=16)
    r1 = Room(id=1, institution_id=1, dept_id=1, code=room_code, room_type=room_type, capacity=60, block="A", gpu_capable=True, is_available=True)
    r2 = Room(id=2, institution_id=1, dept_id=1, code=extra_room_code, room_type=room_type, capacity=60, block="A", gpu_capable=True, is_available=True)
    db.add_all([ay, dept, branch, sec, sub, fac, fac2, r1, r2])
    await db.flush()

    slots, teaching_slots, slot_id = [], [], 1
    for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT"):
        for period in range(1, 9):
            st, et = time(8 + period - 1, 0), time(8 + period - 1, 50)
            slots.append(TimeSlot(
                id=slot_id, institution_id=1, academic_year_id=1, shift_code="REGULAR",
                day=day, period=period, slot_label=f"P{period}", start_time=st, end_time=et,
                coordinate_span=1, is_blocked=False,
            ))
            teaching_slots.append({
                "id": slot_id, "day": day, "period": period, "slot_name": f"P{period}",
                "start_time": st.strftime("%H:%M"), "end_time": et.strftime("%H:%M"),
                "duration_minutes": 50, "coordinate_span": 1, "is_blocked": False,
            })
            slot_id += 1
    db.add_all(slots)
    await db.flush()

    snap = build_period_config_snapshot(
        institution_id=1, academic_year_id=1, shift_code="REGULAR",
        calendar_status="ACTIVE", teaching_slots=teaching_slots, blocked_intervals=[],
    )
    db.add(TimetableVersion(
        id=version_id, institution_id=1, academic_year_id=1, version_label=f"v{version_id}-synth",
        is_current=True, source="WIZARD", valid_from=date.today(), period_config_snapshot=snap,
    ))
    await db.flush()
    db.add(TimetableEntry(
        institution_id=1, timetable_version_id=version_id, section_id=1, subject_id=1,
        room_id=1, time_slot_id=1, faculty_ids=[1], entry_type="L", span_periods=1,
    ))
    await db.commit()
    return version_id
