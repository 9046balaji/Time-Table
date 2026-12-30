"""
VFSTR ACSE Models Package
Lazy-import pattern: each import is wrapped in try/except so that importing
`backend.app.models` in pure-solver or pure-parser tests doesn't cascade-fail
through SQLAlchemy metadata initialisation. At full FastAPI runtime all imports
succeed normally.
"""
try:
    from app.models.base import BaseModel
except ImportError:
    BaseModel = None  # type: ignore[assignment,misc]

try:
    from app.models.institution import Institution
    from app.models.user import User
    from app.models.campus import (
        AcademicRegulation,
        Building,
        CalendarShift,
        Campus,
        Program,
        RoomProfile,
        SectionProfile,
        SubjectProfile,
    )
    from app.models.institution_config import (
        InstitutionPeriodConfig, InstitutionConstraintConfig,
        InstitutionalMandatorySession, ElectiveBasket,
        ElectiveBasketSubject, SectionBatch
    )
    from app.models.department import Department
    from app.models.academic_year import AcademicYear
    from app.models.academic_policy import AcademicPolicyVersion, AcademicPolicyEvent
    from app.models.branch import Branch
    from app.models.section import Section
    from app.models.faculty import Faculty
    from app.models.export_profile import ExportProfile, ExportProfileSection
    from app.models.faculty_subject_competency import FacultySubjectCompetency
    from app.models.self_service import SelfServiceSubmission, ResourceManagerAssignment
    from app.models.subject import Subject
    from app.models.section_subject import SectionSubject
    from app.models.room import Room
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion, TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.models.multi_faculty_assignment import MultiFacultyAssignment
    from app.models.timetable_backup import TimetableVersionBackup, TimetableEntryBackup
    from app.models.solver_run import SolverRun
    from app.models.solve_job import SolveJob, SolveJobEvent
    from app.models.solver_execution import SolverExecution
    from app.models.what_if_scenario import WhatIfScenarioEvidence
    from app.models.clash_report import ClashReport
    from app.models.analytics_audit_run import AnalyticsAuditRun
    from app.models.analytics_report_schedule import AnalyticsReportSchedule, AnalyticsReportDelivery
    from app.models.audit_log import AuditLog
    from app.models.constraint_definition import ConstraintDefinition
    from app.models.agent import AgentSession, AgentEvent, AgentAction, AgentDecision, ApprovalRequest, AgentRun
    from app.models.agent_workflow import AgentWorkflowCheckpoint, AgentWorkflowCandidateSnapshot, AgentWorkflowEvent
    from app.models.notification import NotificationDispatch, NotificationRecipient, VenueStaffAssignment, TimetableChangeSet
    from app.models.calendar_exception import CalendarPublicationApproval, CalendarEventSeries, CalendarOccurrenceMutation, CalendarExceptionOutbox
    from app.models.substitute_offer import SubstituteOffer, SubstituteOfferOutbox
    from app.models.combined_cohort import CombinedCohort
    from app.models.block_transit_cost import BlockTransitCost
    from app.models.institutional_slot_lock import InstitutionalSlotLock
    from app.models.system_setting import SystemSetting
    from app.models.system_setting_revision import SystemSettingRevision
    from app.models.institution_source_revision import InstitutionSourceRevision
    from app.models.college_workbook_import import (
        CollegeWorkbookImportBatch,
        CollegeWorkbookImportRecord,
        CollegeSourceObservedDemand,
        CollegeSourceComponentDemand,
    )
