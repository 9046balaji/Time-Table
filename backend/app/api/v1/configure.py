import io
import csv
import json
from datetime import timezone
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, UploadFile, File, Query, status, HTTPException, Request, Header
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_db
from app.services.configure_service import ConfigureService
from app.schemas.configure import (
    FacultyCreate, FacultyUpdate, FacultyResponse,
    RoomCreate, RoomUpdate, RoomResponse,
    SubjectCreate, SubjectUpdate, SubjectResponse,
    SectionCreate, SectionUpdate, SectionResponse,
    SectionSubjectMapRequest, SectionSubjectMapResponse,
    SectionSubjectCloneRequest, SectionSubjectCloneResponse,
    CSVImportResult, CSVImportPreview, SystemSettingsPayload,
    SystemSettingsHistoryResponse, SystemSettingsRollbackRequest,
    SystemSettingsRollbackResponse,
)
from app.schemas.institutional_configure import (
    AcademicYearCreate, AcademicYearResponse, AcademicYearUpdate,
    BranchCreate, BranchResponse, BranchUpdate,
    CombinedCohortCreate, CombinedCohortResponse, CombinedCohortUpdate,
    DepartmentCreate, DepartmentResponse, DepartmentUpdate,
    InstitutionalSlotLockCreate, InstitutionalSlotLockResponse, InstitutionalSlotLockUpdate,
    TimeSlotCreate, TimeSlotResponse, TimeSlotUpdate,
    BulkMasterStateRequest,
)
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.core.auth import get_current_user, require_roles
from app.core.tenant_context import current_institution_id
from app.services.master_data_audit import MASTER_TABLES
from app.models.audit_log import AuditLog
from app.services.master_data_revision import check_master_revision, guard_master_write
from app.services.master_data_readiness import (
    master_data_readiness,
    master_data_reconciliation_preview,
)
from app.services.master_data_impact import master_data_impact
from app.services.master_data_bulk import bulk_master_state

_MASTER_DATA_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_MASTER_DATA_READ_ONLY_POST_SUFFIXES = ("/import-csv/preview",)


