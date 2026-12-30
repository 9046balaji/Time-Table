from fastapi import APIRouter, Depends
from fastapi.routing import APIRoute
from app.core.auth import get_current_user, require_roles
from app.core.database import establish_tenant_context
from app.api.v1.sections import router as sections_router
from app.api.v1.faculty import router as faculty_router
from app.api.v1.faculty_subject_competency import router as faculty_subject_competency_router
from app.api.v1.rooms import router as rooms_router
from app.api.v1.timetable import router as timetable_router
from app.api.v1.validate import router as validate_router
from app.api.v1.import_excel import router as import_excel_router
from app.api.v1.solve import router as solve_router
from app.api.v1.wizard_solve import router as wizard_solve_router
from app.api.v1.wizard_defaults import router as wizard_defaults_router
from app.api.v1.export import router as export_router
from app.api.v1.configure import router as configure_router
from app.api.v1.telemetry import router as telemetry_router
from app.api.v1.auth import router as auth_router
from app.api.v1.agent import router as agent_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.analytics_reports import router as analytics_reports_router
from app.api.v1.calendar import router as calendar_router, signed_router as signed_calendar_router
from app.api.v1.scenario import router as scenario_router
from app.api.v1.substitute import router as substitute_router
from app.api.v1.constraints import (
    constraints_admin_router,
    constraints_read_router,
    router as constraints_router,
)
from app.api.v1.academic_policy import router as academic_policy_router
from app.api.v1.master_data_preflight import router as master_data_preflight_router
from app.api.v1.solve_jobs import router as solve_jobs_router
from app.api.v1.institutions import router as institutions_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.self_service import router as self_service_router
from app.api.v1.users import router as users_router

api_v1_router = APIRouter()

# Public Auth endpoints (/login, /token) with rate limiting
api_v1_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])

# Protected Core Institutional Resource Endpoints
tenant_dependencies = [Depends(establish_tenant_context)]
api_v1_router.include_router(institutions_router, prefix="/institutions", tags=["Institutions & Multi-College Lifecycle"], dependencies=tenant_dependencies)
api_v1_router.include_router(users_router, prefix="/users", tags=["User Management & RBAC"], dependencies=tenant_dependencies)
api_v1_router.include_router(academic_policy_router, prefix="/academic-policies", tags=["Academic Policy Approvals"], dependencies=tenant_dependencies)
api_v1_router.include_router(master_data_preflight_router, prefix="/master-data", tags=["Master Data Preflight"], dependencies=[Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])), Depends(establish_tenant_context)])
api_v1_router.include_router(constraints_read_router, prefix="/constraints", tags=["Rules & Constraints Engine"], dependencies=tenant_dependencies)
api_v1_router.include_router(constraints_admin_router, prefix="/constraints", tags=["Rules & Constraints Engine"], dependencies=[Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])), Depends(establish_tenant_context)])
api_v1_router.include_router(sections_router, prefix="/sections", tags=["Sections"], dependencies=tenant_dependencies)
api_v1_router.include_router(faculty_router, prefix="/faculty", tags=["Faculty"], dependencies=tenant_dependencies)
api_v1_router.include_router(rooms_router, prefix="/rooms", tags=["Rooms"], dependencies=tenant_dependencies)
api_v1_router.include_router(timetable_router, prefix="/timetable", tags=["Timetable"], dependencies=tenant_dependencies)
api_v1_router.include_router(validate_router, prefix="/validate", tags=["Validation"], dependencies=tenant_dependencies)
api_v1_router.include_router(export_router, prefix="/export", tags=["Export"], dependencies=tenant_dependencies)
api_v1_router.include_router(analytics_router, prefix="/analytics", tags=["Visual Analytics"], dependencies=tenant_dependencies)
api_v1_router.include_router(dashboard_router, prefix="/dashboard", tags=["Dashboard"], dependencies=tenant_dependencies)
api_v1_router.include_router(notifications_router, prefix="/notifications", tags=["Notifications"], dependencies=tenant_dependencies)
api_v1_router.include_router(self_service_router, prefix="/self-service", tags=["Self-Service Lifecycle"], dependencies=tenant_dependencies)
api_v1_router.include_router(analytics_reports_router, prefix="/analytics/reports", tags=["Scheduled Analytics Reports"], dependencies=tenant_dependencies)
api_v1_router.include_router(scenario_router, prefix="/scenario", tags=["What-If Scenario Sandbox"], dependencies=tenant_dependencies)

