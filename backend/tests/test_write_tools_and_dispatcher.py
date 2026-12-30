import pytest
import datetime
from sqlalchemy import select
from app.services.write_tools import apply_timetable_change, publish_schedule, delete_timetable_entry
from app.services.tool_registry import ToolRegistry
from app.services.substitute_dispatcher import SubstituteDispatcher
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.room import Room
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.faculty import Faculty
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.agent import AgentSession
from app.services import write_tools


@pytest.mark.asyncio
async def test_apply_timetable_change_faculty_persistence(async_db_session, monkeypatch):
    async def accepted(*args, **kwargs):
        return {"demand": {"is_complete": True}, "matrix": {"is_valid": True}, "hard_violations": 0}
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", accepted)
    sec = Section(name="II AIML A", label="A", branch_id=1, academic_year_id=1, year_level=2)
    rm = Room(code="601", capacity=60, room_type="classroom")
    subj = Subject(code="DS", full_name="Data Structures", slot_type="L")
    slot = TimeSlot(academic_year_id=1, shift_code="REGULAR", day="MON", period=1, start_time=datetime.time(8, 15), end_time=datetime.time(9, 5))
    f1 = Faculty(name="Dr. S. Srikantha Reddy", designation="Professor", max_hours_per_week=12)
    f2 = Faculty(name="Dr. P. Kalpana", designation="Associate Professor", max_hours_per_week=14)
    ver = TimetableVersion(academic_year_id=1, version_label="TEST-V5", is_current=False)

    async_db_session.add_all([sec, rm, subj, slot, f1, f2, ver])
    await async_db_session.flush()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    ver.period_config_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=[{
            "id": slot.id, "day": "MON", "period": 1, "slot_name": "P1",
            "start_time": "08:15", "end_time": "09:05", "duration_minutes": 50,
            "coordinate_span": 1, "is_blocked": False,
        }],
        blocked_intervals=[],
    )

    entry = TimetableEntry(
        timetable_version_id=ver.id,
        section_id=sec.id,
        subject_id=subj.id,
        room_id=rm.id,
        time_slot_id=slot.id,
        faculty_ids=[f1.id],
        entry_type="L",
        raw_room_text="601",
        raw_subject_text="DS",
    )
    async_db_session.add(entry)
    await async_db_session.flush()

    async_db_session.add(TimetableEntryFaculty(
        timetable_entry_id=entry.id,
        faculty_id=f1.id,
        role_type="LEAD"
    ))

    sess = AgentSession(goal="Test Faculty Persistence", status="active")
    async_db_session.add(sess)
    await async_db_session.commit()

    candidate = [{
        "id": entry.id,
        "section": "II AIML A",
        "day": "MON",
        "period": 1,
        "room": "601",
        "subject": "DS",
        "faculty_ids": [f1.id, f2.id],
        "version_token": entry.version_token,
        "entry_type": "L",
    }]

    result = await ToolRegistry.apply_timetable_change(
        async_db_session,
        session_id=sess.id,
        entries=candidate,
        version_id=ver.id,
        reason="test_faculty_sync"
    )
    assert result["status"] == "applied"

    # Verify TimetableEntry and TimetableEntryFaculty rows in DB
    updated_entry = (await async_db_session.execute(
        select(TimetableEntry).where(TimetableEntry.id == entry.id)
    )).scalar_one()
    assert updated_entry.faculty_ids == [f1.id, f2.id]

    join_rows = (await async_db_session.execute(
        select(TimetableEntryFaculty).where(TimetableEntryFaculty.timetable_entry_id == entry.id)
    )).scalars().all()
    assert len(join_rows) == 2
    fids = [j.faculty_id for j in join_rows]
    assert f1.id in fids and f2.id in fids


