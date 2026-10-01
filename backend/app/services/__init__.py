"""
VFSTR ACSE Services Package
Lazy-import pattern: each import is wrapped in try/except so that importing
`backend.app.services` from a pure-solver test (which only has backend/ on
sys.path, not backend/app/) doesn't cascade-fail. At runtime with the full
FastAPI stack all imports succeed normally.
"""

try:
    from app.services.faculty_service import FacultyService
except ImportError:
    FacultyService = None  # type: ignore[assignment,misc]

try:
    from app.services.section_service import SectionService
except ImportError:
    SectionService = None  # type: ignore[assignment,misc]

try:
    from app.services.room_service import RoomService
except ImportError:
    RoomService = None  # type: ignore[assignment,misc]

try:
    from app.services.timetable_service import TimetableService
except ImportError:
    TimetableService = None  # type: ignore[assignment,misc]

try:
    from app.services.solve_service import SolveService
except ImportError:
    SolveService = None  # type: ignore[assignment,misc]

try:
    from app.services.validate_service import ValidateService
except ImportError:
    ValidateService = None  # type: ignore[assignment,misc]

try:
    from app.services.export_service import ExportService
except ImportError:
    ExportService = None  # type: ignore[assignment,misc]

try:
    from app.services.substitute_dispatcher import SubstituteDispatcher
except ImportError:
    SubstituteDispatcher = None  # type: ignore[assignment,misc]

try:
    from app.services.exam_scheduler_agent import ExamSchedulerAgent
except ImportError:
    ExamSchedulerAgent = None  # type: ignore[assignment,misc]

try:
    from app.services.pareto_optimizer import ParetoOptimizer
except ImportError:
    ParetoOptimizer = None  # type: ignore[assignment,misc]

try:
    from app.services.room_telemetry_agent import RoomTelemetryAgent
except ImportError:
    RoomTelemetryAgent = None  # type: ignore[assignment,misc]

try:
    from app.services.calendar_sync_service import CalendarSyncService
except ImportError:
    CalendarSyncService = None  # type: ignore[assignment,misc]

__all__ = [
    "FacultyService",
    "SectionService",
    "RoomService",
    "TimetableService",
    "SolveService",
    "ValidateService",
    "ExportService",
    "SubstituteDispatcher",
    "ExamSchedulerAgent",
    "ParetoOptimizer",
    "RoomTelemetryAgent",
    "CalendarSyncService",
]
