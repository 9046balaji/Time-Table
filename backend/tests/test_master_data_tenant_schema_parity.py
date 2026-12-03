"""Keep ORM metadata aligned with tenant-composite integrity migrations."""

import pytest
from sqlalchemy import UniqueConstraint

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution_config import ElectiveBasket, ElectiveBasketSubject, SectionBatch
from app.models.multi_faculty_assignment import MultiFacultyAssignment
from app.models.notification import NotificationDispatch, TimetableChangeSet
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.timetable_backup import TimetableEntryBackup, TimetableVersionBackup
from app.models.agent import AgentAction, AgentDecision, AgentEvent, AgentRun, AgentSession, ApprovalRequest
from app.models.clash_report import ClashReport
from app.models.time_slot import TimeSlot


@pytest.mark.parametrize(
    ("model", "constraint_name", "local_columns", "remote_table", "remote_columns"),
    [
        (Branch, "fk_branches_dept_composite", ("institution_id", "dept_id"), "departments", ("institution_id", "id")),
        (Faculty, "fk_faculty_dept_composite", ("institution_id", "dept_id"), "departments", ("institution_id", "id")),
        (Room, "fk_rooms_dept_composite", ("institution_id", "dept_id"), "departments", ("institution_id", "id")),
        (Subject, "fk_subjects_dept_composite", ("institution_id", "dept_id"), "departments", ("institution_id", "id")),
        (Section, "fk_sections_branch_composite", ("institution_id", "branch_id"), "branches", ("institution_id", "id")),
        (Section, "fk_sections_academic_year_composite", ("institution_id", "academic_year_id"), "academic_years", ("institution_id", "id")),
        (Section, "fk_sections_anchor_room_tenant", ("institution_id", "anchor_room_id"), "rooms", ("institution_id", "id")),
    ],
)
def test_core_master_models_declare_migrated_tenant_composite_foreign_keys(
    model, constraint_name, local_columns, remote_table, remote_columns
):
    constraints = {
        constraint.name: constraint
        for constraint in model.__table__.foreign_key_constraints
    }
    constraint = constraints[constraint_name]
    assert tuple(column.name for column in constraint.columns) == local_columns
    elements = tuple(constraint.elements)
    assert tuple(element.column.table.name for element in elements) == (remote_table, remote_table)
    assert tuple(element.column.name for element in elements) == remote_columns
    assert constraint.ondelete == "RESTRICT"


def test_branch_metadata_declares_tenant_candidate_key_used_by_composite_foreign_keys():
    constraints = {constraint.name for constraint in Branch.__table__.constraints}
    assert "uq_branches_inst_id" in constraints
    assert "uq_academic_years_inst_id" in {
        constraint.name for constraint in AcademicYear.__table__.constraints
    }


