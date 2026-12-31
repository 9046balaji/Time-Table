# Data dictionary

Generated from 78 SQLAlchemy tables. A question mark permits null values. PK marks primary keys. Read composite constraints as a unit. Check migrations for database policies, triggers and additional constraints.

## `academic_policy_events`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_policy_versions.institution_id`, `institutions.id`
`policy_version_id` | `INTEGER` | `academic_policy_versions.id`
`sequence` | `INTEGER` | –
`action` | `VARCHAR(20)` | –
`actor_user_id` | `INTEGER` | –
`actor_email` | `VARCHAR(150)` | –
`actor_role` | `VARCHAR(30)` | –
`reason` | `VARCHAR(2000)` | –
`source_evidence` | `VARCHAR(2000)` | –
`previous_hash` | `VARCHAR(64)` | –
`event_hash` | `VARCHAR(64)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () action IN ('PROPOSED','REVIEWED','APPROVED','REJECTED','REVOKED','SUPERSEDED')`
- `CheckConstraint () sequence > 0`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, policy_version_id) → academic_policy_versions.institution_id, academic_policy_versions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, policy_version_id, sequence)`

## `academic_policy_versions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_policy_versions.institution_id`, `academic_years.institution_id`, `institutions.id`
`academic_year_id` | `INTEGER` | `academic_years.id`
`topic` | `VARCHAR(30)` | –
`scope_key` | `VARCHAR(64)` | –
`scope` | `JSON` | –
`revision` | `INTEGER` | –
`rule_version` | `VARCHAR(60)` | –
`effective_from` | `DATE` | –
`effective_to` | `DATE` | –
`parameters` | `JSON` | –
`exceptions` | `JSON` | –
`source_authority` | `VARCHAR(2000)` | –
`proposal_reason` | `VARCHAR(2000)` | –
`proposer_user_id` | `INTEGER` | –
`proposer_email` | `VARCHAR(150)` | –
`supersedes_id` | `INTEGER?` | `academic_policy_versions.id`
`content_hash` | `VARCHAR(64)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () effective_from <= effective_to`
- `CheckConstraint () revision > 0`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `ForeignKeyConstraint (institution_id, supersedes_id) → academic_policy_versions.institution_id, academic_policy_versions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, academic_year_id, topic, scope_key, revision)`
- `UniqueConstraint (institution_id, id)`

## `academic_regulations`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `programs.institution_id`
`program_id` | `INTEGER?` | `programs.id`
`code` | `VARCHAR(30)` | –
`name` | `VARCHAR(150)` | –
`min_weekly_periods` | `INTEGER` | –
`max_weekly_periods` | `INTEGER` | –
`default_lab_block_size` | `INTEGER` | –
`max_lab_block_size` | `INTEGER?` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (program_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, program_id) → programs.institution_id, programs.id`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `academic_years`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`year` | `INTEGER` | –
`semester` | `INTEGER` | –
`label` | `VARCHAR(30)?` | –
`is_current` | `BOOLEAN` | –
`start_date` | `DATE?` | –
`end_date` | `DATE?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, is_current)`
- `Index (institution_id, year, semester)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `agent_actions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `institutions.id`
`session_id` | `INTEGER` | `agent_sessions.id`, `agent_sessions.id`
`tool_name` | `VARCHAR(100)` | –
`arguments` | `JSON?` | –
`result` | `JSON?` | –
`status` | `VARCHAR(30)` | –
`execution_time_ms` | `INTEGER` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (session_id) → agent_sessions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (session_id)`
- `PrimaryKeyConstraint (id)`

## `agent_decisions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `institutions.id`
`session_id` | `INTEGER` | `agent_sessions.id`, `agent_sessions.id`
`decision_type` | `VARCHAR(50)` | –
`reason_code` | `VARCHAR(50)` | –
`selected_option` | `VARCHAR(100)` | –
`risk_level` | `VARCHAR(20)` | –
`rationale` | `TEXT?` | –
`payload` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (session_id) → agent_sessions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (session_id)`
- `PrimaryKeyConstraint (id)`

## `agent_events`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `institutions.id`
`session_id` | `INTEGER` | `agent_sessions.id`, `agent_sessions.id`
`sequence_number` | `INTEGER` | –
`event_type` | `VARCHAR(50)` | –
`source` | `VARCHAR(30)` | –
`severity` | `VARCHAR(20)` | –
`room_code` | `VARCHAR(50)?` | –
`affected_sections` | `JSON` | –
`summary` | `TEXT?` | –
`payload` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (session_id) → agent_sessions.id`
- `Index (affected_sections)`
- `Index (id)`
- `Index (institution_id)`
- `Index (session_id)`
- `PrimaryKeyConstraint (id)`

## `agent_runs`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `institutions.id`
`session_id` | `INTEGER` | `agent_sessions.id`, `agent_sessions.id`
`iteration` | `INTEGER` | –
`objective_score` | `INTEGER` | –
`hard_violations_count` | `INTEGER` | –
`soft_penalty_total` | `INTEGER` | –
`status` | `VARCHAR(30)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (session_id) → agent_sessions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (session_id)`
- `PrimaryKeyConstraint (id)`

## `agent_sessions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`goal` | `VARCHAR(200)` | –
`status` | `VARCHAR(30)` | –
`current_step` | `VARCHAR(50)` | –
`priority` | `JSON` | –
`summary` | `TEXT?` | –
`context` | `JSON?` | –
`iteration` | `INTEGER` | –
`total_iterations` | `INTEGER` | –
`approval_required` | `BOOLEAN` | –
`approval_status` | `VARCHAR(30)` | –
`completed_actions` | `JSON` | –
`failed_actions` | `JSON` | –
`session_timeout_at` | `DATETIME?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `agent_workflow_candidate_snapshots`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `institutions.id`, `timetable_versions.institution_id`
`session_id` | `INTEGER` | `agent_sessions.id`
`workflow_id` | `VARCHAR(36)` | –
`base_timetable_version_id` | `INTEGER` | `timetable_versions.id`
`base_version_sha256` | `VARCHAR(64)` | –
`candidate_entries` | `JSON` | –
`candidate_sha256` | `VARCHAR(64)` | –
`proposer_user_id` | `INTEGER` | –
`proposer_email` | `VARCHAR(150)` | –
`proposer_role` | `VARCHAR(30)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () length(candidate_sha256) = 64 AND length(base_version_sha256) = 64`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, base_timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, workflow_id, candidate_sha256)`

## `agent_workflow_checkpoints`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `agent_workflow_candidate_snapshots.institution_id`, `institutions.id`, `timetable_versions.institution_id`
`session_id` | `INTEGER` | `agent_sessions.id`
`workflow_id` | `VARCHAR(36)` | –
`revision` | `INTEGER` | –
`status` | `VARCHAR(32)` | –
`approval_status` | `VARCHAR(24)` | –
`state_json` | `JSON` | –
`candidate_snapshot_id` | `INTEGER` | `agent_workflow_candidate_snapshots.id`
`candidate_sha256` | `VARCHAR(64)` | –
`base_timetable_version_id` | `INTEGER` | `timetable_versions.id`
`base_version_sha256` | `VARCHAR(64)` | –
`created_by_user_id` | `INTEGER` | –
`created_by_email` | `VARCHAR(150)` | –
`idempotency_key` | `VARCHAR(128)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () approval_status IN ('pending_approval','approved','rejected')`
- `CheckConstraint () revision > 0`
- `CheckConstraint () status IN ('pending_approval','approved','rejected','validated_not_persisted','validation_failed','applied')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, base_timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (institution_id, candidate_snapshot_id) → agent_workflow_candidate_snapshots.institution_id, agent_workflow_candidate_snapshots.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, session_id, status)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, idempotency_key)`
- `UniqueConstraint (institution_id, workflow_id)`