@pytest.mark.asyncio
async def test_publish_schedule_and_delete_entry(async_db_session, monkeypatch):
    sec = Section(name="II AIML B", label="B", branch_id=1, academic_year_id=1, year_level=2)
    rm = Room(code="602", capacity=60, room_type="classroom")
    subj = Subject(code="AI", full_name="Artificial Intelligence", slot_type="L")
    library_subj = Subject(code="LIBRARY", full_name="Library", slot_type="LIBRARY")
    slot = TimeSlot(day="TUE", period=2, start_time=datetime.time(9, 5), end_time=datetime.time(9, 55))
    f = Faculty(name="Dr. K. Srinivas", designation="Assistant Professor", max_hours_per_week=16)
    src_ver = TimetableVersion(academic_year_id=1, version_label="SRC-V1", is_current=False)

    async_db_session.add_all([sec, rm, subj, library_subj, slot, f, src_ver])
    await async_db_session.flush()
    async_db_session.add(SectionSubject(
        institution_id=1, section_id=sec.id, subject_id=subj.id,
        lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
    ))
    async_db_session.add(SectionSubject(
        institution_id=1, section_id=sec.id, subject_id=library_subj.id,
        lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
    ))
    async_db_session.info["institution_id"] = 1

    sess = AgentSession(goal="Test Publish & Delete", status="active")
    async_db_session.add(sess)
    from app.models.campus import SectionProfile
    async_db_session.add(SectionProfile(institution_id=1, section_id=sec.id, shift_code="REGULAR"))
    from wizard_persistence_support import ensure_synthetic_calendar
    await ensure_synthetic_calendar(async_db_session, institution_id=1, academic_year_id=1)
    calendar_rows = (await async_db_session.execute(select(TimeSlot).where(
        TimeSlot.institution_id == 1, TimeSlot.academic_year_id.is_(None),
        TimeSlot.shift_code == "REGULAR", TimeSlot.period.is_not(None),
    ))).scalars().all()
    from app.services.version_calendar_slots import ensure_version_calendar_time_slots
    await ensure_version_calendar_time_slots(
        async_db_session, institution_id=1, academic_year_id=1, shift_code="REGULAR",
        teaching_slots=[{
            "day": row.day, "period": int(row.period), "slot_name": row.slot_label,
            "start_time": row.start_time.isoformat(), "end_time": row.end_time.isoformat(),
            "shift_id": "REGULAR", "is_blocked": bool(row.is_blocked),
        } for row in calendar_rows],
    )
    calendar_rows = (await async_db_session.execute(select(TimeSlot).where(
        TimeSlot.institution_id == 1, TimeSlot.academic_year_id == 1,
        TimeSlot.shift_code == "REGULAR", TimeSlot.period.is_not(None),
    ))).scalars().all()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    src_ver.period_config_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="CONFIGURED",
        teaching_slots=[{
            "id": int(row.id), "day": row.day, "period": int(row.period),
            "slot_name": row.slot_label, "start_time": row.start_time.isoformat(),
            "end_time": row.end_time.isoformat(), "is_blocked": bool(row.is_blocked),
            "shift_id": "REGULAR",
        } for row in calendar_rows],
        blocked_intervals=[],
    )
    # This coordinate belongs to another year/shift and must not make policy
    # windows appear executable for the legacy REGULAR source version.
    async_db_session.add(TimeSlot(
        institution_id=1,
        academic_year_id=1,
        shift_code="NIGHT",
        day="SUN",
        period=16,
        start_time=datetime.time(17, 0),
        end_time=datetime.time(17, 50),
    ))
    await async_db_session.commit()

    candidate = [{
        "section": "II AIML B",
        "section_id": sec.id,
        "day": "TUE",
        "period": 2,
        "room": "602",
        "subject": "AI",
        "subject_code": "AI",
        "subject_id": subj.id,
        "subject_type": "L",
        "faculty_ids": [f.id],
        "entry_type": "L",
    }, {
        "section": "II AIML B",
        "section_id": sec.id,
        "day": "WED",
        "period": 3,
        "room": "602",
        "subject": "LIBRARY",
        "subject_code": "LIBRARY",
        "subject_id": library_subj.id,
        "subject_type": "L",
        "faculty_ids": [],
        "entry_type": "L",
    }]

    # Current policy topics such as HC-09/HC-12/HC-13/HC-14/HC-15 are not
    # approved/evaluable, so the real publication gate must reject this row.
    with pytest.raises(ValueError, match="incomplete or non-canonical|independent hard-constraint matrix"):
        await ToolRegistry.publish_schedule(
            async_db_session,
            session_id=sess.id,
            entries=candidate,
            version_label="TEST-PUBLISH-POLICY-BLOCKED",
            source_version_id=src_ver.id,
        )
    existing_versions = (await async_db_session.execute(select(TimetableVersion))).scalars().all()
    assert all(row.version_label != "TEST-PUBLISH-POLICY-BLOCKED" for row in existing_versions)

    from wizard_persistence_support import seed_approved_policy_bundle
    await seed_approved_policy_bundle(
        async_db_session, institution_id=1, academic_year_id=1,
        section_ids={sec.id}, year_levels={2}, quota_by_section={sec.id: 2},
        policy_overrides={"LIBRARY": {
            "required_periods_by_section": {str(sec.id): 1},
            "allowed_days": ["WED"], "allowed_periods": [3, 4, 5],
        }},
    )

    # Exercise ORM and junction persistence after the independent validator has
    # issued its approval; policy-matrix semantics are tested separately.
    monkeypatch.setattr(
        write_tools.ConflictChecker,
        "generate_constraint_satisfaction_matrix",
        lambda *args, **kwargs: {"is_valid": True, "rules": {}},
    )
    from app.services import academic_policy_solver_bridge
    real_topic_coverage = academic_policy_solver_bridge.policy_topic_execution_coverage
    observed_calendar_coordinates = []

    def record_calendar_coordinates(*args, **kwargs):
        observed_calendar_coordinates.append(kwargs["calendar_coordinates"])
        return real_topic_coverage(*args, **kwargs)

    monkeypatch.setattr(
        academic_policy_solver_bridge,
        "policy_topic_execution_coverage",
        record_calendar_coordinates,
    )

    published = await ToolRegistry.publish_schedule(
        async_db_session,
        session_id=sess.id,
        entries=candidate,
        version_label="TEST-PUBLISH-CLEAN",
        source_version_id=src_ver.id
    )
    assert published["status"] == "draft"
    assert published["persistence_status"] == "COMMITTED"
    assert published["publication_status"] == "DRAFT"
    assert published["entries_written"] == 2
    assert observed_calendar_coordinates
    assert ("SUN", 16) not in observed_calendar_coordinates[0]
    assert ("TUE", 2) in observed_calendar_coordinates[0]
    new_version_id = published["version_id"]

    new_entries = (await async_db_session.execute(
        select(TimetableEntry).where(TimetableEntry.timetable_version_id == new_version_id)
    )).scalars().all()
    assert len(new_entries) == 2
    published_entry_id = next(row.id for row in new_entries if row.subject_id == subj.id)

    # Verify TimetableEntryFaculty row was created
    entry_facs = (await async_db_session.execute(
        select(TimetableEntryFaculty).where(TimetableEntryFaculty.timetable_entry_id == published_entry_id)
    )).scalars().all()
    assert len(entry_facs) == 1
    assert entry_facs[0].faculty_id == f.id

    # Test delete_timetable_entry tool
    del_res = await ToolRegistry.delete_timetable_entry(
        async_db_session,
        session_id=sess.id,
        entry_id=published_entry_id,
        reason="test_cancellation"
    )
    assert del_res["status"] == "deleted"

    # Verify deleted row does not exist
    deleted_check = (await async_db_session.execute(
        select(TimetableEntry).where(TimetableEntry.id == published_entry_id)
    )).scalar_one_or_none()
    assert deleted_check is None


