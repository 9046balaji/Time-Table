from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.timetable_service import TimetableService
from backend.solver.conflict_checker import ConflictChecker

_VALIDATION_DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


class ValidateService:
    @staticmethod
    async def validate_timetable(db: Optional[AsyncSession], version_id: Optional[int] = None) -> Dict[str, Any]:
        """Validate timetable version dynamically using ConflictChecker against database entries.

        hard_violations = total_hard_violations + room_type_clashes
        """
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_res.get("entries", [])
        resolved_version_id = tt_res.get("version_id", version_id)
        resolved_version_label = tt_res.get("version_label", f"V{resolved_version_id}")

        if entries:
            checker = ConflictChecker()
            context = {}
            if tt_res.get("rooms_deferred") is not None:
                context["rooms_deferred"] = bool(tt_res.get("rooms_deferred"))
            if tt_res.get("combined_groups"):
                context["verified_solver_combined_groups"] = tt_res.get("combined_groups")
            report = checker.detect(entries, check_extended_rules=True, context=context or None)
            hard_v = (
                (getattr(report, "total_hard_violations", 0) or 0)
                + (getattr(report, "room_type_clashes", 0) or 0)
            )
            soft_v = getattr(report, "soft_violations", 0) or 0

            details_list = [
                {
                    "clash_type": d.clash_type,
                    "day": d.day,
                    "period": d.period,
                    "room": d.key if d.clash_type == "ROOM" else "",
                    "section_a": d.section_a,
                    "subject_a": d.subject_a,
                    "section_b": d.section_b,
                    "subject_b": d.subject_b,
                    "message": d.message,
                }
                for d in report.details
                if d.clash_type in ("ROOM", "FACULTY") and d.is_violation
            ]

            clash_dist = {
                day: {
                    "day": day,
                    "roomClashes": 0,
                    "facultyClashes": 0,
                    "sectionClashes": 0,
                    "total": 0,
                }
                for day in _VALIDATION_DAYS
            }
            for c in getattr(report, "details", []):
                if hasattr(c, "is_violation") and not c.is_violation:
                    continue
                c_day = str(getattr(c, "day", "")).upper()[:3]
                if c_day in clash_dist:
                    c_type = str(getattr(c, "clash_type", "")).upper()
                    if "ROOM" in c_type:
                        clash_dist[c_day]["roomClashes"] += 1
                        clash_dist[c_day]["total"] += 1
                    elif "FACULTY" in c_type:
                        clash_dist[c_day]["facultyClashes"] += 1
                        clash_dist[c_day]["total"] += 1
                    elif "STUDENT" in c_type or "SECTION" in c_type:
                        clash_dist[c_day]["sectionClashes"] += 1
                        clash_dist[c_day]["total"] += 1

            return {
                "version_id": resolved_version_id,
                "version_label": resolved_version_label,
                "hard_violations": hard_v,
                "soft_violations": soft_v,
                "room_clashes": report.physical_room_clashes,
                "faculty_clashes": report.faculty_clashes,
                "status": "VALID" if hard_v == 0 else "NEEDS_FIX",
                "clash_distribution": list(clash_dist.values()),
                "details": details_list,
            }

        # No DB entries found for this version: return real zero-state report
        empty_clash_dist = [
            {
                "day": d,
                "roomClashes": 0,
                "facultyClashes": 0,
                "sectionClashes": 0,
                "total": 0,
            }
            for d in _VALIDATION_DAYS
        ]
        return {
            "version_id": resolved_version_id,
            "version_label": resolved_version_label,
            "hard_violations": 0,
            "soft_violations": 0,
            "room_clashes": 0,
            "faculty_clashes": 0,
            "status": "EMPTY",
            "clash_distribution": empty_clash_dist,
            "details": [],
        }