## `agent_workflow_events`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `agent_workflow_candidate_snapshots.institution_id`, `agent_workflow_checkpoints.institution_id`, `institutions.id`, `timetable_versions.institution_id`
`session_id` | `INTEGER` | `agent_sessions.id`
`workflow_id` | `VARCHAR(36)` | `agent_workflow_checkpoints.workflow_id`
`sequence` | `INTEGER` | –
`event_type` | `VARCHAR(32)` | –
`actor_user_id` | `INTEGER` | –
`actor_email` | `VARCHAR(150)` | –
`actor_role` | `VARCHAR(30)` | –
`rationale` | `TEXT` | –
`candidate_snapshot_id` | `INTEGER` | `agent_workflow_candidate_snapshots.id`
`candidate_sha256` | `VARCHAR(64)` | –
`base_timetable_version_id` | `INTEGER` | `timetable_versions.id`
`base_version_sha256` | `VARCHAR(64)` | –
`idempotency_key` | `VARCHAR(128)` | –
`previous_hash` | `VARCHAR(64)` | –
`event_hash` | `VARCHAR(64)` | –
`payload` | `JSON` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () event_type IN ('CHECKPOINT_CREATED','APPROVED','REJECTED','RESUMED','VALIDATED_NOT_PERSISTED','VALIDATION_FAILED','REPAIR_APPLIED')`
- `CheckConstraint () length(candidate_sha256) = 64 AND length(base_version_sha256) = 64 AND length(previous_hash) = 64 AND length(event_hash) = 64`
- `CheckConstraint () sequence > 0`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, base_timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (institution_id, candidate_snapshot_id) → agent_workflow_candidate_snapshots.institution_id, agent_workflow_candidate_snapshots.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (institution_id, workflow_id) → agent_workflow_checkpoints.institution_id, agent_workflow_checkpoints.workflow_id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, workflow_id, sequence)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, idempotency_key)`
- `UniqueConstraint (institution_id, workflow_id, sequence)`

## `analytics_audit_runs`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `timetable_versions.institution_id`
`timetable_version_id` | `INTEGER` | `timetable_versions.id`
`audit_run_key` | `VARCHAR(36)` | –
`status` | `VARCHAR(16)` | –
`checker_name` | `VARCHAR(80)` | –
`checker_version` | `VARCHAR(80)` | –
`policy_sha256` | `VARCHAR(64)` | –
`source_sha256` | `VARCHAR(64)` | –
`evidence_sha256` | `VARCHAR(64)` | –
`rule_coverage` | `JSON` | –
`summary` | `JSON` | –
`started_at` | `DATETIME` | –
`completed_at` | `DATETIME` | –
`failure_reason` | `TEXT?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () status IN ('complete','partial','failed')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, timetable_version_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (audit_run_key)`
- `UniqueConstraint (institution_id, id)`

## `analytics_report_deliveries`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `analytics_audit_runs.institution_id`, `analytics_report_schedules.institution_id`, `institutions.id`, `notification_dispatches.institution_id`, `timetable_versions.institution_id`
`schedule_id` | `INTEGER` | `analytics_report_schedules.id`
`timetable_version_id` | `INTEGER?` | `timetable_versions.id`
`audit_run_id` | `INTEGER?` | `analytics_audit_runs.id`
`period_key` | `VARCHAR(96)` | –
`status` | `VARCHAR(24)` | –
`recipient_count` | `INTEGER` | –
`delivered_count` | `INTEGER` | –
`failed_count` | `INTEGER` | –
`attempt_count` | `INTEGER` | –
`payload_sha256` | `VARCHAR(64)?` | –
`failure_code` | `VARCHAR(64)?` | –
`notification_dispatch_id` | `INTEGER?` | `notification_dispatches.id`
`claimed_at` | `DATETIME?` | –
`completed_at` | `DATETIME?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () attempt_count >= 0`
- `CheckConstraint () delivered_count >= 0`
- `CheckConstraint () failed_count >= 0`
- `CheckConstraint () recipient_count >= 0`
- `CheckConstraint () status IN ('PENDING','SENDING','SENT','PARTIAL','FAILED','SKIPPED','UNKNOWN')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, audit_run_id) → analytics_audit_runs.institution_id, analytics_audit_runs.id`
- `ForeignKeyConstraint (institution_id, notification_dispatch_id) → notification_dispatches.institution_id, notification_dispatches.id`
- `ForeignKeyConstraint (institution_id, schedule_id) → analytics_report_schedules.institution_id, analytics_report_schedules.id`
- `ForeignKeyConstraint (institution_id, timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (id)`
- `Index (institution_id, schedule_id, created_at)`
- `Index (status, claimed_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, schedule_id, period_key)`

## `analytics_report_schedules`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `timetable_versions.institution_id`
`version_id` | `INTEGER?` | `timetable_versions.id`
`follow_current_version` | `BOOLEAN` | –
`frequency` | `VARCHAR(12)` | –
`day_of_week` | `SMALLINT?` | –
`day_of_month` | `SMALLINT?` | –
`local_time` | `TIME` | –
`timezone` | `VARCHAR(64)` | –
`recipient_user_ids` | `JSON` | –
`channel` | `VARCHAR(16)` | –
`status` | `VARCHAR(16)` | –
`consent_confirmed_at` | `DATETIME?` | –
`consent_confirmed_by_user_id` | `INTEGER?` | –
`created_by_user_id` | `INTEGER` | –
`schedule_revision` | `INTEGER` | –
`next_run_at` | `DATETIME?` | –
`last_period_key` | `VARCHAR(96)?` | –
`last_delivery_status` | `VARCHAR(24)?` | –
`last_failure_code` | `VARCHAR(64)?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () ((follow_current_version IS TRUE AND version_id IS NULL) OR (follow_current_version IS FALSE AND version_id IS NOT NULL))`
- `CheckConstraint () ((frequency = 'weekly' AND day_of_week BETWEEN 0 AND 6 AND day_of_month IS NULL) OR (frequency = 'monthly' AND day_of_month BETWEEN 1 AND 28 AND day_of_week IS NULL))`
- `CheckConstraint () channel = 'EMAIL'`
- `CheckConstraint () frequency IN ('weekly','monthly')`
- `CheckConstraint () schedule_revision > 0`
- `CheckConstraint () status IN ('PAUSED','ACTIVE','DELETED')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (status, next_run_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `approval_requests`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `institutions.id`
`session_id` | `INTEGER` | `agent_sessions.id`, `agent_sessions.id`
`risk_level` | `VARCHAR(20)` | –
`status` | `VARCHAR(30)` | –
`candidate_snapshot_id` | `INTEGER?` | –
`rationale` | `TEXT?` | –
`payload` | `JSON?` | –
`responded_at` | `DATETIME?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (session_id) → agent_sessions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (session_id)`
- `PrimaryKeyConstraint (id)`

## `audit_logs`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`user_id` | `VARCHAR(50)?` | –
`action` | `VARCHAR(50)` | –
`entity_type` | `VARCHAR(50)` | –
`entity_id` | `VARCHAR(50)?` | –
`old_values` | `JSON?` | –
`new_values` | `JSON?` | –
`timestamp` | `DATETIME` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`

