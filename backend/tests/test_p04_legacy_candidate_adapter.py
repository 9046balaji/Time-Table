from datetime import date

import pytest

from app.schemas.session_contract import CalendarBreak, CalendarDefinition, CalendarPeriod
from app.services.legacy_candidate_session_adapter import (
    adapt_legacy_candidate_to_session_snapshot,
    canonical_component_id_from_section_subject,
)
from app.services.session_compatibility_bridge import (
    LegacyEntityBindings,
    LegacyFacultyBinding,
    LegacyPeriodBinding,
    LegacySectionBinding,
    LegacySubjectBinding,
    LegacyVenueBinding,
    bind_persisted_entry_ids,
    restore_sessions_from_legacy_read,
    validate_write_entries_against_snapshot,
)


def _inputs(*, with_break: bool = False):
    periods = (
        CalendarPeriod(period_id="mon-p1", weekday_key="MONDAY_KEY", order_index=10,
                       label="Block A", starts_at="08:00", ends_at="09:00"),
        CalendarPeriod(period_id="mon-p2", weekday_key="MONDAY_KEY", order_index=20,
                       label="Block B", starts_at="09:00", ends_at="10:00"),
        CalendarPeriod(period_id="mon-p3", weekday_key="MONDAY_KEY", order_index=30,
                       label="Block C", starts_at="10:15" if with_break else "10:00", ends_at="11:00"),
    )
    calendar = CalendarDefinition(
        calendar_id="synthetic-adapter", calendar_version="v-test", institution_id=7,
        timezone="Asia/Kolkata", valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
        weekday_keys=("MONDAY_KEY",), weekday_iso_numbers={"MONDAY_KEY": 1},
        periods=periods,
        breaks=(CalendarBreak(break_id="midday-break", weekday_key="MONDAY_KEY", label="Break",
                              starts_at="10:00", ends_at="10:15"),) if with_break else (),
    )
    bindings = (
        LegacyPeriodBinding(period_id="mon-p1", time_slot_id=551, day="MON", period=1,
                            starts_at="08:00", ends_at="09:00"),
        LegacyPeriodBinding(period_id="mon-p2", time_slot_id=552, day="MON", period=2,
                            starts_at="09:00", ends_at="10:00"),
        LegacyPeriodBinding(period_id="mon-p3", time_slot_id=553, day="MON", period=3,
                            starts_at="10:15" if with_break else "10:00", ends_at="11:00"),
    )
    entities = LegacyEntityBindings(
        sections=(LegacySectionBinding(section_id=101, section_name="II-CS-A"),
                  LegacySectionBinding(section_id=102, section_name="II-DS-A")),
        subjects=(LegacySubjectBinding(subject_id=12, subject_code="22CS101", subject_name="Algorithms"),),
        venues=(LegacyVenueBinding(venue_id=81, room_code="NB501"),
                LegacyVenueBinding(venue_id=82, room_code="NB502")),
        faculty=(LegacyFacultyBinding(faculty_id=501, faculty_name="Faculty One"),
                 LegacyFacultyBinding(faculty_id=502, faculty_name="Faculty Two")),
        entry_type_by_activity={"P": "LAB", "L": "THEORY"},
    )
    return calendar, bindings, entities


def _row(*, section_id=101, session_id="joint-lab-1", period=1, span=2, activity="P"):
    row = {
        "teaching_session_id": session_id,
        "section_id": section_id,
        "subject_id": 12,
        "subject_code": "22CS101",
        "component_id": "22CS101-P",
        "room_id": 81,
        "room_code": "NB501",
        "faculty_ids": [501, 502],
        "faculty_names": ["Faculty One", "Faculty Two"],
        "faculty_roles": ["LEAD", "CO_INSTRUCTOR"],
        "day": "MON",
        "period": period,
        "span_periods": span,
        "activity_type": activity,
        "resource_ids": ["projector-1"],
    }
    return row


def _adapt(rows, *, with_break=False, component_map=None):
    calendar, bindings, entities = _inputs(with_break=with_break)
    return adapt_legacy_candidate_to_session_snapshot(
        candidate_rows=rows,
        calendar=calendar,
        period_bindings=bindings,
        entity_bindings=entities,
        academic_year_id=2026,
        policy_version="synthetic-policy-v1",
        data_version="synthetic-master-v1",
        recurrence_starts_on=date(2026, 1, 1),
        recurrence_ends_on=date(2026, 12, 31),
        component_id_by_key=component_map,
    )


