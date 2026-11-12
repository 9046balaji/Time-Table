"""Seed script for phase1b_two_tenant_isolated database.
Populates Tenant 1 (VFSTR) and Tenant 2 (VIIT) with complete entity graphs
for all 16 cross-tenant FK relationships.
"""
import asyncio
import os
import asyncpg


async def seed():
    app_user = os.getenv("TIMETABLE_APP_USER", "timetable_app")
    app_pw = os.getenv("TIMETABLE_APP_PASSWORD", "")
    pg_host = os.getenv("POSTGRES_HOST", "postgres")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    db_name = os.getenv("TWO_TENANT_DB_NAME", "phase1b_two_tenant_isolated")

    conn = await asyncpg.connect(
        f"postgresql://{app_user}:{app_pw}@{pg_host}:{pg_port}/{db_name}"
    )

    for inst_id in [1, 2]:
        # Set RLS session context for this tenant
        await conn.execute("SELECT set_config('app.current_institution_id', $1, false)", str(inst_id))
        prefix = f"T{inst_id}"

        # 1. Departments
        dept_id = await conn.fetchval(
            """
            INSERT INTO departments (name, code, institution_id, created_at, updated_at)
            VALUES ($1, $2, $3, now(), now())
            RETURNING id
            """,
            f"{prefix} Dept CSE",
            f"{prefix}_CSE",
            inst_id,
        )

        # 2. Branches
        branch_id = await conn.fetchval(
            """
            INSERT INTO branches (dept_id, code, name, institution_id, created_at, updated_at)
            VALUES ($1, $2, $3, $4, now(), now())
            RETURNING id
            """,
            dept_id,
            f"{prefix}_CS",
            f"{prefix} Computer Science",
            inst_id,
        )

        # 3. Faculty
        fac_id = await conn.fetchval(
            """
            INSERT INTO faculty (dept_id, name, designation, max_hours_per_week, is_external, email, institution_id, created_at, updated_at)
            VALUES ($1, $2, 'Professor', 16, false, $3, $4, now(), now())
            RETURNING id
            """,
            dept_id,
            f"Prof {prefix}",
            f"prof_{prefix.lower()}@vignan.ac.in",
            inst_id,
        )

        # Update head_faculty_id on department
        await conn.execute("UPDATE departments SET head_faculty_id=$1 WHERE id=$2", fac_id, dept_id)

        # 4. Rooms
        room_id = await conn.fetchval(
            """
            INSERT INTO rooms (dept_id, code, room_type, capacity, block, gpu_capable, is_available, institution_id, created_at, updated_at)
            VALUES ($1, $2, 'CLASSROOM', 60, 'MAIN', false, true, $3, now(), now())
            RETURNING id
            """,
            dept_id,
            f"{prefix}-Room-101",
            inst_id,
        )

        # 5. Academic Years
        ay_id = await conn.fetchval(
            """
            INSERT INTO academic_years (year_name, start_date, end_date, is_current, institution_id, created_at, updated_at)
            VALUES ($1, '2026-06-01', '2027-05-31', true, $2, now(), now())
            RETURNING id
            """,
            f"{prefix} 2026-2027",
            inst_id,
        )

        # 6. Sections
        sec_id = await conn.fetchval(
            """
            INSERT INTO sections (branch_id, year_level, label, name, strength, academic_year_id, is_active, institution_id, created_at, updated_at)
            VALUES ($1, 2, 'A', $2, 60, $3, true, $4, now(), now())
            RETURNING id
            """,
            branch_id,
            f"{prefix}-SEC-A",
            ay_id,
            inst_id,
        )

        # 7. Subjects
        subj_id = await conn.fetchval(
            """
            INSERT INTO subjects (dept_id, code, full_name, lecture_hours, tutorial_hours, lab_hours, is_lab, gpu_required, slot_type, institution_id, created_at, updated_at)
            VALUES ($1, $2, $3, 3, 1, 0, false, false, 'THEORY', $4, now(), now())
            RETURNING id
            """,
            dept_id,
            f"{prefix}_CS201",
            f"{prefix} Algorithms",
            inst_id,
        )

        # 8. Solver Runs
        sr_id = await conn.fetchval(
            """
            INSERT INTO solver_runs (status, institution_id, created_at, updated_at)
            VALUES ('COMPLETED', $1, now(), now())
            RETURNING id
            """,
            inst_id,
        )

        # 9. Timetable Versions
        tv_id = await conn.fetchval(
            """
            INSERT INTO timetable_versions (version_label, academic_year_id, solver_run_id, is_active, institution_id, created_at, updated_at)
            VALUES ($1, $2, $3, true, $4, now(), now())
            RETURNING id
            """,
            f"{prefix}-V1",
            ay_id,
            sr_id,
            inst_id,
        )

        # 10. Time Slots
        ts_id = await conn.fetchval(
            """
            INSERT INTO time_slots (day_of_week, period_number, start_time, end_time, institution_id, created_at, updated_at)
            VALUES ('MON', 1, '08:15:00', '09:05:00', $1, now(), now())
            RETURNING id
            """,
            inst_id,
        )

        # 11. Timetable Entries
        await conn.fetchval(
            """
            INSERT INTO timetable_entries (timetable_version_id, section_id, subject_id, room_id, time_slot_id, entry_type, is_global_sync, span_periods, version_token, institution_id, created_at, updated_at)
            VALUES ($1, $2, $3, $4, $5, 'L', false, 1, 1, $6, now(), now())
            RETURNING id
            """,
            tv_id,
            sec_id,
            subj_id,
            room_id,
            ts_id,
            inst_id,
        )

        # 12. Clash Reports
        await conn.execute(
            """
            INSERT INTO clash_reports (timetable_version_id, clash_type, day, period_id, room_id, section_a_id, section_b_id, severity, message, institution_id, created_at, updated_at)
            VALUES ($1, 'ROOM_CLASH', 'MON', 1, $2, $3, $3, 'HIGH', 'Test Clash', $4, now(), now())
            """,
            tv_id,
            room_id,
            sec_id,
            inst_id,
        )

        # 13. Combined Cohorts
        await conn.execute(
            """
            INSERT INTO combined_cohorts (code, primary_section_id, primary_section_name, secondary_section_names, subject_code, room_capacity_needed, is_active, designated_room_id, institution_id, created_at, updated_at)
            VALUES ($1, $2, $3, '[]'::json, $4, 60, true, $5, $6, now(), now())
            """,
            f"{prefix}_CB1",
            sec_id,
            f"{prefix}-SEC-A",
            f"{prefix}_CS201",
            room_id,
            inst_id,
        )

        # 14. Notification Dispatches
        disp_id = await conn.fetchval(
            """
            INSERT INTO notification_dispatches (version_id, trigger_source, institution_id, created_at)
            VALUES ($1, 'MANUAL', $2, now())
            RETURNING id
            """,
            tv_id,
            inst_id,
        )

        # 15. Notification Recipients
        await conn.execute(
            """
            INSERT INTO notification_recipients (dispatch_id, stakeholder_type, stakeholder_id, channel, status, institution_id, created_at)
            VALUES ($1, 'FACULTY', 'FAC001', 'WHATSAPP'::notificationchannel, 'DELIVERED'::notificationstatus, $2, now())
            """,
            disp_id,
            inst_id,
        )

    print("ALL 15 TABLES FOR BOTH TENANTS SEEDED SUCCESSFULLY")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(seed())
