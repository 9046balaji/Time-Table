# User Guide

**Verified Revision:** `c0a63915` (`main`), `2026-12-30`
**Evidence:** `repo://frontend/src/app/`, `repo://backend/app/api/v1/router.py#L1-L111`
**Scope:** Route and workflow map grounded in current source code. Browser acceptance varies by institution configuration and release gate status.

This platform is a configurable, multi-institution SaaS timetable system. Every workflow operates within the authenticated user's `institution_id` tenant scope.

## Core Roles

Defined in `backend/app/core/auth.py` (`VALID_INSTITUTIONAL_ROLES`):

- `SUPER_ADMIN` — Platform-wide administration across institutions.
- `ADMIN` / `INSTITUTION_ADMIN` — Institution-wide configuration, user management, policies, and scheduling.
- `HOD` / `DEPT_COORDINATOR` — Department-scoped views, scheduling coordination, and workbook imports (restricted to assigned `dept_id`).
- `RESOURCE_MANAGER` — Managed resource updates requiring explicit assignments (`require_explicit_assignment_for_rm=True`).
- `FACULTY` / `STUDENT` — Read and self-service views scoped to their institution and profile.

## End-to-End Route & Role Matrix (All 17 App Router Pages)

| Workflow Stage | Route | Primary Roles | Key Action |
| --- | --- | --- | --- |
| Overview | `/` | All authenticated roles | Inspect dashboard KPIs, clash summary, and active version health. |
| Institution setup | `/onboarding` | `SUPER_ADMIN`, `ADMIN`, `INSTITUTION_ADMIN` | Configure tenant profile, working days, shifts, and academic year. |
| Master data | `/configure` | `ADMIN`, `INSTITUTION_ADMIN`, `HOD`, `DEPT_COORDINATOR` (read) | Manage faculty, rooms, subjects, sections, and teaching assignments. |
| Policy governance | `/academic-policies` | `ADMIN`, `INSTITUTION_ADMIN` | Version, review, and approve governing academic policies. |
| Constraint rules | `/constraints` | `ADMIN`, `INSTITUTION_ADMIN` (writes) | Configure hard rules vs. soft optimization weights. |
| Workbook import | `/import` | `ADMIN`, `INSTITUTION_ADMIN`, `DEPT_COORDINATOR` | Upload `.xlsx` source evidence (OOXML guarded; lock-checked). |
| Generation | `/ai-scheduler` | `ADMIN`, `INSTITUTION_ADMIN`, `DEPT_COORDINATOR` | Launch guided CP-SAT generation via durable solve jobs. |
| Interactive edit | `/schedule` | `ADMIN`, `INSTITUTION_ADMIN`, `HOD`, `DEPT_COORDINATOR`, `FACULTY`, `STUDENT` | Inspect 6-day / shift grids and validate slot moves. |
| Multi-agent repair | `/agent` | `ADMIN`, `INSTITUTION_ADMIN`, `DEPT_COORDINATOR` | Run disruption simulations and inspect consensus critiques. |
| Substitutes | `/substitute` | `ADMIN`, `INSTITUTION_ADMIN`, `HOD`, `DEPT_COORDINATOR` | Dispatch and track substitute faculty offers. |
| Self-service | `/self-service` | `FACULTY`, `RESOURCE_MANAGER`, admins | Submit drafts isolated from approved snapshots until reviewed. |
| Analytics | `/analytics` | Admins, `HOD`, `DEPT_COORDINATOR` | Review room utilization, workload, and clash metrics. |
| Scheduled reports | `/analytics/reports` | Admins, `HOD` | Manage recurring analytical report definitions. |
| What-if sandbox | `/analytics/scenarios` | Admins, `DEPT_COORDINATOR` | Evaluate counterfactual room/faculty/policy scenarios safely. |
| Exports | `/export` | Admins, `HOD`, `DEPT_COORDINATOR`, `FACULTY` | Export `.xlsx`, printable PDF, and iCalendar (`.ics`) feeds. |
| Telemetry | `/telemetry` | Admins, operators | View venue telemetry and API health diagnostics. |
| Settings | `/settings` | Admins | Inspect runtime health, database diagnostics, and tenant settings. |

All `.xlsx` uploads pass `backend/app/core/workbook_security.py` validation and honor `SelfServiceService.ensure_not_locked(..., for_update=True)`.

Back to [Overview](index.md).