def test_adapter_preserves_joint_session_faculty_roles_component_span_and_calendar_identity():
    snapshot = _adapt([_row(section_id=101), _row(section_id=102)])

    assert len(snapshot.sessions) == 1
    session = snapshot.sessions[0]
    assert session.teaching_session_id == "joint-lab-1"
    assert session.participating_section_ids == (101, 102)
    assert session.subject_id == 12
    assert session.component_id == "22CS101-P"
    assert session.venue_id == 81
    assert [(item.faculty_id, item.role) for item in session.faculty] == [
        (501, "LEAD"), (502, "CO_INSTRUCTOR")
    ]
    assert session.occupied_period_ids == ("mon-p1", "mon-p2")
    assert session.starts_at.isoformat() == "2026-01-05T08:00:00+05:30"
    assert session.ends_at.isoformat() == "2026-01-05T10:00:00+05:30"
    assert session.policy_version == "synthetic-policy-v1"
    assert session.data_version == "synthetic-master-v1"
    assert len(snapshot.legacy_rows) == 4
    assert all(row.span_periods == 1 for row in snapshot.legacy_rows)
    assert {link.canonical_session_id for link in snapshot.row_links} == {"joint-lab-1"}


def test_adapter_requires_resource_ids_to_be_explicit_unique_string_sequences():
    row = _row(session_id=None, span=1)
    row["resource_ids"] = ["  projector-1  ", "gpu-4"]
    session = _adapt([row]).sessions[0]
    assert session.resource_ids == ("projector-1", "gpu-4")

    for invalid in ("projector-1", [None], [""], ["projector-1", "projector-1"]):
        row = _row(session_id=None, span=1)
        row["resource_ids"] = invalid
        with pytest.raises(ValueError, match="candidate resource_ids"):
            _adapt([row])


def test_component_identity_derives_from_exact_section_subject_source_row_and_activity():
    assert canonical_component_id_from_section_subject(42, " l ") == "section-subject:42:L"
    assert canonical_component_id_from_section_subject("42", "T") == "section-subject:42:T"
    assert canonical_component_id_from_section_subject(42, "P") == "section-subject:42:P"

    row = _row(session_id="source-bound-lab", activity="P")
    row.pop("component_id")
    row["section_subject_record_id"] = 42
    snapshot = _adapt([row])
    assert snapshot.sessions[0].component_id == "section-subject:42:P"


def test_joint_session_requires_shared_component_binding_across_source_rows():
    first = _row(section_id=101, session_id="joint-source-lab")
    second = _row(section_id=102, session_id="joint-source-lab")
    for row, source_id in ((first, 1001), (second, 2002)):
        row.pop("component_id")
        row["section_subject_record_id"] = source_id

    with pytest.raises(ValueError, match="disagree on subject, component"):
        _adapt([first, second])


@pytest.mark.parametrize("source_id", [None, 0, -1, True, 1.5, "0042", "bad"])
def test_component_identity_rejects_invalid_section_subject_source_ids(source_id):
    with pytest.raises(ValueError, match="section_subject_record_id must be a positive integer"):
        canonical_component_id_from_section_subject(source_id, "L")


@pytest.mark.parametrize("activity", ["", "LAB", "IDP", "LIBRARY"])
def test_component_identity_rejects_non_ltp_activity_suffixes(activity):
    with pytest.raises(ValueError, match="activity_type must be one of L, T, or P"):
        canonical_component_id_from_section_subject(42, activity)


def test_canonical_span_projection_is_not_wizard_compact_span_persistence_shape():
    """P04 currently expands each occupied period; wizard writes one span row.

    Keep this explicit until persistence/readback support a compact multi-period
    row. Attaching this expanded snapshot to the current wizard write would
    reject its own candidate and could not round-trip its entry ID links.
    """
    snapshot = _adapt([_row(section_id=101), _row(section_id=102)])
    assert len(snapshot.sessions) == 1
    assert len(snapshot.legacy_rows) == 4  # two sections × two occupied periods
    assert all(row.span_periods == 1 for row in snapshot.legacy_rows)

    compact_wizard_rows = [
        {
            "section_id": section_id,
            "section": section_name,
            "subject_id": 12,
            "subject_code": "22CS101",
            "room_id": 81,
            "room": "NB501",
            "time_slot_id": 551,
            "day": "MON",
            "period": 1,
            "entry_type": "P",
            "span_periods": 2,
            "faculty_ids": [501, 502],
        }
        for section_id, section_name in ((101, "II-CS-A"), (102, "II-DS-A"))
    ]
    with pytest.raises(ValueError, match="legacy write rows differ from the typed session projection"):
        validate_write_entries_against_snapshot(compact_wizard_rows, snapshot)


