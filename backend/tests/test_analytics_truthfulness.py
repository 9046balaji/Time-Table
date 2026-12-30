from datetime import time, datetime, timezone
from inspect import signature
from sqlalchemy import event, func, select

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.clash_report import ClashReport
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableVersion
from app.models.timetable import TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.solver_run import SolverRun
from app.models.solve_job import SolveJob, SolveJobEvent
from app.schemas.analytics import AnalyticsDashboard
from app.api.v1.analytics import (
    _audit_hard_rule_coverage,
    _validate_version_scope,
    get_curriculum_analytics,
    compare_analytics_versions,
    create_analytics_audit_run,
    get_analytics_audit_history,
)
from app.services.analytics_service import AnalyticsService


async def _version(
    async_db_session,
    label="V5",
    *,
    day: str = "MON",
    period: int = 1,
    start_time: time = time(8, 0),
    end_time: time = time(8, 50),
    create_default_slot: bool = True,
):
    latest_year = await async_db_session.scalar(select(func.max(AcademicYear.year)))
    year = AcademicYear(
        institution_id=1,
        year=int(latest_year or 2025) + 1,
        semester=1,
        label="Synthetic 2026 Sem 1",
        is_current=False,
    )
    async_db_session.add(year)
    await async_db_session.flush()
    snapshot = None
    if create_default_slot:
        slot = TimeSlot(
            institution_id=1,
            academic_year_id=year.id,
            shift_code="REGULAR",
            day=day,
            period=period,
            slot_label=f"P{period}",
            start_time=start_time,
            end_time=end_time,
            is_blocked=False,
        )
        async_db_session.add(slot)
        await async_db_session.flush()
        from app.services.wizard_generation_provenance import build_period_config_snapshot
        snapshot = build_period_config_snapshot(
            institution_id=1,
            academic_year_id=int(year.id),
            shift_code="REGULAR",
            calendar_status="ACTIVE",
            teaching_slots=[
                {
                    "id": slot.id,
                    "day": slot.day,
                    "period": slot.period,
                    "start_time": start_time.strftime("%H:%M"),
                    "end_time": end_time.strftime("%H:%M"),
                    "coordinate_span": 1,
                }
            ],
            blocked_intervals=[],
        )
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label=label,
        is_current=True,
        source="MANUAL",
        period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.commit()
    return version


async def test_solver_analytics_does_not_inject_v5_clashes_or_compliance(async_db_session):
    version = await _version(async_db_session, "V5")

    sync_engine = async_db_session.get_bind()
    clash_query_count = 0

    def _count_clash_report_queries(_conn, _cursor, statement, _parameters, _context, _executemany):
        nonlocal clash_query_count
        if "clash_reports" in statement.lower():
            clash_query_count += 1

    event.listen(sync_engine, "before_cursor_execute", _count_clash_report_queries)
    try:
        result = await AnalyticsService.get_solver_analytics(async_db_session, version.id)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _count_clash_report_queries)

    assert len(result["revision_trajectory"]) == 1
    trajectory = result["revision_trajectory"][0]
    assert trajectory["version"] == "V5"
    assert trajectory["audit_status"] == "NOT_RECORDED"
    assert trajectory["total"] is None
    assert trajectory["room_clashes"] is None
    assert result["solver_convergence"] == []
    assert result["solver_convergence_status"] == "NOT_RECORDED_PER_ITERATION"
    assert result["agent_decisions"] == []
    assert result["agent_decisions_status"] == "NOT_VERSION_LINKED"
    assert all(item["score"] is None for item in result["constraint_radar"])
    assert all(item["status"] == "NOT_EVALUATED" for item in result["constraint_radar"])
    assert clash_query_count == 1