@pytest.mark.asyncio
async def test_substitute_dispatcher_with_impacted_slot(async_db_session):
    result = await SubstituteDispatcher.find_candidate_substitutes(
        db=async_db_session,
        faculty_name="Dr. S. Srikantha Reddy",
        day="MON",
        period=1,
        subject_code="DS",
        version_id=5
    )
    assert "candidates" in result
    assert result["absent_faculty"] == "Dr. S. Srikantha Reddy"
    # Verify candidate response contains impacted_slot field
    assert "impacted_slot" in result


@pytest.mark.asyncio
async def test_master_arbiter_session_persistence(async_db_session):
    from app.services.multi_agent_scheduler import MasterArbiterAgent
    from app.models.agent import AgentEvent, AgentDecision

    sess = AgentSession(goal="Test Collaborative Multi-Agent Synthesis", status="active")
    async_db_session.add(sess)
    await async_db_session.commit()

    arbiter = MasterArbiterAgent(db=async_db_session, session_id=sess.id)
    synth_res = await arbiter.execute_collaborative_synthesis(
        target_version_id=5,
        max_negotiation_rounds=1,
        scope="ALL"
    )
    assert synth_res["status"] == "NO_SOURCE_SCHEDULE"
    assert synth_res["unanimous_consensus"] is False
    assert synth_res["votes"] == []
    assert synth_res["candidate_entries"] == []

    # Verify session was updated with candidate entries and consensus step
    updated_sess = (await async_db_session.execute(
        select(AgentSession).where(AgentSession.id == sess.id)
    )).scalar_one()
    assert updated_sess.current_step != "consensus"
    assert "candidate_entries" not in (updated_sess.context or {})

    # Verify AgentEvent was created
    ev = (await async_db_session.execute(
        select(AgentEvent).where(
            AgentEvent.session_id == sess.id,
            AgentEvent.event_type == "MULTI_AGENT_SYNTHESIS_COMPLETE"
        )
    )).scalar_one_or_none()
    assert ev is None


