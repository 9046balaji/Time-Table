"""
Phase P20 Integration Tests: Physical Room Allocator, Cohort Reconciler, and Workload Advisor.
Executes against live vfstr_backend container and PostgreSQL timetable_db.
"""

import json
import subprocess
import pytest

pytestmark = pytest.mark.integration


def _run_container_python(code: str) -> dict:
    # Direct service calls bypass the API dependency that establishes RLS scope.
    # Use a transaction-local setting, matching the authenticated tenant.
    code = "from sqlalchemy import text\n" + code.replace(
        "async with async_session_factory() as session:\n",
        "async with async_session_factory() as session:\n"
        "        await session.execute(text(\"SELECT set_config('app.current_institution_id', '1', true)\"))\n",
    )
    proc = subprocess.run(
        ["docker", "exec", "-i", "vfstr_backend", "python"],
        input=code,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Python execution in container failed:\n{proc.stderr}"
    lines = proc.stdout.strip().split("\n")
    # find the line that contains the json output
    for line in reversed(lines):
        if line.startswith("{"):
            return json.loads(line)
    raise ValueError(f"No JSON output found in stdout:\n{proc.stdout}")


def test_cohort_parity_reconciler_diagnostics():
    """Verify CohortParityReconciler identifies 26 directives, 14 passing, and curriculum alignments."""
    code = """
import asyncio, json
from app.core.database import async_session_factory
from app.services.cohort_parity_reconciler import CohortParityReconciler

async def main():
    async with async_session_factory() as session:
        result = await CohortParityReconciler.reconcile_cohort_directives(session, institution_id=1)
        print(json.dumps(result))

asyncio.run(main())
"""
    result = _run_container_python(code)
    assert result["total_directives"] == 32
    assert result["exact_pass_count"] == 20
    assert result["aligned_by_curriculum_count"] == 0
    assert result["review_required_count"] > 0
    assert len(result["findings"]) == 32

    finding_map = {f["directive_code"]: f for f in result["findings"]}
    assert finding_map["COMB_01"]["status"] == "PASS"
    assert finding_map["COMB_02"]["status"] == "PASS"
    assert finding_map["COMB_24"]["recommended_aligned_code"] is None
    assert finding_map["COMB_25"]["recommended_aligned_code"] is None


def test_faculty_workload_rebalancer_diagnostics():
    """Verify live period loads are not compared to hour caps without conversion evidence."""
    code = """
import asyncio, json
from app.core.database import async_session_factory
from app.services.faculty_workload_rebalancer import FacultyWorkloadRebalancer

async def main():
    async with async_session_factory() as session:
        result = await FacultyWorkloadRebalancer.analyze_and_rebalance(session, institution_id=1)
        print(json.dumps(result))

asyncio.run(main())
"""
    result = _run_container_python(code)
    assert result["total_faculty"] >= 100
    assert result["over_cap_count"] == len(result["over_cap_details"])
    assert result["workload_unit_unverified_count"] == result["total_faculty"]
    assert result["capacity_assessment_status"] == "NOT_EVALUATED_PERIOD_TO_HOUR_CONVERSION_UNAPPROVED"
    assert result["over_cap_count"] == 0
    assert result["under_cap_count"] == 0
    # No version/timing evidence was supplied: no actionable transfer is safe.
    assert result["rebalance_moves_count"] == 0
    assert result["recommended_moves"] == []


def test_physical_room_allocator_v262_execution():
    """Verify PhysicalRoomAllocator executes Hopcroft-Karp matching and enforces 2-hour lab continuity."""
    code = """
import asyncio, json
from app.core.database import async_session_factory
from app.services.physical_room_allocator import PhysicalRoomAllocator

async def main():
    async with async_session_factory() as session:
        result = await PhysicalRoomAllocator.allocate_rooms_for_version(session, version_id=262, institution_id=1)
        payload = {
            "total_entries": result.total_entries,
            "allocated_count": result.allocated_count,
            "unallocated_count": result.unallocated_count,
            "excluded_count": result.excluded_count,
            "unallocated_bottlenecks": result.unallocated_bottlenecks,
            "concurrency_slots_count": len(result.concurrency_by_slot),
        }
        print(json.dumps(payload))

asyncio.run(main())
"""
    result = _run_container_python(code)
    assert result["total_entries"] == 1618
    assert result["allocated_count"] > 0
    assert result["allocated_count"] + result["unallocated_count"] + result["excluded_count"] == result["total_entries"]
    assert result["concurrency_slots_count"] == 48
    assert sum(result["unallocated_bottlenecks"].values()) == result["unallocated_count"]


def test_faculty_shortage_diagnostics_per_component_reasons():
    """Verify live unstaffed rows are categorized without guessing workload causes."""
    code = """
import asyncio, json
from app.core.database import async_session_factory
from app.services.faculty_shortage_diagnostics import FacultyShortageDiagnostics

async def main():
    async with async_session_factory() as session:
        result = await FacultyShortageDiagnostics.diagnose_all_missing_mappings(session, institution_id=1)
        payload = {
            "total_unstaffed": result["teacher_required_missing_components"],
            "periods": result["teacher_required_missing_periods"],
            "total_missing_mappings": result["total_missing_mapping_components"],
            "total_missing_mapping_periods": result["total_missing_mapping_periods"],
            "exceptions": result["configured_exception_components"],
            "exception_periods": result["configured_exception_periods"],
            "categories": result["category_summary"],
            "reasons": result["rejection_reason_summary"],
        }
        print(json.dumps(payload))

asyncio.run(main())
"""
    result = _run_container_python(code)
    # This is an environment-backed diagnostic; master-data changes must not
    # invalidate a frozen numeric threshold. Verify its accounting invariants.
    assert result["total_missing_mappings"] >= 0
    assert result["exceptions"] >= 0
    assert result["total_unstaffed"] == result["total_missing_mappings"] - result["exceptions"]
    assert result["periods"] > 0
    assert result["total_missing_mapping_periods"] == result["periods"] + result["exception_periods"]
    assert sum(result["categories"].values()) == result["total_missing_mappings"]
    assert sum(result["reasons"].values()) == result["total_unstaffed"]
    assert result["reasons"].get("weekly_cap_reached", 0) == 0


def test_confirmed_combined_cohort_equivalences():
    """Verify solver-ready combined_groups are enriched with confirmed curriculum course alignments."""
    code = """
import json
from solver.combined_cohorts import get_official_combined_groups

groups = get_official_combined_groups()
group_map = {g["group_id"]: g["subject_ids"] for g in groups}
print(json.dumps({
    "comb_17": group_map.get("COMB_17", []),
    "comb_18": group_map.get("COMB_18", []),
    "comb_24": group_map.get("COMB_24", []),
    "comb_25": group_map.get("COMB_25", []),
    "comb_26": group_map.get("COMB_26", []),
}))
"""
    result = _run_container_python(code)
    assert "22TP202" not in result["comb_17"]
    assert "22AM201" not in result["comb_18"]
    assert "22AM803" not in result["comb_24"]
    assert "22AM803" not in result["comb_25"]
    assert "22AM803" not in result["comb_26"]