async def test_solver_analytics_reuses_grouped_clash_counts_for_selected_version(async_db_session):
    version = await _version(async_db_session, "V_WITH_REUSABLE_CLASH_COUNTS")
    async_db_session.add_all([
        ClashReport(
            institution_id=1,
            timetable_version_id=version.id,
            clash_type="ROOM",
            day="MON",
            period_id=1,
            message="Synthetic room clash",
        ),
        ClashReport(
            institution_id=1,
            timetable_version_id=version.id,
            clash_type="FACULTY",
            day="MON",
            period_id=2,
            message="Synthetic faculty clash",
        ),
    ])
    await async_db_session.commit()

    sync_engine = async_db_session.get_bind()
    clash_query_count = 0

    def _count_clash_report_queries(_conn, _cursor, statement, _parameters, _context, _executemany):
        nonlocal clash_query_count
        if "clash_reports" in statement.lower():
            clash_query_count += 1

    event.listen(sync_engine, "before_cursor_execute", _count_clash_report_queries)
    try:
        result = await AnalyticsService.get_solver_analytics(async_db_session, version.id)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _count_clash_report_queries)

    trajectory = result["revision_trajectory"][0]
    assert trajectory["room_clashes"] == 1
    assert trajectory["faculty_clashes"] == 1
    radar = {item["constraint"]: item for item in result["constraint_radar"]}
    assert radar["HC-01"]["violations"] == 1
    assert radar["HC-02"]["violations"] == 1
    assert clash_query_count == 1


async def test_solver_analytics_projects_only_persisted_cpsat_progress_metrics(async_db_session):
    version = await _version(async_db_session, "V_SOLVER_PROGRESS")
    solver_run = SolverRun(
        institution_id=1,
        algorithm="CP-SAT",
        status="completed",
        runtime_seconds=12.0,
        hard_violations=0,
        soft_violations=0,
        fitness_score=0.0,
        generation_count=0,
    )
    async_db_session.add(solver_run)
    await async_db_session.flush()
    version.solver_run_id = solver_run.id
    now = datetime.now(timezone.utc)
    job = SolveJob(
        id="synthetic-solver-progress-job",
        institution_id=1,
        request_kind="wizard",
        idempotency_key="synthetic-solver-progress-key",
        status="draft",
        request_snapshot={},
        input_sha256="a" * 64,
        policy_snapshot=[],
        policy_sha256="b" * 64,
        source_sha256="c" * 64,
        policy_snapshot_status="CAPTURED_NOT_COMPILED",
        event_sequence=1,
        attempt_count=1,
        max_attempts=3,
        cancel_requested=False,
        solver_run_id=solver_run.id,
        committed_version_id=version.id,
        created_at=now,
        updated_at=now,
    )
    async_db_session.add(job)
    await async_db_session.flush()
    async_db_session.add(SolveJobEvent(
        institution_id=1,
        job_id=job.id,
        sequence=1,
        event_type="solver_progress",
        status="running",
        payload={
            "metrics_source": "CP_SAT_SOLUTION_CALLBACK",
            "sample_index": 1,
            "elapsed_seconds": 3.5,
            "objective_value": 120.0,
            "best_objective_bound": 96.0,
            "relative_gap": 0.2,
        },
        created_at=now,
    ))
    # A similarly shaped event from another producer is not CP-SAT telemetry.
    async_db_session.add(SolveJobEvent(
        institution_id=1,
        job_id=job.id,
        sequence=2,
        event_type="solver_progress",
        status="running",
        payload={"metrics_source": "UNVERIFIED", "elapsed_seconds": 5.0, "objective_value": 1.0},
        created_at=now,
    ))
    await async_db_session.commit()

    result = await AnalyticsService.get_solver_analytics(async_db_session, version.id)

    assert result["solver_convergence_status"] == "MEASURED_CP_SAT_INCUMBENT_BOUND_SAMPLES"
    assert result["solver_convergence"] == [{
        "time_sec": 3.5,
        "integer_objective": 120.0,
        "best_lp_bound": 96.0,
        "relative_gap": 0.2,
    }]