## `block_transit_costs`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`from_block` | `VARCHAR(30)` | –
`to_block` | `VARCHAR(30)` | –
`penalty_cost` | `INTEGER` | –
`walking_minutes` | `INTEGER` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (from_block)`
- `Index (id)`
- `Index (institution_id)`
- `Index (to_block)`
- `PrimaryKeyConstraint (id)`

## `branches`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `departments.institution_id`, `institutions.id`
`dept_id` | `INTEGER` | `departments.id`, `departments.id`
`code` | `VARCHAR(20)` | –
`name` | `TEXT` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (dept_id) → departments.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, dept_id) → departments.institution_id, departments.id`
- `Index (code)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, code)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `buildings`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `campuses.institution_id`, `institutions.id`
`campus_id` | `INTEGER` | `campuses.id`
`code` | `VARCHAR(30)` | –
`name` | `VARCHAR(150)` | –
`floors_count` | `INTEGER` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, campus_id) → campuses.institution_id, campuses.id`
- `Index (campus_id)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `calendar_event_series`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `calendar_publication_approvals.institution_id`, `institutions.id`, `timetable_versions.institution_id`
`version_id` | `INTEGER` | `timetable_versions.id`
`publication_approval_id` | `INTEGER` | `calendar_publication_approvals.id`
`teaching_session_id` | `VARCHAR(120)` | –
`uid` | `VARCHAR(255)` | –
`timezone_name` | `VARCHAR(64)` | –
`weekdays_iso` | `TEXT` | –
`recurrence_frequency` | `VARCHAR(12)` | –
`starts_on` | `DATE` | –
`ends_on` | `DATE` | –
`local_start_time` | `VARCHAR(8)` | –
`local_end_time` | `VARCHAR(8)` | –
`sequence` | `INTEGER` | –
`publication_status` | `VARCHAR(16)` | –
`approval_status` | `VARCHAR(16)` | –
`approval_ref` | `VARCHAR(128)?` | –
`published_at` | `DATETIME?` | –
`approved_at` | `DATETIME?` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () approval_status IN ('PENDING','APPROVED','REJECTED')`
- `CheckConstraint () publication_status IN ('DRAFT','PUBLISHED','REVOKED')`
- `CheckConstraint () recurrence_frequency IN ('WEEKLY','ONCE')`
- `CheckConstraint () sequence >= 0`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, publication_approval_id) → calendar_publication_approvals.institution_id, calendar_publication_approvals.id`
- `ForeignKeyConstraint (institution_id, version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, version_id, teaching_session_id)`

## `calendar_exception_outbox`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `calendar_occurrence_mutations.institution_id`, `institutions.id`
`mutation_id` | `INTEGER` | `calendar_occurrence_mutations.id`
`sequence` | `INTEGER` | –
`idempotency_key` | `VARCHAR(128)` | –
`ical_payload` | `TEXT` | –
`payload_digest` | `VARCHAR(64)` | –
`status` | `VARCHAR(16)` | –
`attempts` | `INTEGER` | –
`last_error` | `TEXT?` | –
`next_attempt_at` | `DATETIME?` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () attempts >= 0`
- `CheckConstraint () sequence >= 1`
- `CheckConstraint () status IN ('PENDING','RETRY','COMPLETED','DEAD')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, mutation_id) → calendar_occurrence_mutations.institution_id, calendar_occurrence_mutations.id`
- `Index (institution_id)`
- `Index (status, next_attempt_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, idempotency_key)`
- `UniqueConstraint (institution_id, mutation_id)`

## `calendar_occurrence_mutations`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `calendar_event_series.institution_id`, `institutions.id`
`series_id` | `INTEGER` | `calendar_event_series.id`
`occurrence_start` | `DATETIME` | –
`replacement_start` | `DATETIME` | –
`replacement_end` | `DATETIME` | –
`summary` | `VARCHAR(255)` | –
`room` | `VARCHAR(255)` | –
`faculty` | `VARCHAR(255)` | –
`proposed_by` | `INTEGER` | –
`proposal_reason` | `TEXT` | –
`proposal_sha256` | `VARCHAR(64)` | –
`status` | `VARCHAR(16)` | –
`revision` | `INTEGER` | –
`decision_by` | `INTEGER?` | –
`decision_at` | `DATETIME?` | –
`decision_ref` | `VARCHAR(128)?` | –
`decision_provenance` | `TEXT?` | –
`decision_idempotency_key` | `VARCHAR(128)?` | –
`decision_sha256` | `VARCHAR(64)?` | –
`approval_ref` | `VARCHAR(128)?` | –
`approved_by` | `INTEGER?` | –
`approved_at` | `DATETIME?` | –
`idempotency_key` | `VARCHAR(128)` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () (status = 'PENDING' AND decision_by IS NULL AND decision_at IS NULL AND decision_ref IS NULL AND decision_provenance IS NULL AND decision_idempotency_key IS NULL AND decision_sha256 IS NULL) OR (status IN ('APPROVED','REJECTED') AND decision_by IS NOT NULL AND decision_at IS NOT NULL AND decision_ref IS NOT NULL AND decision_provenance IS NOT NULL AND decision_idempotency_key IS NOT NULL AND decision_sha256 IS NOT NULL AND ((status = 'APPROVED' AND approval_ref = decision_ref AND approved_by = decision_by AND approved_at = decision_at) OR (status = 'REJECTED' AND approval_ref IS NULL AND approved_by IS NULL AND approved_at IS NULL)))`
- `CheckConstraint () decision_sha256 IS NULL OR length(decision_sha256) = 64`
- `CheckConstraint () length(proposal_sha256) = 64`
- `CheckConstraint () replacement_end > replacement_start`
- `CheckConstraint () revision > 0`
- `CheckConstraint () status IN ('PENDING','APPROVED','REJECTED')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, series_id) → calendar_event_series.institution_id, calendar_event_series.id`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, decision_idempotency_key)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, idempotency_key)`

## `calendar_publication_approvals`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `institutions.id`, `timetable_versions.institution_id`
`version_id` | `INTEGER` | `timetable_versions.id`
`approval_ref` | `VARCHAR(128)` | –
`approved_by` | `INTEGER` | –
`approved_at` | `DATETIME` | –
`provenance` | `TEXT` | –
`snapshot_sha256` | `VARCHAR(64)` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, version_id)`

## `calendar_shifts`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `institutions.id`
`academic_year_id` | `INTEGER?` | `academic_years.id`
`code` | `VARCHAR(20)` | –
`name` | `VARCHAR(100)` | –
`start_time` | `TIME` | –
`end_time` | `TIME` | –
`expected_working_days` | `JSON?` | –
`expected_periods_by_day` | `JSON?` | –
`is_default` | `BOOLEAN` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, academic_year_id, code)`
- `Index (institution_id, code)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `campuses`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`code` | `VARCHAR(30)` | –
`name` | `VARCHAR(150)` | –
`timezone` | `VARCHAR(50)?` | –
`address` | `VARCHAR(255)?` | –
`is_default` | `BOOLEAN` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `clash_reports`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `rooms.institution_id`, `sections.institution_id`, `sections.institution_id`, `timetable_versions.institution_id`
`timetable_version_id` | `INTEGER` | `timetable_versions.id`
`clash_type` | `VARCHAR(50)` | –
`day` | `VARCHAR(10)` | –
`period_id` | `INTEGER` | –
`room_id` | `INTEGER?` | `rooms.id`
`section_a_id` | `INTEGER?` | `sections.id`
`section_b_id` | `INTEGER?` | `sections.id`
`severity` | `VARCHAR(20)` | –
`details` | `JSON?` | –
`message` | `TEXT` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, room_id) → rooms.institution_id, rooms.id`
- `ForeignKeyConstraint (institution_id, section_a_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, section_b_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (room_id)`
- `Index (timetable_version_id)`
- `Index (timetable_version_id, clash_type)`
- `PrimaryKeyConstraint (id)`

## `college_source_component_demand`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `college_workbook_import_batches.institution_id`, `college_workbook_import_records.institution_id`, `institutions.id`, `sections.institution_id`, `subjects.institution_id`
`batch_id` | `INTEGER` | `college_workbook_import_batches.id`
`section_id` | `INTEGER` | `sections.id`
`subject_id` | `INTEGER` | `subjects.id`
`source_record_id` | `INTEGER` | `college_workbook_import_records.id`
`component_label` | `VARCHAR(100)` | –
`observed_blocks` | `INTEGER` | –
`observed_positions` | `INTEGER` | –
`observed_minutes` | `INTEGER` | –
`approved_blocks` | `INTEGER?` | –
`approved_minutes` | `INTEGER?` | –
`status` | `VARCHAR(40)` | –
`source_anchors` | `JSON` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () observed_blocks >= 0 AND observed_positions >= 0 AND observed_minutes >= 0`
- `CheckConstraint () status = 'OBSERVED_ONLY_PENDING_APPROVAL'`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, batch_id) → college_workbook_import_batches.institution_id, college_workbook_import_batches.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, source_record_id) → college_workbook_import_records.institution_id, college_workbook_import_records.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `Index (batch_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, batch_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, batch_id, source_record_id)`

## `college_source_observed_demand`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `college_workbook_import_batches.institution_id`, `college_workbook_import_records.institution_id`, `institutions.id`, `sections.institution_id`, `subjects.institution_id`
`batch_id` | `INTEGER` | `college_workbook_import_batches.id`
`section_id` | `INTEGER` | `sections.id`
`subject_id` | `INTEGER` | `subjects.id`
`source_record_id` | `INTEGER` | `college_workbook_import_records.id`
`observed_blocks` | `INTEGER` | –
`observed_grid_positions` | `INTEGER` | –
`lecture_positions` | `INTEGER` | –
`tutorial_positions` | `INTEGER` | –
`practical_positions` | `INTEGER` | –
`unmarked_positions` | `INTEGER` | –
`minor_positions` | `INTEGER` | –
`observed_minutes_per_week` | `INTEGER` | –
`approved_sessions_per_week` | `INTEGER?` | –
`approved_minutes_per_week` | `INTEGER?` | –
`status` | `VARCHAR(30)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () observed_blocks >= 0 AND observed_grid_positions >= 0 AND observed_minutes_per_week >= 0`
- `CheckConstraint () status = 'OBSERVED_ONLY'`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, batch_id) → college_workbook_import_batches.institution_id, college_workbook_import_batches.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, source_record_id) → college_workbook_import_records.institution_id, college_workbook_import_records.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `Index (batch_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, batch_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, batch_id, section_id, subject_id)`

## `college_workbook_import_batches`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`source_fingerprint` | `VARCHAR(64)` | –
`source_filename` | `VARCHAR(200)` | –
`status` | `VARCHAR(20)` | –
`scope` | `JSON` | –
`counts` | `JSON` | –
`readme_metadata` | `JSON` | –
`diagnostics` | `JSON` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () status IN ('IMPORTED', 'RECONCILED', 'FAILED')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, created_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, source_fingerprint)`