@pytest.mark.no_db
def test_expanded_persistence_readback_preserves_component_shared_session_and_faculty_roles():
    """Canonical identity survives the currently supported expanded row path.

    The wizard's compact span representation is intentionally not asserted as
    supported here; the preceding test pins that mismatch until the persistence
    and readback contracts can represent one DB row covering several periods.
    """
    snapshot = _adapt([_row(section_id=101), _row(section_id=102)])
    write_rows = [row.as_legacy_dict() for row in snapshot.legacy_rows]
    validate_write_entries_against_snapshot(write_rows, snapshot)

    entry_ids = {
        (row.section_id, row.time_slot_id): 1000 + index
        for index, row in enumerate(snapshot.legacy_rows, start=1)
    }
    persisted_snapshot = bind_persisted_entry_ids(snapshot, entry_ids)
    read_rows = []
    for row in persisted_snapshot.legacy_rows:
        payload = row.as_legacy_dict()
        payload["id"] = row.entry_id
        read_rows.append(payload)

    restored = restore_sessions_from_legacy_read(persisted_snapshot, read_rows)
    assert len(restored) == 1
    session = restored[0]
    assert session.teaching_session_id == "joint-lab-1"
    assert session.participating_section_ids == (101, 102)
    assert session.component_id == "22CS101-P"
    assert session.occupied_period_ids == ("mon-p1", "mon-p2")
    assert [(item.faculty_id, item.role) for item in session.faculty] == [
        (501, "LEAD"), (502, "CO_INSTRUCTOR")
    ]


@pytest.mark.no_db
def test_expanded_readback_requires_exact_canonical_persisted_faculty_ids():
    snapshot = _adapt([_row(section_id=101, span=1)])
    persisted = bind_persisted_entry_ids(
        snapshot,
        {(row.section_id, row.time_slot_id): 1200 + index
         for index, row in enumerate(snapshot.legacy_rows)},
    )
    rows = []
    for projected in persisted.legacy_rows:
        payload = projected.as_legacy_dict()
        payload["id"] = projected.entry_id
        rows.append(payload)

    missing_faculty_ids = [dict(row) for row in rows]
    missing_faculty_ids[0].pop("faculty_ids")
    with pytest.raises(ValueError, match="missing persisted field faculty_ids"):
        restore_sessions_from_legacy_read(persisted, missing_faculty_ids)

    for invalid_ids in ([501.75, 502], ["0501", 502], [True, 502], "501"):
        malformed = [dict(row) for row in rows]
        malformed[0]["faculty_ids"] = invalid_ids
        with pytest.raises(ValueError, match="invalid faculty identity"):
            restore_sessions_from_legacy_read(persisted, malformed)


def test_adapter_uses_explicit_component_crosswalk_and_deterministic_candidate_id():
    row = _row(session_id=None, activity="L", span=1)
    row.pop("component_id")
    first = _adapt([row], component_map={(101, 12, "L"): "22CS101-L"})
    second = _adapt([dict(row)], component_map={(101, 12, "L"): "22CS101-L"})

    assert first.sessions[0].component_id == "22CS101-L"
    assert first.sessions[0].teaching_session_id.startswith("candidate-")
    assert first.sessions[0].teaching_session_id == second.sessions[0].teaching_session_id


def test_adapter_rejects_missing_component_role_binding_or_ambiguous_shared_rows():
    row = _row(session_id=None, activity="L", span=1)
    row.pop("component_id")
    with pytest.raises(ValueError, match="no explicit curriculum component identity"):
        _adapt([row])

    row_with_no_role = _row(session_id=None, activity="L", span=1)
    row_with_no_role.pop("faculty_roles")
    with pytest.raises(ValueError, match="one explicit faculty role"):
        _adapt([row_with_no_role])

    changed_section_row = _row(section_id=102)
    changed_section_row["room_id"] = 82
    changed_section_row["room_code"] = "NB502"
    with pytest.raises(ValueError, match="disagree on subject, component, room, faculty"):
        _adapt([_row(section_id=101), changed_section_row])