@pytest.mark.parametrize(
    ("model", "constraint_name", "local_columns", "remote_table", "remote_columns", "ondelete", "set_null_columns"),
    [
        (SectionSubject, "fk_sec_sub_section_composite", ("institution_id", "section_id"), "sections", ("institution_id", "id"), "CASCADE", None),
        (SectionSubject, "fk_sec_sub_subject_composite", ("institution_id", "subject_id"), "subjects", ("institution_id", "id"), "CASCADE", None),
        (SectionSubject, "fk_sec_sub_lecfac_composite", ("institution_id", "lecture_faculty_id"), "faculty", ("institution_id", "id"), "SET NULL", ("lecture_faculty_id",)),
        (SectionSubject, "fk_sec_sub_tutfac_composite", ("institution_id", "tutorial_faculty_id"), "faculty", ("institution_id", "id"), "SET NULL", ("tutorial_faculty_id",)),
        (SectionSubject, "fk_sec_sub_labfac_composite", ("institution_id", "lab_lead_faculty_id"), "faculty", ("institution_id", "id"), "SET NULL", ("lab_lead_faculty_id",)),
        (ClashReport, "fk_clash_version_composite", ("institution_id", "timetable_version_id"), "timetable_versions", ("institution_id", "id"), "CASCADE", None),
        (TimetableVersion, "fk_versions_academic_year_composite", ("institution_id", "academic_year_id"), "academic_years", ("institution_id", "id"), "RESTRICT", None),
        (TimetableEntry, "fk_entries_version_composite", ("institution_id", "timetable_version_id"), "timetable_versions", ("institution_id", "id"), "CASCADE", None),
        (TimetableEntry, "fk_entries_section_composite", ("institution_id", "section_id"), "sections", ("institution_id", "id"), "CASCADE", None),
        (TimetableEntry, "fk_entries_room_composite", ("institution_id", "room_id"), "rooms", ("institution_id", "id"), "SET NULL", ("room_id",)),
        (TimetableEntry, "fk_entries_subject_composite", ("institution_id", "subject_id"), "subjects", ("institution_id", "id"), "RESTRICT", None),
        (TimetableEntry, "fk_entries_time_slot_composite", ("institution_id", "time_slot_id"), "time_slots", ("institution_id", "id"), "RESTRICT", None),
        (TimetableEntryFaculty, "fk_entry_fac_entry_composite", ("institution_id", "timetable_entry_id"), "timetable_entries", ("institution_id", "id"), "CASCADE", None),
        (TimetableEntryFaculty, "fk_entry_fac_faculty_composite", ("institution_id", "faculty_id"), "faculty", ("institution_id", "id"), "CASCADE", None),
        (SectionBatch, "fk_sec_batches_section_composite", ("institution_id", "section_id"), "sections", ("institution_id", "id"), "CASCADE", None),
        (ElectiveBasket, "fk_elec_baskets_ay_composite", ("institution_id", "academic_year_id"), "academic_years", ("institution_id", "id"), "RESTRICT", None),
        (ElectiveBasketSubject, "fk_ebs_basket_composite", ("institution_id", "basket_id"), "elective_baskets", ("institution_id", "id"), "CASCADE", None),
        (ElectiveBasketSubject, "fk_ebs_subject_composite", ("institution_id", "subject_id"), "subjects", ("institution_id", "id"), "CASCADE", None),
        (AgentAction, "fk_agent_actions_session_composite", ("institution_id", "session_id"), "agent_sessions", ("institution_id", "id"), "CASCADE", None),
        (AgentDecision, "fk_agent_decisions_session_composite", ("institution_id", "session_id"), "agent_sessions", ("institution_id", "id"), "CASCADE", None),
        (AgentEvent, "fk_agent_events_session_composite", ("institution_id", "session_id"), "agent_sessions", ("institution_id", "id"), "CASCADE", None),
        (AgentRun, "fk_agent_runs_session_composite", ("institution_id", "session_id"), "agent_sessions", ("institution_id", "id"), "CASCADE", None),
        (ApprovalRequest, "fk_approval_requests_session_composite", ("institution_id", "session_id"), "agent_sessions", ("institution_id", "id"), "CASCADE", None),
    ],
)
def test_remaining_phase1b_composite_tenant_foreign_keys_match_migration(
    model, constraint_name, local_columns, remote_table, remote_columns, ondelete, set_null_columns
):
    from app.models.constraints import TenantSetNullForeignKeyConstraint

    constraints = {constraint.name: constraint for constraint in model.__table__.foreign_key_constraints}
    constraint = constraints[constraint_name]
    assert tuple(column.name for column in constraint.columns) == local_columns
    assert tuple(element.column.table.name for element in constraint.elements) == (remote_table, remote_table)
    assert tuple(element.column.name for element in constraint.elements) == remote_columns
    assert constraint.ondelete == ondelete
    if set_null_columns is None:
        assert not isinstance(constraint, TenantSetNullForeignKeyConstraint)
    else:
        assert isinstance(constraint, TenantSetNullForeignKeyConstraint)
        assert constraint.set_null_columns == set_null_columns


def test_elective_basket_has_candidate_key_for_migrated_subject_composite_fk():
    assert "uq_elective_baskets_inst_id" in {
        constraint.name for constraint in ElectiveBasket.__table__.constraints
    }