async def test_recorded_room_conflict_does_not_imply_zero_faculty_conflicts(async_db_session):
    version = await _version(async_db_session, "V_WITH_ROOM_REPORT")
    async_db_session.add(ClashReport(
        institution_id=1,
        timetable_version_id=version.id,
        clash_type="ROOM",
        day="MON",
        period_id=1,
        message="Synthetic recorded room conflict",
    ))
    await async_db_session.commit()

    overview = await AnalyticsService.get_overview(async_db_session, version.id)
    solver = await AnalyticsService.get_solver_analytics(async_db_session, version.id)

    assert overview["room_clashes"] == 1
    assert overview["faculty_clashes"] is None
    assert overview["zero_clash_gate"] is None
    assert overview["clash_audit_status"] == "RECORDED_ROWS_UNVERIFIED_COMPLETENESS"
    trajectory = solver["revision_trajectory"][0]
    assert trajectory["room_clashes"] == 1
    assert trajectory["faculty_clashes"] is None


async def test_overview_does_not_treat_missing_conflict_audit_as_clean(async_db_session):
    version = await _version(async_db_session, "V5")

    result = await AnalyticsService.get_overview(async_db_session, version.id)

    assert result["total_clashes"] is None
    assert result["room_clashes"] is None
    assert result["faculty_clashes"] is None
    assert result["zero_clash_gate"] is None
    assert result["clash_audit_status"] == "NOT_RECORDED"
    assert result["aicte_compliance_rate"] is None
    assert result["aicte_compliance_status"] == "NOT_EVALUATED"
    assert result["clash_breakdown"]["quota_clashes"] is None
    assert result["occupancy_rate"] is None
    assert result["key_ratios"]["sl_el_protected_hours"] is None


async def test_curriculum_and_welfare_do_not_inject_counts_or_approved_locks(async_db_session):
    version = await _version(async_db_session, "V_EMPTY")

    curriculum = await AnalyticsService.get_curriculum_analytics(async_db_session, version.id)
    welfare = await AnalyticsService.get_welfare_analytics(async_db_session, version.id)

    sizes = {row["name"]: row["size"] for row in curriculum["ltp_composition"]}
    assert sizes["Self-Learning (SL/EL)"] is None
    assert sizes["Minors & Honors"] is None
    assert sizes["Library & Mentoring"] is None
    assert all(row["target_quota"] is None for row in curriculum["section_quota_tracker"])
    assert all(row["satisfied"] is None for row in curriculum["protected_locks"])
    assert all(row["percentage"] is None for row in curriculum["spaced_repetition"])
    assert all(row["reference_baseline"] is None for row in welfare["idle_gaps_comparison"])
    assert welfare["campus_transit_burden"] == []


def test_curriculum_analytics_year_filter_has_no_institution_level_ceiling():
    year_query = signature(get_curriculum_analytics).parameters["year"].default

    assert any(getattr(m, "ge", None) == 1 for m in getattr(year_query, "metadata", []))
    assert not any(hasattr(m, "le") for m in getattr(year_query, "metadata", []))


async def test_faculty_analytics_does_not_claim_aicte_or_fatigue_compliance_without_evidence(async_db_session):
    version = await _version(async_db_session, "V_EMPTY")
    async_db_session.add(Faculty(institution_id=1, name="Synthetic Faculty"))
    await async_db_session.commit()

    result = await AnalyticsService.get_faculty_analytics(async_db_session, version.id)

    assert result["faculty_radar_scores"] == []
    assert result["faculty_radar_status"] == "NOT_EVALUATED_NO_APPROVED_TARGETS"
    assert all(row["aicte_cap"] is None for row in result["aicte_cap_compliance"])
    assert all(row["compliance_status"] == "NOT_EVALUATED_NO_APPROVED_POLICY" for row in result["aicte_cap_compliance"])
    assert all(row["assigned_hours"] is None for row in result["aicte_cap_compliance"])
    assert all(
        row.get(k) is None
        for row in result["daily_fatigue_histogram"]
        for k in ("Observed 1-2h", "Observed 3-4h", "Observed exactly 5h", "Observed over 5h")
    )
    assert all(
        row.get(k) is None
        for row in result["diurnal_teaching_curve"]
        for k in ("Faculty / Instructors", "Senior Leadership")
    )
    assert result["top_faculty_leaderboard"][0]["hours"] is None
    assert result["top_faculty_leaderboard"][0]["max_cap"] is None


