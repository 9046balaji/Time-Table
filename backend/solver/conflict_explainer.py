from typing import Dict, List, Optional, Any, Tuple
try:
    from ortools.sat.python import cp_model
    HAS_ORTOOLS = True
except ImportError:
    HAS_ORTOOLS = False


class SolverConflictExplainer:
    """
    Extracts Sufficient Assumptions for Infeasibility from Google OR-Tools CP-SAT
    and translates raw mathematical conflict cores into plain-English agent critiques.
    
    How it works:
    1. For each institutional constraint, create a BoolVar enforcement literal.
    2. Tag the constraint: model.Add(...).OnlyEnforceIf(literal)
    3. Register all literals: model.AddAssumptions([lit1, lit2, ...])
    4. If solver returns INFEASIBLE, call SufficientAssumptionsForInfeasibility()
       to isolate the minimal unsatisfiable subset (MUS) that causes the conflict.
    5. Presolve Fallback: If presolve collapses assumption clauses before conflict
       analysis, re-run with cp_model_presolve=False to extract the exact core.
    """

    @classmethod
    def diagnose_infeasibility(
        cls,
        model: Any,
        assumption_literals: List[Any],
        literal_descriptions: Dict[int, str]
    ) -> List[str]:
        """
        Solves using CP-SAT assumption variables to isolate the mathematical conflict core.
        
        Args:
            model: cp_model.CpModel instance
            assumption_literals: List of BoolVar literals tagged on constraints
            literal_descriptions: Dict mapping literal.Index() to plain-English description
            
        Returns:
            List of plain-English constraint conflict explanations.
        """
        if not HAS_ORTOOLS:
            return ["OR-Tools not available in current environment."]

        if not assumption_literals:
            return ["No assumption literals provided for conflict diagnosis."]

        # Register assumption literals with the model (must happen before Solve)
        model.add_assumptions(assumption_literals)

        solver = cp_model.CpSolver()
        solver.parameters.log_search_progress = False
        solver.parameters.num_search_workers = 1  # Required for deterministic SufficientAssumptionsForInfeasibility
        status = solver.solve(model)

        if status != cp_model.INFEASIBLE:
            return ["Model is feasible or optimal — no conflict core to extract."]

        # Retrieve the sufficient subset of assumption literals causing the conflict.
        core_literal_indices = solver.sufficient_assumptions_for_infeasibility()

        # Edge-Case Guard: Aggressive presolve can occasionally collapse assumption clauses
        # before the conflict detector reports. If empty, re-run with cp_model_presolve=False.
        if not core_literal_indices:
            solver.parameters.cp_model_presolve = False
            status = solver.solve(model)
            if status == cp_model.INFEASIBLE:
                core_literal_indices = solver.sufficient_assumptions_for_infeasibility()

        if not core_literal_indices:
            return ["Infeasible, but specific conflict core could not be isolated from assumptions."]

        explanations = []
        for idx in core_literal_indices:
            desc = literal_descriptions.get(idx, f"Constraint literal index {idx}")
            explanations.append(desc)

        return explanations

    @classmethod
    def format_conflict_critique(
        cls,
        conflict_explanations: List[str],
        rule_category: str = "COMPUTATIONAL_INFEASIBILITY"
    ) -> Dict[str, Any]:
        """
        Formats raw conflict core explanations into an actionable critique payload for agents.
        """
        bullet_points = "\n".join(f"  • {item}" for item in conflict_explanations)
        message = (
            f"Mathematical Infeasibility Core identified by CP-SAT solver:\n{bullet_points}"
        )
        
        # Derive suggested action based on core contents
        suggested_action = "Review conflicting constraints and relax lower-priority anchors."
        lower_joined = " ".join(conflict_explanations).lower()
        if "faculty" in lower_joined or "aicte" in lower_joined or "workload" in lower_joined:
            suggested_action = "Redistribute faculty teaching assignments or assign co-instructors."
        elif "room" in lower_joined or "venue" in lower_joined or "capacity" in lower_joined:
            suggested_action = "Expand candidate venue pool or relax room capacity threshold."
        elif "break" in lower_joined or "lunch" in lower_joined or "consecutive" in lower_joined:
            suggested_action = "Shift multi-hour lab sessions away from break or lunch boundaries."

        return {
            "agent_name": "SolverConflictExplainer",
            "rule_id": rule_category,
            "severity": "HARD_VETO",
            "message": message,
            "suggested_action": suggested_action,
            "conflict_core": conflict_explanations
        }
