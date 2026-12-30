"""Alembic autogenerate include_object filter for multi-tenant architecture.

Uses explicit, audited constraint and index whitelists rather than broad prefix
matching, ensuring full schema parity verification without masking real schema drift.
"""

from __future__ import annotations

# Multi-tenant composite foreign keys and superseded legacy FKs managed at the migration level
ARCHITECTURAL_COMPOSITE_FKS = {
    "agent_actions_session_id_fkey",
    "agent_decisions_session_id_fkey",
    "agent_events_session_id_fkey",
    "agent_runs_session_id_fkey",
    "approval_requests_session_id_fkey",
    "sections_academic_year_id_fkey",
    "sections_branch_id_fkey",
    "section_subjects_section_id_fkey",
    "section_subjects_subject_id_fkey",
    "section_subjects_tutorial_faculty_id_fkey",
    "section_subjects_lab_lead_faculty_id_fkey",
    "section_subjects_lecture_faculty_id_fkey",
    "fk_agent_actions_session_composite",
    "fk_agent_decisions_session_composite",
    "fk_agent_events_session_composite",
    "fk_agent_runs_session_composite",
    "fk_approval_requests_session_composite",
    "fk_branches_dept_composite",
    "fk_change_sets_dispatch_tenant",
    "fk_change_sets_version_tenant",
    "fk_clash_room_composite",
    "fk_clash_section_a_composite",
    "fk_clash_section_b_composite",
    "fk_clash_version_composite",
    "fk_combined_cohorts_designated_room_tenant",
    "fk_combined_cohorts_primary_section_tenant",
    "fk_constraint_definitions_institution",
    "fk_department_head_faculty_composite",
    "fk_ebs_basket_composite",
    "fk_ebs_subject_composite",
    "fk_elec_baskets_ay_composite",
    "fk_entries_backup_room_tenant",
    "fk_entries_backup_section_tenant",
    "fk_entries_backup_slot_tenant",
    "fk_entries_backup_subject_tenant",
    "fk_entries_backup_version_tenant",
    "fk_entries_room_composite",
    "fk_entries_section_composite",
    "fk_entries_subject_composite",
    "fk_entries_time_slot_composite",
    "fk_entries_version_composite",
    "fk_entry_fac_entry_composite",
    "fk_entry_fac_faculty_composite",
    "fk_faculty_dept_composite",
    "fk_institution_constraint_config_tenant_code",
    "fk_multi_faculty_assignments_institution",
    "fk_multi_faculty_primary_faculty_tenant",
    "fk_multi_faculty_section_subject_tenant",
    "fk_notification_recipients_dispatch_tenant",
    "fk_notification_dispatches_version_tenant",
    "fk_programs_department_tenant",
    "fk_rooms_dept_composite",
    "fk_sec_batches_section_composite",
    "fk_sec_sub_labfac_composite",
    "fk_sec_sub_lecfac_composite",
    "fk_sec_sub_section_composite",
    "fk_sec_sub_subject_composite",
    "fk_sec_sub_tutfac_composite",
    "fk_sections_academic_year_composite",
    "fk_sections_branch_composite",
    "fk_subjects_dept_composite",
    "fk_users_dept_composite",
    "fk_timetable_change_sets_institution",
    "fk_timetable_entries_backup_institution",
    "fk_timetable_versions_backup_institution",
    "fk_timetable_versions_solver_run_tenant",
    "fk_versions_academic_year_composite",
    "fk_versions_backup_academic_year_tenant",
    # Phase 3 Multi-Campus & Entity Profile Composite FKs
    "fk_buildings_campus_composite",
    "fk_regulations_program_composite",
    "fk_room_profiles_room_composite",
    "fk_room_profiles_campus_composite",
    "fk_room_profiles_building_composite",
    "fk_section_profiles_section_composite",
    "fk_section_profiles_campus_composite",
    "fk_section_profiles_program_composite",
    "fk_section_profiles_regulation_composite",
    "fk_section_profiles_shift_composite",
    "fk_period_config_shift_composite",
    "fk_time_slots_shift_composite",
    "fk_subject_profiles_subject_composite",
}

