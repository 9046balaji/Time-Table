"""Execute live 44-section provisional class-coverage timetable generation.

Dispatches a fresh, roomless generation directly from live institution-1
source rows, validates exact demand per section and component, keeps
physical rooms deferred (room_id = null), and asserts that the resulting draft
remains nonpublishable (is_current = false).
"""
import asyncio
import json
import os
import time
import urllib.request
import urllib.error
import uuid
from collections import Counter

API_BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000/api/v1")

TERMINAL_STATUSES = frozenset({"draft", "published", "failed", "cancelled"})


def job_identity(payload):
    """Read the production durable-job identity, rejecting conflicting aliases."""
    identities = {str(payload[key]) for key in ("run_id", "job_id", "id") if payload.get(key)}
    if len(identities) != 1:
        raise RuntimeError("Solve job response has missing or conflicting job identity")
    return identities.pop()


def generation_payload(section_names, environ=None):
    """Build the explicit 44-section roomless-draft request.

    This runner's normal purpose includes saving exact source faculty when
    available. Keep the opt-out available for diagnostic runs, but make an
    unconfigured invocation preserve faculty constraints and role links.
    """
    env = os.environ if environ is None else environ
    return {
        "branch": "ACSE",
        "year_level": "ALL",
        "sections": section_names,
        "preferred_block": "Block-VI (601-619)",
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "solver_timeout_seconds": 180,
        "assignments": [],
        "use_hierarchical": False,
        "linearization_level": 2,
        "enforce_ltp_bundling": True,
        "p1_lab_priority": True,
        "gpu_lab_routing": True,
        "generation_mode": "fresh",
        "is_incremental": False,
        "target_version_id": None,
        "branch_new_version": True,
        "publish_if_complete": False,
        "defer_room_assignment": True,
        "provisional_class_coverage": True,
        "provisional_use_known_faculty": env.get("PROVISIONAL_USE_KNOWN_FACULTY", "1").strip().lower()
        in {"1", "true", "yes", "on"},
        "provisional_persist_known_faculty": env.get("PROVISIONAL_PERSIST_KNOWN_FACULTY", "1").strip().lower()
        in {"1", "true", "yes", "on"},
        "institution_id": 1,
    }


def accepted_draft_version(job, expected_job_id):
    """Fail closed unless this exact job committed an accepted provisional draft."""
    if job_identity(job) != expected_job_id:
        raise RuntimeError("Polled response belongs to a different solve job")
    if job.get("status") != "draft":
        raise RuntimeError(f"Expected a nonpublished draft; job ended as {job.get('status')!r}")
    if job.get("institution_id") != 1:
        raise RuntimeError("Solve job institution does not match institution 1")
    version_id = job.get("committed_version_id")
    if type(version_id) is not int or version_id < 1:
        raise RuntimeError("Draft job has no committed version identity")
    outcome = job.get("outcome")
    if not isinstance(outcome, dict):
        raise RuntimeError("Draft job has no terminal outcome")
    if (outcome.get("persistence_status") != "COMMITTED"
            or outcome.get("class_coverage_status") != "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"
            or outcome.get("publishable") is not False):
        raise RuntimeError("Job did not establish complete, nonpublishable class coverage")
    return version_id


async def poll_job(fetch, expected_job_id, *, attempts=120, sleep=asyncio.sleep):
    """Poll a bounded number of times; never substitute another version on timeout."""
    for _ in range(attempts):
        job = await asyncio.to_thread(fetch)
        if job_identity(job) != expected_job_id:
            raise RuntimeError("Polled response belongs to a different solve job")
        if job.get("status") in TERMINAL_STATUSES:
            return job
        await sleep(2)
    raise TimeoutError(f"Solve job {expected_job_id} did not reach terminal status")


def verify_counts(*, entries, sections, assigned_rooms, null_rooms, is_current,
                  expected_entries, expected_sections):
    if (entries != expected_entries or sections != expected_sections
            or assigned_rooms != 0 or null_rooms != entries or is_current is not False):
        raise RuntimeError("Persisted draft failed demand/count/roomless/noncurrent acceptance")


def verify_source_demand(placements, source_rows):
    """Match every persisted placement to the precise live component quota."""
    sources = {row["id"]: row for row in source_rows}
    expected = Counter()
    for row in source_rows:
        for component, field in (("L", "lecture_slots_needed"),
                                 ("T", "tutorial_slots_needed"), ("P", "lab_slots_needed")):
            periods = row[field]
            if type(periods) is not int or periods < 0:
                raise RuntimeError("Source demand contains invalid period counts")
            if periods:
                expected[(row["id"], component)] = periods
    actual = Counter()
    for item in placements:
        source = sources.get(item["section_subject_id"])
        if not source or any(source[field] != item[field]
                             for field in ("institution_id", "section_id", "subject_id")):
            raise RuntimeError("Placement does not match its live source identity")
        actual[(item["section_subject_id"], item["component_type"])] += 1
    if actual != expected:
        raise RuntimeError("Persisted placements do not match exact live component demand")