def test_adapter_fails_closed_on_break_crossing_and_unknown_period_mapping():
    with pytest.raises(ValueError, match="crosses protected break"):
        _adapt([_row(session_id=None, period=2, span=2)], with_break=True)

    row = _row(session_id=None, period=4, span=1)
    with pytest.raises(ValueError, match="has no explicit calendar binding"):
        _adapt([row])


def test_adapter_rejects_candidate_and_explicit_identity_conflicts():
    with pytest.raises(ValueError, match="within the explicit calendar validity"):
        calendar, bindings, entities = _inputs()
        adapt_legacy_candidate_to_session_snapshot(
            candidate_rows=[_row()], calendar=calendar, period_bindings=bindings,
            entity_bindings=entities, academic_year_id=2026,
            policy_version="p1", data_version="d1",
            recurrence_starts_on=date(2025, 12, 1), recurrence_ends_on=date(2026, 12, 31),
        )

    with pytest.raises(ValueError, match="has no explicit entity binding"):
        row = _row(session_id=None)
        row["faculty_ids"] = [999]
        row["faculty_names"] = ["Unknown"]
        _adapt([row])


@pytest.mark.parametrize("faculty_id", [501.75, "0501", 0, -1, True, "not-an-id"])
def test_adapter_rejects_noncanonical_or_noninteger_faculty_ids(faculty_id):
    row = _row(session_id=None)
    row["faculty_ids"] = [faculty_id]
    if faculty_id == "0501":
        row["faculty_names"] = ["Faculty One"]
    with pytest.raises(ValueError, match="candidate faculty IDs must be positive integers"):
        _adapt([row])


def test_current_wizard_candidate_shape_fails_closed_without_canonical_identity_bindings():
    """A raw CSAT row is not yet safe input for the canonical P04 adapter.

    The wizard supplies display/generated IDs and faculty names at the solver
    boundary. A caller must first bind those values to stable database and
    component identities; direct conversion must not guess.
    """
    candidate = {
        "id": "II-CS-A_22CS101(P)_03_101",
        "section_id": "II-CS-A",
        "section": "II-CS-A",
        "subject_id": "II-CS-A_22CS101(P)_03_101",
        "subject_code": "22CS101(P)",
        "room_id": "NB501",
        "room_code": "NB501",
        "time_slot_id": 551,
        "day": "MON",
        "period": 1,
        "faculty": "Faculty One",
        "faculty_id": 501,
        "facultyNames": ["Faculty One", "Faculty Two"],
        "entry_type": "P",
        "span_periods": 2,
    }
    with pytest.raises(ValueError, match="valid section_id"):
        _adapt([candidate])

    # Even after a caller resolves section and subject IDs, the route shape
    # still lacks explicit faculty role bindings required by the contract.
    candidate["section_id"] = 101
    candidate["subject_id"] = 12
    candidate["subject_code"] = "22CS101"
    candidate["component_id"] = "22CS101-P"
    candidate["room_id"] = 81
    with pytest.raises(ValueError, match="one explicit faculty role"):
        _adapt([candidate])


@pytest.mark.no_db
def test_solver_candidate_preserves_source_curriculum_row_identity_without_claiming_authority():
    """Stable source IDs survive CP-SAT output while P04 canonical bindings remain explicit."""
    from backend.solver.csat_solver import CPSATSolver, SolverConfig

    sections = [{
        "id": "II-CS-A", "section_record_id": 101, "year_level": 2,
        "student_count": 20,
    }]
    section_subjects = [{
        "section_id": "II-CS-A", "subject_id": "generated-1",
        "subject_code": "22CS101", "subject_name": "Algorithms",
        "subject_type": "L", "total_slots_needed": 1,
        "faculty_name": "Faculty One", "faculty_id": 501,
        "section_subject_record_id": 9001, "subject_record_id": 12,
        "activity_type": "L",
    }]
    rooms = [{"id": 81, "code": "NB501", "room_type": "classroom", "capacity": 40}]
    time_slots = [
        {"id": index + 1, "day": day, "period": period, "is_blocked": False}
        for index, (day, period) in enumerate(
            (day, period) for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            for period in range(1, 9)
        )
    ]
    result = CPSATSolver(SolverConfig(timeout_seconds=3, use_hierarchical=False)).solve(
        sections, section_subjects, rooms, time_slots,
    )

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    candidate = result["entries"][0]
    assert candidate["section_record_id"] == 101
    assert candidate["section_subject_record_id"] == 9001
    assert candidate["subject_record_id"] == 12
    assert candidate["activity_type"] == "L"
    assert "component_id" not in candidate
    assert "faculty_roles" not in candidate


