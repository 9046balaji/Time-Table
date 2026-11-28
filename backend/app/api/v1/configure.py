import io
import csv
import json
from datetime import timezone
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, UploadFile, File, Query, status, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.database import get_db
from app.services.configure_service import ConfigureService
from app.schemas.configure import (
    FacultyCreate, FacultyUpdate, FacultyResponse,
    RoomCreate, RoomUpdate, RoomResponse,
    SubjectCreate, SubjectUpdate, SubjectResponse,
    SectionCreate, SectionUpdate, SectionResponse,
    SectionSubjectMapRequest, SectionSubjectMapResponse,
    SectionSubjectCloneRequest, SectionSubjectCloneResponse,
    CSVImportResult, CSVImportPreview, SystemSettingsPayload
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
from app.core.auth import get_current_user
from app.services.master_data_audit import MASTER_TABLES
from app.models.audit_log import AuditLog
from app.services.master_data_revision import check_master_revision, guard_master_write
from app.services.master_data_readiness import master_data_readiness
from app.services.master_data_impact import master_data_impact
from app.services.master_data_bulk import bulk_master_state

router = APIRouter()


@router.get("/readiness")
async def get_master_data_readiness(db: AsyncSession = Depends(get_db)):
    return await master_data_readiness(db)


@router.get("/impact")
async def get_master_data_impact(entity_type: str, entity_id: int, db: AsyncSession = Depends(get_db)):
    return await master_data_impact(db, entity_type, entity_id)


@router.post("/bulk-state")
async def update_bulk_master_state(request: Request, payload: BulkMasterStateRequest, db: AsyncSession = Depends(get_db), user: Dict[str, Any] = Depends(get_current_user)):
    db.info["master_data_actor"] = user.get("sub", "unknown")
    await guard_master_write(request, db)
    return await bulk_master_state(db, payload)


async def get_configure_service(request: Request, db: AsyncSession = Depends(get_db), user: Dict[str, Any] = Depends(get_current_user)) -> ConfigureService:
    """Dependency injection helper providing ConfigureService instance."""
    db.info["master_data_actor"] = user.get("sub", "unknown")
    await guard_master_write(request, db)
    await check_master_revision(request, db)
    return ConfigureService(db)


async def get_institutional_configure_service(request: Request, db: AsyncSession = Depends(get_db), user: Dict[str, Any] = Depends(get_current_user)) -> InstitutionalConfigureService:
    db.info["master_data_actor"] = user.get("sub", "unknown")
    await guard_master_write(request, db)
    await check_master_revision(request, db)
    return InstitutionalConfigureService(db)


@router.get("/history")
async def master_record_history(entity_type: str, entity_id: int, db: AsyncSession = Depends(get_db)):
    if entity_type not in MASTER_TABLES:
        raise HTTPException(status_code=400, detail="Unknown master entity type.")
    stmt = select(AuditLog).where(
        AuditLog.entity_type == entity_type, AuditLog.entity_id == str(entity_id),
        AuditLog.action.in_(["MASTER_CREATE", "MASTER_UPDATE", "MASTER_DELETE"]),
    )
    inst_id = db.info.get("institution_id")
    if isinstance(inst_id, int) and not isinstance(inst_id, bool) and inst_id >= 1:
        stmt = stmt.where(AuditLog.institution_id == inst_id)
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
    description="Retrieve list of student sections filtered by year level (II/III/IV Year) or branch ID."
)
async def list_sections(
    year_level: Optional[int] = Query(None, description="Filter by year level (1, 2, 3, 4)"),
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
async def get_csv_template(entity_type: str = Query(..., description="faculty | rooms | subjects | sections | assignments")):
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
    content = await file.read()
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
    content = await file.read()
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
async def list_time_slots(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    return await service.list_time_slots()


@router.get("/export-data")
async def export_master_data(service: InstitutionalConfigureService = Depends(get_institutional_configure_service)):
    content = json.dumps(jsonable_encoder(await service.export_master_data()), ensure_ascii=False, indent=2)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="vfstr-master-data-backup.json"'},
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


@router.get(
    "/settings",
    response_model=Dict[str, Any],
    summary="Get system settings and parameters",
    description="Retrieve system configurations across profile, workload policies, constraint weights, webhooks, WhatsApp, exam rules, and theme."
)
async def get_system_settings(
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.get_system_settings()


@router.post(
    "/settings",
    response_model=Dict[str, Any],
    summary="Update system settings and parameters",
    description="Update system parameters including soft constraint weights, outbound webhooks, WhatsApp dispatch thresholds, exam rules, and coordinator profile."
)
async def update_system_settings(
    payload: SystemSettingsPayload,
    service: ConfigureService = Depends(get_configure_service)
):
    return await service.save_system_settings(payload.model_dump(exclude_unset=True))



