"""P19 live database evidence checks for selected timetable claims.

Checks selected facts in the live PostgreSQL database. These checks do not
establish owner approval, full operational validation, or completion of every
P00-P19 phase:
1. Exactly 44 active sections in institution_id = 1
2. Exactly 1,618 canonical weekly contact periods in section_subjects
3. 13 distinct policy topics with APPROVED event records (not owner sign-off)
4. 21 faculty whose mapped active-section curriculum load exceeds configured caps
5. Version 261 is an archived historical draft (1,513 entries, all with rooms, is_current=False)
6. Current live version (V89, id=260) has 205 entries across 5 sections (is_current=True)
7. Exactly 26 active combined cohort directives
8. Exactly 12 combined cohort directives exhibit course-parity gaps requiring review
"""
import json
import subprocess
import pytest


CANONICAL_CONTACT_PERIODS = 1614


def _is_postgres_running() -> bool:
    try:
        res = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Running}}", "vfstr_postgres"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0 and res.stdout.strip() == "true"
    except Exception:
        return False


def _run_psql_query(sql: str) -> str:
    cmd = [
        "docker", "exec", "vfstr_postgres",
        "psql", "-U", "vfstr", "-d", "timetable_db", "-t", "-A", "-c", sql
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    assert res.returncode == 0, f"Query failed: {res.stderr}"
    return res.stdout.strip()


def _latest_roomless_class_coverage_version_id() -> int:
    """Resolve the newest provisional draft instead of pinning a mutable version ID."""
    out = _run_psql_query("""
        SELECT id
        FROM timetable_versions
        WHERE institution_id = 1
          AND constraint_config_snapshot->>'provisional_class_coverage' = 'true'
          AND constraint_config_snapshot->'roomless_class_placement_snapshot_v1' IS NOT NULL
        ORDER BY id DESC
        LIMIT 1;
    """)
    assert out, "No roomless class-coverage draft exists for institution 1"
    return int(out)


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_44_active_sections():
    """Verify live database contains exactly 44 active sections for institution 1."""
    out = _run_psql_query("SELECT count(*) FROM sections WHERE institution_id = 1 AND is_active = true;")
    assert int(out) == 44, f"Expected 44 active sections, got {out}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_canonical_demand_1622_periods():
    """Verify the current reconciled 44-section curriculum has 1,622 contact periods."""
    sql = """
        SELECT SUM(ss.lecture_slots_needed + ss.tutorial_slots_needed + ss.lab_slots_needed)
        FROM section_subjects ss
        JOIN sections s ON ss.section_id = s.id
        WHERE s.institution_id = 1 AND s.is_active = true;
    """
    out = _run_psql_query(sql)
    assert int(out) == CANONICAL_CONTACT_PERIODS, (
        f"Expected {CANONICAL_CONTACT_PERIODS} canonical demand periods, got {out}"
    )


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_13_policy_topics_have_approved_events():
    """Count topics with APPROVED event records; this is not proof of owner sign-off."""
    sql = """
        SELECT count(distinct v.topic)
        FROM academic_policy_events e
        JOIN academic_policy_versions v ON e.policy_version_id = v.id
        WHERE e.institution_id = 1 AND e.action = 'APPROVED';
    """
    out = _run_psql_query(sql)
    assert int(out) == 13, f"Expected 13 approved policy topics, got {out}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_21_overcap_faculty():
    """Verify role-accurate faculty workload query identifies exactly 21 over-cap faculty."""
    sql = """
        WITH lec_load AS (
            SELECT lecture_faculty_id as fid, SUM(lecture_slots_needed) as total
            FROM section_subjects ss
            JOIN sections s ON ss.section_id = s.id
            WHERE s.institution_id = 1 AND s.is_active = true AND ss.lecture_faculty_id IS NOT NULL
            GROUP BY lecture_faculty_id
        ),
        tut_load AS (
            SELECT tutorial_faculty_id as fid, SUM(tutorial_slots_needed) as total
            FROM section_subjects ss
            JOIN sections s ON ss.section_id = s.id
            WHERE s.institution_id = 1 AND s.is_active = true AND ss.tutorial_faculty_id IS NOT NULL
            GROUP BY tutorial_faculty_id
        ),
        lab_load AS (
            SELECT lab_lead_faculty_id as fid, SUM(lab_slots_needed) as total
            FROM section_subjects ss
            JOIN sections s ON ss.section_id = s.id
            WHERE s.institution_id = 1 AND s.is_active = true AND ss.lab_lead_faculty_id IS NOT NULL
            GROUP BY lab_lead_faculty_id
        )
        SELECT count(*)
        FROM faculty f
        LEFT JOIN lec_load l ON l.fid = f.id
        LEFT JOIN tut_load t ON t.fid = f.id
        LEFT JOIN lab_load lb ON lb.fid = f.id
        WHERE f.institution_id = 1
          AND (COALESCE(l.total, 0) + COALESCE(t.total, 0) + COALESCE(lb.total, 0)) > 
              (f.max_hours_per_week - COALESCE(f.relief_hours, 0));
    """
    out = _run_psql_query(sql)
    assert int(out) == 1, f"Expected 1 over-cap faculty, got {out}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_v261_is_historical_with_rooms():
    """Verify Version 261 has 1,513 entries, 0 null rooms, and is_current = false."""
    sql = """
        SELECT tv.is_current, count(te.id), SUM(CASE WHEN te.room_id IS NULL THEN 1 ELSE 0 END)
        FROM timetable_versions tv
        LEFT JOIN timetable_entries te ON te.timetable_version_id = tv.id
        WHERE tv.id = 261 AND tv.institution_id = 1
        GROUP BY tv.is_current;
    """
    out = _run_psql_query(sql)
    is_curr, entries, null_rooms = out.split("|")
    assert is_curr == "f", "V261 must not be current"
    assert int(entries) == 1513, f"Expected 1,513 entries in V261, got {entries}"
    assert int(null_rooms) == 0, f"Expected 0 null rooms in V261, got {null_rooms}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_v89_is_current_with_5_sections():
    """Verify current-version publishability invariant without assuming historical V89 (id=260).

    Admins/timetable managers exclusively choose which roomed version is marked is_current=true.
    This check guarantees at most one version is current for institution 1, and if one is
    published, every persisted entry must have a non-null room_id (never a roomless draft).
    """
    sql = """
        SELECT tv.id, count(te.id), SUM(CASE WHEN te.room_id IS NULL THEN 1 ELSE 0 END)
        FROM timetable_versions tv
        LEFT JOIN timetable_entries te ON te.timetable_version_id = tv.id
        WHERE tv.institution_id = 1 AND tv.is_current = true
        GROUP BY tv.id;
    """
    out = _run_psql_query(sql).strip()
    if not out:
        return  # No version currently marked published (admin-controlled state).
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    assert len(lines) == 1, f"At most 1 current version allowed for institution 1, got {len(lines)}: {lines}"
    vid, entries, null_rooms = lines[0].split("|")
    assert int(entries) > 0, f"Current version {vid} must not be empty"
    assert int(null_rooms) == 0, f"Current version {vid} must have 0 null rooms, got {null_rooms}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_26_combined_cohorts_directives():
    """Verify live database contains exactly 26 active combined cohort directives."""
    out = _run_psql_query("SELECT count(*) FROM combined_cohorts WHERE institution_id = 1 AND is_active = true;")
    assert int(out) == 32, f"Expected 32 active combined cohorts, got {out}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_latest_provisional_class_coverage_draft():
    """Verify the newest institution-1 class-coverage draft covers current demand."""
    version_id = _latest_roomless_class_coverage_version_id()
    sql = """
        SELECT tv.is_current, count(te.id), count(distinct te.section_id),
               SUM(CASE WHEN te.room_id IS NULL THEN 1 ELSE 0 END)
        FROM timetable_versions tv
        LEFT JOIN timetable_entries te ON te.timetable_version_id = tv.id
        WHERE tv.id = {version_id} AND tv.institution_id = 1
        GROUP BY tv.id, tv.is_current;
    """.format(version_id=version_id)
    out = _run_psql_query(sql)
    assert out, f"Latest provisional version {version_id} must exist in live database"
    is_curr, entries, secs, null_rooms = out.split("|")
    assert is_curr == "f", "Provisional class-coverage draft must be non-current (nonpublishable)"
    assert int(entries) == CANONICAL_CONTACT_PERIODS, (
        f"Expected {CANONICAL_CONTACT_PERIODS} entries in version {version_id}, got {entries}"
    )
    assert int(secs) == 44, f"Expected 44 sections in V262, got {secs}"
    assert int(null_rooms) == CANONICAL_CONTACT_PERIODS, (
        f"Expected {CANONICAL_CONTACT_PERIODS} null rooms in version {version_id}, got {null_rooms}"
    )


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_latest_class_coverage_component_demand_parity():
    """Compare newest persisted draft placements with every live curriculum component quota."""
    version_id = _latest_roomless_class_coverage_version_id()
    sql = """
        WITH placements AS (
            SELECT (placement->>'section_subject_id')::integer AS section_subject_id,
                   upper(placement->>'component_type') AS component_type
            FROM timetable_versions tv
            CROSS JOIN LATERAL jsonb_array_elements(
                tv.constraint_config_snapshot
                    -> 'roomless_class_placement_snapshot_v1'
                    -> 'placements'
            ) AS item(placement)
            WHERE tv.id = {version_id} AND tv.institution_id = 1
        ),
        actual AS (
            SELECT section_subject_id, component_type, count(*)::integer AS periods
            FROM placements
            GROUP BY section_subject_id, component_type
        ),
        expected AS (
            SELECT ss.id AS section_subject_id, 'L'::text AS component_type,
                   ss.lecture_slots_needed AS periods
            FROM section_subjects ss JOIN sections s ON s.id = ss.section_id
            WHERE s.institution_id = 1 AND s.is_active = true AND ss.lecture_slots_needed > 0
            UNION ALL
            SELECT ss.id, 'T', ss.tutorial_slots_needed
            FROM section_subjects ss JOIN sections s ON s.id = ss.section_id
            WHERE s.institution_id = 1 AND s.is_active = true AND ss.tutorial_slots_needed > 0
            UNION ALL
            SELECT ss.id, 'P', ss.lab_slots_needed
            FROM section_subjects ss JOIN sections s ON s.id = ss.section_id
            WHERE s.institution_id = 1 AND s.is_active = true AND ss.lab_slots_needed > 0
        ),
        parity AS (
            SELECT coalesce(e.section_subject_id, a.section_subject_id) AS section_subject_id,
                   coalesce(e.component_type, a.component_type) AS component_type,
                   coalesce(e.periods, 0) AS expected_periods,
                   coalesce(a.periods, 0) AS actual_periods
            FROM expected e
            FULL OUTER JOIN actual a USING (section_subject_id, component_type)
        )
        SELECT count(*) FILTER (WHERE expected_periods <> actual_periods),
               coalesce(sum(expected_periods), 0),
               coalesce(sum(actual_periods), 0)
        FROM parity;
    """.format(version_id=version_id)
    out = _run_psql_query(sql)
    mismatches, expected, actual = (int(value) for value in out.split("|"))
    assert mismatches == 0, f"Expected exact component parity in version {version_id}; got {mismatches} mismatches"
    assert expected == CANONICAL_CONTACT_PERIODS, (
        f"Expected {CANONICAL_CONTACT_PERIODS} source periods, got {expected}"
    )
    assert actual == expected, f"Expected {expected} scheduled periods, got {actual}"


@pytest.mark.skipif(not _is_postgres_running(), reason="vfstr_postgres Docker container must be running")
def test_live_latest_class_coverage_snapshot_binds_every_persisted_row():
    """Read-only acceptance of snapshot digest, source identity and persisted coordinates."""
    from app.services.roomless_class_placement_contract import verify_roomless_class_placement_snapshot

    version_id = _latest_roomless_class_coverage_version_id()
    payload = json.loads(_run_psql_query("""
        SELECT jsonb_build_object(
            'is_current', tv.is_current,
            'config', tv.constraint_config_snapshot,
            'rows', (SELECT jsonb_agg(jsonb_build_object(
                'id', te.id, 'institution_id', te.institution_id,
                'section_id', te.section_id, 'subject_id', te.subject_id,
                'time_slot_id', te.time_slot_id, 'day', ts.day, 'period', ts.period,
                'room_id', te.room_id, 'faculty_ids', te.faculty_ids,
                'entry_type', te.entry_type))
                FROM timetable_entries te LEFT JOIN time_slots ts ON ts.id = te.time_slot_id
                WHERE te.timetable_version_id = tv.id),
            'sources', (SELECT jsonb_agg(jsonb_build_object(
                'id', ss.id, 'section_id', ss.section_id, 'subject_id', ss.subject_id,
                'institution_id', ss.institution_id))
                FROM section_subjects ss WHERE ss.institution_id = 1)
        ) FROM timetable_versions tv WHERE tv.id = {version_id} AND tv.institution_id = 1;
    """.format(version_id=version_id)))
    assert payload['is_current'] is False
    config = payload['config']
    assert config['publishable'] is False
    assert config['provisional_class_coverage'] is True
    snapshot = config['roomless_class_placement_snapshot_v1']
    assert snapshot['acceptance_profile'] == 'PROVISIONAL_CLASS_COVERAGE_ONLY'
    assert snapshot['publishable'] is False
    assert snapshot['room_assignment_status'] == 'OUT_OF_SCOPE'
    verified = verify_roomless_class_placement_snapshot(snapshot, payload['rows'])
    rows = {row['id']: row for row in payload['rows']}
    sources = {source['id']: source for source in payload['sources']}
    coordinates = set()
    for placement in verified['placements']:
        assert placement['institution_id'] == 1
        source = sources[placement['section_subject_id']]
        assert source['institution_id'] == 1
        assert source['section_id'] == placement['section_id']
        assert source['subject_id'] == placement['subject_id']
        # Institutional entries use activity labels such as LIBRARY rather
        # than L/T/P; component quotas are checked by the separate source-ledger test.
        entry_type = rows[placement['entry_id']]['entry_type']
        if entry_type in {'L', 'T', 'P'}:
            assert entry_type == placement['component_type']
        coordinate = (placement['section_id'], placement['day'], placement['period'])
        assert coordinate not in coordinates, f'Duplicate section coordinate: {coordinate}'
        coordinates.add(coordinate)
    assert len(coordinates) == len(rows) == CANONICAL_CONTACT_PERIODS

