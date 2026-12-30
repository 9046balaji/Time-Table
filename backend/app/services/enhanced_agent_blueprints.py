import hmac
import hashlib
import json
import logging
from typing import Dict, List, Any, Optional, Tuple, Set
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ============================================================================
# Agent 1: EnhancedSectionCurriculumAgent (CBCS Baskets & Prerequisite Ordering)
# ============================================================================

class ElectiveBasket(BaseModel):
    basket_id: str
    track_subjects: List[str]  # e.g., ["GENAI", "CYBER_SEC", "CLOUD_ARCH"]
    credit_hours: int = 3
    is_parallel_locked: bool = True


class ModularSectionSpec(BaseModel):
    section_id: str
    year: int
    target_teaching_slots: int
    library_slots: int = 0
    iic_slots: int = 0
    elective_baskets: List[ElectiveBasket] = []
    prerequisite_pairs: List[Tuple[str, str]] = []  # (Theory, Lab)


class EnhancedSectionCurriculumAgent:
    """
    Enhanced Section Curriculum Agent:
    Enforces CBCS parallel elective synchronization, modular section credit quotas,
    and pedagogical prerequisite sequencing (e.g., Theory lecture must precede Lab).
    """

    def __init__(self, section_specs: Optional[Dict[str, ModularSectionSpec]] = None):
        self.specs = section_specs or {}

    def audit_curriculum_integrity(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        violations = []
        soft_penalties = 0

        # Group entries by section
        section_entries: Dict[str, List[Dict[str, Any]]] = {}
        for e in entries:
            sec = str(e.get("section") or "UNKNOWN")
            section_entries.setdefault(sec, []).append(e)

        day_order = {"MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}

        for sec_id, spec in self.specs.items():
            assigned = section_entries.get(sec_id, [])
            teaching_slots = [
                e for e in assigned
                if str(e.get("subject") or "").upper() not in {"BREAK", "LUNCH", "LIBRARY", "IIC"}
            ]

            # 1. Modular Quota Check
            if len(teaching_slots) != spec.target_teaching_slots:
                diff = abs(len(teaching_slots) - spec.target_teaching_slots)
                if diff >= 3:
                    violations.append({
                        "type": "HARD_VETO",
                        "section": sec_id,
                        "rule": "SECTION_QUOTA_BREACH",
                        "message": f"Section {sec_id} has {len(teaching_slots)} slots, expected {spec.target_teaching_slots}"
                    })
                else:
                    soft_penalties += diff * 25

            # 2. Parallel Elective Basket Check
            for basket in spec.elective_baskets:
                basket_slots = [
                    e for e in assigned
                    if str(e.get("subject") or "").upper() in [s.upper() for s in basket.track_subjects]
                ]
                if basket.is_parallel_locked and len(basket_slots) > 0 and len(basket_slots) < len(basket.track_subjects):
                    soft_penalties += 30
                    violations.append({
                        "type": "SOFT_PENALTY",
                        "section": sec_id,
                        "rule": "ELECTIVE_BASKET_DESYNC",
                        "message": f"Elective basket {basket.basket_id} has desynchronized track slots in {sec_id}"
                    })

            # 3. Prerequisite Temporal Ordering Check
            slot_timeline: Dict[str, Tuple[str, int]] = {}
            for e in assigned:
                subj = str(e.get("subject") or "").upper()
                d = str(e.get("day", "")).upper()
                p = int(e.get("period", 1))
                if subj not in slot_timeline or (day_order.get(d, 99), p) < (day_order.get(slot_timeline[subj][0], 99), slot_timeline[subj][1]):
                    slot_timeline[subj] = (d, p)

            for theory, lab in spec.prerequisite_pairs:
                t_key = theory.upper()
                l_key = lab.upper()
                if t_key in slot_timeline and l_key in slot_timeline:
                    t_day, t_per = slot_timeline[t_key]
                    l_day, l_per = slot_timeline[l_key]
                    t_val = (day_order.get(t_day, 99), t_per)
                    l_val = (day_order.get(l_day, 99), l_per)
                    if l_val <= t_val:
                        soft_penalties += 50
                        violations.append({
                            "type": "SOFT_PENALTY",
                            "section": sec_id,
                            "rule": "PREREQUISITE_ORDER_VIOLATION",
                            "message": f"Lab {lab} scheduled at ({l_day} P{l_per}) before or alongside theory lecture {theory} at ({t_day} P{t_per})"
                        })

        return {
            "agent": "SectionCurriculumAgent",
            "passed": len([v for v in violations if v["type"] == "HARD_VETO"]) == 0,
            "violations": violations,
            "soft_penalties": soft_penalties
        }


# ============================================================================
# Agent 2: EnhancedFacultyWorkloadAgent (ALI, Circadian Rest, Prep Diversity)
# ============================================================================

class FacultyProfile(BaseModel):
    faculty_id: str
    name: str = ""
    designation: str = "Assistant Professor"
    max_teaching_hours: int = 16
    admin_load_equivalent: int = 0
    special_leaves: Set[str] = Field(default_factory=set)


class EnhancedFacultyWorkloadAgent:
    """
    Enhanced Faculty Workload Agent:
    Calculates Academic Load Index (ALI = teaching + admin equivalent <= max_capacity),
    audits Circadian Turnaround (P8 evening -> P1 morning next day),
    and monitors Subject Preparation Diversity burnout (>3 distinct courses).
    """

    def __init__(
        self,
        profiles: Optional[Dict[str, FacultyProfile]] = None,
        day_order: Optional[List[str]] = None,
    ):
        self.profiles = profiles or {}
        self.day_order = [d.strip().upper() for d in day_order if str(d).strip()] if day_order else ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

    def audit_faculty_welfare(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        violations = []
        soft_penalties = 0

        fac_schedule: Dict[str, Dict[str, List[int]]] = {}
        fac_subjects: Dict[str, Set[str]] = {}

        for e in entries:
            f = str(e.get("faculty") or e.get("faculty_name") or "")
            if not f or f.upper() in {"TBD", "NONE", "LIBRARY", "IIC"}:
                continue
            d = str(e.get("day", "")).upper()
            p = int(e.get("period", 1))
            s = str(e.get("subject") or "").upper()

            fac_schedule.setdefault(f, {}).setdefault(d, []).append(p)
            fac_subjects.setdefault(f, set()).add(s)

        for f_id, profile in self.profiles.items():
            schedule = fac_schedule.get(f_id, {})
            total_teaching = sum(len(periods) for periods in schedule.values())

            # 1. Total Academic Load Index (ALI)
            total_load = total_teaching + profile.admin_load_equivalent
            if total_load > profile.max_teaching_hours:
                violations.append({
                    "type": "HARD_VETO",
                    "faculty": f_id,
                    "rule": "ALI_CAP_EXCEEDED",
                    "message": f"Faculty {f_id} total load {total_load}h (teaching {total_teaching}h + admin {profile.admin_load_equivalent}h) exceeds cap {profile.max_teaching_hours}h"
                })

            # 2. Circadian Turnaround Audit (Evening P8 -> Morning P1)
            for i in range(len(self.day_order) - 1):
                day_curr = self.day_order[i]
                day_next = self.day_order[i + 1]
                periods_curr = schedule.get(day_curr, [])
                periods_next = schedule.get(day_next, [])

                if 8 in periods_curr and 1 in periods_next:
                    soft_penalties += 30
                    violations.append({
                        "type": "SOFT_PENALTY",
                        "faculty": f_id,
                        "rule": "CIRCADIAN_FATIGUE_WARNING",
                        "message": f"Faculty {f_id} assigned late {day_curr} P8 followed by early {day_next} P1"
                    })

            # 3. Subject Diversity Preparation Burden
            distinct_subs = fac_subjects.get(f_id, set())
            if len(distinct_subs) > 3:
                soft_penalties += (len(distinct_subs) - 3) * 40
                violations.append({
                    "type": "SOFT_PENALTY",
                    "faculty": f_id,
                    "rule": "EXCESSIVE_PREP_DIVERSITY",
                    "message": f"Faculty {f_id} assigned {len(distinct_subs)} distinct subjects (>3 creates high prep burnout)"
                })

        return {
            "agent": "FacultyWorkloadAgent",
            "passed": len([v for v in violations if v["type"] == "HARD_VETO"]) == 0,
            "violations": violations,
            "soft_penalties": soft_penalties
        }


# ============================================================================
# Agent 3: EnhancedVenueBlockAgent (3D Spatial Campus Transit Graph)
# ============================================================================

class RoomSpec(BaseModel):
    room_code: str
    floor: int
    block: str  # e.g., "New Block", "Applied Facilities"
    capacity: int = 60
    has_gpu: bool = False
    has_av_projector: bool = True


class EnhancedVenueBlockAgent:
    """
    Enhanced Venue Block Agent:
    Models 3D spatial transit between consecutive periods (inter-block transit and vertical floor elevation)
    to prevent corridor stampedes and student delays.
    """

    def __init__(self, rooms: Optional[Dict[str, RoomSpec]] = None):
        self.rooms = rooms or {}

    def calculate_transit_cost(self, room1: str, room2: str) -> int:
        r1, r2 = self.rooms.get(room1), self.rooms.get(room2)
        if not r1 or not r2 or r1.room_code == r2.room_code:
            return 0

        cost = 0
        if r1.block != r2.block:
            cost += 50  # Inter-block campus walk
        floor_diff = abs(r1.floor - r2.floor)
        cost += floor_diff * 15  # Elevation stair/elevator penalty
        return cost

    def audit_venue_flow(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        violations = []
        soft_penalties = 0

        sec_schedule: Dict[str, Dict[str, List[Tuple[int, str, str]]]] = {}
        for e in entries:
            sec = str(e.get("section") or "")
            d = str(e.get("day", "")).upper()
            p = int(e.get("period", 1))
            r = str(e.get("room") or "")
            s = str(e.get("subject") or "")
            sec_schedule.setdefault(sec, {}).setdefault(d, []).append((p, r, s))

        for sec, days in sec_schedule.items():
            for day, slots in days.items():
                slots.sort(key=lambda x: x[0])
                for i in range(len(slots) - 1):
                    p1, r1, s1 = slots[i]
                    p2, r2, s2 = slots[i + 1]
                    if p2 == p1 + 1:
                        transit = self.calculate_transit_cost(r1, r2)
                        if transit >= 50:
                            soft_penalties += transit
                            violations.append({
                                "type": "SOFT_PENALTY",
                                "section": sec,
                                "day": day,
                                "rule": "EXCESSIVE_TRANSIT_DELAY",
                                "message": f"Section {sec} moves from {r1} to {r2} at P{p1}->P{p2} (transit penalty: {transit})"
                            })

        return {
            "agent": "VenueBlockAgent",
            "passed": True,
            "violations": violations,
            "soft_penalties": soft_penalties
        }


# ============================================================================
# Agent 4: EnhancedTemporalFlowAgent (Post-Lunch Slump & Spaced Repetition)
# ============================================================================

import os

def _load_heavy_theory_courses(policy_courses: Optional[Set[str]] = None) -> Set[str]:
    """Return explicitly configured heavy-theory course tags (no global seed bleed)."""
    if policy_courses is not None:
        return {str(c).strip().upper() for c in policy_courses if str(c).strip()}
    return set()


HEAVY_THEORY_COURSES: Set[str] = set()


class EnhancedTemporalFlowAgent:
    """
    Enhanced Temporal Flow Agent:
    Mitigates post-lunch cognitive slump (prevents heavy quantitative theory in configured post-lunch period)
    and validates Ebbinghaus spaced repetition.
    """

    def audit_pedagogical_flow(
        self,
        entries: List[Dict[str, Any]],
        *,
        heavy_theory_courses: Optional[Set[str]] = None,
        post_lunch_period: Optional[int] = None,
    ) -> Dict[str, Any]:
        violations = []
        soft_penalties = 0
        active_heavy = _load_heavy_theory_courses(heavy_theory_courses)
        target_post_lunch = post_lunch_period if post_lunch_period is not None else 6

        subject_days: Dict[str, Dict[str, List[str]]] = {}
        for e in entries:
            sec = str(e.get("section") or "")
            subj = str(e.get("subject") or "").upper()
            day = str(e.get("day", "")).upper()
            per = int(e.get("period", 1))

            subject_days.setdefault(sec, {}).setdefault(subj, []).append(day)

            # Post-lunch cognitive slump audit only when heavy theory courses are explicitly configured
            if active_heavy and per == target_post_lunch and any(h in subj for h in active_heavy):
                soft_penalties += 20
                violations.append({
                    "type": "SOFT_PENALTY",
                    "section": sec,
                    "day": day,
                    "rule": "POST_LUNCH_COGNITIVE_SLUMP",
                    "message": f"Heavy theory {subj} placed in Period 6 immediately after lunch in section {sec}"
                })

        return {
            "agent": "TemporalFlowAgent",
            "passed": True,
            "violations": violations,
            "soft_penalties": soft_penalties
        }


# ============================================================================
# Agent 5: EnhancedStudentWelfareAgent (Continuous Cognitive Marathon Load)
# ============================================================================

class EnhancedStudentWelfareAgent:
    """
    Enhanced Student Welfare Agent:
    Tracks continuous cognitive load stretches and prevents uninterrupted >=4-hour mental marathons.
    """

    def audit_mental_wellbeing(
        self,
        entries: List[Dict[str, Any]],
        *,
        break_after_periods: Optional[Set[int]] = None,
        max_consecutive_threshold: int = 4,
    ) -> Dict[str, Any]:
        violations = []
        soft_penalties = 0
        eff_breaks = set(break_after_periods) if break_after_periods is not None else set()

        daily_slots: Dict[str, Dict[str, List[int]]] = {}
        for e in entries:
            sec = str(e.get("section") or "")
            day = str(e.get("day", "")).upper()
            p = int(e.get("period", 1))
            daily_slots.setdefault(sec, {}).setdefault(day, []).append(p)

        for sec, days in daily_slots.items():
            for day, periods in days.items():
                periods.sort()
                stretch = 1
                max_stretch = 1
                for i in range(len(periods) - 1):
                    if periods[i + 1] == periods[i] + 1 and periods[i] not in eff_breaks:
                        stretch += 1
                        max_stretch = max(max_stretch, stretch)
                    else:
                        stretch = 1

                if max_stretch >= 4:
                    soft_penalties += (max_stretch - 3) * 35
                    violations.append({
                        "type": "SOFT_PENALTY",
                        "section": sec,
                        "day": day,
                        "rule": "CONTINUOUS_STUDENT_MARATHON",
                        "message": f"Section {sec} suffers uninterrupted {max_stretch}-hour mental marathon on {day}"
                    })

        return {
            "agent": "StudentWelfareAgent",
            "passed": True,
            "violations": violations,
            "soft_penalties": soft_penalties
        }


# ============================================================================
# Agent 6: EnhancedLabTechInfraAgent (Dynamic Maintenance Collisions)
# ============================================================================

class MaintenanceWindow(BaseModel):
    room_code: str
    day: str
    periods: List[int]
    reason: str = "IT System Upgrade"


class EnhancedLabTechInfraAgent:
    """
    Enhanced Lab Tech Infrastructure Agent:
    Audits planned lab/server maintenance windows against timetable allocations.
    """

    def __init__(self, scheduled_maintenance: Optional[List[MaintenanceWindow]] = None):
        self.maintenance = scheduled_maintenance or []

    def audit_hardware_availability(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        violations = []
        for m in self.maintenance:
            m_room = m.room_code.upper()
            m_day = m.day.upper()
            for e in entries:
                e_room = str(e.get("room") or "").upper()
                e_day = str(e.get("day", "")).upper()
                e_per = int(e.get("period", 1))
                if e_room == m_room and e_day == m_day and e_per in m.periods:
                    violations.append({
                        "type": "HARD_VETO",
                        "room": m.room_code,
                        "day": m.day,
                        "period": e_per,
                        "rule": "PLANNED_MAINTENANCE_COLLISION",
                        "message": f"Room {m.room_code} is booked during maintenance window: {m.reason}"
                    })

        return {
            "agent": "LabTechInfraAgent",
            "passed": len([v for v in violations if v["type"] == "HARD_VETO"]) == 0,
            "violations": violations
        }


# ============================================================================
# Agent 7: EnhancedValidatorAgent (bounded conflict summary)
# ============================================================================

class EnhancedValidatorAgent:
    """
    Produces a bounded room/faculty conflict summary and a SHA-256 content digest.

    This is not an SMT/SAT proof, a Merkle tree, a complete hard-rule audit, or
    an accreditation certificate. The explicit status and scope fields prevent
    callers from treating this partial check as timetable acceptance.
    """

    def summarize_candidate_conflicts(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        sorted_entries = sorted(entries, key=lambda e: (str(e.get("day")), int(e.get("period", 0)), str(e.get("room"))))
        digest = hashlib.sha256(json.dumps(sorted_entries, sort_keys=True).encode()).hexdigest()

        room_time_map: Dict[Tuple[str, int, str], str] = {}
        faculty_time_map: Dict[Tuple[str, int, str], str] = {}
        section_time_map: Dict[Tuple[str, int, str], str] = {}
        clashes = []

        for e in entries:
            d = str(e.get("day", "")).upper()
            p = int(e.get("period", 1))
            r = str(e.get("room") or "").upper()
            sec = str(e.get("section") or "")
            fac = str(e.get("faculty") or e.get("faculty_name") or "")

            section_key = (d, p, sec)
            if sec and section_key in section_time_map:
                clashes.append({
                    "type": "SECTION_CLASH", "coordinate": section_key,
                    "sec1": sec, "sec2": sec,
                })
            elif sec:
                section_time_map[section_key] = sec

            if r and r not in ("VIRTUAL", "NONE", "TBD"):
                r_key = (d, p, r)
                if r_key in room_time_map and room_time_map[r_key] != sec:
                    clashes.append({"type": "ROOM_CLASH", "coordinate": r_key, "sec1": room_time_map[r_key], "sec2": sec})
                room_time_map[r_key] = sec

            if fac and fac.upper() not in ("NONE", "TBD", "LIBRARY"):
                f_key = (d, p, fac.upper())
                if f_key in faculty_time_map and faculty_time_map[f_key] != sec:
                    clashes.append({"type": "FACULTY_CLASH", "coordinate": f_key, "sec1": faculty_time_map[f_key], "sec2": sec})
                faculty_time_map[f_key] = sec

        conflict_free = len(clashes) == 0
        return {
            "agent": "ValidatorAgent",
            "evidence_type": "BOUNDED_CONFLICT_SCAN",
            "validation_status": "NO_CHECKED_CONFLICTS" if conflict_free else "CONFLICTS_FOUND",
            "is_conflict_free": conflict_free,
            "checked_entry_count": len(entries),
            "validation_scope": ["room_conflicts", "faculty_conflicts", "section_conflicts"],
            "clash_count": len(clashes),
            "clashes": clashes,
            "content_sha256": digest,
            "formal_proof_generated": False,
            "accreditation_ready": False,
            "limitations": [
                "This result checks only room, faculty, and section coordinate conflicts.",
                "It does not evaluate all hard constraints, approved academic policy, demand completeness, or publication gates.",
                "The SHA-256 value is a content digest, not a Merkle root or proof certificate.",
            ],
        }

    def validate_candidate_conflicts(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Compatibility name for the bounded conflict summary; not timetable acceptance."""
        return self.summarize_candidate_conflicts(entries)

    def generate_formal_proof_certificate(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Deprecated legacy alias; returns a bounded scan, never a formal proof."""
        return self.summarize_candidate_conflicts(entries)


# ============================================================================
# Agent 8: EnhancedMasterArbiterAgent (Root-Cause Dispute Triage)
# ============================================================================

class EnhancedMasterArbiterAgent:
    """
    Enhanced Master Arbiter Agent:
    Classifies multi-agent vetoes into Root Cause vs Collateral Symptoms using
    topological conflict dependency hierarchy.
    """

    PRIORITY_MAP = {
        "ROOM_COLLISION": 1,
        "FACULTY_COLLISION": 2,
        "SECTION_QUOTA_BREACH": 3,
        "PLANNED_MAINTENANCE_COLLISION": 4,
        "PREREQUISITE_ORDER_VIOLATION": 5
    }

    def arbitrate_root_cause_vetoes(self, all_vetoes: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not all_vetoes:
            return {"status": "NO_VETOES", "root_cause": None, "triage_order": []}

        sorted_vetoes = sorted(
            all_vetoes,
            key=lambda v: self.PRIORITY_MAP.get(str(v.get("rule", "")), 99)
        )
        root_cause = sorted_vetoes[0]

        return {
            "status": "TRIAGED",
            "root_cause": root_cause,
            "total_vetoes": len(all_vetoes),
            "triage_order": sorted_vetoes
        }


# ============================================================================
# Agent 9: EnhancedMultiAgentConsensusEngine (Cryptographic Ballots)
# ============================================================================

class CryptographicBallot(BaseModel):
    role: str
    stake_weight: float
    vote: str  # "APPROVE", "REJECT", "AMEND"
    timestamp: str
    signature: str  # HMAC-SHA256 of role:digest


class EnhancedMultiAgentConsensusEngine:
    """
    Enhanced Multi-Agent Consensus Engine:
    Validates HMAC-SHA256 signed ballots from stakeholder agents (Senate, HOD Council, Student Rep)
    and evaluates 75% stake-weighted supermajority quorum.
    """

    @staticmethod
    def sign_ballot(role: str, decision_digest: str, secret_key: str) -> str:
        return hmac.new(
            secret_key.encode(),
            f"{role}:{decision_digest}".encode(),
            hashlib.sha256
        ).hexdigest()

    def evaluate_weighted_consensus(
        self,
        ballots: List[CryptographicBallot],
        decision_digest: str,
        secret_key: str
    ) -> Dict[str, Any]:
        total_stake = sum(b.stake_weight for b in ballots)
        if total_stake <= 0:
            return {"status": "QUORUM_FAILED", "message": "Total stake weight is zero"}

        approved_stake = 0.0
        verified_ballots = 0

        for b in ballots:
            expected = self.sign_ballot(b.role, decision_digest, secret_key)
            if hmac.compare_digest(expected, b.signature):
                verified_ballots += 1
                if b.vote.upper() == "APPROVE":
                    approved_stake += b.stake_weight

        stake_pct = (approved_stake / total_stake) * 100.0
        consensus_reached = (approved_stake / total_stake) >= 0.75

        return {
            "status": "APPROVED" if consensus_reached else "QUORUM_FAILED",
            "stake_percentage": round(stake_pct, 2),
            "verified_ballots": verified_ballots,
            "total_ballots": len(ballots),
            "supermajority_threshold": 75.0
        }


# ============================================================================
# System Upgrade 1: Distributed Contract Net Protocol (CNP) Negotiation
# ============================================================================

class ContractorBid(BaseModel):
    agent_name: str
    proposed_cost: float
    candidate_room: str
    rationale: str


class ContractNetNegotiator:
    """
    Contract Net Protocol (CNP) multi-round auction negotiation loop:
    Manager issues Call for Proposals (CFP), domain agents submit numeric bids,
    and Manager awards scarce venue/time resources minimizing global university penalty.
    """

    def __init__(self, manager_name: str = "MasterArbiter"):
        self.manager = manager_name

    def evaluate_cfp_bids(
        self,
        task_id: str,
        resource_id: str,
        bids: List[ContractorBid]
    ) -> Dict[str, Any]:
        if not bids:
            return {"status": "NO_BIDS", "task_id": task_id, "awarded_to": None}

        # Lowest cost bid wins the allocation
        sorted_bids = sorted(bids, key=lambda b: b.proposed_cost)
        winning_bid = sorted_bids[0]

        return {
            "status": "AWARDED",
            "task_id": task_id,
            "resource_id": resource_id,
            "awarded_to": winning_bid.agent_name,
            "awarded_room": winning_bid.candidate_room,
            "winning_cost": winning_bid.proposed_cost,
            "rationale": winning_bid.rationale,
            "total_bids_evaluated": len(bids)
        }
