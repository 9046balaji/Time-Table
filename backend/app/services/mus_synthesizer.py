import logging
from typing import Dict, List, Any, Optional, Set
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ConflictExplanation(BaseModel):
    conflict_type: str
    severity: str = "CRITICAL"
    primary_entity: str
    conflicting_entity: Optional[str] = None
    time_coordinate: Dict[str, Any] = Field(default_factory=dict)
    violated_rule: str
    human_explanation: str
    actionable_remedies: List[str] = Field(default_factory=list)


class MUSSynthesizer:
    """
    Natural Language Minimal Unsatisfiable Core (MUS) & Infeasibility Synthesizer.
    
    Transforms raw CP-SAT assumption conflict cores and conflict-checker clash sets
    into human-actionable, academic explanations with structured prescriptive remedies.
    """

    RULE_DESCRIPTIONS = {
        "HC-01": "Room Exclusivity: Multiple sections cannot occupy the same physical room simultaneously.",
        "HC-02": "Faculty Exclusivity: An instructor cannot teach two classes at the same time.",
        "HC-03": "Section Exclusivity: A student cohort cannot attend two sessions concurrently.",
        "HC-05": "Room Capacity: Student section enrollment exceeds physical room seating capacity.",
        "HC-06": "Venue Type: Laboratory courses must be assigned to approved lab rooms.",
        "HC-07": "Institutional Breaks: Classes cannot be scheduled during 09:55 Tea Break or 12:40 Lunch Break.",
        "HC-08": "Lab Consecutiveness & Lunch Guard: 3-hour labs cannot cross the lunch break (12:40-13:40).",
        "HC-09": "Minors & Honors Protection: Locked to Wednesday & Thursday Periods 7-8.",
        "HC-10": "4th Year SL/EL Protection: 4th year self-learning locked to Periods 1-2.",
        "HC-11": "Leadership Morning Exclusion: Deans, HoDs, and Senior Professors cannot teach in P1-P2.",
        "HC-12": "Section Weekly Quota: Target weekly hours breached (Yr 2: 36h, Yr 3: 45h, Yr 4: 39h).",
        "HC-15": "Wednesday Counselling Lock: Wednesday Period 5 locked for Student Mentoring.",
    }

    @classmethod
    def synthesize_conflict_explanation(
        cls,
        clash: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None
    ) -> ConflictExplanation:
        """
        Synthesizes a single clash event into a comprehensive ConflictExplanation.
        """
        clash_type = str(clash.get("type") or clash.get("conflict_type") or "UNKNOWN").upper()
        day = clash.get("day") or (clash.get("coordinate", [None])[0] if isinstance(clash.get("coordinate"), (list, tuple)) else "UNKNOWN")
        period = clash.get("period") or (clash.get("coordinate", [None, None])[1] if isinstance(clash.get("coordinate"), (list, tuple)) else 0)
        time_coord = {"day": str(day).upper(), "period": int(period) if period else 0}

        remedies = []
        rule = "HC-01"
        human_text = ""

        if "ROOM" in clash_type:
            rule = "HC-01"
            room = clash.get("room") or (clash.get("coordinate", [None, None, None])[2] if isinstance(clash.get("coordinate"), (list, tuple)) else "Unknown Room")
            sec1 = clash.get("sec1") or clash.get("section1") or "Section A"
            sec2 = clash.get("sec2") or clash.get("section2") or "Section B"
            human_text = (
                f"Room Overlap in {room}: Both {sec1} and {sec2} are scheduled simultaneously on {time_coord['day']} "
                f"Period {time_coord['period']}. A physical classroom cannot be double-booked."
            )
            remedies = [
                f"Relocate {sec2} to an alternative vacant classroom on {time_coord['day']} Period {time_coord['period']}.",
                f"Reschedule {sec2} to an open period on {time_coord['day']} where {room} is free.",
                f"Verify if {sec1} and {sec2} are a declared combined cohort sharing this lecture."
            ]
            return ConflictExplanation(
                conflict_type="ROOM_COLLISION",
                severity="CRITICAL",
                primary_entity=f"Room {room}",
                conflicting_entity=f"{sec1} vs {sec2}",
                time_coordinate=time_coord,
                violated_rule=f"HC-01 ({cls.RULE_DESCRIPTIONS.get('HC-01')})",
                human_explanation=human_text,
                actionable_remedies=remedies
            )

        elif "FACULTY" in clash_type:
            rule = "HC-02"
            fac = clash.get("faculty") or (clash.get("coordinate", [None, None, None])[2] if isinstance(clash.get("coordinate"), (list, tuple)) else "Unknown Faculty")
            sec1 = clash.get("sec1") or clash.get("section1") or "Section A"
            sec2 = clash.get("sec2") or clash.get("section2") or "Section B"
            human_text = (
                f"Faculty Double-Booking: Instructor {fac} is simultaneously assigned to {sec1} and {sec2} "
                f"on {time_coord['day']} Period {time_coord['period']}."
            )
            remedies = [
                f"Dispatch a qualified substitute faculty from the department competency pool for {sec2}.",
                f"Move {sec2}'s lecture with {fac} to an alternative day/period where {fac} is free.",
                f"Swap teaching periods between {sec1} and another cohort taught by a different faculty member."
            ]
            return ConflictExplanation(
                conflict_type="FACULTY_COLLISION",
                severity="CRITICAL",
                primary_entity=f"Faculty {fac}",
                conflicting_entity=f"{sec1} vs {sec2}",
                time_coordinate=time_coord,
                violated_rule=f"HC-02 ({cls.RULE_DESCRIPTIONS.get('HC-02')})",
                human_explanation=human_text,
                actionable_remedies=remedies
            )

        elif "CAPACITY" in clash_type or "OVERCROWD" in clash_type:
            rule = "HC-05"
            room = clash.get("room", "Unknown Room")
            capacity = clash.get("capacity", 0)
            enrollment = clash.get("enrollment", 0)
            sec = clash.get("section", "Target Section")
            human_text = (
                f"Room Capacity Exceeded: Section {sec} with enrollment {enrollment} exceeds seating capacity "
                f"of {room} (capacity: {capacity}) on {time_coord['day']} Period {time_coord['period']}."
            )
            remedies = [
                f"Reallocate {sec} to a larger lecture hall (e.g., NB601, NB602, or NB604).",
                f"Split {sec} into two lab/tutorial batches if this is a practical course."
            ]
            return ConflictExplanation(
                conflict_type="CAPACITY_BREACH",
                severity="HIGH",
                primary_entity=f"Section {sec} ({enrollment} students)",
                conflicting_entity=f"Room {room} (Capacity: {capacity})",
                time_coordinate=time_coord,
                violated_rule=f"HC-05 ({cls.RULE_DESCRIPTIONS.get('HC-05')})",
                human_explanation=human_text,
                actionable_remedies=remedies
            )

        elif "LUNCH" in clash_type or "LAB_SPLIT" in clash_type or "HC-08" in clash_type:
            rule = "HC-08"
            sec = clash.get("section", "Target Section")
            human_text = (
                f"Lab Lunch Break Violation: A 3-hour laboratory session for {sec} was scheduled starting at "
                f"Period {time_coord['period']}, which illegally intersects the 12:40-13:40 institutional lunch break."
            )
            remedies = [
                "Shift the 3-hour lab start period strictly to Period 3 (10:10-12:40) or Period 6 (1:40-4:05).",
                "Do not start 3-hour labs at Period 4 or Period 5."
            ]
            return ConflictExplanation(
                conflict_type="LAB_LUNCH_GUARD_VIOLATION",
                severity="CRITICAL",
                primary_entity=f"Section {sec}",
                time_coordinate=time_coord,
                violated_rule=f"HC-08 ({cls.RULE_DESCRIPTIONS.get('HC-08')})",
                human_explanation=human_text,
                actionable_remedies=remedies
            )

        # Default fallback
        human_text = f"Constraint Violation: Clash detected for {clash_type} at {time_coord['day']} P{time_coord['period']}."
        return ConflictExplanation(
            conflict_type=clash_type,
            severity="MEDIUM",
            primary_entity=str(clash.get("entity") or "Unknown Entity"),
            time_coordinate=time_coord,
            violated_rule="INSTITUTIONAL_CONSTRAINT",
            human_explanation=human_text,
            actionable_remedies=["Consult MasterArbiterAgent for local re-solve."]
        )

    @classmethod
    def synthesize_mus_report(
        cls,
        clashes: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Synthesizes a list of clashes into a unified academic report.
        """
        explanations = [cls.synthesize_conflict_explanation(c, context) for c in clashes]
        
        # Categorize by severity
        critical = [e for e in explanations if e.severity == "CRITICAL"]
        high = [e for e in explanations if e.severity == "HIGH"]
        medium = [e for e in explanations if e.severity == "MEDIUM"]

        summary = (
            f"Detected {len(explanations)} total constraint conflict(s) "
            f"({len(critical)} Critical, {len(high)} High, {len(medium)} Medium). "
            f"{'Immediate human intervention or solver repair required.' if critical else 'Minor reallocations recommended.'}"
        )

        return {
            "status": "UNSAT_CORE_DIAGNOSED" if explanations else "SAT_CLEAN",
            "summary": summary,
            "total_conflicts": len(explanations),
            "critical_count": len(critical),
            "explanations": [e.model_dump() for e in explanations],
            "recommended_actions": list(dict.fromkeys(
                r for e in explanations for r in e.actionable_remedies
            ))
        }