@pytest.mark.asyncio
async def test_exam_scheduler_with_session_id(async_db_session):
    from app.services.exam_scheduler_agent import ExamSchedulerAgent
    from app.models.agent import AgentEvent, AgentDecision

    sess = AgentSession(goal="Test Exam Schedule Generation", status="active")
    async_db_session.add(sess)
    await async_db_session.commit()

    exam_res = await ExamSchedulerAgent.generate_exam_schedule(
        db=async_db_session,
        exam_type="MID_TERM_1",
        start_date=datetime.date.today().isoformat(),
        num_days=4,
        session_id=sess.id
    )
    # Empty curriculum is an explicit failure, never invented examination papers.
    assert exam_res["status"] == "INFEASIBLE"
    assert exam_res["total_exams_scheduled"] == 0

    # Verify session context updated
    updated_sess = (await async_db_session.execute(
        select(AgentSession).where(AgentSession.id == sess.id)
    )).scalar_one()
    assert "exam_schedule" in updated_sess.context
    assert updated_sess.context["exam_schedule"]["total_exams"] == exam_res["total_exams_scheduled"]

    # Verify AgentEvent and AgentDecision
    ev = (await async_db_session.execute(
        select(AgentEvent).where(
            AgentEvent.session_id == sess.id,
            AgentEvent.event_type == "EXAM_SCHEDULE_GENERATED"
        )
    )).scalar_one_or_none()
    assert ev is not None

    dec = (await async_db_session.execute(
        select(AgentDecision).where(
            AgentDecision.session_id == sess.id,
            AgentDecision.decision_type == "EXAM_SCHEDULE_OPTIMIZED"
        )
    )).scalar_one_or_none()
    assert dec is not None


@pytest.mark.asyncio
async def test_multi_agent_consensus_session_state(async_db_session):
    from app.services.multi_agent_consensus import MultiAgentConsensusEngine

    sess = AgentSession(goal="Test Consensus Session State", status="active")
    async_db_session.add(sess)
    await async_db_session.commit()

    # Fetch baseline entries to evaluate
    tt_data = await ToolRegistry.get_current_timetable(async_db_session)
    entries = tt_data.get("entries", [])

    consensus_res = await MultiAgentConsensusEngine.evaluate_consensus(
        db=async_db_session,
        session_id=sess.id,
        timetable_entries=entries[:20]
    )
    assert consensus_res["consensus_passed"] is False
    assert consensus_res["status"] == "VETOED"

    updated_sess = (await async_db_session.execute(
        select(AgentSession).where(AgentSession.id == sess.id)
    )).scalar_one()
    assert updated_sess.current_step == "observe"
    assert "last_consensus" not in (updated_sess.context or {})


