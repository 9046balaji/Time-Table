import random
import time
from collections import Counter, defaultdict
from typing import List, Dict, Any, Tuple, Optional, Set
from backend.solver.fitness import FitnessEvaluator
try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker


class GeneticAlgorithmOptimizer:
    """
    Heuristic Genetic Algorithm Optimizer for timetable fine-tuning and soft constraint minimization.
    """

    def __init__(
        self,
        population_size: int = 50,
        generations: int = 100,
        mutation_rate: float = 0.05,
        elite_size: int = 5
    ):
        self.population_size = population_size
        self.generations = generations
        self.mutation_rate = mutation_rate
        self.elite_size = min(elite_size, population_size // 2)

    def optimize(
        self,
        initial_entries: List[Dict[str, Any]],
        *,
        available_coordinates: Optional[List[Tuple[str, int]]] = None,
        output_roomless: bool = False,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        validation_context: Optional[Dict[str, Any]] = None,
        repair_inputs: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Executes population generation, tournament selection, crossover, and mutation.
        Returns optimized entries dictionary with runtime and fitness metrics.
        """
        start_time = time.perf_counter()
        if repair_inputs is not None:
            from backend.solver.repair_pipeline import RepairInputs
            if not isinstance(repair_inputs, RepairInputs):
                raise ValueError("Authoritative repair inputs required")
            if output_roomless or validation_context is not None:
                raise ValueError("Persisted GA requires one authoritative physical repair context")
            if time_slots is not None and time_slots != repair_inputs.time_slots:
                raise ValueError("GA calendar differs from the persisted version")
            time_slots = repair_inputs.time_slots
        if not initial_entries:
            return {
                "algorithm": "GeneticAlgorithm",
                "runtime_seconds": 0.0,
                "generations": 0,
                "fitness_score": 0,
                "hard_violations": None,
                "soft_violations": 0,
                "soft_penalty": None,
                "soft_penalty_metric": "NOT_EVALUATED",
                "soft_penalty_status": "NOT_EVALUATED",
                "validation_status": "NOT_EVALUATED",
                "is_validated": False,
                "validation_passed": False,
                "optimized_entries": []
            }

        # Each row is one demand-period gene. Repair coordinates while rows
        # retain their original identities and positions; never insert, drop,
        # or shuffle genes to resolve a clash.
        if time_slots is not None and available_coordinates is None:
            available_coordinates = [
                (str(slot["day"]), slot["period"]) for slot in time_slots
                if not slot.get("is_blocked") and slot.get("day") and type(slot.get("period")) is int
            ]
        coordinates = self._normalize_coordinates(available_coordinates)
        slot_index: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for slot in time_slots or []:
            if slot.get("is_blocked") or slot.get("id") is None:
                continue
            shift = str(slot.get("shift_id") or slot.get("shift_code") or "").strip().upper()
            slot_index[shift, str(slot.get("day")).upper()[:3], slot.get("period")].append(slot)
        binding_conflict = False

        def repair(genes: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
            nonlocal binding_conflict
            candidate = self._repair_coordinates(genes, coordinates)
            if candidate is None:
                return None
            # Rebind moved genes only to a unique slot in the same shift.
            # A coordinate pair alone cannot identify a foreign key.
            for old, new in zip(initial_entries, candidate):
                if any(old.get(k) is not None for k in ("time_slot_id", "start_time", "end_time")):
                    if (str(old.get("day")).upper()[:3], old.get("period")) == (new["day"], new["period"]):
                        for key in ("time_slot_id", "start_time", "end_time"):
                            if key in old or key in new:
                                new[key] = old.get(key)
                    else:
                        shift = str(old.get("shift_id") or old.get("shift_code") or "").strip().upper()
                        matches = slot_index.get((shift, new["day"], new["period"]), [])
                        if len(matches) != 1 or any(
                            old.get(k) is not None and matches[0].get(k) is None for k in ("start_time", "end_time")
                        ):
                            binding_conflict = True
                            return None
                        slot = matches[0]
                        new["time_slot_id"] = slot["id"]
                        for key in ("start_time", "end_time"):
                            if key in slot:
                                new[key] = slot[key]
                if old.get("room") != new.get("room"):
                    if any(old.get(k) is not None for k in ("room_id", "room_capacity", "room_type")):
                        binding_conflict = True
                        return None
                for alias in ("room_code", "roomCode"):
                    if alias in new and new.get("room") and old.get(alias) == old.get("room"):
                        new[alias] = new["room"]
            return candidate

        base_candidate = repair(initial_entries)
        if base_candidate is None:
            return {
                "algorithm": "GeneticAlgorithm",
                "runtime_seconds": round(max(0.0, time.perf_counter() - start_time), 2),
                "generations": 0,
                "fitness_score": 0,
                "hard_violations": 1,
                "soft_violations": 0,
                "is_validated": False,
                "validation_passed": False,
                "status": "UNRESOLVED_BINDING" if binding_conflict else "INFEASIBLE_CLASS_COORDINATES",
                "optimized_entries": [],
            }

        # Initialize Population from repaired seed variants. Every generated
        # individual preserves exact input demand and has unique section-time
        # coordinates before fitness evaluation.
        population: List[List[Dict[str, Any]]] = [base_candidate]
        for _ in range(1, self.population_size):
            variant = [dict(e) for e in base_candidate]
            for item in variant:
                if random.random() < 0.05:
                    item["day"], item["period"] = random.choice(coordinates)
            population.append(repair(variant) or
                              [dict(e) for e in base_candidate])

        best_individual = base_candidate
        best_eval = FitnessEvaluator.evaluate(best_individual)

        # Collect valid room codes from initial candidate set
        candidate_rooms = sorted({str(e.get("room", "")).strip() for e in initial_entries if e.get("room")})

        for gen in range(1, self.generations + 1):
            # Evaluate Population
            evaluations = [(ind, FitnessEvaluator.evaluate(ind)) for ind in population]
            evaluations.sort(key=lambda x: x[1]["fitness_score"], reverse=True)

            current_best, current_best_eval = evaluations[0]
            if current_best_eval["fitness_score"] > best_eval["fitness_score"]:
                best_individual = current_best
                best_eval = current_best_eval

            # Elitism: retain top performers
            new_population = [evaluations[i][0] for i in range(self.elite_size)]

            # Generate remaining population through crossover & mutation
            while len(new_population) < self.population_size:
                p1 = self._tournament_select(evaluations)
                p2 = self._tournament_select(evaluations)
                child = self._crossover(p1, p2)
                child = self._mutate(
                    child,
                    candidate_rooms=candidate_rooms,
                    mutate_rooms=not output_roomless,
                )
                new_population.append(repair(child) or
                                      [dict(e) for e in p1])

            population = new_population

        # Enforce zero-hard-violation ConflictChecker validation gate (Risk D)
        check_context = dict(validation_context or {})
        if time_slots is not None:
            check_context["time_slots"] = time_slots
        checker = ConflictChecker()

        def hard_checks(individual: List[Dict[str, Any]]) -> Tuple[int, int]:
            if repair_inputs is not None:
                # The shared gate expands persisted spans, checks identities,
                # locks and demand, then runs independent and policy checks.
                gate = repair_inputs.check(initial_entries, individual)
                return (0, 0) if gate["status"] == "VALIDATED" else (1, 1)
            eval_entries = [dict(entry) for entry in individual]
            if output_roomless or not candidate_rooms:
                for entry in eval_entries:
                    if not entry.get("room") or "__CLASS_ONLY__" in str(entry.get("room")):
                        entry["room"] = "VIRTUAL"
            report = checker.detect(
                eval_entries, check_extended_rules=True, context=check_context
            )
            lab_audit = ConstraintRules.audit_lab_starting_periods(
                eval_entries, time_slots=check_context.get("time_slots")
            )
            reference_count = 0
            if validation_context is not None and not output_roomless:
                from backend.solver.independent_reference_validator import validate_schedule_independently

                reference = validate_schedule_independently(
                    individual, **{**validation_context, "time_slots": time_slots if time_slots is not None
                                   else validation_context.get("time_slots", [])}
                )
                reference_count = reference.total_violations
            return report.total_hard_violations + len(lab_audit.get("violations", [])), reference_count

        # SR-07: Fail closed / mark NOT_EVALUATED when no authoritative context is supplied.
        # Context-free legacy checks produced 1,629 false findings on valid V302 schedules.
        has_authoritative_context = (repair_inputs is not None) or (validation_context is not None)
        if not has_authoritative_context:
            runtime = round(max(0.0, time.perf_counter() - start_time), 2)
            output_entries = [dict(entry) for entry in best_individual]
            if output_roomless:
                for entry in output_entries:
                    for key in ("room", "room_code", "room_id", "room_type", "room_capacity"):
                        entry.pop(key, None)
            return {
                "algorithm": "GeneticAlgorithm",
                "runtime_seconds": runtime,
                "generations": self.generations,
                "fitness_score": best_eval["fitness_score"],
                "hard_violations": None,
                "candidate_hard_violations": None,
                "candidate_reference_violations": None,
                "validation_source": "UNVERIFIED_NO_CONTEXT",
                "validation_status": "NOT_EVALUATED",
                "retained_valid_seed": False,
                "soft_violations": best_eval["soft_violations"],
                "soft_penalty": best_eval["soft_violations"],
                "soft_penalty_metric": "GA_FITNESS_PENALTY",
                "soft_penalty_status": "MEASURED",
                "is_validated": False,
                "validation_passed": False,
                "class_coordinates_unique": self._has_unique_section_coordinates(best_individual),
                "optimized_entries": output_entries,
            }

        # Fitness is a search heuristic. Never replace a valid starting
        # schedule with a higher-scoring child rejected by the full checks.
        native_count, reference_count = hard_checks(best_individual)
        # The checks overlap. Do not add the same clash twice.
        candidate_violations = max(native_count, reference_count)
        retained_seed = bool(
            candidate_violations and best_individual != base_candidate
            and hard_checks(base_candidate) == (0, 0)
        )
        if retained_seed:
            best_individual = base_candidate
            best_eval = FitnessEvaluator.evaluate(base_candidate)
        total_hard_violations = 0 if retained_seed else candidate_violations
        runtime = round(max(0.0, time.perf_counter() - start_time), 2)

        is_validated = total_hard_violations == 0
        output_entries = [dict(entry) for entry in best_individual]
        if output_roomless:
            for entry in output_entries:
                for key in ("room", "room_code", "room_id", "room_type", "room_capacity"):
                    entry.pop(key, None)
        return {
            "algorithm": "GeneticAlgorithm",
            "runtime_seconds": runtime,
            "generations": self.generations,
            "fitness_score": best_eval["fitness_score"],
            "hard_violations": total_hard_violations,
            "candidate_hard_violations": candidate_violations,
            "candidate_reference_violations": reference_count if validation_context is not None and not output_roomless else None,
            "validation_source": "REPAIR_PIPELINE" if repair_inputs is not None else "AUTHORITATIVE_CONTEXT",
            "validation_status": "VALIDATED" if is_validated else "REJECTED",
            "retained_valid_seed": retained_seed,
            "soft_violations": best_eval["soft_violations"],
            "soft_penalty": best_eval["soft_violations"],
            "soft_penalty_metric": "GA_FITNESS_PENALTY",
            "soft_penalty_status": "MEASURED",
            "is_validated": is_validated,
            "validation_passed": is_validated,
            "class_coordinates_unique": self._has_unique_section_coordinates(best_individual),
            "optimized_entries": output_entries
        }

    @staticmethod
    def _normalize_coordinates(available_coordinates: Optional[List[Tuple[str, int]]]) -> List[Tuple[str, int]]:
        days = ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")
        aliases = {
            "SUNDAY": "SUN", "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
            "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT",
        }
        raw_coordinates = (
            available_coordinates
            if available_coordinates is not None
            else [(day, period) for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT") for period in range(1, 9)]
        )
        normalized = set()
        for raw_day, raw_period in raw_coordinates:
            day_value = raw_day.strip().upper()
            day = aliases.get(day_value, day_value[:3])
            if day not in days or isinstance(raw_period, bool):
                continue
            period = raw_period
            if not 1 <= period <= 24:
                continue
            normalized.add((day, period))
        day_order = {day: index for index, day in enumerate(days)}
        return sorted(normalized, key=lambda coordinate: (day_order[coordinate[0]], coordinate[1]))

    @classmethod
    def _is_lab_entry(cls, entry: Dict[str, Any]) -> bool:
        subject_code = str(entry.get("subject_code") or entry.get("subject") or "").strip()
        subject_type = str(
            entry.get("subject_type") or entry.get("type") or entry.get("entry_type") or "L"
        ).strip().upper()
        continuous = entry.get("continuous_slots")
        span = entry.get("span_periods")
        try:
            c_val = int(continuous) if continuous is not None else 1
        except (TypeError, ValueError):
            c_val = 1
        try:
            s_val = int(span) if span is not None else 1
        except (TypeError, ValueError):
            s_val = 1
        if c_val >= 2 or s_val >= 2:
            return True
        return ConstraintRules.is_lab_subject(subject_code, subject_type)

    @classmethod
    def _group_section_lab_pairs(
        cls, entries: List[Dict[str, Any]], indexes: List[int]
    ) -> Tuple[List[Tuple[int, int]], List[int]]:
        """
        Group multi-period lab entries into pairs (idx1, idx2) of 2-hour sessions.
        Any odd remainder or non-lab entries are returned as singletons.
        """
        lab_groups: Dict[Tuple[str, str], List[int]] = defaultdict(list)
        singletons: List[int] = []

        for index in indexes:
            entry = entries[index]
            if cls._is_lab_entry(entry):
                sub = str(
                    entry.get("subject_code") or entry.get("subject") or entry.get("subject_id") or ""
                ).strip()
                sec = str(entry.get("section_id") or entry.get("section") or "").strip()
                lab_groups[(sec, sub)].append(index)
            else:
                singletons.append(index)

        lab_pairs: List[Tuple[int, int]] = []
        for group in lab_groups.values():
            i = 0
            while i + 1 < len(group):
                lab_pairs.append((group[i], group[i + 1]))
                i += 2
            if i < len(group):
                singletons.append(group[i])

        return lab_pairs, singletons

    @classmethod
    def _repair_coordinates(
        cls,
        individual: List[Dict[str, Any]],
        available_coordinates: Optional[List[Tuple[str, int]]] = None,
    ) -> Optional[List[Dict[str, Any]]]:
        """Repair duplicate section slots without changing demand genes or their order."""
        coordinates = cls._normalize_coordinates(available_coordinates)
        if not coordinates or any(not isinstance(entry, dict) for entry in individual):
            return None
        entries = [dict(entry) for entry in individual]
        by_section: Dict[str, List[int]] = defaultdict(list)
        for index, entry in enumerate(entries):
            section = str(entry.get("section_id") or entry.get("section") or "").strip()
            if not section:
                return None
            by_section[section].append(index)

        days = ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")
        aliases = {"MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
                   "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT"}
        day_index = {day: index for index, day in enumerate(days)}
        coordinate_set = set(coordinates)
        derived_lab_starts = {
            p for (d, p) in coordinate_set
            if (d, p + 1) in coordinate_set
        }
        valid_lab_starts = derived_lab_starts or ConstraintRules.VALID_LAB_START_PERIODS

        for indexes in by_section.values():
            if len(indexes) > len(coordinates):
                return None
            preferences: Dict[int, Tuple[str, int]] = {}
            counts: Counter[Tuple[str, int]] = Counter()
            for index in indexes:
                entry = entries[index]
                raw_day = str(entry.get("day") or "MON").strip().upper()
                day = aliases.get(raw_day, raw_day[:3])
                try:
                    period = int(entry.get("period", 1))
                except (TypeError, ValueError):
                    period = 1
                preferred = (day, period)
                preferences[index] = preferred
                if preferred in coordinate_set:
                    counts[preferred] += 1

            occupied: Set[Tuple[str, int]] = set()
            lab_pairs, singletons = cls._group_section_lab_pairs(entries, indexes)

            # Phase 1: Preserve already valid, non-colliding consecutive lab pairs
            pending_lab_pairs: List[Tuple[int, int]] = []
            for idx1, idx2 in lab_pairs:
                c1 = preferences[idx1]
                c2 = preferences[idx2]
                day1, p1 = c1
                day2, p2 = c2
                is_valid_pair = (
                    day1 == day2
                    and p2 == p1 + 1
                    and p1 in valid_lab_starts
                    and c1 in coordinate_set
                    and c2 in coordinate_set
                    and c1 not in occupied
                    and c2 not in occupied
                    and counts[c1] == 1
                    and counts[c2] == 1
                )
                if is_valid_pair:
                    occupied.add(c1)
                    occupied.add(c2)
                    entries[idx1]["day"], entries[idx1]["period"] = c1
                    entries[idx2]["day"], entries[idx2]["period"] = c2
                    if entries[idx1].get("room"):
                        entries[idx2]["room"] = entries[idx1]["room"]
                else:
                    pending_lab_pairs.append((idx1, idx2))

            # Phase 2: Repair pending lab pairs to atomic (day, p) and (day, p+1) blocks
            for idx1, idx2 in pending_lab_pairs:
                old_day, old_period = preferences[idx1]
                if old_day not in day_index or not 1 <= old_period <= 24:
                    old_day, old_period = (coordinates[0][0], coordinates[0][1]) if coordinates else ("MON", 1)
                candidate_blocks = [
                    (c[0], c[1])
                    for c in coordinates
                    if c[1] in valid_lab_starts
                    and (c[0], c[1]) not in occupied
                    and (c[0], c[1] + 1) in coordinate_set
                    and (c[0], c[1] + 1) not in occupied
                ]
                if not candidate_blocks:
                    return None
                replacement_start = min(
                    candidate_blocks,
                    key=lambda coordinate: (
                        abs(day_index[coordinate[0]] - day_index[old_day]),
                        abs(coordinate[1] - old_period),
                        day_index[coordinate[0]],
                        coordinate[1],
                    ),
                )
                r_day, r_p = replacement_start
                entries[idx1]["day"], entries[idx1]["period"] = r_day, r_p
                entries[idx2]["day"], entries[idx2]["period"] = r_day, r_p + 1
                if entries[idx1].get("room"):
                    entries[idx2]["room"] = entries[idx1]["room"]
                occupied.add((r_day, r_p))
                occupied.add((r_day, r_p + 1))

            # Phase 3: Preserve already-unique valid singleton coordinates
            pending_singletons: List[int] = []
            for index in singletons:
                preferred = preferences[index]
                if preferred in coordinate_set and counts[preferred] == 1 and preferred not in occupied:
                    occupied.add(preferred)
                    entries[index]["day"], entries[index]["period"] = preferred
                else:
                    pending_singletons.append(index)

            # Phase 4: Repair pending singletons
            for index in pending_singletons:
                old_day, old_period = preferences[index]
                if old_day not in day_index or not 1 <= old_period <= 24:
                    old_day, old_period = (coordinates[0][0], coordinates[0][1]) if coordinates else ("MON", 1)
                choices = [coordinate for coordinate in coordinates if coordinate not in occupied]
                if not choices:
                    return None
                replacement = min(
                    choices,
                    key=lambda coordinate: (
                        abs(day_index[coordinate[0]] - day_index[old_day]),
                        abs(coordinate[1] - old_period),
                        day_index[coordinate[0]],
                        coordinate[1],
                    ),
                )
                entries[index]["day"], entries[index]["period"] = replacement
                occupied.add(replacement)

        return entries if cls._has_unique_section_coordinates(entries) else None

    @staticmethod
    def _has_unique_section_coordinates(entries: List[Dict[str, Any]]) -> bool:
        coordinates = [
            (str(entry.get("section_id") or entry.get("section") or "").strip().upper(),
             str(entry.get("day") or "").strip().upper()[:3], entry.get("period"))
            for entry in entries
        ]
        return (all(section and day and period is not None for section, day, period in coordinates)
                and len(set(coordinates)) == len(coordinates))

    def _tournament_select(
        self, evaluations: List[Tuple[List[Dict[str, Any]], Dict[str, Any]]], k: int = 3
    ) -> List[Dict[str, Any]]:
        competitors = random.sample(evaluations, min(k, len(evaluations)))
        competitors.sort(key=lambda x: x[1]["fitness_score"], reverse=True)
        return competitors[0][0]

    def _crossover(
        self, parent1: List[Dict[str, Any]], parent2: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        if len(parent1) <= 1:
            return [dict(e) for e in parent1]
        cut = random.randint(1, len(parent1) - 1)
        child = [dict(e) for e in parent1[:cut]] + [dict(e) for e in parent2[cut:]]
        return child

    def _mutate(
        self,
        individual: List[Dict[str, Any]],
        candidate_rooms: Optional[List[str]] = None,
        *,
        mutate_rooms: bool = True,
    ) -> List[Dict[str, Any]]:
        """Multi-dimensional genetic mutation perturbing period, day, or room allocation."""
        mutated = [dict(e) for e in individual]
        ts_days = list(dict.fromkeys(
            str(s.get("day", "")).strip().upper()[:3]
            for s in (getattr(self, "time_slots", None) or [])
            if s.get("day") and not s.get("is_blocked")
        ))
        ind_days = list(dict.fromkeys(
            str(e.get("day", "")).strip().upper()[:3]
            for e in individual
            if e.get("day")
        ))
        days = ts_days or ind_days or ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        rooms = ((candidate_rooms or list({str(e.get("room", "")).strip()
                                           for e in individual if e.get("room")}))
                 if mutate_rooms else [])

        by_section: Dict[str, List[int]] = defaultdict(list)
        for index, entry in enumerate(mutated):
            section = str(entry.get("section_id") or entry.get("section") or "").strip()
            if section:
                by_section[section].append(index)

        valid_lab_starts = sorted(
            ConstraintRules.derive_valid_lab_start_periods(getattr(self, "time_slots", None))
        )
        ts_periods = sorted({
            int(s["period"])
            for s in (getattr(self, "time_slots", None) or [])
            if isinstance(s.get("period"), int) and not s.get("is_blocked")
        })
        valid_periods = ts_periods or list(range(1, 9))
        lab_allowed_days = [d for d in days if d != "SAT"] if len(days) > 5 and "SAT" in days else list(days)

        for indexes in by_section.values():
            lab_pairs, singletons = self._group_section_lab_pairs(mutated, indexes)

            for idx1, idx2 in lab_pairs:
                if random.random() < self.mutation_rate:
                    roll = random.random()
                    if roll < 0.60 and valid_lab_starts:
                        p = random.choice(valid_lab_starts)
                        mutated[idx1]["period"] = p
                        mutated[idx2]["period"] = p + 1
                    elif roll < 0.85 and lab_allowed_days:
                        new_day = random.choice(lab_allowed_days)
                        mutated[idx1]["day"] = new_day
                        mutated[idx2]["day"] = new_day
                    elif rooms:
                        new_room = random.choice(rooms)
                        mutated[idx1]["room"] = new_room
                        mutated[idx2]["room"] = new_room

            for index in singletons:
                item = mutated[index]
                if random.random() < self.mutation_rate:
                    roll = random.random()
                    if roll < 0.60:
                        item["period"] = random.choice(valid_periods)
                    elif roll < 0.85:
                        stype = str(item.get("type") or item.get("entry_type") or item.get("subject_type") or "L").upper()
                        allowed_days = lab_allowed_days if stype in ("P", "LAB") else days
                        item["day"] = random.choice(allowed_days)
                    elif rooms:
                        item["room"] = random.choice(rooms)

        return mutated
