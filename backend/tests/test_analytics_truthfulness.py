from app.models.academic_year import AcademicYear
from app.models.clash_report import ClashReport
from app.models.faculty import Faculty
from app.models.timetable import TimetableVersion
from app.services.analytics_service import AnalyticsService


async def _version(async_db_session, label="V5"):
    year = AcademicYear(
        institution_id=1,
        year=2026,
        semester=1,
        label="Synthetic 2026 Sem 1",
        is_current=False,
    )
    async_db_session.add(year)
    await async_db_session.flush()
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label=label,
        is_current=True,
        source="MANUAL",
    )
    async_db_session.add(version)
    await async_db_session.commit()
    return version


async def test_solver_analytics_does_not_inject_v5_clashes_or_compliance(async_db_session):
    version = await _version(async_db_session, "V5")

    result = await AnalyticsService.get_solver_analytics(async_db_session, version.id)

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
    assert result["daily_fatigue_histogram"] == []
    assert result["diurnal_teaching_curve"] == []
    assert result["top_faculty_leaderboard"][0]["hours"] is None
    assert result["top_faculty_leaderboard"][0]["max_cap"] is None


async def test_space_analytics_does_not_invent_rooms_or_calendar_slots(async_db_session):
    version = await _version(async_db_session, "V_EMPTY")

    result = await AnalyticsService.get_space_analytics(async_db_session, version.id)

    assert result["total_venues"] == 0
    assert result["occupancy_heatmap"] == []
    assert result["scatter_fit"] == []
    assert result["gpu_cluster_load"] == []