## `college_workbook_import_records`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `college_workbook_import_batches.institution_id`, `institutions.id`
`batch_id` | `INTEGER` | `college_workbook_import_batches.id`
`worksheet` | `VARCHAR(60)` | –
`source_row` | `INTEGER` | –
`record_key` | `VARCHAR(200)?` | –
`payload` | `JSON` | –
`resolved_entity` | `VARCHAR(50)?` | –
`resolved_record_id` | `INTEGER?` | –
`generated_values` | `JSON` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, batch_id) → college_workbook_import_batches.institution_id, college_workbook_import_batches.id`
- `Index (batch_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, batch_id, worksheet)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (batch_id, worksheet, source_row)`
- `UniqueConstraint (institution_id, id)`

## `combined_cohorts`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `rooms.institution_id`, `sections.institution_id`
`code` | `VARCHAR(50)` | –
`primary_section_id` | `INTEGER?` | `sections.id`
`primary_section_name` | `VARCHAR(50)` | –
`secondary_section_names` | `JSON` | –
`subject_code` | `VARCHAR(30)` | –
`subject_name` | `VARCHAR(100)?` | –
`designated_room_id` | `INTEGER?` | `rooms.id`
`designated_room_code` | `VARCHAR(20)?` | –
`room_capacity_needed` | `INTEGER` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, designated_room_id) → rooms.institution_id, rooms.id`
- `ForeignKeyConstraint (institution_id, primary_section_id) → sections.institution_id, sections.id`
- `Index (code)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, code)`

## `constraint_definitions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`code` | `VARCHAR(20)` | –
`name` | `VARCHAR(100)` | –
`type` | `VARCHAR(10)` | –
`category` | `VARCHAR(50)` | –
`default_weight` | `INTEGER` | –
`weight` | `INTEGER` | –
`is_active` | `BOOLEAN` | –
`is_locked` | `BOOLEAN` | –
`is_custom` | `BOOLEAN` | –
`description` | `TEXT?` | –
`parameters` | `TEXT?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, code)`
- `PrimaryKeyConstraint (id)`

## `departments`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `faculty.institution_id`, `institutions.id`
`code` | `VARCHAR(20)` | –
`name` | `TEXT` | –
`head_faculty_id` | `INTEGER?` | `faculty.id`
`program_type` | `VARCHAR(50)?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, head_faculty_id) → faculty.institution_id, faculty.id`
- `Index (code)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `elective_basket_subjects`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `elective_baskets.institution_id`, `institutions.id`, `subjects.institution_id`
`basket_id` | `INTEGER` | `elective_baskets.id`, `elective_baskets.id`
`subject_id` | `INTEGER` | `subjects.id`, `subjects.id`
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (basket_id) → elective_baskets.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, basket_id) → elective_baskets.institution_id, elective_baskets.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `ForeignKeyConstraint (subject_id) → subjects.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, basket_id, subject_id)`

## `elective_baskets`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `institutions.id`
`academic_year_id` | `INTEGER` | `academic_years.id`, `academic_years.id`
`code` | `VARCHAR(30)` | –
`name` | `VARCHAR(100)` | –
`year_level` | `INTEGER` | –
`slots_per_week` | `INTEGER` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (academic_year_id) → academic_years.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, academic_year_id, code)`
- `UniqueConstraint (institution_id, id)`

## `export_profile_sections`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `export_profiles.institution_id`, `institutions.id`, `sections.institution_id`
`export_profile_id` | `INTEGER` | `export_profiles.id`
`section_id` | `INTEGER` | `sections.id`
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, export_profile_id) → export_profiles.institution_id, export_profiles.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `Index (export_profile_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (section_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (export_profile_id, section_id)`

## `export_profiles`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`code` | `VARCHAR(40)` | –
`name` | `VARCHAR(120)` | –
`description` | `VARCHAR(255)?` | –
`section_ids` | `JSON` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `faculty`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `departments.institution_id`, `institutions.id`
`dept_id` | `INTEGER?` | `departments.id`, `departments.id`
`employee_id` | `VARCHAR(30)?` | –
`name` | `TEXT` | –
`designation` | `VARCHAR(50)` | –
`cadre` | `VARCHAR(60)?` | –
`admin_role` | `VARCHAR(60)?` | –
`relief_hours` | `INTEGER` | –
`max_hours_per_week` | `INTEGER` | –
`max_daily_classes` | `INTEGER` | –
`phone` | `VARCHAR(30)?` | –
`email` | `VARCHAR(100)?` | –
`is_external` | `BOOLEAN` | –
`is_lab_only` | `BOOLEAN` | –
`aliases` | `JSON?` | –
`availability` | `JSON?` | –
`subject_preferences` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (dept_id) → departments.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, dept_id) → departments.institution_id, departments.id`
- `Index (employee_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (name)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, employee_id)`
- `UniqueConstraint (institution_id, id)`

## `faculty_subject_competencies`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `faculty.institution_id`, `institutions.id`, `subjects.institution_id`
`faculty_id` | `INTEGER` | `faculty.id`
`subject_id` | `INTEGER` | `subjects.id`
`component` | `VARCHAR(1)` | –
`rating` | `FLOAT` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () component IN ('L', 'T', 'P')`
- `CheckConstraint () rating IN (0.0, 0.7, 1.0)`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, faculty_id) → faculty.institution_id, faculty.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, faculty_id, subject_id, component)`

## `institution_constraint_config`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `constraint_definitions.institution_id`, `institutions.id`
`constraint_code` | `VARCHAR(50)` | `constraint_definitions.code`
`is_active` | `BOOLEAN` | –
`weight` | `INTEGER?` | –
`parameters` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, constraint_code) → constraint_definitions.institution_id, constraint_definitions.code`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, constraint_code)`

## `institution_period_config`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `calendar_shifts.institution_id`, `institutions.id`
`academic_year_id` | `INTEGER?` | `academic_years.id`
`shift_id` | `VARCHAR(20)` | –
`shift_profile_id` | `INTEGER?` | `calendar_shifts.id`
`day` | `VARCHAR(3)` | –
`period` | `INTEGER` | –
`coordinate_span` | `INTEGER` | –
`slot_label` | `VARCHAR(20)?` | –
`start_time` | `TIME` | –
`end_time` | `TIME` | –
`duration_minutes` | `INTEGER` | –
`is_blocked` | `BOOLEAN` | –
`block_reason` | `VARCHAR(50)?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () NOT is_blocked OR coordinate_span = 1`
- `CheckConstraint () coordinate_span BETWEEN 1 AND 16`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, academic_year_id, shift_id, day, period)`
- `Index (institution_id, shift_id, day, period)`
- `Index (shift_profile_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, shift_profile_id) → calendar_shifts.institution_id, calendar_shifts.id`

## `institution_source_revisions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER PK` | –
`revision` | `BIGINT` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () revision >= 0`
- `PrimaryKeyConstraint (institution_id)`

## `institutional_mandatory_sessions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`name` | `VARCHAR(100)` | –
`session_type` | `VARCHAR(30)` | –
`scope_type` | `VARCHAR(20)` | –
`scope_value` | `VARCHAR(50)?` | –
`lock_days` | `JSON` | –
`lock_periods` | `JSON` | –
`applies_to_subjects` | `JSON?` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`

## `institutional_slot_locks`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`lock_type` | `VARCHAR(50)` | –
`day` | `VARCHAR(10)` | –
`period` | `INTEGER` | –
`target_year_level` | `INTEGER?` | –
`description` | `VARCHAR(200)?` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (lock_type)`
- `PrimaryKeyConstraint (id)`