def verify_source_staffing(placements, source_rows, known_faculty_ids):
    """Check that any persisted lead/support IDs match their exact source component."""
    sources = {row["id"]: row for row in source_rows}
    for item in placements:
        source = sources.get(item["section_subject_id"])
        if source is None:
            raise RuntimeError("Staffing readback references an unknown section-subject source")
        lead_field = {"L": "lecture_faculty_id", "T": "tutorial_faculty_id", "P": "lab_lead_faculty_id"}[item["component_type"]]
        lead_id = source.get(lead_field)
        expected = [int(lead_id)] if lead_id is not None and int(lead_id) in known_faculty_ids else []
        if item["component_type"] == "P":
            for faculty_id in source.get("lab_co_faculty_ids") or []:
                faculty_id = int(faculty_id)
                if faculty_id in known_faculty_ids and faculty_id not in expected:
                    expected.append(faculty_id)
        actual = [int(value) for value in item.get("faculty_ids") or []]
        if actual != expected:
            raise RuntimeError(
                f"Persisted {item['component_type']} faculty differs from exact source roles "
                f"for section-subject {item['section_subject_id']}: expected {expected}, got {actual}"
            )


async def main():
    from sqlalchemy import text
    from app.core.auth import create_access_token
    from app.core.database import async_session_factory
    from app.services.roomless_class_placement_contract import verify_roomless_class_placement_snapshot
    print("=" * 80)
    print("LIVE INSTITUTION-1 44-SECTION PROVISIONAL CLASS-COVERAGE GENERATION")
    print("=" * 80)
    
    # 1. Fetch active sections from live database
    async with async_session_factory() as db:
        await db.execute(text("SET app.current_institution_id = '1'"))
        sec_res = await db.execute(text("""
            SELECT name, year_level
            FROM sections
            WHERE institution_id = 1 AND is_active = true
            ORDER BY year_level, name
        """))
        sections = sec_res.fetchall()
        section_names = [s[0] for s in sections]
        
        demand_res = await db.execute(text("""
            SELECT SUM(ss.lecture_slots_needed + ss.tutorial_slots_needed + ss.lab_slots_needed)
            FROM section_subjects ss
            JOIN sections s ON ss.section_id = s.id
            WHERE s.institution_id = 1 AND s.is_active = true
        """))
        canonical_demand = demand_res.scalar() or 0

    print(f"Active Sections:  {len(section_names)}")
    print(f"Canonical Demand: {canonical_demand} contact periods/week")
    
    # 2. Generate signed admin JWT token
    token = create_access_token({
        "sub": "admin@vfstr.ac.in",
        "role": "ADMIN",
        "institution_id": 1,
        "dept_id": 1,
    })
    
    # 3. Construct generation payload
    idempotency_key = f"live-44sec-class-coverage-{uuid.uuid4()}"
    payload = generation_payload(section_names)
    
    # 4. Dispatch generation request to API
    req_body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/solve/generate-from-wizard",
        data=req_body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": idempotency_key,
        },
        method="POST"
    )
    
    print("\nDispatching generation request to /solve/generate-from-wizard...")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            dispatch_status = resp.status
            dispatch_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8")
        raise RuntimeError(f"Dispatch failed with HTTP {e.code}: {err_msg}") from e
        
    print(f"Dispatch accepted (HTTP {dispatch_status})")
    job_id = job_identity(dispatch_data)
    print(f"Job ID: {job_id}")
    print(f"Initial Status: {dispatch_data.get('status')}")
    
    # 5. Poll job status
    print("\nPolling job progress...")
    def fetch_job():
        poll_req = urllib.request.Request(
            f"{API_BASE}/solve/jobs/{job_id}",
            headers={"Accept": "application/json", "Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(poll_req, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))

    job_result = await poll_job(fetch_job, job_id)
    committed_version_id = accepted_draft_version(job_result, job_id)
    elapsed = time.time() - t0
    print(f"\nSolve job {job_id} reached draft in {elapsed:.2f}s")

    print("\n--- Verifying Database Persistence ---")
    async with async_session_factory() as db:
        await db.execute(text("SET app.current_institution_id = '1'"))
        
        job_res = await db.execute(text("""
            SELECT committed_version_id, status
            FROM solve_jobs WHERE id = :job_id AND institution_id = 1
        """), {"job_id": job_id})
        persisted_job = job_res.fetchone()
        if not persisted_job or persisted_job[0] != committed_version_id or persisted_job[1] != "draft":
            raise RuntimeError("Database job does not own the reported committed draft")

        if committed_version_id:
            entry_res = await db.execute(text("""
                SELECT COUNT(*) as total_entries,
                       COUNT(DISTINCT section_id) as total_sections,
                       COUNT(room_id) as assigned_rooms,
                       SUM(CASE WHEN room_id IS NULL THEN 1 ELSE 0 END) as null_rooms
                FROM timetable_entries
                WHERE timetable_version_id = :vid AND institution_id = 1
            """), {"vid": committed_version_id})
            entry_row = entry_res.fetchone()
            if entry_row is None:
                raise RuntimeError("Missing timetable_entries summary row")
            entries_count, sec_count, assigned_rooms, null_rooms = entry_row
            
            ver_res = await db.execute(text("""
                SELECT id, version_label, is_current, notes, created_at, constraint_config_snapshot
                FROM timetable_versions
                WHERE id = :vid AND institution_id = 1
            """), {"vid": committed_version_id})
            v_info = ver_res.fetchone()
            
            if not v_info:
                raise RuntimeError("Committed draft is absent from institution 1")
            verify_counts(
                entries=entries_count, sections=sec_count, assigned_rooms=assigned_rooms,
                null_rooms=null_rooms, is_current=v_info[2],
                expected_entries=canonical_demand, expected_sections=len(section_names),
            )
            rows_res = await db.execute(text("""
                SELECT te.id, te.institution_id, te.section_id, te.subject_id,
                       te.time_slot_id, te.room_id, te.faculty_ids, ts.day, ts.period
                FROM timetable_entries te JOIN time_slots ts ON ts.id = te.time_slot_id
                WHERE te.timetable_version_id = :vid AND te.institution_id = 1
            """), {"vid": committed_version_id})
            rows = [dict(row) for row in rows_res.mappings()]
            config = v_info[5] or {}
            snapshot = verify_roomless_class_placement_snapshot(
                config.get("roomless_class_placement_snapshot_v1"), rows,
            )
            if config.get("publishable") is not False or config.get("provisional_class_coverage") is not True:
                raise RuntimeError("Persisted version lacks nonpublishable provisional profile")
            sources_res = await db.execute(text("""
                SELECT ss.id, ss.institution_id, ss.section_id, ss.subject_id,
                       ss.lecture_slots_needed, ss.tutorial_slots_needed, ss.lab_slots_needed,
                       ss.lecture_faculty_id, ss.tutorial_faculty_id, ss.lab_lead_faculty_id,
                       ss.lab_co_faculty_ids
                FROM section_subjects ss JOIN sections s ON s.id = ss.section_id
                WHERE s.institution_id = 1 AND s.is_active = true AND ss.institution_id = 1
            """))
            source_rows = [dict(row) for row in sources_res.mappings()]
            verify_source_demand(snapshot["placements"], source_rows)
            if payload["provisional_persist_known_faculty"]:
                faculty_ids_res = await db.execute(text("""
                    SELECT id FROM faculty WHERE institution_id = 1
                """))
                known_faculty_ids = {int(row[0]) for row in faculty_ids_res.fetchall()}
                verify_source_staffing(snapshot["placements"], source_rows, known_faculty_ids)

            print(f"Committed Version: #{committed_version_id} ({v_info[1]})")
            print(f"  - Total Entries:       {entries_count}")
            print(f"  - Total Sections:      {sec_count}")
            print(f"  - Assigned Rooms:      {assigned_rooms}")
            print(f"  - Null Rooms:          {null_rooms} (100% roomless: {null_rooms == entries_count})")
            print(f"  - Is Current:          {v_info[2]} (Nonpublishable invariant: {v_info[2] is False})")
            
            # Check year breakdown
            yr_res = await db.execute(text("""
                SELECT s.year_level, COUNT(te.id), COUNT(DISTINCT s.id)
                FROM timetable_entries te
                JOIN sections s ON te.section_id = s.id
                WHERE te.timetable_version_id = :vid AND te.institution_id = 1
                GROUP BY s.year_level
                ORDER BY s.year_level
            """), {"vid": committed_version_id})
            yr_rows = yr_res.fetchall()
            print("\nEntries Scheduled by Cohort:")
            for yr in yr_rows:
                print(f"  Year {yr[0]}: {yr[1]} periods across {yr[2]} sections")

if __name__ == "__main__":
    asyncio.run(main())