async def test_space_analytics_does_not_invent_rooms_or_calendar_slots(async_db_session):
    version = await _version(async_db_session, "V_EMPTY")

    result = await AnalyticsService.get_space_analytics(async_db_session, version.id)

    assert result["total_venues"] == 0
    assert result["room_assignment_coverage"] == {
        "scheduled_entries": 0,
        "room_assigned_entries": 0,
        "roomless_entries": 0,
        "coverage_rate": None,
        "status": "NOT_MEASURED",
    }
    assert result["occupancy_heatmap"] == []
    assert result["scatter_fit"] == []
    assert result["gpu_cluster_load"] == []


async def test_space_analytics_does_not_report_zero_utilization_without_room_assignments(async_db_session):
    version = await _version(async_db_session, "V_ROOM_ASSIGNMENTS_UNKNOWN")
    async_db_session.add_all([
        Room(
            institution_id=1, code="AN-NO-ASSIGNMENT", room_type="classroom",
            capacity=40, block="AN", is_available=True,
        ),
        TimeSlot(
            institution_id=1, academic_year_id=None, shift_code="REGULAR",
            day="MON", period=1, slot_label="P1", start_time=time(8, 0),
            end_time=time(8, 50), is_blocked=False,
        ),
    ])
    await async_db_session.commit()

    result = await AnalyticsService.get_space_analytics(async_db_session, version.id)

    assert result["room_assignment_coverage"]["status"] == "NOT_MEASURED"
    assert result["occupancy_heatmap"] == []
    assert result["building_blocks"]
    assert all(item["occupancyRate"] is None for item in result["building_blocks"])


async def test_faculty_analytics_counts_normalized_co_instructors(async_db_session):
    version = await _version(async_db_session, "V_NORMALIZED_STAFF")
    department = Department(institution_id=1, code="AN-TEST", name="Analytics Test")
    async_db_session.add(department)
    await async_db_session.flush()
    branch = Branch(institution_id=1, dept_id=department.id, code="AN", name="Analytics")
    async_db_session.add(branch)
    await async_db_session.flush()
    section = Section(
        institution_id=1, branch_id=branch.id, year_level=2, label="A",
        name="Analytics A", strength=40, academic_year_id=version.academic_year_id,
    )
    lead = Faculty(institution_id=1, name="Normalized Lead")
    co_teacher = Faculty(institution_id=1, name="Normalized Co-teacher")
    slot = TimeSlot(
        institution_id=1, day="MON", period=3, slot_label="P3",
        start_time=time(10, 10), end_time=time(11, 0), is_blocked=False,
    )
    async_db_session.add_all([section, lead, co_teacher, slot])
    await async_db_session.flush()
    entry = TimetableEntry(
        institution_id=1, timetable_version_id=version.id, section_id=section.id,
        time_slot_id=slot.id, entry_type="P", faculty_ids=[], span_periods=1,
        raw_subject_text="Analytics Lab",
    )
    async_db_session.add(entry)
    await async_db_session.flush()
    async_db_session.add_all([
        TimetableEntryFaculty(institution_id=1, timetable_entry_id=entry.id, faculty_id=lead.id, role_type="LEAD"),
        TimetableEntryFaculty(institution_id=1, timetable_entry_id=entry.id, faculty_id=co_teacher.id, role_type="CO_INSTRUCTOR"),
    ])
    await async_db_session.commit()

    result = await AnalyticsService.get_faculty_analytics(async_db_session, version.id)
    hours = {row["name"]: row["hours"] for row in result["top_faculty_leaderboard"]}

    assert hours["Normalized Lead"] == 1
    assert hours["Normalized Co-teacher"] == 1
    assert result["faculty_assignment_coverage"]["normalized_assignment_entries"] == 1
    assert result["faculty_assignment_coverage"]["unassigned_teaching_entries"] == 0