# Administrative Configuration & Reference Data Endpoints (Reads allowed for HOD/DEPT_COORDINATOR; mutations & sensitive reads strictly ADMIN/INSTITUTION_ADMIN inside configure.py)
api_v1_router.include_router(configure_router, prefix="/configure", tags=["Master Configuration"], dependencies=[Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])), Depends(establish_tenant_context)])
api_v1_router.include_router(faculty_subject_competency_router, prefix="/configure", tags=["Faculty Competencies"], dependencies=[Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])), Depends(establish_tenant_context)])
configure_direct_alias_router = APIRouter()
_canonical_master_list_paths = {"/faculty", "/rooms", "/sections"}
_canonical_managed_room_routes = {
    ("/rooms", "POST"),
    ("/rooms/{room_id}", "PUT"),
    ("/rooms/{room_id}", "DELETE"),
}
for _route in configure_router.routes:
    if isinstance(_route, APIRoute) and (
        (_route.path in _canonical_master_list_paths and "GET" in _route.methods)
        or any((_route.path, method) in _canonical_managed_room_routes for method in (_route.methods or ()))
    ):
        # These canonical endpoints are already mounted from the resource
        # routers above. Omitting their duplicate direct aliases ensures a
        # single authoritative handler, auth dependency, and audit path.
        continue
    configure_direct_alias_router.routes.append(_route)

api_v1_router.include_router(
    configure_direct_alias_router,
    prefix="",
    tags=["Master Configuration Direct Aliases"],
    dependencies=[Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])), Depends(establish_tenant_context)],
)
api_v1_router.include_router(wizard_defaults_router, prefix="/configure", tags=["Wizard Configuration"], dependencies=tenant_dependencies)
api_v1_router.include_router(import_excel_router, prefix="/import/excel", tags=["Import"], dependencies=[Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR"])), Depends(establish_tenant_context)])

# Solver Endpoints
api_v1_router.include_router(solve_router, prefix="/solve", tags=["Solver"], dependencies=tenant_dependencies)
api_v1_router.include_router(solve_jobs_router, prefix="/solve/jobs", tags=["Durable Solve Jobs"], dependencies=tenant_dependencies)
api_v1_router.include_router(wizard_solve_router, prefix="/solve", tags=["Wizard Solver"], dependencies=tenant_dependencies)
api_v1_router.include_router(wizard_solve_router, prefix="/wizard", tags=["Wizard Solver Alias"], dependencies=tenant_dependencies)

# Specialized Multi-Agent & Telemetry Endpoints
api_v1_router.include_router(agent_router, prefix="/agent", tags=["Agent"], dependencies=tenant_dependencies)
api_v1_router.include_router(telemetry_router, prefix="/telemetry", tags=["Telemetry & Health"], dependencies=tenant_dependencies)

# Legacy fail-closed calendar routes, HMAC-signed calendar feed, and role-protected substitute routes
api_v1_router.include_router(signed_calendar_router, prefix="/calendar", tags=["Calendar Signed Feeds"])
api_v1_router.include_router(calendar_router, prefix="/calendar", tags=["Calendar iCal Feeds"], dependencies=tenant_dependencies)
api_v1_router.include_router(substitute_router, prefix="/substitute", tags=["WhatsApp Substitute Gateway"], dependencies=tenant_dependencies)



