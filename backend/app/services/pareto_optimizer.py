import time
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.timetable_service import TimetableService
try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker


class ParetoOptimizer:
    """
    Multi-Objective Pareto Frontier Explorer.
    Evaluates timetable configurations across competing institutional soft constraint objectives:
    1. Faculty Welfare (Workload balance, daily fatigue, free research blocks)
    2. Student Pedagogy (Minimal free gaps, morning theory retention, reduced afternoon load)
    3. Campus Infrastructure & Transit (GPU lab alignment, minimal cross-block sprints)
    """

    PROFILES = {
        "FACULTY_CENTRIC": {
            "name": "Faculty Welfare Focus",
            "description": "Minimizes teacher daily fatigue and balances weekly class distribution.",
            "weights": {"faculty_fatigue": 0.50, "student_gaps": 0.20, "campus_transit": 0.15, "afternoon_load": 0.15}
        },
        "STUDENT_CENTRIC": {
            "name": "Student Pedagogy Focus",
            "description": "Eliminates isolated gaps in student schedules and limits late afternoon fatigue.",
            "weights": {"faculty_fatigue": 0.15, "student_gaps": 0.45, "campus_transit": 0.15, "afternoon_load": 0.25}
        },
        "INFRASTRUCTURE_CENTRIC": {
            "name": "Campus Locality & GPU Focus",
            "description": "Maximizes GPU laboratory matching and clusters classes to prevent campus sprints.",
            "weights": {"faculty_fatigue": 0.15, "student_gaps": 0.15, "campus_transit": 0.50, "afternoon_load": 0.20}
        },
        "BALANCED_CONSENSUS": {
            "name": "Balanced Consensus",
            "description": "Standard multi-agent compromise balancing all stakeholders equally.",
            "weights": {"faculty_fatigue": 0.25, "student_gaps": 0.25, "campus_transit": 0.25, "afternoon_load": 0.25}
        }
    }

    @staticmethod
    def evaluate_objectives(
        timetable_entries: List[Dict[str, Any]],
        *,
        heavy_faculty_daily_threshold: int = 5,
        late_periods: Optional[Tuple[int, ...]] = None,
        late_load_threshold_pct: float = 25.0,
    ) -> Dict[str, Any]:
        """Compute weighted-sum / Chebyshev candidate scores (0..100, higher is better).

        NOTE (OE-14): This module evaluates scalarized stakeholder profiles for a
        candidate timetable; it does not compute a multi-solution Pareto frontier.
        """
        total_slots = max(len(timetable_entries), 1)

        # 1. Faculty Fatigue Score (SC-02)
        fac_daily_hours: Dict[Tuple[str, str], int] = {}
        for e in timetable_entries:
            fac = str(e.get("faculty") or e.get("facultyNames") or "").strip()
            d = str(e.get("day", "")).upper()
            if fac and d:
                fac_daily_hours[(fac, d)] = fac_daily_hours.get((fac, d), 0) + 1

        heavy_days = sum(1 for (_fac, _d), hrs in fac_daily_hours.items() if hrs >= heavy_faculty_daily_threshold)
        faculty_fatigue_score = max(0.0, 100.0 - (heavy_days * 3.5))

        # 2. Student Gap Compactness (SC-03)
        sec_day_slots: Dict[Tuple[str, str], set] = {}
        for e in timetable_entries:
            sec = str(e.get("section") or "")
            d = str(e.get("day", "")).upper()
            p = int(e.get("period", 1))
            if sec and d:
                sec_day_slots.setdefault((sec, d), set()).add(p)

        isolated_gaps = 0
        for (_sec, _d), periods in sec_day_slots.items():
            if len(periods) >= 2:
                for p in range(min(periods) + 1, max(periods)):
                    if p not in periods:
                        isolated_gaps += 1

        student_gap_score = max(0.0, 100.0 - (isolated_gaps * 1.5))

        # 3. Campus Locality & Transit Score (SC-09)
        transit_audit = ConstraintRules.calculate_block_transit_score(timetable_entries)
        cross_block_sprints = transit_audit.get("cross_block_sprints", 0)
        campus_transit_score = max(0.0, 100.0 - (cross_block_sprints * 2.0))

        # 4. Late-Period Load Score (configurable late_periods & threshold)
        eff_late_periods = set(late_periods) if late_periods is not None else {7, 8}
        late_slots = sum(1 for e in timetable_entries if int(e.get("period", 1)) in eff_late_periods)
        late_ratio = (late_slots / total_slots) * 100.0
        afternoon_load_score = max(0.0, 100.0 - max(0.0, (late_ratio - late_load_threshold_pct) * 2.5))

        return {
            "algorithm_kind": "SCALARIZED_WEIGHTED_CHEBYSHEV",
            "faculty_fatigue_score": round(faculty_fatigue_score, 1),
            "student_gap_score": round(student_gap_score, 1),
            "campus_transit_score": round(campus_transit_score, 1),
            "afternoon_load_score": round(afternoon_load_score, 1),
            "raw_metrics": {
                "heavy_faculty_days": heavy_days,
                "isolated_student_gaps": isolated_gaps,
                "cross_block_sprints": cross_block_sprints,
                "late_afternoon_pct": round(late_ratio, 1)
            }
        }

    @staticmethod
    def compute_composite_profile_scores(objectives: Dict[str, Any]) -> Dict[str, Any]:
        """
        Applies profile weights to produce composite fitness ratings across the 4 profiles.
        """
        f_score = objectives["faculty_fatigue_score"]
        s_score = objectives["student_gap_score"]
        t_score = objectives["campus_transit_score"]
        a_score = objectives["afternoon_load_score"]

        profile_scores = {}
        for p_key, p_meta in ParetoOptimizer.PROFILES.items():
            w = p_meta["weights"]
            composite = (
                (f_score * w["faculty_fatigue"]) +
                (s_score * w["student_gaps"]) +
                (t_score * w["campus_transit"]) +
                (a_score * w["afternoon_load"])
            )
            profile_scores[p_key] = {
                "name": p_meta["name"],
                "description": p_meta["description"],
                "composite_score": round(composite, 1)
            }

        return profile_scores

    @staticmethod
    def compute_augmented_chebyshev_scalarization(
        objectives: Dict[str, Any],
        weights: Optional[Dict[str, float]] = None,
        utopia: Optional[Dict[str, float]] = None,
        nadir: Optional[Dict[str, float]] = None,
        rho: float = 1e-4
    ) -> Dict[str, Any]:
        """
        Multi-Objective Augmented Chebyshev Scalarization (Section 4.2).
        Minimizes maximum weighted distance to Utopia point plus an augmentation term
        to guarantee strict Pareto efficiency on non-convex Pareto frontiers:
        
            min max_i { w_i * d_i' } + rho * sum_i (w_i * d_i')
            
        where d_i' = (z_i^* - f_i) / (z_i^* - z_i^{nad} + eps) for maximization objectives.
        """
        weights = weights or {"faculty_fatigue": 0.25, "student_gaps": 0.25, "campus_transit": 0.25, "afternoon_load": 0.25}
        utopia = utopia or {"faculty_fatigue": 100.0, "student_gaps": 100.0, "campus_transit": 100.0, "afternoon_load": 100.0}
        nadir = nadir or {"faculty_fatigue": 0.0, "student_gaps": 0.0, "campus_transit": 0.0, "afternoon_load": 0.0}

        obj_map = {
            "faculty_fatigue": objectives.get("faculty_fatigue_score", 0.0),
            "student_gaps": objectives.get("student_gap_score", 0.0),
            "campus_transit": objectives.get("campus_transit_score", 0.0),
            "afternoon_load": objectives.get("afternoon_load_score", 0.0),
        }

        weighted_distances: Dict[str, float] = {}
        weighted_sum = 0.0

        for key, val in obj_map.items():
            w = weights.get(key, 0.25)
            z_star = utopia.get(key, 100.0)
            z_nad = nadir.get(key, 0.0)
            range_val = max(1e-6, z_star - z_nad)
            # Normalized deficiency from utopia
            norm_dist = max(0.0, (z_star - val) / range_val)
            w_dist = w * norm_dist
            weighted_distances[key] = round(w_dist, 5)
            weighted_sum += w_dist

        max_weighted_dist = max(weighted_distances.values()) if weighted_distances else 0.0
        chebyshev_metric = max_weighted_dist + (rho * weighted_sum)
        # Scaled fitness (100 is ideal Pareto point)
        chebyshev_fitness = max(0.0, min(100.0, 100.0 * (1.0 - chebyshev_metric)))

        return {
            "chebyshev_metric": round(chebyshev_metric, 5),
            "chebyshev_fitness": round(chebyshev_fitness, 2),
            "max_weighted_deviation": round(max_weighted_dist, 5),
            "augmentation_term": round(rho * weighted_sum, 6),
            "weighted_distances": weighted_distances,
            "utopia_point": utopia,
            "nadir_point": nadir,
            "rho": rho,
        }

    @staticmethod
    def rank_candidates_chebyshev(
        candidates: List[Dict[str, Any]],
        profile_key: str = "BALANCED_CONSENSUS",
        rho: float = 1e-4
    ) -> List[Dict[str, Any]]:
        """
        Ranks a list of candidate timetable evaluations using Augmented Chebyshev Scalarization.
        Dynamically derives empirical Utopia and Nadir reference points across the candidate set.
        """
        if not candidates:
            return []

        weights = ParetoOptimizer.PROFILES.get(profile_key, ParetoOptimizer.PROFILES["BALANCED_CONSENSUS"])["weights"]

        # Derive empirical Utopia (ideal) and Nadir (worst) across candidates
        keys = ["faculty_fatigue_score", "student_gap_score", "campus_transit_score", "afternoon_load_score"]
        key_short = {
            "faculty_fatigue_score": "faculty_fatigue",
            "student_gap_score": "student_gaps",
            "campus_transit_score": "campus_transit",
            "afternoon_load_score": "afternoon_load"
        }

        utopia = {}
        nadir = {}
        for k in keys:
            vals = [c.get("objectives", {}).get(k, 0.0) for c in candidates]
            utopia[key_short[k]] = max(vals) if vals else 100.0
            nadir[key_short[k]] = min(vals) if vals else 0.0

        ranked = []
        for cand in candidates:
            objs = cand.get("objectives", {})
            cheb = ParetoOptimizer.compute_augmented_chebyshev_scalarization(
                objs, weights=weights, utopia=utopia, nadir=nadir, rho=rho
            )
            item = dict(cand)
            item["chebyshev_scalar"] = cheb
            item["pareto_rank_score"] = cheb["chebyshev_fitness"]
            ranked.append(item)

        # Sort descending by chebyshev_fitness (higher fitness = closer to Utopia)
        ranked.sort(key=lambda x: x["pareto_rank_score"], reverse=True)
        return ranked

    @staticmethod
    async def evaluate_timetable(
        db: AsyncSession,
        version_id: Optional[int] = None,
        candidate_entries: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Evaluates the target timetable or candidate against multi-objective Pareto dimensions.
        """
        start_time = time.time()
        if not candidate_entries:
            if version_id is not None and (type(version_id) is not int or version_id < 1):
                raise ValueError("version_id must be a positive integer")
            resolved_v_id = await TimetableService._resolve_version_id(db, version_id)
            if type(resolved_v_id) is not int or resolved_v_id < 1:
                raise ValueError("No timetable version is available for this institution")
            tt_res = await TimetableService.get_version_timetable(db, version_id=resolved_v_id, section_name="ALL")
            entries = tt_res.get("entries", [])
            version_id = resolved_v_id
        else:
            entries = candidate_entries

        checker = ConflictChecker()
        clash_report = checker.detect(entries)

        objectives = ParetoOptimizer.evaluate_objectives(entries)
        profile_scores = ParetoOptimizer.compute_composite_profile_scores(objectives)
        chebyshev_metrics = ParetoOptimizer.compute_augmented_chebyshev_scalarization(objectives)

        elapsed_ms = int((time.time() - start_time) * 1000)

        return {
            "version_id": version_id,
            "total_slots": len(entries),
            "hard_violations": clash_report.total_hard_violations,
            "is_feasible": clash_report.total_hard_violations == 0,
            "objectives": objectives,
            "profile_scores": profile_scores,
            "chebyshev_scalar": chebyshev_metrics,
            "execution_time_ms": elapsed_ms
        }
