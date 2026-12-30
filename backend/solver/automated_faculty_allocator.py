"""
backend/solver/automated_faculty_allocator.py
Automated Multi-Section Faculty Allocation Engine for VFSTR Timetable Scheduler.

Implements Stage 1 of the automated timetabling pipeline:
Given:
  1. Student Sections (e.g., IV AIML-A through IV AIML-E)
  2. Curriculum Demands per section (Subjects, Modalities: L, T, P, Weekly Hours)
  3. Department Faculty Pool (Competencies, Cadres, AICTE Weekly Caps, Leadership status)

Solves an integer programming / CP-SAT optimization model to:
  • Automatically assign qualified primary faculty to every section-subject (ZERO hardcoding)
  • Automatically assign qualified lab co-faculty for multi-hour practicals
  • Strictly enforce AICTE cadre workload caps (Prof: 12h, Assoc: 14h, Asst: 16h, HoD: 10h, Contract: 18h)
  • Prevent faculty overloading and minimize inter-faculty workload variance
  • Maximize subject competency and section continuity (same teacher across lecture + tutorial)
  • Produce fully populated, clash-safe section_subjects input for Stage 2 (CP-SAT Timetable Grid Solver).
"""

from typing import List, Dict, Any, Tuple, Optional, Set
from collections import defaultdict
from ortools.sat.python import cp_model

import sys
import os
_parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_root_dir = os.path.dirname(_parent_dir)
for p in (_parent_dir, _root_dir):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from backend.solver.constraints import ConstraintRules
except ImportError:
    try:
        from solver.constraints import ConstraintRules
    except ImportError:
        from constraints import ConstraintRules

try:
    from backend.solver.preference_learning import DynamicPreferenceEngine
except ImportError:
    try:
        from solver.preference_learning import DynamicPreferenceEngine
    except ImportError:
        DynamicPreferenceEngine = None