## `institutions`

Column | Type | References
--- | --- | ---
`name` | `VARCHAR(200)` | –
`short_name` | `VARCHAR(50)` | –
`domain` | `VARCHAR(100)?` | –
`country` | `VARCHAR(60)?` | –
`timezone` | `VARCHAR(50)?` | –
`academic_year_start_month` | `INTEGER?` | –
`working_days` | `JSON` | –
`daily_periods` | `INTEGER` | –
`period_duration_minutes` | `INTEGER` | –
`morning_start` | `TIME` | –
`lunch_start` | `TIME?` | –
`lunch_end` | `TIME?` | –
`logo_url` | `VARCHAR(500)?` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `Index (id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (domain)`
- `UniqueConstraint (short_name)`

## `multi_faculty_assignments`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `faculty.institution_id`, `institutions.id`, `section_subjects.institution_id`
`section_subject_id` | `INTEGER` | `section_subjects.id`, `section_subjects.id`
`primary_faculty_id` | `INTEGER` | `faculty.id`, `faculty.id`
`co_faculty_ids` | `JSON?` | –
`role` | `VARCHAR(50)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, primary_faculty_id) → faculty.institution_id, faculty.id`
- `ForeignKeyConstraint (institution_id, section_subject_id) → section_subjects.institution_id, section_subjects.id`
- `ForeignKeyConstraint (primary_faculty_id) → faculty.id`
- `ForeignKeyConstraint (section_subject_id) → section_subjects.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, id)`
- `PrimaryKeyConstraint (id)`

## `notification_dispatches`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `institutions.id`, `timetable_versions.institution_id`
`version_id` | `INTEGER?` | `timetable_versions.id`
`version_snapshot` | `JSON?` | –
`trigger_source` | `VARCHAR(64)` | –
`change_summary` | `TEXT?` | –
`diff_json` | `JSON?` | –
`affected_sections_json` | `JSON?` | –
`total_recipients` | `INTEGER?` | –
`delivered_count` | `INTEGER?` | –
`failed_count` | `INTEGER?` | –
`dispatch_started_at` | `DATETIME?` | –
`dispatch_completed_at` | `DATETIME?` | –
`metadata_json` | `JSON?` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (version_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, version_id) → timetable_versions.institution_id, timetable_versions.id`
- `UniqueConstraint (institution_id, id)`

## `notification_recipients`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `institutions.id`, `notification_dispatches.institution_id`
`dispatch_id` | `INTEGER` | `notification_dispatches.id`
`stakeholder_type` | `VARCHAR(32)` | –
`stakeholder_id` | `VARCHAR(128)` | –
`stakeholder_name` | `VARCHAR(255)?` | –
`channel` | `VARCHAR(9)` | –
`status` | `VARCHAR(12)` | –
`message_body` | `TEXT?` | –
`delivery_proof` | `JSON?` | –
`error_detail` | `TEXT?` | –
`sent_at` | `DATETIME?` | –
`acknowledged_at` | `DATETIME?` | –
`created_at` | `DATETIME?` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, dispatch_id) → notification_dispatches.institution_id, notification_dispatches.id`
- `Index (dispatch_id)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`

## `programs`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `departments.institution_id`, `institutions.id`
`dept_id` | `INTEGER?` | `departments.id`
`code` | `VARCHAR(30)` | –
`name` | `VARCHAR(150)` | –
`degree_level` | `VARCHAR(30)` | –
`duration_years` | `INTEGER` | –
`is_active` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (dept_id)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, dept_id) → departments.institution_id, departments.id`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `resource_manager_assignments`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `rooms.institution_id`
`user_email` | `VARCHAR(150)` | –
`room_id` | `INTEGER` | `rooms.id`
`assigned_by_email` | `VARCHAR(150)?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, room_id) → rooms.institution_id, rooms.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (room_id)`
- `Index (user_email)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, user_email, room_id)`

## `room_profiles`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `buildings.institution_id`, `campuses.institution_id`, `institutions.id`, `rooms.institution_id`
`room_id` | `INTEGER` | `rooms.id`
`campus_id` | `INTEGER?` | `campuses.id`
`building_id` | `INTEGER?` | `buildings.id`
`equipment_tags` | `JSON` | –
`is_ada_accessible` | `BOOLEAN` | –
`allowed_shift_codes` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, room_id) → rooms.institution_id, rooms.id`
- `Index (building_id)`
- `Index (campus_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (room_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, building_id) → buildings.institution_id, buildings.id`
- `TenantSetNullForeignKeyConstraint (institution_id, campus_id) → campuses.institution_id, campuses.id`
- `UniqueConstraint (institution_id, room_id)`

## `rooms`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `departments.institution_id`, `institutions.id`
`dept_id` | `INTEGER?` | `departments.id`, `departments.id`
`code` | `VARCHAR(20)` | –
`room_type` | `VARCHAR(30)` | –
`capacity` | `INTEGER` | –
`floor` | `VARCHAR(10)?` | –
`block` | `VARCHAR(30)` | –
`gpu_capable` | `BOOLEAN` | –
`is_available` | `BOOLEAN` | –
`aliases` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (dept_id) → departments.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, dept_id) → departments.institution_id, departments.id`
- `Index (code)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, code)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `section_batches`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `sections.institution_id`
`section_id` | `INTEGER` | `sections.id`, `sections.id`
`batch_name` | `VARCHAR(20)` | –
`student_count` | `INTEGER` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (section_id) → sections.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, section_id, batch_name)`

## `section_profiles`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_regulations.institution_id`, `calendar_shifts.institution_id`, `campuses.institution_id`, `institutions.id`, `programs.institution_id`, `sections.institution_id`
`section_id` | `INTEGER` | `sections.id`
`campus_id` | `INTEGER?` | `campuses.id`
`program_id` | `INTEGER?` | `programs.id`
`regulation_id` | `INTEGER?` | `academic_regulations.id`
`shift_code` | `VARCHAR(20)` | –
`shift_profile_id` | `INTEGER?` | `calendar_shifts.id`
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `Index (campus_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (program_id)`
- `Index (regulation_id)`
- `Index (section_id)`
- `Index (shift_profile_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, campus_id) → campuses.institution_id, campuses.id`
- `TenantSetNullForeignKeyConstraint (institution_id, program_id) → programs.institution_id, programs.id`
- `TenantSetNullForeignKeyConstraint (institution_id, regulation_id) → academic_regulations.institution_id, academic_regulations.id`
- `TenantSetNullForeignKeyConstraint (institution_id, shift_profile_id) → calendar_shifts.institution_id, calendar_shifts.id`
- `UniqueConstraint (institution_id, section_id)`

## `section_subjects`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `faculty.institution_id`, `faculty.institution_id`, `faculty.institution_id`, `institutions.id`, `sections.institution_id`, `subjects.institution_id`
`section_id` | `INTEGER` | `sections.id`, `sections.id`
`subject_id` | `INTEGER` | `subjects.id`, `subjects.id`
`lecture_slots_needed` | `INTEGER` | –
`tutorial_slots_needed` | `INTEGER` | –
`lab_slots_needed` | `INTEGER` | –
`lecture_faculty_id` | `INTEGER?` | `faculty.id`, `faculty.id`
`tutorial_faculty_id` | `INTEGER?` | `faculty.id`, `faculty.id`
`lab_lead_faculty_id` | `INTEGER?` | `faculty.id`, `faculty.id`
`lab_co_faculty_ids` | `JSON?` | –
`lab_consecutive_override` | `INTEGER?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () lab_slots_needed BETWEEN 0 AND 168 AND lab_slots_needed = CAST(lab_slots_needed AS INTEGER)`
- `CheckConstraint () lecture_slots_needed BETWEEN 0 AND 168 AND lecture_slots_needed = CAST(lecture_slots_needed AS INTEGER)`
- `CheckConstraint () tutorial_slots_needed BETWEEN 0 AND 168 AND tutorial_slots_needed = CAST(tutorial_slots_needed AS INTEGER)`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `ForeignKeyConstraint (lab_lead_faculty_id) → faculty.id`
- `ForeignKeyConstraint (lecture_faculty_id) → faculty.id`
- `ForeignKeyConstraint (section_id) → sections.id`
- `ForeignKeyConstraint (subject_id) → subjects.id`
- `ForeignKeyConstraint (tutorial_faculty_id) → faculty.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, id)`
- `Index (lab_lead_faculty_id)`
- `Index (lecture_faculty_id)`
- `Index (tutorial_faculty_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, lab_lead_faculty_id) → faculty.institution_id, faculty.id`
- `TenantSetNullForeignKeyConstraint (institution_id, lecture_faculty_id) → faculty.institution_id, faculty.id`
- `TenantSetNullForeignKeyConstraint (institution_id, tutorial_faculty_id) → faculty.institution_id, faculty.id`
- `UniqueConstraint (institution_id, section_id, subject_id)`

