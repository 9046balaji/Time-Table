from typing import Dict, List, Any, Optional, Tuple, Set
try:
    from ortools.sat.python import cp_model
    HAS_ORTOOLS = True
except ImportError:
    HAS_ORTOOLS = False


class ReifiedRelaxationManager:
    """
    Dynamic Reified Constraint Relaxation Manager for CP-SAT.
    Enforces a strict reverse-order hierarchy of constraint relaxations when
    extreme resource contention makes full feasibility mathematically impossible.
    
    Hierarchy (Relax in strict reverse order only when necessary):
    - Priority 1 (Lowest penalty, relaxes first): HC-10 (4th Year SL/EL afternoon block)
    - Priority 2: HC-09 (Minors/Honors THU P7-P8 -> FRI P7-P8)
    - Priority 3: HC-08 (3-Hour Lab Consecutiveness -> 2h + 1h split)
    - Priority 4 (Highest soft penalty, relaxes last): HC-05 (Room Capacity 5% tolerance)
    
    IMMUTABLE INVARIANTS (Never Relaxed under any circumstances):
    - HC-01: Room Conflict (physical exclusivity)
    - HC-02: Faculty Double-Booking
    - HC-03: Student Cohort Conflict
    - HC-07: Break & Lunch Protection (09:55-10:10 and 12:40-13:40)
    """

    IMMUTABLE_INVARIANTS: Set[str] = {
        "HC-01", "HC-01_ROOM_CLASH", "ROOM_CLASH",
        "HC-02", "HC-02_FACULTY_DOUBLE_BOOK", "FACULTY_DOUBLE_BOOK",
        "HC-03", "HC-03_SECTION_CLASH", "SECTION_CLASH",
        "HC-07", "HC-07_BREAK_PROTECTION", "BREAK_PROTECTION", "LUNCH_PROTECTION"
    }

    RELAXATION_PENALTIES: Dict[str, int] = {
        "HC-10": 10000,
        "HC-10_SL_EL": 10000,
        "HC-09": 25000,
        "HC-09_MINORS_HONORS": 25000,
        "HC-08": 50000,
        "HC-08_LAB_CONSECUTIVE": 50000,
        "HC-05": 100000,
        "HC-05_CAPACITY_FIT": 100000,
    }

    def __init__(
        self,
        model: Optional[Any] = None,
        penalty_overrides: Optional[Dict[str, int]] = None,
    ):
        self.model = model
        self.reified_literals: Dict[str, Dict[str, Any]] = {}
        self.penalty_terms: List[Any] = []
        self.penalty_overrides: Dict[str, int] = {
            k.upper().strip(): int(v)
            for k, v in (penalty_overrides or {}).items()
            if not self.is_immutable(k) and isinstance(v, int) and v > 0
        }

    def is_immutable(self, rule_id: str) -> bool:
        """Checks if a rule is an immutable invariant that can never be relaxed."""
        rule_upper = rule_id.upper().strip()
        return any(rule_upper == inv or inv in rule_upper for inv in self.IMMUTABLE_INVARIANTS)

    def get_penalty_weight(self, rule_id: str) -> int:
        """Retrieves objective penalty weight according to tenant overrides or default hierarchy."""
        rule_upper = rule_id.upper().strip()
        for key, weight in self.penalty_overrides.items():
            if key in rule_upper or rule_upper == key:
                return weight
        for key, weight in self.RELAXATION_PENALTIES.items():
            if key in rule_upper:
                return weight
        return 75000  # Default intermediate penalty

    def add_reified_constraint(
        self,
        rule_id: str,
        name: str,
        description: str,
        allow_relaxation: bool = True
    ) -> Tuple[Optional[Any], bool]:
        """
        Registers an indicator literal for a constraint.
        
        Returns:
            Tuple of (indicator_literal, is_relaxable).
            If rule is immutable or allow_relaxation is False, returns (None, False).
        """
        if not HAS_ORTOOLS or self.model is None:
            return None, False

        if self.is_immutable(rule_id) or not allow_relaxation:
            # Physical Invariant: Cannot be relaxed
            return None, False

        # Create reification boolean literal: True = Constraint Enforced, False = Relaxed
        b_var = self.model.new_bool_var(f"b_reify_{rule_id}_{name}")
        penalty = self.get_penalty_weight(rule_id)

        # Objective penalty when relaxed: penalty * (1 - b_var)
        self.penalty_terms.append(penalty * (1 - b_var))

        self.reified_literals[name] = {
            "literal": b_var,
            "rule_id": rule_id,
            "description": description,
            "penalty": penalty
        }

        return b_var, True

    def get_total_relaxation_penalty_expr(self) -> Any:
        """Returns the sum of all relaxation penalty terms to append to the objective."""
        if not self.penalty_terms:
            return 0
        return sum(self.penalty_terms)

    def extract_relaxed_constraints(self, solver: Any) -> List[Dict[str, Any]]:
        """
        Inspects solved model and identifies any constraints that were relaxed.
        """
        if not HAS_ORTOOLS or solver is None:
            return []

        relaxed = []
        for name, meta in self.reified_literals.items():
            lit = meta["literal"]
            # Value == 0 means the constraint was relaxed
            val = solver.Value(lit)
            if val == 0:
                relaxed.append({
                    "name": name,
                    "rule_id": meta["rule_id"],
                    "description": meta["description"],
                    "penalty_incurred": meta["penalty"]
                })
        return relaxed
