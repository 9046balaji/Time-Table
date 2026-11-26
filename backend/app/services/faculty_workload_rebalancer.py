"""Read-only workload transfer proposals with explicit competency and timing evidence.

This is a deterministic review advisor, not an optimizer or an assignment writer.
No recommendation is emitted unless a recipient has recorded teaching experience
for the exact course/component and passes the fixed-placement checks.
"""
from __future__ import annotations

from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.faculty_shortage_diagnostics import (
    COMPONENT_FIELDS, evaluate_candidate, load_diagnostic_context,
)


def propose_rebalances(context: dict[str, Any]) -> dict[str, Any]:
    profiles = context["profiles"]
    over = sorted((p for p in profiles.values() if p.get("workload_units_comparable")
                   and p["effective_cap"] is not None
                   and p["assigned"]>p["effective_cap"]),
                  key=lambda p:(-(p["assigned"]-p["effective_cap"]),p["id"]))
    recipients = {fid for fid,p in profiles.items() if p.get("workload_units_comparable")
                  and p["surplus"] is not None and p["surplus"]>0}
    simulated = {fid:dict(p) for fid,p in profiles.items()}
    busy = {fid:set(coords) for fid,coords in context["faculty_busy"].items()}
    moves, blocked = [], []
    for donor in over:
        deficit = donor["assigned"]-donor["effective_cap"]
        courses = [(s,m,int(s[needed])) for s in context["sources"]
                   for m,(needed,owner) in COMPONENT_FIELDS.items()
                   if s[owner]==donor["id"] and s[needed]>0]
        for source,modality,slots in sorted(courses,key=lambda item:(item[2],item[0]["id"],item[1])):
            if deficit<=0:
                break
            placements = context["placements"].get((source["id"],modality))
            options, rejections = [], []
            for fid in sorted(recipients):
                if fid==donor["id"] or (source["subject_code"],modality) not in context["competency"].get(fid,set()):
                    continue
                result = evaluate_candidate(simulated[fid],slots,placements,busy.get(fid,set()),
                    context["section_conflicts"].get(source["section_id"],set()))
                if result["status"]=="FEASIBLE_FOR_FIXED_PLACEMENTS":
                    options.append(fid)
                else:
                    rejections.append({"faculty_id":fid,**result})
            if not options:
                blocked.append({"section_subject_id":source["id"],"modality":modality,
                    "reason":"no_verified_recipient_for_fixed_placements",
                    "candidate_checks":rejections})
                continue
            fid = min(options,key=lambda candidate:(simulated[candidate]["assigned"],candidate))
            receiver = simulated[fid]
            moves.append({"from_faculty_id":donor["id"],"to_faculty_id":fid,
                "from_faculty":donor["name"],"to_faculty":receiver["name"],
                "section_subject_id":source["id"],"section":source["section_name"],
                "subject_code":source["subject_code"],"subject_name":source["subject_name"],
                "modality":modality,"slots":slots,"status":"REVIEW_REQUIRED_NOT_APPLIED",
                "competency_basis":"RECORDED_EXACT_COURSE_COMPONENT",
                "reason":"Recipient passes configured-cap, availability, daily and fixed-coordinate conflict checks; academic review remains required."})
            receiver["assigned"]+=slots
            receiver["surplus"]=max(0,receiver["effective_cap"]-receiver["assigned"])
            simulated[donor["id"]]["assigned"] = max(0, simulated[donor["id"]]["assigned"] - slots)
            busy.setdefault(fid,set()).update((p["day"],p["period"]) for p in placements)
            deficit-=slots
    return {"total_faculty":len(profiles),
        "faculty_with_load":sum(p["assigned"]>0 for p in profiles.values()),
        "over_cap_count":len(over),"under_cap_count":len(recipients),
        "unverified_cap_count":sum(p["effective_cap"] is None for p in profiles.values()),
        "workload_unit_unverified_count":sum(not p.get("workload_units_comparable",False)
                                              for p in profiles.values()),
        "capacity_assessment_status":(
            "PARTIAL_APPROVED_UNIT_COMPARABILITY"
            if any(p.get("workload_units_comparable",False) for p in profiles.values())
            else "NOT_EVALUATED_PERIOD_TO_HOUR_CONVERSION_UNAPPROVED"
        ),
        "rebalance_moves_count":len(moves),"recommended_moves":moves,
        "blocked_transfers":blocked,"assessment_status":"READ_ONLY_REVIEW_NOT_ASSIGNMENT",
        "timing_status":context["timing_status"],
        "load_basis":"ACTIVE_SECTION_ROLE_AND_CO_INSTRUCTOR_DEMAND; maximum of mapped load and observed version occupancy",
        "over_cap_details":[{"faculty_id":p["id"],"name":p["name"],
            "effective_cap":p["effective_cap"],"assigned_slots":p["assigned"],
            "excess_periods":p["assigned"]-p["effective_cap"],
            "workload_unit_status":p["workload_unit_status"]} for p in over]}


class FacultyWorkloadRebalancer:
    @classmethod
    async def analyze_and_rebalance(cls,db:AsyncSession,institution_id:int,
                                    version_id:int|None=None)->dict[str,Any]:
        context=await load_diagnostic_context(db,institution_id,version_id)
        return {"institution_id":institution_id,"version_id":version_id,**propose_rebalances(context)}