## `sections`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `branches.institution_id`, `institutions.id`, `rooms.institution_id`
`branch_id` | `INTEGER` | `branches.id`, `branches.id`
`year_level` | `INTEGER` | –
`label` | `VARCHAR(50)` | –
`name` | `VARCHAR(50)` | –
`strength` | `INTEGER` | –
`whatsapp_chat_id` | `VARCHAR(64)?` | –
`academic_year_id` | `INTEGER` | `academic_years.id`, `academic_years.id`
`is_active` | `BOOLEAN` | –
`anchor_room_id` | `INTEGER?` | `rooms.id`, `rooms.id`
`anchor_room_code` | `VARCHAR(20)?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (academic_year_id) → academic_years.id`
- `ForeignKeyConstraint (anchor_room_id) → rooms.id`
- `ForeignKeyConstraint (branch_id) → branches.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `ForeignKeyConstraint (institution_id, anchor_room_id) → rooms.institution_id, rooms.id`
- `ForeignKeyConstraint (institution_id, branch_id) → branches.institution_id, branches.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (name)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, branch_id, year_level, label, academic_year_id)`
- `UniqueConstraint (institution_id, id)`

## `self_service_submissions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`entity_type` | `VARCHAR(20)` | –
`entity_id` | `INTEGER` | –
`owner_email` | `VARCHAR(150)` | –
`status` | `VARCHAR(30)` | –
`revision` | `INTEGER` | –
`payload_snapshot` | `JSON?` | –
`submitted_at` | `DATETIME?` | –
`confirmed_at` | `DATETIME?` | –
`locked_at` | `DATETIME?` | –
`locked_by_email` | `VARCHAR(150)?` | –
`unlock_reason` | `TEXT?` | –
`unlock_requested_at` | `DATETIME?` | –
`reviewed_by_email` | `VARCHAR(150)?` | –
`reviewed_at` | `DATETIME?` | –
`review_note` | `TEXT?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () entity_type IN ('FACULTY', 'ROOM')`
- `CheckConstraint () revision >= 1`
- `CheckConstraint () status IN ('DRAFT', 'SUBMITTED', 'LOCKED', 'UNLOCK_REQUESTED', 'APPROVED_FOR_EDIT', 'REJECTED')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (owner_email)`
- `Index (status)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, entity_type, entity_id)`

## `solve_job_events`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `solve_jobs.institution_id`
`job_id` | `VARCHAR(36)` | `solve_jobs.id`
`sequence` | `INTEGER` | –
`event_type` | `VARCHAR(40)` | –
`status` | `VARCHAR(20)` | –
`payload` | `JSON` | –
`created_at` | `DATETIME` | –

- `CheckConstraint () sequence > 0`
- `ForeignKeyConstraint (institution_id, job_id) → solve_jobs.institution_id, solve_jobs.id`
- `Index (institution_id, job_id, sequence)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, job_id, sequence)`

## `solve_jobs`

Column | Type | References
--- | --- | ---
`id` | `VARCHAR(36) PK` | –
`institution_id` | `INTEGER` | `institutions.id`, `solver_runs.institution_id`, `timetable_versions.institution_id`
`request_kind` | `VARCHAR(24)` | –
`idempotency_key` | `VARCHAR(128)` | –
`status` | `VARCHAR(20)` | –
`request_snapshot` | `JSON` | –
`input_sha256` | `VARCHAR(64)` | –
`policy_snapshot` | `JSON` | –
`policy_sha256` | `VARCHAR(64)` | –
`source_sha256` | `VARCHAR(64)` | –
`policy_snapshot_status` | `VARCHAR(30)` | –
`event_sequence` | `INTEGER` | –
`attempt_count` | `INTEGER` | –
`max_attempts` | `INTEGER` | –
`cancel_requested` | `BOOLEAN` | –
`dispatch_attempts` | `INTEGER` | –
`dispatch_next_at` | `DATETIME?` | –
`dispatch_lease_expires_at` | `DATETIME?` | –
`dispatch_sent_at` | `DATETIME?` | –
`dispatch_error` | `VARCHAR(60)?` | –
`celery_task_id` | `VARCHAR(36)?` | –
`lease_expires_at` | `DATETIME?` | –
`solver_run_id` | `INTEGER?` | `solver_runs.id`
`committed_version_id` | `INTEGER?` | `timetable_versions.id`
`outcome_json` | `JSON?` | –
`error_code` | `VARCHAR(60)?` | –
`error_message` | `TEXT?` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –
`started_at` | `DATETIME?` | –
`completed_at` | `DATETIME?` | –

- `CheckConstraint () attempt_count >= 0 AND max_attempts BETWEEN 1 AND 5`
- `CheckConstraint () dispatch_attempts >= 0 AND dispatch_attempts <= 5`
- `CheckConstraint () status IN ('queued','running','candidate','validating','draft','published','what_if_complete','failed','cancelled')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, committed_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (institution_id, solver_run_id) → solver_runs.institution_id, solver_runs.id`
- `Index (institution_id, status, created_at)`
- `Index (status, dispatch_next_at, dispatch_lease_expires_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, idempotency_key)`

## `solver_execution_telemetry`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER PK` | `institutions.id`
`execution_id` | `CHAR(32) PK` | –
`attempt` | `INTEGER PK` | –
`path` | `TEXT PK` | –
`recorded_at` | `DATETIME` | –
`requested_solver` | `TEXT` | –
`actual_executed_solver` | `TEXT?` | –
`selection_reason` | `TEXT` | –
`fallback_reason` | `TEXT?` | –
`optimality_scope` | `TEXT` | –
`soft_penalty` | `JSON` | –
`elapsed_seconds` | `FLOAT` | –
`solver_status` | `TEXT` | –
`validation_status` | `TEXT` | –
`persistence_status` | `TEXT` | –

- `CheckConstraint () attempt > 0`
- `CheckConstraint () elapsed_seconds >= 0 AND elapsed_seconds < 'Infinity'`
- `CheckConstraint () jsonb_typeof(soft_penalty) = 'number' OR soft_penalty = '"NOT_EVALUATED"'::jsonb`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (institution_id, recorded_at, execution_id, attempt, path)`
- `PrimaryKeyConstraint (institution_id, execution_id, attempt, path)`

## `solver_runs`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`started_at` | `DATETIME?` | –
`completed_at` | `DATETIME?` | –
`algorithm` | `VARCHAR(50)` | –
`status` | `VARCHAR(20)` | –
`hard_violations` | `INTEGER` | –
`soft_violations` | `INTEGER` | –
`fitness_score` | `FLOAT` | –
`generation_count` | `INTEGER` | –
`runtime_seconds` | `FLOAT` | –
`scope_json` | `JSON?` | –
`config` | `JSON?` | –
`celery_job_id` | `VARCHAR(36)?` | –
`solve_job_id` | `VARCHAR(36)?` | –
`result_json` | `JSON?` | –
`error_message` | `TEXT?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `subject_profiles`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `subjects.institution_id`
`subject_id` | `INTEGER` | `subjects.id`
`delivery_modality` | `VARCHAR(30)` | –
`required_equipment_tags` | `JSON` | –
`lab_batch_required` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (subject_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, subject_id)`

## `subjects`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `departments.institution_id`, `institutions.id`
`dept_id` | `INTEGER?` | `departments.id`, `departments.id`
`code` | `VARCHAR(30)` | –
`full_name` | `TEXT` | –
`lecture_hours` | `INTEGER` | –
`tutorial_hours` | `INTEGER` | –
`lab_hours` | `INTEGER` | –
`is_lab` | `BOOLEAN` | –
`gpu_required` | `BOOLEAN` | –
`slot_type` | `VARCHAR(20)` | –
`requires_consecutive` | `INTEGER?` | –
`title_aliases` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (dept_id) → departments.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, dept_id) → departments.institution_id, departments.id`
- `Index (code)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, code)`
- `UniqueConstraint (institution_id, id)`