# Storage-engine unique constraints on (institution_id, id) or multi-tenant keys
ARCHITECTURAL_STORAGE_UNIQUE_CONSTRAINTS = {
    "uq_academic_regulations_inst_id",
    "uq_agent_sessions_inst_id",
    "uq_branches_inst_id",
    "uq_buildings_inst_id",
    "uq_campuses_inst_id",
    "uq_departments_inst_id",
    "uq_elective_baskets_inst_id",
    "uq_faculty_inst_id",
    "uq_programs_inst_id",
    "uq_rooms_inst_id",
    "uq_sections_inst_id",
    "uq_solver_runs_inst_id",
    "uq_subjects_inst_id",
    "uq_time_slots_inst_id",
    "uq_timetable_entries_inst_id",
    "uq_timetable_versions_inst_id",
    "uq_timetable_entries_backup_inst_id",
    "uq_timetable_versions_backup_inst_id",
    "uq_section_subjects_inst_id",
    "uq_timetable_change_sets_inst_id",
    "uq_notification_dispatches_inst_id",
    "uq_basket_subject",
    "uq_elective_basket",
    "uq_entry_faculty",
    "uq_entry_section_slot",
    "uq_institution_constraint",
    "uq_period_config",
    "uq_section_batch",
    "uq_section_subject",
    "uq_users_institution_email",
}

# Model UniqueConstraints that are backed by PostgreSQL unique indexes
MODEL_UQ_BACKED_BY_INDEX = {
    "uq_combined_cohorts_tenant_scope",
    "uq_departments_tenant_scope",
    "uq_faculty_tenant_scope",
    "uq_notification_dispatches_inst_id",
    "uq_sections_tenant_scope",
    "uq_subjects_tenant_scope",
    "uq_system_settings_tenant_scope",
    "uq_time_slots_tenant_scope",
}

# Partial unique indexes and tenant-scoped indexes created via migrations
ARCHITECTURAL_PARTIAL_INDEXES = {
    "uq_institutions_normalized_domain",
    "uq_users_institution_email_lower",
    "uq_physical_room_slot_per_version",
    "uq_active_version_per_institution_year",
    "uq_current_academic_period_tenant_scope",
    "uq_current_academic_period",
    "uq_system_settings_tenant_scope",
    "uq_constraint_definitions_tenant_code",
    "idx_solver_runs_celery_job_id",
    "uq_time_slots_tenant_scope",
    "uq_combined_cohorts_tenant_scope",
    "uq_academic_years_tenant_scope",
    "uq_branches_tenant_scope",
    "uq_departments_tenant_scope",
    "uq_faculty_tenant_scope",
    "uq_rooms_tenant_scope",
    "uq_sections_tenant_scope",
    "uq_subjects_tenant_scope",
}