async def test_overview_occupancy_excludes_unavailable_rooms(async_db_session):
    version = await _version(
        async_db_session,
        "V_ROOM_AVAILABILITY",
        day="MON",
        period=3,
        start_time=time(10, 10),
        end_time=time(11, 0),
    )
    department = Department(institution_id=1, code="ROOM-AN", name="Room Analytics")
    async_db_session.add(department)
    await async_db_session.flush()
    branch = Branch(institution_id=1, dept_id=department.id, code="RA", name="Room Analytics")
    async_db_session.add(branch)
    await async_db_session.flush()
    section = Section(
        institution_id=1, branch_id=branch.id, year_level=2, label="A",
        name="Room Analytics A", strength=40, academic_year_id=version.academic_year_id,
    )
    roomless_section = Section(
        institution_id=1, branch_id=branch.id, year_level=2, label="B",
        name="Room Analytics B", strength=40, academic_year_id=version.academic_year_id,
    )
    available = Room(institution_id=1, code="AN-OPEN", room_type="classroom", capacity=50, block="AN", is_available=True)
    unavailable = Room(institution_id=1, code="AN-CLOSED", room_type="classroom", capacity=50, block="AN", is_available=False)
    slot = (await async_db_session.execute(
        select(TimeSlot).where(TimeSlot.institution_id == 1, TimeSlot.academic_year_id == version.academic_year_id)
    )).scalar_one()
    async_db_session.add_all([section, roomless_section, available, unavailable])
    await async_db_session.flush()
    async_db_session.add(TimetableEntry(
        institution_id=1, timetable_version_id=version.id, section_id=section.id,
        room_id=available.id, time_slot_id=slot.id, entry_type="L", span_periods=1,
    ))
    async_db_session.add(TimetableEntry(
        institution_id=1, timetable_version_id=version.id, section_id=roomless_section.id,
        time_slot_id=slot.id, entry_type="P", span_periods=1,
    ))
    await async_db_session.commit()

    overview = await AnalyticsService.get_overview(async_db_session, version.id)
    space = await AnalyticsService.get_space_analytics(async_db_session, version.id)

    assert overview["total_rooms"] == 2
    assert overview["available_rooms"] == 1
    assert overview["occupancy_rate"] == 100.0
    assert space["total_venues"] == 2
    assert space["available_venues"] == 1
    assert space["unavailable_venues"] == 1
    assert space["occupancy_heatmap"][0]["slots"][0]["available_rooms"] == 1
    assert space["occupancy_heatmap"][0]["slots"][0]["rate"] == 100.0
    assert space["room_assignment_coverage"] == {
        "scheduled_entries": 2,
        "room_assigned_entries": 1,
        "roomless_entries": 1,
        "coverage_rate": 50.0,
        "status": "PARTIAL",
    }