## `substitute_offer_outbox`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `substitute_offers.institution_id`
`offer_id` | `INTEGER` | `substitute_offers.id`
`message_kind` | `VARCHAR(24)` | –
`status` | `VARCHAR(24)` | –
`attempts` | `INTEGER` | –
`lease_token` | `VARCHAR(64)?` | –
`lease_expires_at` | `DATETIME?` | –
`next_attempt_at` | `DATETIME?` | –
`provider_message_id` | `VARCHAR(255)?` | –
`last_error` | `TEXT?` | –
`idempotency_key` | `VARCHAR(128)` | –
`started_at` | `DATETIME?` | –
`completed_at` | `DATETIME?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () attempts >= 0`
- `CheckConstraint () message_kind IN ('OFFER','CONFIRMATION','REJECTION')`
- `CheckConstraint () status IN ('PENDING','CLAIMED','SENDING','RETRY','COMPLETED','AMBIGUOUS','DEAD')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, offer_id) → substitute_offers.institution_id, substitute_offers.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (status, next_attempt_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, idempotency_key)`

## `substitute_offers`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `agent_sessions.institution_id`, `faculty.institution_id`, `faculty.institution_id`, `institutions.id`, `substitute_offers.institution_id`, `timetable_versions.institution_id`
`version_id` | `INTEGER` | `timetable_versions.id`
`timetable_entry_id` | `INTEGER` | `timetable_entries.id`
`session_id` | `INTEGER` | `agent_sessions.id`
`original_faculty_id` | `INTEGER?` | `faculty.id`
`candidate_faculty_id` | `INTEGER` | `faculty.id`
`recipient_phone` | `VARCHAR(32)` | –
`original_faculty_name` | `VARCHAR(255)?` | –
`candidate_name` | `VARCHAR(255)` | –
`reason` | `TEXT` | –
`slot_snapshot` | `JSON` | –
`candidate_queue` | `JSON` | –
`parent_offer_id` | `INTEGER?` | `substitute_offers.id`
`source_version_token` | `INTEGER` | –
`source_snapshot_sha256` | `VARCHAR(64)` | –
`status` | `VARCHAR(24)` | –
`token_key_id` | `VARCHAR(32)` | –
`token_nonce` | `VARCHAR(64)` | –
`token_digest` | `VARCHAR(64)` | –
`idempotency_key` | `VARCHAR(128)` | –
`expires_at` | `DATETIME` | –
`response_action` | `VARCHAR(8)?` | –
`response_sender` | `VARCHAR(32)?` | –
`response_digest` | `VARCHAR(64)?` | –
`response_received_at` | `DATETIME?` | –
`response_result` | `JSON?` | –
`decided_at` | `DATETIME?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () (response_action IS NULL AND response_sender IS NULL AND response_digest IS NULL AND response_received_at IS NULL) OR (response_action IS NOT NULL AND response_sender IS NOT NULL AND response_digest IS NOT NULL AND response_received_at IS NOT NULL)`
- `CheckConstraint () length(source_snapshot_sha256) = 64`
- `CheckConstraint () length(token_digest) = 64`
- `CheckConstraint () response_action IS NULL OR response_action IN ('ACCEPT','REJECT')`
- `CheckConstraint () source_version_token > 0`
- `CheckConstraint () status IN ('PENDING_SEND','PENDING','RESPONSE_QUEUED','PROCESSING','ACCEPTED','REJECTED','CASCADED','EXPIRED','CANCELLED','SEND_AMBIGUOUS','RESPONSE_FAILED')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, candidate_faculty_id) → faculty.institution_id, faculty.id`
- `ForeignKeyConstraint (institution_id, original_faculty_id) → faculty.institution_id, faculty.id`
- `ForeignKeyConstraint (institution_id, parent_offer_id) → substitute_offers.institution_id, substitute_offers.id`
- `ForeignKeyConstraint (institution_id, session_id) → agent_sessions.institution_id, agent_sessions.id`
- `ForeignKeyConstraint (institution_id, version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (timetable_entry_id) → timetable_entries.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, parent_offer_id)`
- `Index (institution_id, status, expires_at)`
- `Index (institution_id, timetable_entry_id, status)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, idempotency_key)`
- `UniqueConstraint (institution_id, token_digest)`

## `system_setting_revisions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`setting_key` | `VARCHAR(50)` | –
`revision` | `INTEGER` | –
`action` | `VARCHAR(16)` | –
`actor_id` | `VARCHAR(100)` | –
`reason` | `VARCHAR(500)` | –
`snapshot` | `JSON` | –
`previous_hash` | `VARCHAR(64)` | –
`content_hash` | `VARCHAR(64)` | –
`source_revision` | `INTEGER?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () action IN ('BASELINE', 'UPDATE', 'ROLLBACK')`
- `CheckConstraint () revision >= 0`
- `CheckConstraint () source_revision IS NULL OR source_revision >= 0`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, setting_key, revision)`

## `system_settings`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`
`key` | `VARCHAR(50)` | –
`value` | `JSON` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (key)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, key)`

## `time_slots`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `calendar_shifts.institution_id`, `institutions.id`
`academic_year_id` | `INTEGER?` | `academic_years.id`
`shift_code` | `VARCHAR(20)` | –
`shift_profile_id` | `INTEGER?` | `calendar_shifts.id`
`day` | `VARCHAR(3)` | –
`period` | `INTEGER?` | –
`coordinate_span` | `INTEGER` | –
`slot_label` | `VARCHAR(20)?` | –
`start_time` | `TIME` | –
`end_time` | `TIME` | –
`is_blocked` | `BOOLEAN` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () NOT is_blocked OR coordinate_span = 1`
- `CheckConstraint () academic_year_id IS NULL OR length(trim(shift_code)) > 0`
- `CheckConstraint () coordinate_span BETWEEN 1 AND 16`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `Index (day)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, academic_year_id, shift_code, day, period)`
- `Index (institution_id, academic_year_id, shift_code, day, start_time, end_time)`
- `Index (institution_id, shift_code, day, period)`
- `Index (shift_profile_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, shift_profile_id) → calendar_shifts.institution_id, calendar_shifts.id`
- `UniqueConstraint (institution_id, id)`

## `timetable_change_sets`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `institutions.id`, `notification_dispatches.institution_id`, `timetable_versions.institution_id`
`version_id` | `INTEGER` | `timetable_versions.id`
`trigger_source` | `VARCHAR(64)` | –
`before_entries` | `JSON` | –
`after_entries` | `JSON` | –
`status` | `VARCHAR(24)` | –
`dispatch_id` | `INTEGER?` | `notification_dispatches.id`, `notification_dispatches.id`
`error_detail` | `TEXT?` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (dispatch_id) → notification_dispatches.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, version_id) → timetable_versions.institution_id, timetable_versions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, id)`
- `Index (status)`
- `Index (version_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, dispatch_id) → notification_dispatches.institution_id, notification_dispatches.id`

## `timetable_entries`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `rooms.institution_id`, `sections.institution_id`, `subjects.institution_id`, `time_slots.institution_id`, `timetable_versions.institution_id`
`timetable_version_id` | `INTEGER` | `timetable_versions.id`, `timetable_versions.id`
`section_id` | `INTEGER` | `sections.id`, `sections.id`
`subject_id` | `INTEGER?` | `subjects.id`, `subjects.id`
`source_section_subject_id` | `INTEGER?` | `section_subjects.id`
`room_id` | `INTEGER?` | `rooms.id`, `rooms.id`
`time_slot_id` | `INTEGER` | `time_slots.id`, `time_slots.id`
`faculty_ids` | `JSON?` | –
`entry_type` | `VARCHAR(20)` | –
`is_global_sync` | `BOOLEAN` | –
`span_periods` | `INTEGER` | –
`raw_subject_text` | `VARCHAR(100)?` | –
`raw_room_text` | `VARCHAR(50)?` | –
`version_token` | `INTEGER` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `CheckConstraint () span_periods BETWEEN 1 AND 4`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`
- `ForeignKeyConstraint (institution_id, time_slot_id) → time_slots.institution_id, time_slots.id`
- `ForeignKeyConstraint (institution_id, timetable_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (room_id) → rooms.id`
- `ForeignKeyConstraint (section_id) → sections.id`
- `ForeignKeyConstraint (source_section_subject_id) → section_subjects.id`
- `ForeignKeyConstraint (subject_id) → subjects.id`
- `ForeignKeyConstraint (time_slot_id) → time_slots.id`
- `ForeignKeyConstraint (timetable_version_id) → timetable_versions.id`
- `Index (faculty_ids)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, id)`
- `Index (room_id)`
- `Index (room_id, timetable_version_id, time_slot_id)`
- `Index (source_section_subject_id)`
- `Index (subject_id)`
- `Index (time_slot_id)`
- `Index (timetable_version_id, room_id, time_slot_id)`
- `Index (timetable_version_id, section_id, time_slot_id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, room_id) → rooms.institution_id, rooms.id`
- `UniqueConstraint (institution_id, timetable_version_id, section_id, time_slot_id)`