except ImportError:
    Institution = User = None  # type: ignore[assignment,misc]
    Campus = Building = Program = AcademicRegulation = CalendarShift = None  # type: ignore[assignment,misc]
    RoomProfile = SectionProfile = SubjectProfile = None  # type: ignore[assignment,misc]
    InstitutionPeriodConfig = InstitutionConstraintConfig = InstitutionalMandatorySession = None  # type: ignore[assignment,misc]
    ElectiveBasket = ElectiveBasketSubject = SectionBatch = None  # type: ignore[assignment,misc]
    Department = AcademicYear = Branch = Section = Faculty = FacultySubjectCompetency = None  # type: ignore[assignment,misc]
    ExportProfile = ExportProfileSection = None  # type: ignore[assignment,misc]
    SelfServiceSubmission = ResourceManagerAssignment = None  # type: ignore[assignment,misc]
    Subject = SectionSubject = Room = TimeSlot = None  # type: ignore[assignment,misc]
    TimetableVersion = TimetableEntry = TimetableEntryFaculty = MultiFacultyAssignment = None  # type: ignore[assignment,misc]
    TimetableVersionBackup = TimetableEntryBackup = None  # type: ignore[assignment,misc]
    SolverRun = SolveJob = SolveJobEvent = ClashReport = AnalyticsAuditRun = AuditLog = ConstraintDefinition = None  # type: ignore[assignment,misc]
    WhatIfScenarioEvidence = None  # type: ignore[assignment,misc]
    AnalyticsReportSchedule = AnalyticsReportDelivery = None  # type: ignore[assignment,misc]
    AgentSession = AgentEvent = AgentAction = AgentDecision = None  # type: ignore[assignment,misc]
    ApprovalRequest = AgentRun = None  # type: ignore[assignment,misc]
    AgentWorkflowCheckpoint = AgentWorkflowCandidateSnapshot = AgentWorkflowEvent = None  # type: ignore[assignment,misc]
    NotificationDispatch = NotificationRecipient = VenueStaffAssignment = TimetableChangeSet = None  # type: ignore[assignment,misc]
    CalendarPublicationApproval = CalendarEventSeries = CalendarOccurrenceMutation = CalendarExceptionOutbox = None  # type: ignore[assignment,misc]
    SubstituteOffer = SubstituteOfferOutbox = None  # type: ignore[assignment,misc]
    CombinedCohort = BlockTransitCost = InstitutionalSlotLock = SystemSetting = None  # type: ignore[assignment,misc]
    SystemSettingRevision = None  # type: ignore[assignment,misc]
    InstitutionSourceRevision = None  # type: ignore[assignment,misc]
    CollegeWorkbookImportBatch = CollegeWorkbookImportRecord = None  # type: ignore[assignment,misc]
    CollegeSourceObservedDemand = CollegeSourceComponentDemand = None  # type: ignore[assignment,misc]

__all__ = [
    "BaseModel",
    "Institution",
    "User",
    "InstitutionPeriodConfig",
    "InstitutionConstraintConfig",
    "InstitutionalMandatorySession",
    "ElectiveBasket",
    "ElectiveBasketSubject",
    "SectionBatch",
    "Department",
    "AcademicYear",
    "AcademicPolicyVersion",
    "AcademicPolicyEvent",
    "Branch",
    "Section",
    "Faculty",
    "ExportProfile",
    "ExportProfileSection",
    "FacultySubjectCompetency",
    "SelfServiceSubmission",
    "ResourceManagerAssignment",
    "Subject",
    "SectionSubject",
    "Room",
    "TimeSlot",
    "TimetableVersion",
    "TimetableEntry",
    "TimetableEntryFaculty",
    "MultiFacultyAssignment",
    "TimetableVersionBackup",
    "TimetableEntryBackup",
    "SolverRun",
    "SolveJob",
    "SolveJobEvent",
    "WhatIfScenarioEvidence",
    "ClashReport",
    "AnalyticsAuditRun",
    "AnalyticsReportSchedule",
    "AnalyticsReportDelivery",
    "AuditLog",
    "ConstraintDefinition",
    "AgentSession",
    "AgentEvent",
    "AgentAction",
    "AgentDecision",
    "ApprovalRequest",
    "AgentRun",
    "AgentWorkflowCheckpoint",
    "AgentWorkflowCandidateSnapshot",
    "AgentWorkflowEvent",
    "NotificationDispatch",
    "NotificationRecipient",
    "VenueStaffAssignment",
    "TimetableChangeSet",
    "CalendarPublicationApproval",
    "CalendarEventSeries",
    "CalendarOccurrenceMutation",
    "CalendarExceptionOutbox",
    "SubstituteOffer",
    "SubstituteOfferOutbox",
    "CombinedCohort",
    "BlockTransitCost",
    "InstitutionalSlotLock",
    "SystemSetting",
    "SystemSettingRevision",
    "InstitutionSourceRevision",
    "CollegeWorkbookImportBatch",
    "CollegeWorkbookImportRecord",
    "CollegeSourceObservedDemand",
    "CollegeSourceComponentDemand",
]