def test_adapter_supports_roomless_teaching_session_and_projects_null_room_legacy_rows():
    calendar, bindings, entities = _inputs()
    row = {
        "teaching_session_id": "roomless-lecture-1",
        "section_id": 101,
        "subject_id": 12,
        "subject_code": "22CS101",
        "component_id": "22CS101-L",
        "faculty_ids": [501],
        "faculty_names": ["Faculty One"],
        "faculty_roles": ["LEAD"],
        "day": "MON",
        "period": 1,
        "span_periods": 1,
        "activity_type": "L",
    }
    snapshot = adapt_legacy_candidate_to_session_snapshot(
        candidate_rows=[row],
        calendar=calendar,
        period_bindings=bindings,
        entity_bindings=entities,
        academic_year_id=2026,
        policy_version="synthetic-policy-v1",
        data_version="synthetic-master-v1",
        recurrence_starts_on=date(2026, 1, 1),
        recurrence_ends_on=date(2026, 12, 31),
        allow_roomless=True,
    )

    assert len(snapshot.sessions) == 1
    session = snapshot.sessions[0]
    assert session.contract_version == "1.1"
    assert session.activity_kind == "TEACHING_ROOM_PENDING"
    assert session.venue_id is None
    assert session.subject_id == 12
    assert session.component_id == "22CS101-L"

    assert len(snapshot.legacy_rows) == 1
    legacy_row = snapshot.legacy_rows[0]
    assert legacy_row.room_id is None
    assert legacy_row.room is None
    dict_repr = legacy_row.as_legacy_dict()
    assert dict_repr["room_id"] is None
    assert dict_repr["room_code"] is None

    write_entry = {
        "section_id": 101,
        "section": "II-CS-A",
        "subject_id": 12,
        "subject_code": "22CS101",
        "room_id": None,
        "room": None,
        "time_slot_id": 551,
        "day": "MON",
        "period": 1,
        "entry_type": "THEORY",
        "span_periods": 1,
        "faculty_ids": [501],
    }
    validate_write_entries_against_snapshot([write_entry], snapshot)

    bound = bind_persisted_entry_ids(snapshot, {(101, 551): 7001})
    read_entry = {
        "id": 7001,
        "institution_id": 7,
        "section_id": 101,
        "subject_id": 12,
        "subject_code": "22CS101",
        "room_id": None,
        "room": None,
        "time_slot_id": 551,
        "day": "MON",
        "period": 1,
        "entry_type": "THEORY",
        "span_periods": 1,
        "is_global_sync": False,
        "faculty_ids": [501],
    }
    restored = restore_sessions_from_legacy_read(bound, [read_entry])
    assert len(restored) == 1
    assert restored[0].venue_id is None
    assert restored[0].teaching_session_id == "roomless-lecture-1"


def test_roomless_session_rejects_injected_venue_id_on_construction():
    from app.schemas.session_contract import SessionRecurrence, TeachingSession
    from datetime import datetime, timezone

    with pytest.raises(ValueError, match="roomless teaching sessions require venue_id to be None"):
        TeachingSession(
            contract_version="1.1",
            teaching_session_id="invalid-roomless-1",
            institution_id=7,
            academic_year_id=2026,
            calendar_id="synthetic-adapter",
            calendar_version="v-test",
            policy_version="synthetic-policy-v1",
            data_version="synthetic-master-v1",
            activity_kind="TEACHING_ROOM_PENDING",
            activity_type="L",
            subject_id=12,
            component_id="22CS101-L",
            participating_section_ids=(101,),
            venue_id=81,  # Must fail closed when venue_id is provided
            occupied_period_ids=("mon-p1",),
            weekday_key="MONDAY_KEY",
            starts_at=datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc),
            ends_at=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
            recurrence=SessionRecurrence(
                frequency="WEEKLY",
                weekday_keys=("MONDAY_KEY",),
                starts_on=date(2026, 1, 1),
                ends_on=date(2026, 12, 31),
            ),
        )