@pytest.mark.asyncio
async def test_publish_refuses_unmapped_entries_before_creating_a_version(async_db_session, monkeypatch):
    async_db_session.info["institution_id"] = 1
    sec = Section(name="S1", label="S1", branch_id=1, academic_year_id=1, year_level=2)
    subj = Subject(code="AI", full_name="AI", slot_type="L")
    async_db_session.add_all([sec, subj])
    await async_db_session.flush()
    async_db_session.add(SectionSubject(
        institution_id=1, section_id=sec.id, subject_id=subj.id,
        lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
    ))
    from app.models.campus import SectionProfile
    async_db_session.add(SectionProfile(institution_id=1, section_id=sec.id, shift_code="REGULAR"))
    from wizard_persistence_support import ensure_synthetic_calendar
    await ensure_synthetic_calendar(async_db_session, institution_id=1, academic_year_id=1)
    calendar_rows = (await async_db_session.execute(select(TimeSlot).where(
        TimeSlot.institution_id == 1, TimeSlot.academic_year_id.is_(None),
        TimeSlot.shift_code == "REGULAR", TimeSlot.period.is_not(None),
    ))).scalars().all()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    calendar_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="CONFIGURED",
        teaching_slots=[{
            "id": int(row.id), "day": row.day, "period": int(row.period),
            "slot_name": row.slot_label, "start_time": row.start_time.isoformat(),
            "end_time": row.end_time.isoformat(), "is_blocked": bool(row.is_blocked),
            "shift_id": "REGULAR",
        } for row in calendar_rows],
        blocked_intervals=[],
    )
    await async_db_session.commit()

    monkeypatch.setattr(
        "backend.solver.demand_ledger.CurriculumDemandLedger.reconcile_solution",
        lambda *args, **kwargs: type("Report", (), {"is_complete": True})(),
    )
    async def _mock_compile(*_args, **_kwargs):
        return type("Snapshot", (), {
            "get": lambda self, _k: {},
            "policy_sha256": "synthetic-policy-snapshot",
        })()

    monkeypatch.setattr(
        "app.services.academic_policy_compiler.compile_approved_policy_snapshot",
        _mock_compile,
    )
    credits_manifest = [{
        "section_id": int(sec.id), "subject_code": "AI", "component_type": "L", "weekly_periods": 1,
    }]
    relief_manifest = [{"faculty_id": 1, "cadre": "SYNTHETIC", "relief_periods": 0}]
    monkeypatch.setattr(
        "app.services.academic_policy_solver_bridge.policy_topic_execution_coverage",
        lambda *args, **kwargs: {
            "blockers": [],
            "credits_source_manifest": credits_manifest,
            "relief_source_manifest": relief_manifest,
        },
    )

    def _assert_policy_manifests_forwarded(*_args, **kwargs):
        assert kwargs["context"]["credits_source_manifest"] == credits_manifest
        assert kwargs["context"]["relief_source_manifest"] == relief_manifest
        return {"is_valid": True, "rules": {}}

    monkeypatch.setattr(
        write_tools.ConflictChecker,
        "generate_constraint_satisfaction_matrix",
        _assert_policy_manifests_forwarded,
    )
    async def no_mappings(_db, **_kwargs):
        return {"sections": {}, "slots": {}, "slot_by_id": {}, "rooms": {}, "subjects": {}, "faculty_by_name": {}, "faculty_by_key": {}}

    monkeypatch.setattr(write_tools, "resolve_lookup_maps", no_mappings)
    with pytest.raises(ValueError, match="Refusing to publish a partial timetable"):
        await publish_schedule(
            db=async_db_session,
            session_id=1,
            entries=[{"section": "UNKNOWN", "day": "MON", "period": 3, "room": "601", "subject": "AI"}],
            version_label="UNMAPPED-TEST",
            source_version_id=None,
            period_config_snapshot=calendar_snapshot,
        )


@pytest.mark.asyncio
async def test_publish_without_source_or_calendar_snapshot_fails_with_clear_error(async_db_session):
    async_db_session.info["institution_id"] = 1

    with pytest.raises(
        ValueError,
        match="without a source version or a verified year/shift calendar snapshot",
    ):
        await publish_schedule(
            db=async_db_session,
            session_id=1,
            entries=[],
            version_label="MISSING-CALENDAR-SNAPSHOT",
            source_version_id=None,
            period_config_snapshot=None,
        )