async def _authorize_master_data_mutation(
    request: Request,
    user: Dict[str, Any] = Depends(get_current_user),
) -> None:
    """Limit master-data mutations to admins; allow scoped academic reads.

    Configure endpoints share service dependencies, so enforce the write role
    once at the router boundary. CSV preview remains a read-only POST.
    HOD and DEPT_COORDINATOR may read academic/calendar reference data needed
    by scheduling and policy workflows, while sensitive reads and all writes
    remain strictly restricted to institutional administrators.
    """
    if request.method.upper() not in _MASTER_DATA_WRITE_METHODS:
        require_roles(["ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])(user)
        return
    path = request.url.path.rstrip("/")
    if any(path.endswith(suffix) for suffix in _MASTER_DATA_READ_ONLY_POST_SUFFIXES):
        return
    require_roles(["ADMIN", "INSTITUTION_ADMIN"])(user)


router = APIRouter(dependencies=[Depends(_authorize_master_data_mutation)])


async def _read_limited_csv_upload(file: UploadFile) -> bytes:
    """Read only enough to distinguish an accepted CSV from an oversized upload."""
    limit = settings.MAX_UPLOAD_SIZE_BYTES
    if type(limit) is not int or limit < 1:
        raise HTTPException(status_code=500, detail="CSV upload size limit is invalid.")
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded CSV exceeds the maximum allowed size of {limit} bytes.",
        )
    return content


@router.get("/readiness")
async def get_master_data_readiness(db: AsyncSession = Depends(get_db)):
    return await master_data_readiness(db)


@router.get("/reconciliation-preview")
async def get_master_data_reconciliation_preview(
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    """Return a tenant-scoped proposal report; this endpoint never writes rows."""
    return await master_data_reconciliation_preview(db)


@router.get("/impact")
async def get_master_data_impact(
    entity_type: str,
    entity_id: int,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    return await master_data_impact(db, entity_type, entity_id)


@router.post("/bulk-state")
async def update_bulk_master_state(request: Request, payload: BulkMasterStateRequest, db: AsyncSession = Depends(get_db), user: Dict[str, Any] = Depends(get_current_user)):
    db.info["master_data_actor"] = user.get("sub", "unknown")
    await guard_master_write(request, db)
    return await bulk_master_state(db, payload)


async def get_configure_service(request: Request, db: AsyncSession = Depends(get_db), user: Dict[str, Any] = Depends(get_current_user)) -> ConfigureService:
    """Dependency injection helper providing ConfigureService instance."""
    actor_id = str(user.get("id") or user.get("sub") or "unknown")
    db.info["master_data_actor"] = actor_id
    await guard_master_write(request, db)
    await check_master_revision(request, db)
    return ConfigureService(db, actor_user_id=actor_id)


async def get_institutional_configure_service(request: Request, db: AsyncSession = Depends(get_db), user: Dict[str, Any] = Depends(get_current_user)) -> InstitutionalConfigureService:
    db.info["master_data_actor"] = user.get("sub", "unknown")
    await guard_master_write(request, db)
    await check_master_revision(request, db)
    return InstitutionalConfigureService(db)


from app.schemas.multi_campus import (  # noqa: E402
    AcademicRegulationCreate,
    AcademicRegulationResponse,
    BuildingCreate,
    BuildingResponse,
    CalendarShiftCreate,
    CalendarShiftResponse,
    CalendarShiftUpdate,
    CampusCreate,
    CampusResponse,
    ElectiveBasketCreate,
    ElectiveBasketResponse,
    ElectiveBasketUpdate,
    PeriodConfigCalendarReplace,
    PeriodConfigResponse,
    ProgramCreate,
    ProgramResponse,
    RoomProfileUpsert,
    SectionBatchCreate,
    SectionBatchResponse,
    SectionBatchUpdate,
    SectionProfileBulkShiftRequest,
    SectionProfileUpsert,
    SubjectProfileUpsert,
    TimeGridPresetRequest,
)
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService  # noqa: E402


async def get_multi_campus_service(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
) -> MultiCampusTimeGridService:
    db.info["master_data_actor"] = user.get("sub", "unknown")
    await guard_master_write(request, db)
    await check_master_revision(request, db)
    return MultiCampusTimeGridService(db)


@router.get("/history")
async def master_record_history(
    entity_type: str,
    entity_id: int,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    if entity_type not in MASTER_TABLES:
        raise HTTPException(status_code=400, detail="Unknown master entity type.")
    inst_id = db.info.get("institution_id")
    if type(inst_id) is not int or inst_id < 1:
        inst_id = current_institution_id()
    if type(inst_id) is not int or inst_id < 1:
        # Audit history is tenant data. Never fall back to a cross-tenant query
        # if the request-scoped session/context invariant is missing.
        raise HTTPException(status_code=403, detail="Institution context is required.")
    stmt = select(AuditLog).where(
        AuditLog.entity_type == entity_type, AuditLog.entity_id == str(entity_id),
        AuditLog.action.in_(["MASTER_CREATE", "MASTER_UPDATE", "MASTER_DELETE"]),
    ).where(AuditLog.institution_id == inst_id)
    rows = (await db.execute(stmt.order_by(AuditLog.id.desc()).limit(100))).scalars().all()
    return jsonable_encoder([{
        "id": row.id, "actor": row.user_id, "action": row.action, "timestamp": row.timestamp if row.timestamp.tzinfo else row.timestamp.replace(tzinfo=timezone.utc),
        "before": row.old_values, "after": row.new_values,
    } for row in rows])


# ---------------------------------------------------------
# FACULTY ENDPOINTS
# ---------------------------------------------------------
@router.get(
    "/faculty",
    response_model=List[FacultyResponse],
    summary="List all faculty instructors",
    description="Retrieve list of faculty members with optional filtering by department ID, designation rank, or name search query."
)
async def list_faculty(
    dept_id: Optional[int] = Query(None, description="Filter by department ID"),
    designation: Optional[str] = Query(None, description="Filter by designation rank"),
    search: Optional[str] = Query(None, description="Filter by instructor name"),
    version_id: Optional[int] = Query(None, description="Timetable version ID to aggregate hours/subjects/sections for"),
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.list_faculty(dept_id=dept_id, designation=designation, search=search, version_id=version_id)



@router.post(
    "/faculty",
    response_model=FacultyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new faculty instructor",
    description="Register a new faculty member with institutional employee ID, rank, weekly workload hour limit, and availability."
)
async def create_faculty(
    payload: FacultyCreate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.create_faculty(payload)


@router.put(
    "/faculty/{faculty_id}",
    response_model=FacultyResponse,
    summary="Update faculty instructor specs",
    description="Modify workload caps, daily class limits, contact details, or designation rank for a faculty member."
)
async def update_faculty(
    faculty_id: int,
    payload: FacultyUpdate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.update_faculty(faculty_id, payload)


@router.delete(
    "/faculty/{faculty_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a faculty instructor",
    description="Delete a faculty member from master records."
)
async def delete_faculty(
    faculty_id: int,
    service: ConfigureService = Depends(get_configure_service)
):
    await service.delete_faculty(faculty_id)
    return None


# ---------------------------------------------------------
# ROOM & VENUE ENDPOINTS
# ---------------------------------------------------------
@router.get(
    "/rooms",
    response_model=List[RoomResponse],
    summary="List all classrooms & computer labs",
    description="Retrieve venue list filtered by room type (classroom/computer_lab/gpu_lab), block, or GPU capability."
)
async def list_rooms(
    room_type: Optional[str] = Query(None, description="Filter by room type"),
    block: Optional[str] = Query(None, description="Filter by building block"),
    floor: Optional[str] = Query(None, description="Filter by floor tag"),
    gpu_capable: Optional[bool] = Query(None, description="Filter by GPU compute capability"),
    is_available: Optional[bool] = Query(None, description="Filter by operational availability"),
    search: Optional[str] = Query(None, description="Search by room code"),
    version_id: Optional[int] = Query(None, description="Timetable version ID to aggregate occupancy for"),
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.list_rooms(
        room_type=room_type,
        block=block,
        floor=floor,
        gpu_capable=gpu_capable,
        is_available=is_available,
        search=search,
        version_id=version_id,
    )



@router.post(
    "/rooms",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new classroom or computer lab venue",
    description="Register a new venue code with student seating capacity, building block, and GPU hardware tags."
)
async def create_room(
    payload: RoomCreate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.create_room(payload)


@router.put(
    "/rooms/{room_id}",
    response_model=RoomResponse,
    summary="Update venue specs",
    description="Modify room capacity, type, floor level, or GPU compute flags."
)
async def update_room(
    room_id: int,
    payload: RoomUpdate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.update_room(room_id, payload)


@router.delete(
    "/rooms/{room_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a venue",
    description="Delete a venue from master room records."
)
async def delete_room(
    room_id: int,
    service: ConfigureService = Depends(get_configure_service)
):
    await service.delete_room(room_id)
    return None


# ---------------------------------------------------------
# CURRICULUM SUBJECT ENDPOINTS
# ---------------------------------------------------------
@router.get(
    "/subjects",
    response_model=List[SubjectResponse],
    summary="List curriculum courses",
    description="Retrieve subjects filtered by slot type (L/T/P), lab requirement, or course name search query."
)
async def list_subjects(
    slot_type: Optional[str] = Query(None, description="Filter by slot type (L/T/P)"),
    is_lab: Optional[bool] = Query(None, description="Filter by practical lab requirement"),
    search: Optional[str] = Query(None, description="Search course code or full title"),
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.list_subjects(slot_type=slot_type, is_lab=is_lab, search=search)


@router.post(
    "/subjects",
    response_model=SubjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new course curriculum subject",
    description="Register a new subject with L/T/P weekly credit hours, consecutive period requirements, and GPU flags."
)
async def create_subject(
    payload: SubjectCreate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.create_subject(payload)


@router.put(
    "/subjects/{subject_id}",
    response_model=SubjectResponse,
    summary="Update course specs",
    description="Modify L/T/P credit hours or lab rules for a subject."
)
async def update_subject(
    subject_id: int,
    payload: SubjectUpdate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.update_subject(subject_id, payload)


@router.delete(
    "/subjects/{subject_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a course",
    description="Delete a subject from curriculum records."
)
async def delete_subject(
    subject_id: int,
    service: ConfigureService = Depends(get_configure_service)
):
    await service.delete_subject(subject_id)
    return None


# ---------------------------------------------------------
# SECTION ENDPOINTS
# ---------------------------------------------------------
@router.get(
    "/sections",
    response_model=List[SectionResponse],
    summary="List student sections",
    description="Retrieve student sections filtered by their persisted year level or branch ID."
)
async def list_sections(
    year_level: Optional[int] = Query(None, ge=1, description="Filter by positive persisted institution year level"),
    branch_id: Optional[int] = Query(None, description="Filter by branch ID"),
    search: Optional[str] = Query(None, description="Search by section name"),
    version_id: Optional[int] = Query(None, description="Timetable version ID to aggregate scheduled slots for"),
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.list_sections(year_level=year_level, branch_id=branch_id, search=search, version_id=version_id)



@router.post(
    "/sections",
    response_model=SectionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new student section",
    description="Register a new section with student strength and academic year mapping."
)
async def create_section(
    payload: SectionCreate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.create_section(payload)


@router.put(
    "/sections/{section_id}",
    response_model=SectionResponse,
    summary="Update section specs",
    description="Modify section student strength, year level, or active status."
)
async def update_section(
    section_id: int,
    payload: SectionUpdate,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.update_section(section_id, payload)


@router.delete(
    "/sections/{section_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a section",
    description="Delete a section from records."
)
async def delete_section(
    section_id: int,
    service: ConfigureService = Depends(get_configure_service)
):
    await service.delete_section(section_id)
    return None


@router.get("/import-csv/template")
async def get_csv_template(
    entity_type: str = Query(..., description="faculty | rooms | subjects | sections | assignments"),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    templates = {
        "faculty": "name,employee_id,dept_id,designation,cadre,admin_role,relief_hours,phone,email,max_hours_per_week,max_daily_classes,is_external,availability\n",
        "rooms": "code,dept_id,room_type,capacity,floor,block,gpu_capable,is_available,aliases\n",
        "subjects": "code,full_name,dept_id,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,requires_consecutive\n",
        "sections": "name,label,year_level,strength,branch_id,academic_year_id,is_active\n",
        "assignments": "section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,lecture_faculty_id,tutorial_faculty_id,lab_lead_faculty_id,lab_co_faculty_ids,lab_consecutive_override\n",
    }
    normalized_type = entity_type.strip().lower()
    if normalized_type not in templates:
        raise HTTPException(status_code=400, detail="Choose faculty, rooms, subjects, sections, or assignments.")
    return Response(
        content=templates[normalized_type],
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={normalized_type}-template.csv"},
    )


@router.post("/import-csv/preview", response_model=CSVImportPreview, summary="Validate CSV data without writing it")
async def preview_csv_data(
    entity_type: str = Query(..., description="faculty | rooms | subjects | sections | assignments"),
    file: UploadFile = File(...),
    service: ConfigureService = Depends(get_configure_service),
):
    content = await _read_limited_csv_upload(file)
    return await service.preview_csv_data(entity_type=entity_type, content=content)


@router.post(
    "/import-csv",
    response_model=CSVImportResult,
    summary="Import validated entities from CSV file",
    description="All-or-nothing import for faculty, rooms, subjects, sections, or new curriculum assignments after previewing row validation."
)
async def import_csv_data(
    entity_type: str = Query(..., description="faculty | rooms | subjects | sections | assignments"),
    file: UploadFile = File(...),
    service: ConfigureService = Depends(get_configure_service)
):
    content = await _read_limited_csv_upload(file)
    return await service.import_csv_data(entity_type=entity_type, content=content)


@router.get(
    "/assignments",
    response_model=List[Dict[str, Any]],
    summary="List course faculty assignments",
    description="Retrieve mapping matrix of faculty and subjects per section."
)
async def list_assignments(
    section_id: Optional[int] = Query(None),
    subject_id: Optional[int] = Query(None),
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.list_assignments(section_id=section_id, subject_id=subject_id)


@router.post(
    "/assignments",
    response_model=SectionSubjectMapResponse,
    summary="Assign faculty to course section",
    description="Create or update section-subject assignment."
)
async def map_section_subject(
    payload: SectionSubjectMapRequest,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.batch_assign_section_subject(payload)


@router.post("/assignments/clone", response_model=SectionSubjectCloneResponse)
async def clone_section_subject_assignments(
    payload: SectionSubjectCloneRequest,
    service: ConfigureService = Depends(get_configure_service),
):
    return await service.clone_section_subject_assignments(payload)


@router.delete("/assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_section_subject_assignment(
    assignment_id: int,
    service: ConfigureService = Depends(get_configure_service),
):
    await service.delete_section_subject_assignment(assignment_id)


# ---------------------------------------------------------
# INSTITUTIONAL REFERENCE MASTERS
# ---------------------------------------------------------
@router.get("/departments", response_model=List[DepartmentResponse])
async def list_departments(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.list_departments()


@router.post("/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
async def create_department(payload: DepartmentCreate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.create_department(payload)


@router.put("/departments/{department_id}", response_model=DepartmentResponse)
async def update_department(department_id: int, payload: DepartmentUpdate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.update_department(department_id, payload)


@router.delete("/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(department_id: int, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    await service.delete_department(department_id)
    return None


@router.get("/branches", response_model=List[BranchResponse])
async def list_branches(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.list_branches()


@router.post("/branches", response_model=BranchResponse, status_code=status.HTTP_201_CREATED)
async def create_branch(payload: BranchCreate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.create_branch(payload)


@router.put("/branches/{branch_id}", response_model=BranchResponse)
async def update_branch(branch_id: int, payload: BranchUpdate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.update_branch(branch_id, payload)


@router.delete("/branches/{branch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_branch(branch_id: int, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    await service.delete_branch(branch_id)
    return None


@router.get("/academic-years", response_model=List[AcademicYearResponse])
async def list_academic_years(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.list_academic_years()


@router.post("/academic-years", response_model=AcademicYearResponse, status_code=status.HTTP_201_CREATED)
async def create_academic_year(payload: AcademicYearCreate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.create_academic_year(payload)


@router.put("/academic-years/{academic_year_id}", response_model=AcademicYearResponse)
async def update_academic_year(academic_year_id: int, payload: AcademicYearUpdate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.update_academic_year(academic_year_id, payload)


@router.delete("/academic-years/{academic_year_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_academic_year(academic_year_id: int, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    await service.delete_academic_year(academic_year_id)
    return None


@router.get("/combined-cohorts", response_model=List[CombinedCohortResponse])
async def list_combined_cohorts(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.list_combined_cohorts()


@router.post("/combined-cohorts", response_model=CombinedCohortResponse, status_code=status.HTTP_201_CREATED)
async def create_combined_cohort(payload: CombinedCohortCreate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.create_combined_cohort(payload)


@router.put("/combined-cohorts/{cohort_id}", response_model=CombinedCohortResponse)
async def update_combined_cohort(cohort_id: int, payload: CombinedCohortUpdate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.update_combined_cohort(cohort_id, payload)


@router.delete("/combined-cohorts/{cohort_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_combined_cohort(cohort_id: int, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    await service.delete_combined_cohort(cohort_id)
    return None


@router.get("/slot-locks", response_model=List[InstitutionalSlotLockResponse])
async def list_slot_locks(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.list_slot_locks()


@router.post("/slot-locks", response_model=InstitutionalSlotLockResponse, status_code=status.HTTP_201_CREATED)
async def create_slot_lock(payload: InstitutionalSlotLockCreate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.create_slot_lock(payload)


@router.put("/slot-locks/{lock_id}", response_model=InstitutionalSlotLockResponse)
async def update_slot_lock(lock_id: int, payload: InstitutionalSlotLockUpdate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.update_slot_lock(lock_id, payload)


@router.delete("/slot-locks/{lock_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_slot_lock(lock_id: int, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    await service.delete_slot_lock(lock_id)
    return None


@router.get("/time-slots", response_model=List[TimeSlotResponse])
async def list_time_slots(
    academic_year_id: Optional[int] = Query(default=None, gt=0),
    shift_code: Optional[str] = Query(default=None, min_length=1, max_length=20),
    service: InstitutionalConfigureService = Depends(get_institutional_configure_service),
):
    return await service.list_time_slots(academic_year_id=academic_year_id, shift_code=shift_code)


@router.get("/export-data")
async def export_master_data(
    service: InstitutionalConfigureService = Depends(get_institutional_configure_service),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    content = json.dumps(jsonable_encoder(await service.export_master_data()), ensure_ascii=False, indent=2)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="master-data-backup.json"'},
    )


@router.post("/time-slots", response_model=TimeSlotResponse, status_code=status.HTTP_201_CREATED)
async def create_time_slot(payload: TimeSlotCreate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.create_time_slot(payload)


@router.put("/time-slots/{slot_id}", response_model=TimeSlotResponse)
async def update_time_slot(slot_id: int, payload: TimeSlotUpdate, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.update_time_slot(slot_id, payload)


@router.delete("/time-slots/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_time_slot(slot_id: int, service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    await service.delete_time_slot(slot_id)
    return None


_SETTINGS_PROFILE_FIELDS = (
    "name",
    "employee_id",
    "designation",
    "department",
    "email",
    "phone",
    "office_location",
)


def _settings_profile_readback(stored: Dict[str, Any]) -> Dict[str, Any]:
    profile = stored.get("profile")
    if not isinstance(profile, dict):
        return {}
    return {key: profile[key] for key in _SETTINGS_PROFILE_FIELDS if key in profile}


@router.get(
    "/settings",
    response_model=Dict[str, Any],
    summary="Get system settings and parameters",
    description="Retrieve the supported institution coordinator profile record."
)
async def get_system_settings(
    service: ConfigureService = Depends(get_configure_service),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    # Legacy JSON keys can contain dormant policy values or webhook URLs.
    # The Settings API only exposes the profile record supported by its UI.
    stored = await service.get_system_settings()
    return {"profile": _settings_profile_readback(stored)}


@router.post(
    "/settings",
    response_model=Dict[str, Any],
    summary="Update system settings and parameters",
    description="Update validated coordinator profile fields only. Policy and infrastructure settings use their dedicated workflows."
)
async def update_system_settings(
    payload: SystemSettingsPayload,
    expected_revision: Optional[int] = Header(None, alias="X-Settings-Revision", ge=0),
    service: ConfigureService = Depends(get_configure_service),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    if expected_revision is None:
        stored = await service.save_system_settings(payload.model_dump(exclude_unset=True))
    else:
        stored = await service.save_system_settings(
            payload.model_dump(exclude_unset=True), expected_revision=expected_revision
        )
    return {"profile": _settings_profile_readback(stored)}


@router.get("/settings/history", response_model=SystemSettingsHistoryResponse)
async def get_system_settings_history(
    limit: int = Query(50, ge=1, le=100),
    service: ConfigureService = Depends(get_configure_service),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    return await service.get_system_settings_history(limit=limit)


@router.post("/settings/rollback", response_model=SystemSettingsRollbackResponse)
async def rollback_system_settings(
    payload: SystemSettingsRollbackRequest,
    service: ConfigureService = Depends(get_configure_service),
    _actor: Dict[str, Any] = Depends(require_roles(["ADMIN"])),
):
    return await service.rollback_system_settings(
        target_revision=payload.target_revision,
        expected_revision=payload.expected_revision,
        reason=payload.reason,
    )


# ---------------------------------------------------------
# PHASE 3: MULTI-CAMPUS HIERARCHY, SHIFTS & DYNAMIC TIMEGRID
# ---------------------------------------------------------
@router.get("/campuses", response_model=List[CampusResponse])
async def list_campuses(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_campuses()


@router.post("/campuses", response_model=CampusResponse, status_code=status.HTTP_201_CREATED)
async def create_campus(
    payload: CampusCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_campus(payload)


@router.put("/campuses/{campus_id}", response_model=CampusResponse)
async def update_campus(
    campus_id: int,
    payload: CampusCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_campus(campus_id, payload)


@router.delete("/campuses/{campus_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campus(
    campus_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_campus(campus_id)
    return None


@router.get("/buildings", response_model=List[BuildingResponse])
async def list_buildings(
    campus_id: Optional[int] = Query(None, gt=0),
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.list_buildings(campus_id=campus_id)


@router.post("/buildings", response_model=BuildingResponse, status_code=status.HTTP_201_CREATED)
async def create_building(
    payload: BuildingCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_building(payload)


@router.put("/buildings/{building_id}", response_model=BuildingResponse)
async def update_building(
    building_id: int,
    payload: BuildingCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_building(building_id, payload)


@router.delete("/buildings/{building_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_building(
    building_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_building(building_id)
    return None


@router.get("/programs", response_model=List[ProgramResponse])
async def list_programs(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_programs()


@router.post("/programs", response_model=ProgramResponse, status_code=status.HTTP_201_CREATED)
async def create_program(
    payload: ProgramCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_program(payload)


@router.put("/programs/{program_id}", response_model=ProgramResponse)
async def update_program(
    program_id: int,
    payload: ProgramCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_program(program_id, payload)


@router.delete("/programs/{program_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_program(
    program_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_program(program_id)
    return None


@router.get("/regulations", response_model=List[AcademicRegulationResponse])
async def list_regulations(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_regulations()


@router.post("/regulations", response_model=AcademicRegulationResponse, status_code=status.HTTP_201_CREATED)
async def create_regulation(
    payload: AcademicRegulationCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_regulation(payload)


@router.put("/regulations/{regulation_id}", response_model=AcademicRegulationResponse)
async def update_regulation(
    regulation_id: int,
    payload: AcademicRegulationCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_regulation(regulation_id, payload)


@router.delete("/regulations/{regulation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_regulation(
    regulation_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_regulation(regulation_id)
    return None


@router.get("/shifts", response_model=List[CalendarShiftResponse])
async def list_shifts(
    academic_year_id: Optional[int] = Query(None, gt=0),
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.list_shifts(academic_year_id=academic_year_id)


@router.post("/shifts", response_model=CalendarShiftResponse, status_code=status.HTTP_201_CREATED)
async def create_shift(
    payload: CalendarShiftCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_shift(payload)


@router.put("/shifts/{shift_id}", response_model=CalendarShiftResponse)
async def update_shift(
    shift_id: int,
    payload: CalendarShiftUpdate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_shift(shift_id, payload)


@router.delete("/shifts/code/{shift_code}", status_code=status.HTTP_204_NO_CONTENT)
@router.delete(
    "/shifts/{shift_code}",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False,
    deprecated=True,
)
async def delete_shift(
    shift_code: str,
    academic_year_id: Optional[int] = Query(None, gt=0),
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_shift(shift_code, academic_year_id=academic_year_id)
    return None


@router.get("/period-configs", response_model=List[PeriodConfigResponse])
async def list_period_configs(
    shift_id: Optional[str] = Query(None, max_length=20),
    academic_year_id: Optional[int] = Query(None, gt=0),
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.list_period_configs(shift_id=shift_id, academic_year_id=academic_year_id)


@router.put("/period-configs/calendar", response_model=List[PeriodConfigResponse])
async def replace_period_config_calendar(
    payload: PeriodConfigCalendarReplace,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.replace_period_calendar(payload)


@router.post("/period-configs/slot")
async def upsert_period_config_slot():
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Single-slot calendar writes are no longer accepted because readers may treat a partial "
            "calendar as complete. Submit the complete year/shift calendar with "
            "PUT /api/v1/configure/period-configs/calendar."
        ),
    )


@router.post("/time-grids/generate-from-preset")
async def generate_time_grid_from_preset(
    payload: TimeGridPresetRequest,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.generate_timegrid_from_preset(payload)


@router.get("/elective-baskets", response_model=List[ElectiveBasketResponse])
async def list_elective_baskets(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_elective_baskets()


@router.post("/elective-baskets", response_model=ElectiveBasketResponse, status_code=status.HTTP_201_CREATED)
async def create_elective_basket(
    payload: ElectiveBasketCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_elective_basket(payload)


@router.put("/elective-baskets/{basket_id}", response_model=ElectiveBasketResponse)
async def update_elective_basket(
    basket_id: int,
    payload: ElectiveBasketUpdate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_elective_basket(basket_id, payload)


@router.delete("/elective-baskets/{basket_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_elective_basket(
    basket_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_elective_basket(basket_id)
    return None


@router.get("/section-batches", response_model=List[SectionBatchResponse])
async def list_section_batches(
    section_id: Optional[int] = Query(None, gt=0),
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.list_section_batches(section_id=section_id)


@router.post("/section-batches", response_model=SectionBatchResponse, status_code=status.HTTP_201_CREATED)
async def create_section_batch(
    payload: SectionBatchCreate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.create_section_batch(payload)


@router.put("/section-batches/{batch_id}", response_model=SectionBatchResponse)
async def update_section_batch(
    batch_id: int,
    payload: SectionBatchUpdate,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.update_section_batch(batch_id, payload)


@router.delete("/section-batches/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_section_batch(
    batch_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    await service.delete_section_batch(batch_id)
    return None


@router.get("/rooms/profiles")
async def list_room_profiles(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_room_profiles()


@router.get("/rooms/{room_id}/profile")
async def get_room_profile(
    room_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.get_room_profile(room_id)


@router.put("/rooms/{room_id}/profile")
async def upsert_room_profile(
    room_id: int,
    payload: RoomProfileUpsert,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    if payload.room_id != room_id:
        raise HTTPException(status_code=400, detail="Path room_id must match payload room_id.")
    return await service.upsert_room_profile(payload)


@router.get("/sections/profiles")
async def list_section_profiles(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_section_profiles()


@router.put("/sections/profiles/bulk")
async def bulk_upsert_section_shifts(
    payload: SectionProfileBulkShiftRequest,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.bulk_upsert_section_shifts(payload.section_ids, payload.shift_code)


@router.get("/sections/{section_id}/profile")
async def get_section_profile(
    section_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.get_section_profile(section_id)


@router.put("/sections/{section_id}/profile")
async def upsert_section_profile(
    section_id: int,
    payload: SectionProfileUpsert,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    if payload.section_id != section_id:
        raise HTTPException(status_code=400, detail="Path section_id must match payload section_id.")
    return await service.upsert_section_profile(payload)


@router.get("/subjects/profiles")
async def list_subject_profiles(service: MultiCampusTimeGridService = Depends(get_multi_campus_service)):
    return await service.list_subject_profiles()


@router.get("/subjects/{subject_id}/profile")
async def get_subject_profile(
    subject_id: int,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    return await service.get_subject_profile(subject_id)


@router.put("/subjects/{subject_id}/profile")
async def upsert_subject_profile(
    subject_id: int,
    payload: SubjectProfileUpsert,
    service: MultiCampusTimeGridService = Depends(get_multi_campus_service),
):
    if payload.subject_id != subject_id:
        raise HTTPException(status_code=400, detail="Path subject_id must match payload subject_id.")
    return await service.upsert_subject_profile(payload)