async def test_overview_occupancy_uses_only_the_selected_version_calendar(async_db_session):
    version = await _version(async_db_session, "V_VERSION_CALENDAR_OCCUPANCY")
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    version.period_config_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=version.academic_year_id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "day": "MON", "period": 1, "start_time": "08:00", "end_time": "08:50",
        }],
        blocked_intervals=[],
    )
    department = Department(institution_id=1, code="OCC-AN", name="Occupancy Analytics")
    async_db_session.add(department)
    await async_db_session.flush()
    branch = Branch(institution_id=1, dept_id=department.id, code="OA", name="Occupancy Analytics")
    async_db_session.add(branch)
    await async_db_session.flush()
    section = Section(
        institution_id=1, branch_id=branch.id, year_level=4, label="A",
        name="Occupancy Analytics A", strength=30, academic_year_id=version.academic_year_id,
    )
    room = Room(
        institution_id=1, code="OCC-ROOM", room_type="classroom", capacity=40,
        block="OA", is_available=True,
    )
    selected_slot = (await async_db_session.execute(
        select(TimeSlot).where(TimeSlot.institution_id == 1, TimeSlot.academic_year_id == version.academic_year_id)
    )).scalar_one()
    latest_year = await async_db_session.scalar(select(func.max(AcademicYear.year)))
    other_year = AcademicYear(
        institution_id=1, year=int(latest_year or 2025) + 1, semester=1,
        label="Out-of-version occupancy calendar", is_current=False,
    )
    async_db_session.add_all([section, room, other_year])
    await async_db_session.flush()
    other_slot = TimeSlot(
        institution_id=1, academic_year_id=other_year.id, shift_code="REGULAR",
        day="MON", period=2, slot_label="Other P2", start_time=time(14, 0),
        end_time=time(14, 50), is_blocked=False,
    )
    async_db_session.add(other_slot)
    await async_db_session.flush()
    async_db_session.add(TimetableEntry(
        institution_id=1, timetable_version_id=version.id, section_id=section.id,
        room_id=room.id, time_slot_id=selected_slot.id, entry_type="SL_EL", span_periods=1,
    ))
    # A same-tenant row can be corrupted to point outside this version's
    # calendar. It must not inflate the selected-version occupancy numerator.
    async_db_session.add(TimetableEntry(
        institution_id=1, timetable_version_id=version.id, section_id=section.id,
        room_id=room.id, time_slot_id=other_slot.id, entry_type="SL_EL", span_periods=1,
    ))
    await async_db_session.commit()

    overview = await AnalyticsService.get_overview(async_db_session, version.id)

    assert overview["occupancy_rate"] == 100.0
    assert overview["key_ratios"]["sl_el_protected_hours"] == 1


async def test_aggregate_analytics_matches_typed_response_contract(async_db_session):
    version = await _version(async_db_session, "V_TYPED_CONTRACT")
    payload = {
        "version_id": version.id,
        "generated_at": "2026-11-29T00:00:00+00:00",
        "source_as_of": None,
        "metric_definition_version": "analytics-metrics-2026-11-29-v1",
        "domain_status": {
            "overview": "PARTIAL", "space": "NOT_MEASURED", "faculty": "PARTIAL",
            "curriculum": "PARTIAL", "welfare": "PARTIAL", "solver": "PARTIAL",
        },
        "overview": await AnalyticsService.get_overview(async_db_session, version.id),
        "space": await AnalyticsService.get_space_analytics(async_db_session, version.id),
        "faculty": await AnalyticsService.get_faculty_analytics(async_db_session, version.id),
        "curriculum": await AnalyticsService.get_curriculum_analytics(async_db_session, version.id),
        "welfare": await AnalyticsService.get_welfare_analytics(async_db_session, version.id),
        "solver": await AnalyticsService.get_solver_analytics(async_db_session, version.id),
    }

    response = AnalyticsDashboard.model_validate(payload)
    assert response.overview.version_id == version.id
    assert response.overview.zero_clash_gate is None
    assert response.space.scatter_fit_total == 0
    assert response.faculty.faculty_assignment_coverage.status == "MEASURED"
    assert response.curriculum.ltp_source == "TENANT_MASTER_SUBJECT_DEMAND"
    assert response.solver.solver_convergence_status == "NOT_RECORDED_PER_ITERATION"