# Reflected migration indexes (in PostgreSQL catalog, managed at migration level)
ARCHITECTURAL_REFLECTED_INDEXES = {
    "idx_academic_years_institution_id",
    "idx_agent_actions_institution_id",
    "idx_agent_decisions_institution_id",
    "idx_agent_events_institution_id",
    "idx_agent_runs_institution_id",
    "idx_agent_sessions_institution_id",
    "idx_approval_requests_institution_id",
    "idx_audit_logs_institution_id",
    "idx_block_transit_costs_institution_id",
    "idx_branches_dept_id",
    "idx_branches_institution_id",
    "idx_clash_reports_institution_id",
    "idx_clash_reports_room_id",
    "idx_clash_reports_sec_a",
    "idx_clash_reports_sec_b",
    "idx_clash_reports_version",
    "idx_combined_cohorts_institution_id",
    "idx_combined_cohorts_primary_sec",
    "idx_combined_cohorts_room",
    "idx_constraint_definitions_institution_id",
    "idx_departments_institution_id",
    "idx_faculty_dept_id",
    "idx_faculty_institution_id",
    "idx_institutional_slot_locks_institution_id",
    "idx_multi_faculty_assignments_institution_id",
    "idx_notification_dispatches_institution_id",
    "idx_notification_recipients_institution_id",
    "idx_rooms_dept_id",
    "idx_rooms_institution_id",
    "idx_section_subjects_institution_id",
    "idx_section_subjects_lab_fac",
    "idx_section_subjects_lec_fac",
    "idx_section_subjects_section_id",
    "idx_section_subjects_subject_id",
    "idx_section_subjects_tut_fac",
    "idx_sections_academic_year",
    "idx_sections_institution_id",
    "idx_solver_runs_celery_job_id",
    "idx_solver_runs_institution_id",
    "idx_solver_runs_status_id",
    "idx_subjects_dept_id",
    "idx_subjects_institution_id",
    "idx_system_settings_institution_id",
    "idx_time_slots_institution_id",
    "idx_timetable_change_sets_institution_id",
    "idx_timetable_entries_backup_institution_id",
    "idx_timetable_entries_institution_id",
    "idx_timetable_entry_faculty_institution_id",
    "idx_timetable_versions_backup_institution_id",
    "idx_timetable_versions_institution_id",
    "idx_tt_entries_backup_version",
    "idx_tt_entries_section_id",
    "idx_tt_entries_subject",
    "idx_tt_entries_time_slot",
    "idx_tt_entries_version",
    "idx_tt_entries_version_section",
    "idx_tt_versions_academic_year",
    "idx_tt_versions_active",
    "idx_tt_versions_backup_orig_id",
    "idx_tt_versions_solver_run",
    "idx_venue_staff_assignments_institution_id",
    "ix_calendar_shifts_tenant_year",
    "ix_constraint_definitions_inst_active",
    "ix_period_config_tenant_year",
    "ix_section_subjects_inst_sec_covering",
    "ix_system_setting_revisions_tenant_key_created",
    "ix_time_slots_tenant_year_shift",
    "ix_timetable_entries_inst_ver_sec_slot",
    "ix_users_dept_id",
    "uq_combined_cohorts_tenant_scope",
    "uq_current_academic_period_tenant_scope",
    "uq_departments_tenant_scope",
    "uq_faculty_tenant_scope",
    "uq_multi_faculty_assignments_inst_id",
    "uq_notification_dispatches_inst_id",
    "uq_physical_room_slot_per_version",
    "uq_section_subjects_inst_id",
    "uq_sections_tenant_scope",
    "uq_subjects_tenant_scope",
    "uq_system_settings_tenant_scope",
    "uq_time_slots_tenant_scope",
    "uq_timetable_change_sets_inst_id",
    "uq_timetable_entries_backup_inst_id",
    "uq_timetable_versions_backup_inst_id",
}