@pytest.mark.parametrize(
    ("model", "constraint_name", "local_columns", "remote_table", "remote_columns", "ondelete", "set_null_columns"),
    [
        (TimetableChangeSet, "fk_change_sets_version_tenant", ("institution_id", "version_id"), "timetable_versions", ("institution_id", "id"), "RESTRICT", None),
        (TimetableChangeSet, "fk_change_sets_dispatch_tenant", ("institution_id", "dispatch_id"), "notification_dispatches", ("institution_id", "id"), "SET NULL", ("dispatch_id",)),
        (MultiFacultyAssignment, "fk_multi_faculty_section_subject_tenant", ("institution_id", "section_subject_id"), "section_subjects", ("institution_id", "id"), "CASCADE", None),
        (MultiFacultyAssignment, "fk_multi_faculty_primary_faculty_tenant", ("institution_id", "primary_faculty_id"), "faculty", ("institution_id", "id"), "RESTRICT", None),
        (TimetableVersionBackup, "fk_versions_backup_academic_year_tenant", ("institution_id", "academic_year_id"), "academic_years", ("institution_id", "id"), "RESTRICT", None),
        (TimetableEntryBackup, "fk_entries_backup_version_tenant", ("institution_id", "backup_version_id"), "timetable_versions_backup", ("institution_id", "id"), "CASCADE", None),
        (TimetableEntryBackup, "fk_entries_backup_section_tenant", ("institution_id", "section_id"), "sections", ("institution_id", "id"), "RESTRICT", None),
        (TimetableEntryBackup, "fk_entries_backup_subject_tenant", ("institution_id", "subject_id"), "subjects", ("institution_id", "id"), "SET NULL", ("subject_id",)),
        (TimetableEntryBackup, "fk_entries_backup_room_tenant", ("institution_id", "room_id"), "rooms", ("institution_id", "id"), "SET NULL", ("room_id",)),
        (TimetableEntryBackup, "fk_entries_backup_slot_tenant", ("institution_id", "time_slot_id"), "time_slots", ("institution_id", "id"), "RESTRICT", None),
    ],
)
def test_phase1d_composite_fks_match_model_metadata(
    model, constraint_name, local_columns, remote_table, remote_columns, ondelete, set_null_columns
):
    from app.models.constraints import TenantSetNullForeignKeyConstraint

    constraints = {constraint.name: constraint for constraint in model.__table__.foreign_key_constraints}
    constraint = constraints[constraint_name]
    assert tuple(column.name for column in constraint.columns) == local_columns
    assert tuple(element.column.table.name for element in constraint.elements) == (remote_table, remote_table)
    assert tuple(element.column.name for element in constraint.elements) == remote_columns
    assert constraint.ondelete == ondelete
    if set_null_columns is None:
        assert not isinstance(constraint, TenantSetNullForeignKeyConstraint)
    else:
        assert isinstance(constraint, TenantSetNullForeignKeyConstraint)
        assert constraint.set_null_columns == set_null_columns


@pytest.mark.parametrize(
    ("model", "index_name"),
    [
        (Department, "uq_departments_inst_id"),
        (Branch, "uq_branches_inst_id"),
        (AcademicYear, "uq_academic_years_inst_id"),
        (Room, "uq_rooms_inst_id"),
        (Faculty, "uq_faculty_inst_id"),
        (Subject, "uq_subjects_inst_id"),
        (Section, "uq_sections_inst_id"),
        (TimeSlot, "uq_time_slots_inst_id"),
        (TimetableVersion, "uq_timetable_versions_inst_id"),
        (AgentSession, "uq_agent_sessions_inst_id"),
        (ElectiveBasket, "uq_elective_baskets_inst_id"),
        (SectionSubject, "uq_section_subjects_inst_id"),
        (TimetableEntry, "uq_timetable_entries_inst_id"),
        (NotificationDispatch, "uq_notification_dispatches_inst_id"),
        (TimetableChangeSet, "uq_timetable_change_sets_inst_id"),
        (MultiFacultyAssignment, "uq_multi_faculty_assignments_inst_id"),
        (TimetableVersionBackup, "uq_timetable_versions_backup_inst_id"),
        (TimetableEntryBackup, "uq_timetable_entries_backup_inst_id"),
    ],
)
def test_migrated_tenant_candidate_keys_match_model_metadata(model, index_name):
    candidates = {
        candidate.name: candidate
        for candidate in (*model.__table__.indexes, *model.__table__.constraints)
    }
    assert index_name in candidates
    candidate = candidates[index_name]
    assert isinstance(candidate, UniqueConstraint) or candidate.unique
    assert tuple(column.name for column in candidate.columns) == ("institution_id", "id")