async def test_audit_evidence_schema_cannot_assert_zero_clash_gate_without_coverage():
    from app.schemas.analytics import AnalyticsAuditRunResponse

    run = AnalyticsAuditRunResponse.model_validate({
        "audit_run_key": "synthetic-audit-run",
        "timetable_version_id": 1,
        "status": "partial",
        "checker_name": "ConflictChecker",
        "checker_version": "test",
        "policy_sha256": "a" * 64,
        "source_sha256": "b" * 64,
        "evidence_sha256": "c" * 64,
        "rule_coverage": {"required": ["HC-01", "HC-15"], "evaluated": ["HC-01"], "complete": False},
        "summary": {"hard_violations": 0, "zero_clash_gate": None},
        "started_at": "2026-11-29T00:00:00+00:00",
        "completed_at": "2026-11-29T00:00:01+00:00",
    })
    assert run.status == "partial"
    assert run.rule_coverage["complete"] is False
    assert run.summary["zero_clash_gate"] is None


def _audit_matrix(statuses, *, integrity="PASS", violations=0):
    return {
        "rules": {code: {"status": status} for code, status in statuses.items()},
        "candidate_input_integrity": {"status": integrity},
        "total_hard_violations": violations,
    }


def test_audit_coverage_uses_real_rule_statuses_and_keeps_missing_demand_partial():
    statuses = {f"HC-{index:02d}": "PASS" for index in range(1, 16)}
    statuses["HC-04"] = "NOT_EVALUATED"

    coverage, zero_clash_gate = _audit_hard_rule_coverage(
        _audit_matrix(statuses), calendar_supported=True,
    )

    assert coverage["required"] == [f"HC-{index:02d}" for index in range(1, 16)]
    assert coverage["evaluated"] == [code for code in coverage["required"] if code != "HC-04"]
    assert coverage["rule_statuses"]["HC-04"] == "NOT_EVALUATED"
    assert coverage["complete"] is False
    assert zero_clash_gate is None


def test_audit_zero_clash_gate_requires_all_rules_and_supported_input():
    all_pass = {f"HC-{index:02d}": "PASS" for index in range(1, 16)}
    full_coverage, gate = _audit_hard_rule_coverage(
        _audit_matrix(all_pass), calendar_supported=True,
    )
    assert full_coverage["complete"] is True
    assert gate is True

    unsupported_coverage, unsupported_gate = _audit_hard_rule_coverage(
        _audit_matrix(all_pass), calendar_supported=False,
    )
    assert unsupported_coverage["complete"] is False
    assert unsupported_gate is None

    all_pass["HC-15"] = "FAIL"
    violation_coverage, violation_gate = _audit_hard_rule_coverage(
        _audit_matrix(all_pass, violations=1), calendar_supported=True,
    )
    assert violation_coverage["complete"] is True
    assert violation_gate is False


async def test_analytics_audit_history_persists_partial_evidence(async_db_session):
    version = await _version(async_db_session, "V_AUDIT_PARTIAL")

    created = await create_analytics_audit_run(version.id, async_db_session)
    history = await get_analytics_audit_history(version.id, async_db_session)

    assert created["status"] == "partial"
    assert created["rule_coverage"]["complete"] is False
    assert created["rule_coverage"]["required"] == [f"HC-{index:02d}" for index in range(1, 16)]
    assert created["rule_coverage"]["rule_statuses"]["HC-04"] == "NOT_EVALUATED"
    assert "HC-01" in created["rule_coverage"]["evaluated"]
    assert "HC-04" not in created["rule_coverage"]["evaluated"]
    assert created["summary"]["zero_clash_gate"] is None
    assert created["source_sha256"] != created["evidence_sha256"]
    latest = history["latest"]
    assert latest is not None
    assert latest["audit_run_key"] == created["audit_run_key"]


async def test_version_comparison_marks_unverified_clashes_not_comparable(async_db_session):
    baseline = await _version(async_db_session, "V_COMPARE_BASE")
    candidate = await _version(async_db_session, "V_COMPARE_CANDIDATE")

    result = await compare_analytics_versions(baseline.id, candidate.id, async_db_session)

    assert result["baseline_version_label"] == baseline.version_label
    assert result["candidate_version_label"] == candidate.version_label
    assert result["metrics"]["recorded_clashes"]["status"] == "not_comparable"
    assert result["metrics"]["solver_objective"]["status"] == "not_measured"
    assert result["context"]["policy"] == "unknown"
    assert result["context"]["solver_parameters"] == "unknown"
    assert result["context"]["master_data_basis"] == "current_shared_tenant_snapshot"
    assert result["comparison_status"] == "partial"