## `timetable_entries_backup`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `institutions.id`, `rooms.institution_id`, `sections.institution_id`, `subjects.institution_id`, `time_slots.institution_id`, `timetable_versions_backup.institution_id`
`backup_version_id` | `INTEGER` | `timetable_versions_backup.id`, `timetable_versions_backup.id`
`original_entry_id` | `INTEGER?` | –
`section_id` | `INTEGER` | `sections.id`
`subject_id` | `INTEGER?` | `subjects.id`
`room_id` | `INTEGER?` | `rooms.id`
`time_slot_id` | `INTEGER` | `time_slots.id`
`faculty_ids` | `JSON?` | –
`entry_type` | `VARCHAR(20)` | –
`is_global_sync` | `BOOLEAN` | –
`span_periods` | `INTEGER` | –
`raw_subject_text` | `VARCHAR(100)?` | –
`raw_room_text` | `VARCHAR(50)?` | –
`faculty_mappings` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (backup_version_id) → timetable_versions_backup.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, backup_version_id) → timetable_versions_backup.institution_id, timetable_versions_backup.id`
- `ForeignKeyConstraint (institution_id, section_id) → sections.institution_id, sections.id`
- `ForeignKeyConstraint (institution_id, time_slot_id) → time_slots.institution_id, time_slots.id`
- `Index (backup_version_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, id)`
- `PrimaryKeyConstraint (id)`
- `TenantSetNullForeignKeyConstraint (institution_id, room_id) → rooms.institution_id, rooms.id`
- `TenantSetNullForeignKeyConstraint (institution_id, subject_id) → subjects.institution_id, subjects.id`

## `timetable_entry_faculty`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `faculty.institution_id`, `institutions.id`, `timetable_entries.institution_id`
`timetable_entry_id` | `INTEGER` | `timetable_entries.id`, `timetable_entries.id`
`faculty_id` | `INTEGER` | `faculty.id`, `faculty.id`
`role_type` | `VARCHAR(20)` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (faculty_id) → faculty.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, faculty_id) → faculty.institution_id, faculty.id`
- `ForeignKeyConstraint (institution_id, timetable_entry_id) → timetable_entries.institution_id, timetable_entries.id`
- `ForeignKeyConstraint (timetable_entry_id) → timetable_entries.id`
- `Index (faculty_id)`
- `Index (id)`
- `Index (institution_id)`
- `Index (timetable_entry_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, timetable_entry_id, faculty_id)`

## `timetable_versions`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `institutions.id`, `solver_runs.institution_id`
`academic_year_id` | `INTEGER` | `academic_years.id`, `academic_years.id`
`version_label` | `VARCHAR(20)` | –
`valid_from` | `DATE?` | –
`is_current` | `BOOLEAN` | –
`solver_run_id` | `INTEGER?` | `solver_runs.id`
`source` | `VARCHAR(20)` | –
`notes` | `TEXT?` | –
`period_config_snapshot` | `JSON?` | –
`constraint_config_snapshot` | `JSON?` | –
`calendar_id` | `VARCHAR(80)?` | –
`calendar_version` | `INTEGER?` | –
`session_contract_snapshot` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (academic_year_id) → academic_years.id`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `ForeignKeyConstraint (institution_id, solver_run_id) → solver_runs.institution_id, solver_runs.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, academic_year_id)`
- `Index (version_label)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`

## `timetable_versions_backup`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `academic_years.institution_id`, `institutions.id`
`original_version_id` | `INTEGER` | –
`version_label` | `VARCHAR(50)` | –
`academic_year_id` | `INTEGER` | `academic_years.id`
`valid_from` | `DATE?` | –
`source` | `VARCHAR(50)` | –
`notes` | `TEXT?` | –
`slots_count` | `INTEGER` | –
`deleted_at` | `DATETIME` | –
`deleted_by` | `VARCHAR(100)` | –
`snapshot_data` | `JSON?` | –
`solver_run_id` | `INTEGER?` | –
`period_config_snapshot` | `JSON?` | –
`constraint_config_snapshot` | `JSON?` | –
`session_contract_snapshot` | `JSON?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, academic_year_id) → academic_years.institution_id, academic_years.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (institution_id, id)`
- `Index (original_version_id)`
- `PrimaryKeyConstraint (id)`

## `users`

Column | Type | References
--- | --- | ---
`institution_id` | `INTEGER` | `departments.institution_id`, `institutions.id`
`dept_id` | `INTEGER?` | `departments.id`
`email` | `VARCHAR(150)` | –
`full_name` | `VARCHAR(150)?` | –
`password_hash` | `VARCHAR(255)` | –
`role` | `VARCHAR(30)` | –
`is_active` | `BOOLEAN` | –
`must_change_password` | `BOOLEAN` | –
`password_updated_at` | `DATETIME?` | –
`last_login_at` | `DATETIME?` | –
`id` | `INTEGER PK` | –
`created_at` | `DATETIME` | –
`updated_at` | `DATETIME` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, dept_id) → departments.institution_id, departments.id`
- `Index (dept_id)`
- `Index (id)`
- `Index (institution_id)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, email)`

## `venue_staff_assignments`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `institutions.id`
`room_code` | `VARCHAR(32)` | –
`staff_name` | `VARCHAR(255)` | –
`role` | `VARCHAR(64)` | –
`contact_phone` | `VARCHAR(20)?` | –
`contact_email` | `VARCHAR(255)?` | –
`whatsapp_number` | `VARCHAR(20)?` | –
`is_active` | `INTEGER?` | –
`created_at` | `DATETIME?` | –
`updated_at` | `DATETIME?` | –

- `ForeignKeyConstraint (institution_id) → institutions.id`
- `Index (id)`
- `Index (institution_id)`
- `Index (room_code)`
- `PrimaryKeyConstraint (id)`

## `what_if_scenario_evidence`

Column | Type | References
--- | --- | ---
`id` | `INTEGER PK` | –
`institution_id` | `INTEGER` | `institutions.id`, `solve_jobs.institution_id`, `timetable_versions.institution_id`
`job_id` | `VARCHAR(36)` | `solve_jobs.id`
`baseline_version_id` | `INTEGER` | `timetable_versions.id`
`scenario_name` | `VARCHAR(100)` | –
`status` | `VARCHAR(24)` | –
`baseline_sha256` | `VARCHAR(64)` | –
`result_sha256` | `VARCHAR(64)` | –
`result_json` | `JSON` | –
`started_at` | `DATETIME` | –
`completed_at` | `DATETIME` | –

- `CheckConstraint () status IN ('validated', 'rejected')`
- `ForeignKeyConstraint (institution_id) → institutions.id`
- `ForeignKeyConstraint (institution_id, baseline_version_id) → timetable_versions.institution_id, timetable_versions.id`
- `ForeignKeyConstraint (institution_id, job_id) → solve_jobs.institution_id, solve_jobs.id`
- `Index (institution_id, baseline_version_id, completed_at)`
- `PrimaryKeyConstraint (id)`
- `UniqueConstraint (institution_id, id)`
- `UniqueConstraint (institution_id, job_id)`