def test_roomless_session_readback_rejects_injected_room_id_in_persisted_row():
    calendar, bindings, entities = _inputs()
    row = {
        "teaching_session_id": "roomless-lecture-2",
        "section_id": 101,
        "subject_id": 12,
        "subject_code": "22CS101",
        "component_id": "22CS101-L",
        "day": "MON",
        "period": 1,
        "activity_type": "L",
    }
    snapshot = adapt_legacy_candidate_to_session_snapshot(
        candidate_rows=[row],
        calendar=calendar,
        period_bindings=bindings,
        entity_bindings=entities,
        academic_year_id=2026,
        policy_version="synthetic-policy-v1",
        data_version="synthetic-master-v1",
        recurrence_starts_on=date(2026, 1, 1),
        recurrence_ends_on=date(2026, 12, 31),
        allow_roomless=True,
    )
    bound = bind_persisted_entry_ids(snapshot, {(101, 551): 7002})

    # Readback row has injected room_id=81 when snapshot expected room_id=None
    tampered_entry = {
        "id": 7002,
        "institution_id": 7,
        "section_id": 101,
        "subject_id": 12,
        "subject_code": "22CS101",
        "room_id": 81,  # Injected!
        "room": "NB501",
        "time_slot_id": 551,
        "day": "MON",
        "period": 1,
        "entry_type": "THEORY",
        "span_periods": 1,
        "is_global_sync": False,
        "faculty_ids": [],
    }
    with pytest.raises(ValueError, match="changed room_id; expected None"):
        restore_sessions_from_legacy_read(bound, [tampered_entry])


def test_adapter_rejects_roomless_row_when_allow_roomless_is_false():
    calendar, bindings, entities = _inputs()
    row = {
        "section_id": 101,
        "subject_id": 12,
        "subject_code": "22CS101",
        "component_id": "22CS101-L",
        "day": "MON",
        "period": 1,
        "activity_type": "L",
    }
    with pytest.raises(ValueError, match="candidate row needs an explicit room_id or room_code"):
        adapt_legacy_candidate_to_session_snapshot(
            candidate_rows=[row],
            calendar=calendar,
            period_bindings=bindings,
            entity_bindings=entities,
            academic_year_id=2026,
            policy_version="synthetic-policy-v1",
            data_version="synthetic-master-v1",
            recurrence_starts_on=date(2026, 1, 1),
            recurrence_ends_on=date(2026, 12, 31),
            allow_roomless=False,
        )


def test_roomless_session_allows_unassigned_faculty_when_permitted():
    calendar, bindings, entities = _inputs()
    row = {
        "teaching_session_id": "roomless-unstaffed-1",
        "section_id": 101,
        "subject_id": 12,
        "subject_code": "22CS101",
        "component_id": "22CS101-L",
        "day": "MON",
        "period": 1,
        "activity_type": "L",
    }
    snapshot = adapt_legacy_candidate_to_session_snapshot(
        candidate_rows=[row],
        calendar=calendar,
        period_bindings=bindings,
        entity_bindings=entities,
        academic_year_id=2026,
        policy_version="synthetic-policy-v1",
        data_version="synthetic-master-v1",
        recurrence_starts_on=date(2026, 1, 1),
        recurrence_ends_on=date(2026, 12, 31),
        allow_roomless=True,
    )
    assert snapshot.sessions[0].faculty == ()
    assert snapshot.legacy_rows[0].faculty_ids == ()

    write_entry = {
        "section_id": 101,
        "section": "II-CS-A",
        "subject_id": 12,
        "subject_code": "22CS101",
        "room_id": None,
        "room": None,
        "time_slot_id": 551,
        "day": "MON",
        "period": 1,
        "entry_type": "THEORY",
        "span_periods": 1,
        "faculty_ids": [],
    }
    validate_write_entries_against_snapshot([write_entry], snapshot)