async def test_version_comparison_compares_solver_objective_only_for_matching_policy(monkeypatch, async_db_session):
    from unittest.mock import AsyncMock

    baseline = await _version(async_db_session, "V_COMPARE_OBJECTIVE_BASE")
    candidate = await _version(async_db_session, "V_COMPARE_OBJECTIVE_CANDIDATE")
    candidate.academic_year_id = baseline.academic_year_id
    baseline.is_current = False
    candidate.is_current = False
    baseline.period_config_snapshot = candidate.period_config_snapshot = {"periods": 8}
    baseline.constraint_config_snapshot = candidate.constraint_config_snapshot = {"hard_rules": "v1"}
    baseline.session_contract_snapshot = candidate.session_contract_snapshot = {"days": 6}
    baseline_run = SolverRun(institution_id=1, algorithm="CP-SAT", status="completed", config={"workers": 8})
    candidate_run = SolverRun(institution_id=1, algorithm="CP-SAT", status="completed", config={"workers": 8})
    async_db_session.add_all([baseline_run, candidate_run])
    await async_db_session.flush()
    baseline.solver_run_id = baseline_run.id
    candidate.solver_run_id = candidate_run.id
    await async_db_session.commit()

    solver_results = {
        baseline.id: {
            "solver_run": {"id": baseline_run.id, "algorithm": "CP-SAT"},
            "solver_convergence": [{"integer_objective": 120.0, "best_lp_bound": 96.0}],
        },
        candidate.id: {
            "solver_run": {"id": candidate_run.id, "algorithm": "CP-SAT"},
            "solver_convergence": [{"integer_objective": 100.0, "best_lp_bound": 92.0}],
        },
    }

    async def solver_analytics(*, db, version_id):
        return solver_results[version_id]

    monkeypatch.setattr(AnalyticsService, "get_solver_analytics", AsyncMock(side_effect=solver_analytics))
    comparable = await compare_analytics_versions(baseline.id, candidate.id, async_db_session)
    assert comparable["context"]["academic_year"] == "same"
    assert comparable["context"]["policy"] == "same"
    assert comparable["context"]["solver_parameters"] == "same"
    assert comparable["metrics"]["solver_objective"] == {
        "baseline": 120.0, "candidate": 100.0, "delta": -20.0, "status": "comparable", "reason": None,
    }
    assert comparable["metrics"]["solver_best_bound"]["delta"] == -4.0

    candidate.constraint_config_snapshot = {"hard_rules": "v2"}
    await async_db_session.commit()
    incomparable = await compare_analytics_versions(baseline.id, candidate.id, async_db_session)
    assert incomparable["context"]["policy"] == "different"
    assert incomparable["metrics"]["solver_objective"]["status"] == "not_comparable"
    assert incomparable["metrics"]["solver_objective"]["delta"] is None
    assert "policy snapshots differ" in incomparable["metrics"]["solver_objective"]["reason"]

    candidate.constraint_config_snapshot = baseline.constraint_config_snapshot
    candidate_run.config = {"workers": 4}
    await async_db_session.commit()
    changed_parameters = await compare_analytics_versions(baseline.id, candidate.id, async_db_session)
    assert changed_parameters["context"]["solver_parameters"] == "different"
    assert changed_parameters["metrics"]["solver_objective"]["status"] == "not_comparable"
    assert "parameters differ" in changed_parameters["metrics"]["solver_objective"]["reason"]


async def test_analytics_version_guard_hides_foreign_and_unknown_versions(async_db_session):
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as missing:
        await _validate_version_scope(async_db_session, 987654)

    assert missing.value.status_code == 404
    assert missing.value.detail == "Timetable version not found"