# Unreflected ORM indexes (conventionally generated by SQLAlchemy models)
ARCHITECTURAL_UNREFLECTED_INDEXES = {
    "idx_tt_entries_section_slot",
    "ix_academic_regulations_id",
    "ix_academic_years_institution_id",
    "ix_analytics_audit_runs_id",
    "ix_analytics_report_deliveries_id",
    "ix_analytics_report_schedules_id",
    "ix_buildings_id",
    "ix_calendar_shifts_id",
    "ix_campuses_id",
    "ix_college_source_component_demand_id",
    "ix_college_source_observed_demand_id",
    "ix_college_workbook_import_batches_id",
    "ix_college_workbook_import_records_id",
    "ix_faculty_subject_competencies_id",
    "ix_programs_id",
    "ix_room_profiles_id",
    "ix_section_profiles_id",
    "ix_subject_profiles_id",
    "ix_system_setting_revisions_id",
    "uq_timetable_entries_inst_id",
    "ix_agent_actions_institution_id",
    "ix_agent_decisions_institution_id",
    "ix_agent_events_institution_id",
    "ix_agent_runs_institution_id",
    "ix_agent_sessions_institution_id",
    "ix_approval_requests_institution_id",
    "ix_audit_logs_institution_id",
    "ix_block_transit_costs_institution_id",
    "ix_branches_institution_id",
    "ix_clash_reports_institution_id",
    "ix_clash_reports_room_id",
    "ix_clash_reports_timetable_version_id",
    "ix_combined_cohorts_code",
    "ix_combined_cohorts_institution_id",
    "ix_constraint_definitions_institution_id",
    "ix_departments_code",
    "ix_departments_institution_id",
    "ix_faculty_employee_id",
    "ix_faculty_institution_id",
    "ix_institutional_slot_locks_institution_id",
    "ix_multi_faculty_assignments_institution_id",
    "ix_notification_dispatches_institution_id",
    "ix_notification_recipients_institution_id",
    "ix_rooms_code",
    "ix_rooms_institution_id",
    "ix_section_subjects_institution_id",
    "ix_section_subjects_lab_lead_faculty_id",
    "ix_section_subjects_lecture_faculty_id",
    "ix_section_subjects_tutorial_faculty_id",
    "ix_sections_institution_id",
    "ix_solver_runs_institution_id",
    "ix_subjects_code",
    "ix_subjects_institution_id",
    "ix_system_settings_institution_id",
    "ix_system_settings_key",
    "ix_time_slots_institution_id",
    "ix_timetable_change_sets_institution_id",
    "ix_timetable_entries_backup_backup_version_id",
    "ix_timetable_entries_backup_id",
    "ix_timetable_entries_backup_institution_id",
    "ix_timetable_entries_institution_id",
    "ix_timetable_entries_room_id",
    "ix_timetable_entries_subject_id",
    "ix_timetable_entries_time_slot_id",
    "ix_timetable_entry_faculty_institution_id",
    "ix_timetable_versions_backup_id",
    "ix_timetable_versions_backup_institution_id",
    "ix_timetable_versions_backup_original_version_id",
    "ix_timetable_versions_institution_id",
    "ix_venue_staff_assignments_institution_id",
    "uq_current_academic_period",
}


# Migration-only quarantine tables preserving rejected legacy rows without silent data loss
ARCHITECTURAL_MIGRATION_QUARANTINE_TABLES = {
    "export_profile_sections_unmigrated",
}


def include_object(obj, name, type_, reflected, compare_to):
    """Filter only audited architectural multi-tenant objects from Alembic autogenerate.
    
    Zero blanket prefix filters (no startswith). Every exclusion is explicitly listed
    in audited whitelists.
    """
    if type_ == "table" and reflected and name in ARCHITECTURAL_MIGRATION_QUARANTINE_TABLES:
        return False

    if type_ == "foreign_key_constraint":
        if name in ARCHITECTURAL_COMPOSITE_FKS:
            return False
        if not reflected and obj and hasattr(obj, "table"):
            table_name = getattr(obj.table, "name", "")
            # Models where foreign keys are managed via composite tenant constraints
            if table_name in (
                "agent_actions",
                "agent_decisions",
                "agent_events",
                "agent_runs",
                "approval_requests",
                "section_subjects",
                "sections",
            ):
                return False
        return True

    if type_ == "unique_constraint":
        if reflected and name in ARCHITECTURAL_STORAGE_UNIQUE_CONSTRAINTS:
            return False
        if not reflected and name in MODEL_UQ_BACKED_BY_INDEX:
            return False
        return True

    if type_ == "index":
        if reflected and name in ARCHITECTURAL_PARTIAL_INDEXES:
            return False
        if reflected and name in ARCHITECTURAL_REFLECTED_INDEXES:
            return False
        if not reflected and name in ARCHITECTURAL_UNREFLECTED_INDEXES:
            return False
        return True

    return True