class AutomatedFacultyAllocator:
    """
    Automated Faculty Allocation Optimizer using Google OR-Tools CP-SAT.
    Eliminates manual pre-definition of teachers per section.
    """

    def __init__(self, timeout_seconds: int = 15):
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def get_course_family(code: str) -> str:
        """Extracts base course identifier by stripping modality tags."""
        clean = code.strip().upper()
        for suffix in ["(P)", "(T)", "(L)", "(LAB)", "-P", "-T", "-L", " LAB", " PRACTICAL", " TUTORIAL"]:
            clean = clean.replace(suffix, "")
        return clean.strip()

    @staticmethod
    async def load_exempt_subject_ids(db, institution_id):
        """Resolve exemptions from the tenant curriculum, never request labels."""
        from sqlalchemy import select
        from app.models.subject import Subject
        from app.services.config_package_service import load_faculty_exempt_activity_codes
        codes = await load_faculty_exempt_activity_codes(db, institution_id)
        if not codes:
            return frozenset()
        rows = await db.execute(select(Subject.id, Subject.slot_type).where(
            Subject.institution_id == institution_id))
        return frozenset(sid for sid, kind in rows
                         if str(kind or "").strip().upper().replace(" ", "_") in codes)

    @staticmethod
    def faculty_exempt(req, exempt_subject_ids):
        """Only trusted curriculum subject IDs can add a tenant exemption."""
        return (req.get("subject_id") is not None and req["subject_id"] in exempt_subject_ids
                or ConstraintRules.is_self_directed_subject(req.get("subject_type", "L"), req["subject_code"]))

    def allocate(
        self,
        sections: List[Dict[str, Any]],
        curriculum_requirements: List[Dict[str, Any]],
        faculty_pool: List[Dict[str, Any]],
        existing_allocations: Optional[Dict[str, int]] = None,
        enforce_ltp_bundling: bool = True,
        preference_engine: Optional[Any] = None,
        *,
        exempt_subject_ids: frozenset = frozenset(),
    ) -> Dict[str, Any]:
        """
        Executes automated faculty allocation.

        Args:
            sections: List of section dicts (id, name, year, strength, branch).
            curriculum_requirements: List of subject requirement dicts:
                - subject_code (e.g. 'TM', 'CNS', 'KRR')
                - subject_name (e.g. 'Text Mining')
                - subject_type ('L', 'T', 'P', 'SL_EL', 'M_H')
                - weekly_hours (int)
                - continuous_slots (1 or 2)
                - requires_co_faculty (bool, optional)
            faculty_pool: List of faculty dicts:
                - name (str)
                - designation (str)
                - cadre (str)
                - max_hours (int)
                - qualified_subjects (List[str], codes or keywords)
                - is_leadership (bool)
            existing_allocations: Optional pre-existing hours committed elsewhere.
            enforce_ltp_bundling: If True, guarantees that the same primary faculty is
                assigned to all components (Lecture, Tutorial, Practical) of a course for each section.

        Returns:
            Dict with:
                - status: 'OPTIMAL' | 'FEASIBLE' | 'INFEASIBLE'
                - section_subjects: List[Dict] fully populated with assigned faculty
                - faculty_workloads: Dict[str, int] of total assigned hours per faculty
                - allocation_matrix: Dict[(section_id, subject_code), primary_fac]
                - faculty_sections_attended: Dict[str, List[str]] sections attended per faculty
                - section_attendance_summary: Dict with capacity analysis per faculty
        """
        model = cp_model.CpModel()
        existing_hours = existing_allocations or {}

        # 1. Index faculty
        fac_by_name = {f["name"]: f for f in faculty_pool}
        fac_names = list(fac_by_name.keys())

        # Build qualification map: subject_code -> List[fac_name]
        qualified_fac_by_code: Dict[str, List[str]] = defaultdict(list)
        for f in faculty_pool:
            fname = f["name"]
            q_subs = [ConstraintRules.normalize_string(s).upper() for s in f.get("qualified_subjects", [])]
            for req in curriculum_requirements:
                scode = req["subject_code"]
                clean_code = self.get_course_family(scode)
                sname_norm = ConstraintRules.normalize_string(req.get("subject_name", "")).upper()
                # Match code or full name keywords
                if any(
                    qs and (qs == clean_code or self.get_course_family(qs) == clean_code
                            or (sname_norm and qs == sname_norm))
                    for qs in q_subs
                ):
                    qualified_fac_by_code[scode].append(fname)

        # Group requirements by course family for LTP bundling
        family_to_indices: Dict[str, List[int]] = defaultdict(list)
        for r_idx, req in enumerate(curriculum_requirements):
            stype = req.get("subject_type", "L")
            is_self_directed = self.faculty_exempt(req, exempt_subject_ids)
            if not is_self_directed:
                fam = self.get_course_family(req["subject_code"])
                family_to_indices[fam].append(r_idx)

        # Harmonize eligible faculty across family components
        if enforce_ltp_bundling:
            for fam, r_indices in family_to_indices.items():
                if len(r_indices) > 1:
                    # A bundled teacher must qualify for every component.
                    component_sets = [set(qualified_fac_by_code[curriculum_requirements[idx]["subject_code"]]) for idx in r_indices]
                    fam_facs = set.intersection(*component_sets)
                    for idx in r_indices:
                        sc = curriculum_requirements[idx]["subject_code"]
                        qualified_fac_by_code[sc] = sorted(fam_facs)

        # 2. Decision Variables
        # y[sec_id, req_idx, f_name] = 1 if faculty assigned as primary
        y: Dict[Tuple[str, int, str], cp_model.IntVar] = {}
        # y_co[sec_id, req_idx, f_name] = 1 if faculty assigned as lab co-faculty
        y_co: Dict[Tuple[str, int, str], cp_model.IntVar] = {}

        # Tracking total hours per faculty
        fac_hour_terms: Dict[str, List[Any]] = defaultdict(list)

        for sec in sections:
            sec_id = sec["id"]
            for r_idx, req in enumerate(curriculum_requirements):
                scode = req["subject_code"]
                stype = req.get("subject_type", "L")
                hours = req.get("weekly_hours", 1)
                is_self_directed = self.faculty_exempt(req, exempt_subject_ids)

                if is_self_directed:
                    continue  # Self-directed subjects do not require faculty allocation

                eligible_facs = qualified_fac_by_code.get(scode, [])

                # Exactly 1 primary faculty per (section, requirement)
                prim_vars = []
                for fname in eligible_facs:
                    v = model.new_bool_var(f"y_{sec_id}_{r_idx}_{fname}")
                    y[(sec_id, r_idx, fname)] = v
                    prim_vars.append(v)
                    fac_hour_terms[fname].append(v * hours)

                model.add(sum(prim_vars) == 1)

                # Co-faculty for practical labs (only if explicitly required)
                if stype in ("P", "LAB"):
                    co_vars = []
                    co_eligible = qualified_fac_by_code.get(scode, [])
                    for fname in co_eligible:
                        v_co = model.new_bool_var(f"yco_{sec_id}_{r_idx}_{fname}")
                        y_co[(sec_id, r_idx, fname)] = v_co
                        co_vars.append(v_co)
                        fac_hour_terms[fname].append(v_co * hours)
                        # Primary and co-faculty cannot be the same person
                        if (sec_id, r_idx, fname) in y:
                            model.add(y[(sec_id, r_idx, fname)] + v_co <= 1)

                    if req.get("requires_co_faculty", False):
                        model.add(sum(co_vars) == 1)
                    else:
                        model.add(sum(co_vars) == 0)

            # Enforce full L-T-P Course Bundling: Same primary teacher takes ALL components (L, T, P) for the section
            if enforce_ltp_bundling:
                for fam, r_indices in family_to_indices.items():
                    if len(r_indices) > 1:
                        base_idx = r_indices[0]
                        for comp_idx in r_indices[1:]:
                            for fname in fac_names:
                                v_base = y.get((sec_id, base_idx, fname))
                                v_comp = y.get((sec_id, comp_idx, fname))
                                if v_base is not None and v_comp is not None:
                                    model.add(v_base == v_comp)

        # 3. Faculty Workload Cap Constraints (HC-11 / SC-01)
        for f in faculty_pool:
            fname = f["name"]
            max_h = f.get("max_hours", 16)
            base_h = existing_hours.get(fname, 0)
            avail_h = max(0, max_h - base_h)

            terms = fac_hour_terms.get(fname, [])
            if terms:
                model.add(sum(terms) <= avail_h)

        # 4. Objective: Maximize Section Continuity & Balance Workload
        obj_terms = []

        # 4.1 Continuity: If teacher T teaches Lecture of course C for section S,
        # strongly prefer having the same teacher for Tutorial of course C for section S
        for sec in sections:
            sec_id = sec["id"]
            for r_idx1, req1 in enumerate(curriculum_requirements):
                if req1.get("subject_type") == "L":
                    base1 = req1["subject_code"]
                    # Find matching tutorial requirement
                    for r_idx2, req2 in enumerate(curriculum_requirements):
                        if req2.get("subject_type") == "T" and base1 in req2["subject_code"]:
                            for fname in fac_names:
                                v_lec = y.get((sec_id, r_idx1, fname))
                                v_tut = y.get((sec_id, r_idx2, fname))
                                if v_lec is not None and v_tut is not None:
                                    match_var = model.new_bool_var(f"cont_{sec_id}_{base1}_{fname}")
                                    model.add(match_var == 1).OnlyEnforceIf([v_lec, v_tut])
                                    model.add(match_var == 0).OnlyEnforceIf(v_lec.Not())
                                    obj_terms.append(match_var * -100)  # Strong reward for continuity

        # 4.2 Workload equity: minimize maximum workload across faculty
        max_cap_bound = max((max(0, int(f.get("max_hours", 16))) for f in faculty_pool), default=0)
        max_workload = model.new_int_var(0, max_cap_bound, "max_workload")
        for fname in fac_names:
            terms = fac_hour_terms.get(fname, [])
            if terms:
                model.add(sum(terms) <= max_workload)
        obj_terms.append(max_workload * 20)

        # 4.3 Leadership alignment: HoD/Leads preferred for theory lectures
        for f in faculty_pool:
            fname = f["name"]
            is_lead = f.get("is_leadership", False)
            for (sec_id, r_idx, fn), var in y.items():
                if fn == fname:
                    req = curriculum_requirements[r_idx]
                    stype = req.get("subject_type", "L")
                    if is_lead and stype == "L":
                        obj_terms.append(var * -15)
                    elif not is_lead and stype in ("P", "T"):
                        obj_terms.append(var * -5)

        # 4.4 Section clustering: prefer a faculty teaching 2-3 sections of the same subject
        for fname in fac_names:
            for scode in {req["subject_code"] for req in curriculum_requirements}:
                matched_req_indices = [
                    idx for idx, req in enumerate(curriculum_requirements)
                    if req["subject_code"] == scode and req.get("subject_type") == "L"
                ]
                if matched_req_indices:
                    sec_vars = [
                        y[(sec["id"], r_idx, fname)]
                        for sec in sections
                        for r_idx in matched_req_indices
                        if (sec["id"], r_idx, fname) in y
                    ]
                    if len(sec_vars) >= 2:
                        cluster_sum = model.new_int_var(0, len(sec_vars), f"cluster_{fname}_{scode}")
                        model.add(cluster_sum == sum(sec_vars))
                        obj_terms.append(cluster_sum * -25)

        # 4.5 Reward co-faculty assignment when capacity allows
        for v_co in y_co.values():
            obj_terms.append(v_co * -10)

        # 4.6 NeuMF Dynamic Preference Learning (SC-03):
        # Prefer allocating faculty to subjects where NeuMF predicts high satisfaction/affinity
        if preference_engine is not None and hasattr(preference_engine, "get_affinity"):
            for (sec_id, r_idx, fname), var in y.items():
                req = curriculum_requirements[r_idx]
                scode = req.get("subject_code", "")
                affinity = preference_engine.get_affinity(fname, scode)
                bonus = int(round(affinity * 30))
                if bonus > 0:
                    obj_terms.append(var * -bonus)

        if obj_terms:
            model.minimize(sum(obj_terms))

        # Solve
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = float(self.timeout_seconds)
        solver.parameters.num_search_workers = 4
        status = solver.solve(model)

        is_success = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        if not is_success:
            diagnostics: List[Dict[str, Any]] = []
            total_required = 0
            for req in curriculum_requirements:
                if self.faculty_exempt(req, exempt_subject_ids):
                    continue
                scode = req["subject_code"]
                stype = req.get("subject_type", "L")
                hours = int(req.get("weekly_hours", 1))
                eligible = qualified_fac_by_code.get(scode, [])
                req_copies = len(sections)
                total_required += hours * req_copies
                if req.get("requires_co_faculty", False) and stype in ("P", "LAB"):
                    total_required += hours * req_copies
                if not eligible:
                    diagnostics.append({
                        "code": "ZERO_QUALIFIED_FACULTY",
                        "subject_code": scode,
                        "subject_type": stype,
                        "reason": f"No qualified faculty available for {scode} ({stype})"
                        + (" after L-T-P bundling intersection." if enforce_ltp_bundling else "."),
                    })
                elif req.get("requires_co_faculty", False) and stype in ("P", "LAB") and len(eligible) < 2:
                    diagnostics.append({
                        "code": "INSUFFICIENT_CO_FACULTY_CANDIDATES",
                        "subject_code": scode,
                        "subject_type": stype,
                        "eligible_count": len(eligible),
                        "reason": f"{scode} ({stype}) requires distinct primary and co-faculty, but only {len(eligible)} qualified candidate(s) exist.",
                    })
                else:
                    max_avail = max(
                        max(0, int(fac_by_name[fn].get("max_hours", 16)) - int(existing_hours.get(fn, 0)))
                        for fn in eligible
                    )
                    if max_avail < hours:
                        diagnostics.append({
                            "code": "SINGLE_FACULTY_CAP_EXCEEDED",
                            "subject_code": scode,
                            "subject_type": stype,
                            "required_hours": hours,
                            "max_eligible_available_hours": max_avail,
                            "reason": f"{scode} ({stype}) needs {hours}h, exceeding max remaining capacity ({max_avail}h) among qualified faculty.",
                        })
            total_avail = sum(
                max(0, int(f.get("max_hours", 16)) - int(existing_hours.get(f["name"], 0)))
                for f in faculty_pool
            )
            if total_required > total_avail:
                diagnostics.append({
                    "code": "TOTAL_CAPACITY_SHORTFALL",
                    "required_hours": total_required,
                    "available_hours": total_avail,
                    "shortfall_hours": total_required - total_avail,
                    "reason": f"Total required demand ({total_required}h incl. co-faculty) exceeds available faculty capacity ({total_avail}h) by {total_required - total_avail}h.",
                })
            if not diagnostics:
                diagnostics.append({
                    "code": "SOLVER_CONSTRAINTS_INFEASIBLE",
                    "reason": f"CP-SAT returned {solver.status_name(status)} under configured caps, bundling, and qualification constraints.",
                })
            return {
                "status": solver.status_name(status),
                "section_subjects": [],
                "faculty_workloads": {},
                "allocation_matrix": {},
                "explanation": "; ".join(d["reason"] for d in diagnostics),
                "diagnostics": diagnostics,
            }

        # 5. Build Resulting section_subjects
        section_subjects: List[Dict[str, Any]] = []
        faculty_workloads: Dict[str, int] = defaultdict(int)
        allocation_matrix: Dict[Tuple[str, str], str] = {}
        ss_id_counter = 1

        for sec in sections:
            sec_id = sec["id"]
            sec_name = sec.get("name", sec_id)

            for r_idx, req in enumerate(curriculum_requirements):
                scode = req["subject_code"]
                stype = req.get("subject_type", "L")
                hours = req.get("weekly_hours", 1)
                c_slots = req.get("continuous_slots", 2 if stype in ("P", "LAB") else 1)
                is_self_directed = self.faculty_exempt(req, exempt_subject_ids)

                prim_fac = ""
                co_facs: List[str] = []

                if not is_self_directed:
                    for fname in fac_names:
                        v = y.get((sec_id, r_idx, fname))
                        if v is not None and solver.value(v) == 1:
                            prim_fac = fname
                            faculty_workloads[fname] += hours
                            allocation_matrix[(sec_id, scode)] = fname
                            break

                    if stype in ("P", "LAB"):
                        for fname in fac_names:
                            v_co = y_co.get((sec_id, r_idx, fname))
                            if v_co is not None and solver.value(v_co) == 1:
                                co_facs.append(fname)
                                faculty_workloads[fname] += hours
                                break

                section_subjects.append({
                    "id": ss_id_counter,
                    "subject_id": ss_id_counter,
                    "section_id": sec_id,
                    "section_name": sec_name,
                    "subject_code": scode,
                    "subject_type": stype,
                    "weekly_hours": hours,
                    "total_slots_needed": hours,
                    "faculty_name": prim_fac,
                    "co_faculty": co_facs,
                    "continuous_slots": c_slots,
                })
                ss_id_counter += 1

        # Build Section Attendance Summary per Faculty
        faculty_sections_attended: Dict[str, List[str]] = defaultdict(list)
        section_attendance_summary: Dict[str, Dict[str, Any]] = {}
        for fname in fac_names:
            fmeta = fac_by_name[fname]
            assigned_h = faculty_workloads.get(fname, 0)
            max_h = fmeta.get("max_hours", 16)
            
            # Find distinct sections and courses taught
            taught_courses: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"sections": [], "hours": 0, "types": set()})
            distinct_sections = set()
            for ss in section_subjects:
                if ss.get("faculty_name") == fname:
                    sec_n = ss.get("section_name", ss.get("section_id"))
                    distinct_sections.add(sec_n)
                    fam = self.get_course_family(ss.get("subject_code", ""))
                    taught_courses[fam]["sections"].append(sec_n)
                    taught_courses[fam]["hours"] += ss.get("weekly_hours", 0)
                    taught_courses[fam]["types"].add(ss.get("subject_type", ""))
                elif fname in ss.get("co_faculty", []):
                    sec_n = ss.get("section_name", ss.get("section_id"))
                    distinct_sections.add(sec_n)
                    fam = self.get_course_family(ss.get("subject_code", ""))
                    taught_courses[fam + " (Co-Lab)"]["sections"].append(sec_n)
                    taught_courses[fam + " (Co-Lab)"]["hours"] += ss.get("weekly_hours", 0)
                    taught_courses[fam + " (Co-Lab)"]["types"].add("CO_LAB")

            faculty_sections_attended[fname] = sorted(distinct_sections)
            
            clean_courses = {}
            for cname, cinfo in taught_courses.items():
                clean_courses[cname] = {
                    "sections": sorted(set(cinfo["sections"])),
                    "total_hours": cinfo["hours"],
                    "modalities": sorted(cinfo["types"]),
                }

            section_attendance_summary[fname] = {
                "designation": fmeta.get("designation", ""),
                "cadre": fmeta.get("cadre", ""),
                "cap_hours": max_h,
                "assigned_hours": assigned_h,
                "buffer_hours": max(0, max_h - assigned_h),
                "sections_count": len(distinct_sections),
                "sections": sorted(distinct_sections),
                "courses": clean_courses,
                "is_compliant": assigned_h <= max_h,
            }

        return {
            "status": "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE",
            "section_subjects": section_subjects,
            "faculty_workloads": dict(faculty_workloads),
            "allocation_matrix": allocation_matrix,
            "faculty_sections_attended": dict(faculty_sections_attended),
            "section_attendance_summary": section_attendance_summary,
        }

