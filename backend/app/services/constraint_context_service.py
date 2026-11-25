"""
backend/app/services/constraint_context_service.py

Dynamic Database-Driven Constraint & Domain Context Provider.
Fetches all operational domain invariants directly from PostgreSQL:
- Classroom & Lab Venue Sets (rooms table)
- Section Anchor Venues (sections table)
- Cross-Section Combined Cohorts (combined_cohorts table)
- Campus Building Blocks & Transit Matrix (rooms & block_transit_costs tables)
- Faculty Leadership & Workload Caps (faculty table)
- Institutional Slot Locks (institutional_slot_locks table)
"""

import logging
from typing import Dict, Set, List, Tuple, Optional, Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import async_session_factory
from app.core.tenant_context import current_institution_id
from backend.solver.custom_rules import CustomRule, compile_active_custom_rules

logger = logging.getLogger(__name__)


# Baseline hard invariants are not runtime-disableable. Their current-semester
# values may be further constrained by approved policy coverage, but an
# ``is_active`` flag must never turn off the underlying hard safety rule.
NON_RELAXABLE_HARD_CONSTRAINT_CODES = frozenset(f"HC-{number:02d}" for number in range(1, 16))


class ConstraintContextService:
    """
    Cached, database-backed provider for all domain constraints and entity topologies.
    Ensures zero hardcoding in solver constraints and multi-agent audits.
    """

    _tenant_caches: Dict[int, Dict[str, Any]] = {}
    _classroom_rooms: Set[str] = set()
    _lab_rooms: Set[str] = set()
    _gpu_lab_rooms: Set[str] = set()
    _section_anchor_rooms: Dict[str, str] = {}
    _combined_cohorts: List[Dict[str, Any]] = []
    _transit_costs: Dict[Tuple[str, str], int] = {}
    _room_to_block: Dict[str, str] = {}
    _room_to_floor: Dict[str, int] = {}
    _leadership_faculty: Set[str] = set()
    _faculty_workload_caps: Dict[str, int] = {}
    _slot_locks: List[Dict[str, Any]] = []
    _constraints_by_code: Dict[str, Dict[str, Any]] = {}

    @classmethod
    def invalidate_cache(cls) -> None:
        """Call whenever rooms, sections, faculty, or cohort rules are mutated."""
        institution_id = current_institution_id()
        if institution_id is None:
            cls._tenant_caches.clear()
        else:
            cls._tenant_caches.pop(institution_id, None)

    @classmethod
    def _state(cls) -> Dict[str, Any]:
        institution_id = current_institution_id()
        if institution_id is None:
            return {}
        return cls._tenant_caches.get(institution_id, {})

    @classmethod
    async def refresh_if_needed(cls, db: Optional[AsyncSession] = None, force: bool = False) -> None:
        """Loads all data from PostgreSQL tables if cache is cold or force is True."""
        if db is not None:
            institution_id = db.info.get("institution_id")
            if not isinstance(institution_id, int) or institution_id < 1:
                raise ValueError("Constraint context refresh requires a tenant-scoped session")
            if institution_id in cls._tenant_caches and not force:
                return
            await cls._load_from_db(db)
        else:
            institution_id = current_institution_id()
            if institution_id is None:
                raise ValueError("Constraint context refresh requires an authenticated institution")
            if institution_id in cls._tenant_caches and not force:
                return
            async with async_session_factory() as session:
                session.info["institution_id"] = institution_id
                await cls._load_from_db(session)

    @classmethod
    async def _load_from_db(cls, session: AsyncSession) -> None:
        tenant_id: Optional[int] = None
        try:
            raw_inst_id = session.info.get("institution_id")
            if not isinstance(raw_inst_id, int) or raw_inst_id < 1:
                raise ValueError("Constraint context load requires a tenant-scoped session")
            tenant_id = raw_inst_id
            institution_id = raw_inst_id
            state: Dict[str, Any] = {}
            from app.models.room import Room
            from app.models.section import Section
            from app.models.faculty import Faculty
            from app.models.combined_cohort import CombinedCohort
            from app.models.block_transit_cost import BlockTransitCost
            from app.models.institutional_slot_lock import InstitutionalSlotLock

            # 1. Rooms Classification, Blocks & Floors
            r_stmt = select(Room).where(Room.institution_id == institution_id, Room.is_available == True)
            res_r = await session.execute(r_stmt)
            rooms = res_r.scalars().all()

            classrooms = set()
            labs = set()
            gpu_labs = set()
            canonical_classrooms = set()
            canonical_labs = set()
            canonical_gpu_labs = set()
            room_aliases: Dict[str, str] = {}
            room_blocks = {}
            room_floors = {}

            for r in rooms:
                code_norm = str(r.code).strip().upper()
                rtype = str(r.room_type or "").lower()
                is_gpu = bool(getattr(r, "gpu_capable", False) or rtype == "gpu_lab")
                is_practical = rtype in {"computer_lab", "gpu_lab", "project_room"}

                if is_gpu:
                    gpu_labs.add(code_norm)
                    canonical_gpu_labs.add(code_norm)
                    labs.add(code_norm)
                    canonical_labs.add(code_norm)
                elif is_practical:
                    labs.add(code_norm)
                    canonical_labs.add(code_norm)

                if not is_practical:
                    classrooms.add(code_norm)
                    canonical_classrooms.add(code_norm)

                # Track aliases if present for membership lookups without inflating canonical counts
                for alias in (r.aliases or []):
                    a_norm = str(alias).strip().upper()
                    if a_norm and a_norm != code_norm:
                        room_aliases[a_norm] = code_norm
                    if is_gpu:
                        gpu_labs.add(a_norm)
                        labs.add(a_norm)
                    elif is_practical:
                        labs.add(a_norm)
                    if not is_practical:
                        classrooms.add(a_norm)

                # Blocks & Floors
                blk = str(r.block or "NB")
                if "Aryabhatta" in blk or "U-Block" in blk or "NB" in blk or "Block-VI" in blk:
                    b_code = "NB"
                elif "Applied" in blk or "AFTF" in blk or "AFF" in blk or "AF" in blk:
                    b_code = "AF"
                elif "Divisional" in blk or "H-Block" in blk:
                    b_code = "HB"
                elif "Central Library" in blk or "Library" in blk or "Virtual" in blk:
                    b_code = "VIRTUAL"
                else:
                    b_code = "UNKNOWN"

                room_blocks[code_norm] = b_code
                try:
                    f_int = int(str(r.floor).replace("Floor", "").strip())
                except ValueError:
                    f_int = None
                if f_int is not None:
                    room_floors[code_norm] = f_int
                for alias in (r.aliases or []):
                    a_norm = str(alias).strip().upper()
                    room_blocks[a_norm] = b_code
                    if f_int is not None:
                        room_floors[a_norm] = f_int

            state["classroom_rooms"] = classrooms
            state["lab_rooms"] = labs
            state["gpu_lab_rooms"] = gpu_labs
            state["canonical_classroom_rooms"] = canonical_classrooms
            state["canonical_lab_rooms"] = canonical_labs
            state["canonical_gpu_lab_rooms"] = canonical_gpu_labs
            state["room_aliases"] = room_aliases
            state["room_to_block"] = room_blocks
            state["room_to_floor"] = room_floors

            # 2. Section Anchor Rooms
            s_stmt = select(Section).where(Section.institution_id == institution_id, Section.is_active == True)
            res_s = await session.execute(s_stmt)
            sections = res_s.scalars().all()
            anchors = {}
            for s in sections:
                if s.anchor_room_code:
                    anchors[s.name.strip().upper()] = s.anchor_room_code.strip().upper()
            state["section_anchor_rooms"] = anchors

            # 3. Combined Cohorts
            cc_stmt = select(CombinedCohort).where(CombinedCohort.institution_id == institution_id, CombinedCohort.is_active == True)
            res_cc = await session.execute(cc_stmt)
            cohorts = res_cc.scalars().all()
            state["combined_cohorts"] = [
                {
                    "id": c.code,
                    "primary_section": c.primary_section_name,
                    "secondary_sections": c.secondary_section_names,
                    "subject_name": c.subject_name or "",
                    "subject_code": c.subject_code,
                    "designated_room": c.designated_room_code,
                    "room_capacity_needed": c.room_capacity_needed,
                }
                for c in cohorts
            ]

            # 4. Block Transit Costs
            tc_stmt = select(BlockTransitCost).where(BlockTransitCost.institution_id == institution_id)
            res_tc = await session.execute(tc_stmt)
            tcs = res_tc.scalars().all()
            t_map = {}
            for t in tcs:
                t_map[(t.from_block, t.to_block)] = t.penalty_cost
            state["transit_costs"] = t_map

            # 5. Faculty Leadership & Workload Caps
            f_stmt = select(Faculty).where(Faculty.institution_id == institution_id)
            res_f = await session.execute(f_stmt)
            facs = res_f.scalars().all()
            leaders = set()
            caps = {}
            for f in facs:
                fname = f.name.strip().upper()
                caps[fname] = f.max_hours_per_week or 16
                admin = (f.admin_role or "").upper()
                cadre = (f.cadre or "").upper()
                desig = (f.designation or "").upper()
                if (
                    any(k in admin for k in ("DEAN", "HOD", "HEAD", "LEAD", "DIRECTOR"))
                    or "LEADERSHIP" in cadre
                    or any(k in desig for k in ("DEAN", "HOD", "HEAD"))
                ):
                    leaders.add(fname)
            state["leadership_faculty"] = leaders
            state["faculty_workload_caps"] = caps

            # 6. Institutional Slot Locks
            sl_stmt = select(InstitutionalSlotLock).where(InstitutionalSlotLock.institution_id == institution_id, InstitutionalSlotLock.is_active == True)
            res_sl = await session.execute(sl_stmt)
            locks = res_sl.scalars().all()
            state["slot_locks"] = [
                {
                    "lock_type": l.lock_type,
                    "day": l.day.upper(),
                    "period": l.period,
                    "target_year_level": l.target_year_level,
                    "description": l.description or ""
                }
                for l in locks
            ]

            # 7. Constraint Definitions (Dynamic Weights, Active Flags, and Parameters from Database)
            try:
                from app.models.constraint_definition import ConstraintDefinition
                import json
                c_stmt = select(ConstraintDefinition).where(ConstraintDefinition.institution_id == institution_id)
                res_c = await session.execute(c_stmt)
                defs = res_c.scalars().all()
                c_map = {}
                for d in defs:
                    params = {}
                    if d.parameters:
                        try:
                            params = json.loads(d.parameters)
                        except (ValueError, TypeError) as exc:
                            if d.is_active:
                                raise ValueError(f"Active constraint {d.code} has malformed JSON parameters") from exc
                            params = {}
                    if not isinstance(params, dict):
                        if d.is_active:
                            raise ValueError(f"Active constraint {d.code} requires an object parameter schema")
                        params = {}
                    if d.code.upper() in c_map:
                        raise ValueError(f"Constraint identity is ambiguous: {d.code.upper()}")
                    c_map[d.code.upper()] = {
                        "code": d.code.upper(),
                        "name": d.name,
                        "type": d.type,
                        "category": d.category,
                        "weight": d.weight,
                        "is_active": d.is_active,
                        "is_locked": d.is_locked,
                        "is_custom": d.is_custom,
                        "parameters": params,
                    }
                compile_active_custom_rules(c_map.values())
                state["constraints_by_code"] = c_map
            except Exception as ce:
                raise RuntimeError("Constraint definitions could not be loaded/compiled; solver configuration is unavailable") from ce

            cls._tenant_caches[institution_id] = state
            classroom_alias_count = len(state["classroom_rooms"] - state["canonical_classroom_rooms"])
            lab_alias_count = len(state["lab_rooms"] - state["canonical_lab_rooms"])
            logger.info(
                "ConstraintContextService: Loaded %d classrooms (%d aliases), %d labs (%d aliases), %d anchors, %d combined cohorts, %d slot locks, %d constraints from PostgreSQL.",
                len(state["canonical_classroom_rooms"]), classroom_alias_count,
                len(state["canonical_lab_rooms"]), lab_alias_count,
                len(state["section_anchor_rooms"]),
                len(state["combined_cohorts"]), len(state["slot_locks"]), len(state.get("constraints_by_code", {}))
            )
        except Exception as ex:
            # A failed force-refresh cannot leave an older, apparently valid
            # custom-rule snapshot available to a subsequent caller.
            if tenant_id is not None:
                cls._tenant_caches.pop(tenant_id, None)
            logger.exception("ConstraintContextService failed to load institution %s", tenant_id)
            raise RuntimeError(
                f"Could not load solver context for institution {tenant_id}"
            ) from ex

    # --- Synchronous Accessors with Graceful Fallback ---

    @classmethod
    def get_active_custom_rules(cls) -> list[tuple[CustomRule, int]]:
        return [(compiled.rule, compiled.weight) for compiled in cls.get_compiled_custom_rules()]

    @classmethod
    def get_compiled_custom_rules(cls):
        return compile_active_custom_rules(cls._state().get("constraints_by_code", {}).values())

    @classmethod
    def get_classroom_rooms(cls) -> Set[str]:
        state = cls._state()
        if "classroom_rooms" in state:
            return state["classroom_rooms"]
        if current_institution_id() is not None:
            return set()
        # Fallback to defaults if DB not yet queried
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules._DEFAULT_CLASSROOM_ROOMS

    @classmethod
    def get_lab_rooms(cls) -> Set[str]:
        state = cls._state()
        if "lab_rooms" in state:
            return state["lab_rooms"]
        if current_institution_id() is not None:
            return set()
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules._DEFAULT_LAB_ROOMS

    @classmethod
    def get_gpu_lab_rooms(cls) -> Set[str]:
        return cls._state().get("gpu_lab_rooms", set())

    @classmethod
    def get_canonical_classroom_rooms(cls) -> Set[str]:
        state = cls._state()
        if "canonical_classroom_rooms" in state:
            return state["canonical_classroom_rooms"]
        return cls.get_classroom_rooms()

    @classmethod
    def get_canonical_lab_rooms(cls) -> Set[str]:
        state = cls._state()
        if "canonical_lab_rooms" in state:
            return state["canonical_lab_rooms"]
        return cls.get_lab_rooms()

    @classmethod
    def get_canonical_gpu_lab_rooms(cls) -> Set[str]:
        state = cls._state()
        if "canonical_gpu_lab_rooms" in state:
            return state["canonical_gpu_lab_rooms"]
        return cls.get_gpu_lab_rooms()

    @classmethod
    def get_room_aliases(cls) -> Dict[str, str]:
        return cls._state().get("room_aliases", {})

    @classmethod
    def get_section_anchor_rooms(cls) -> Dict[str, str]:
        state = cls._state()
        if "section_anchor_rooms" in state:
            return state["section_anchor_rooms"]
        if current_institution_id() is not None:
            return {}
        from backend.solver.combined_cohorts import _DEFAULT_SECTION_ANCHOR_ROOMS
        return _DEFAULT_SECTION_ANCHOR_ROOMS

    @classmethod
    def get_combined_cohorts(cls) -> List[Dict[str, Any]]:
        state = cls._state()
        if "combined_cohorts" in state:
            return state["combined_cohorts"]
        if current_institution_id() is not None:
            return []
        from backend.solver.combined_cohorts import _DEFAULT_COMBINED_COHORTS
        return _DEFAULT_COMBINED_COHORTS

    @classmethod
    def get_transit_costs(cls) -> Dict[Tuple[str, str], int]:
        state = cls._state()
        if "transit_costs" in state:
            return state["transit_costs"]
        if current_institution_id() is not None:
            return {}
        from backend.solver.campus_spatial_matrix import _DEFAULT_TRANSIT_COST
        return _DEFAULT_TRANSIT_COST

    @classmethod
    def get_room_to_block(cls) -> Dict[str, str]:
        state = cls._state()
        if "room_to_block" in state:
            return state["room_to_block"]
        if current_institution_id() is not None:
            return {}
        from backend.solver.campus_spatial_matrix import _DEFAULT_ROOM_TO_BLOCK
        return _DEFAULT_ROOM_TO_BLOCK

    @classmethod
    def get_room_to_floor(cls) -> Dict[str, int]:
        state = cls._state()
        if "room_to_floor" in state:
            return state["room_to_floor"]
        if current_institution_id() is not None:
            return {}
        from backend.solver.campus_spatial_matrix import _DEFAULT_ROOM_TO_FLOOR
        return _DEFAULT_ROOM_TO_FLOOR

    @classmethod
    def get_leadership_faculty(cls) -> Set[str]:
        state = cls._state()
        if "leadership_faculty" in state:
            return state["leadership_faculty"]
        if current_institution_id() is not None:
            return set()
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules._DEFAULT_LEADERSHIP_FACULTY_NAMES

    @classmethod
    def get_faculty_max_hours(cls, faculty_name: str, designation: str = "Assistant Professor") -> int:
        fname = faculty_name.strip().upper()
        state = cls._state()
        if fname in state.get("faculty_workload_caps", {}):
            return state["faculty_workload_caps"][fname]
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules.get_max_faculty_hours(designation)

    @classmethod
    def get_slot_locks(cls) -> List[Dict[str, Any]]:
        return cls._state().get("slot_locks", [])

    @classmethod
    def get_all_constraints(cls) -> Dict[str, Dict[str, Any]]:
        return cls._state().get("constraints_by_code", {})

    @classmethod
    def get_year_daily_caps(cls) -> Dict[str, int]:
        """
        Dynamically fetches Year Daily Caps from QUOTA-01, QUOTA-02, QUOTA-03, and HC-12.
        Falls back to canonical defaults {"II": 6, "III": 8, "IV": 7}.
        """
        caps = {"II": 6, "III": 8, "IV": 7}
        # Check QUOTA-01..03
        q1 = cls.get_constraint_parameters("QUOTA-01")
        if "daily_cap" in q1:
            caps["II"] = int(q1["daily_cap"])
        q2 = cls.get_constraint_parameters("QUOTA-02")
        if "daily_cap" in q2:
            caps["III"] = int(q2["daily_cap"])
        q3 = cls.get_constraint_parameters("QUOTA-03")
        if "daily_cap" in q3:
            caps["IV"] = int(q3["daily_cap"])

        # Check HC-12 parameters as alternate override
        hc12 = cls.get_constraint_parameters("HC-12")
        if "year_2_daily_cap" in hc12:
            caps["II"] = int(hc12["year_2_daily_cap"])
        if "year_3_daily_cap" in hc12:
            caps["III"] = int(hc12["year_3_daily_cap"])
        if "year_4_daily_cap" in hc12:
            caps["IV"] = int(hc12["year_4_daily_cap"])
        return caps

    @classmethod
    def get_faculty_daily_cap(cls) -> int:
        """
        Dynamically fetches the hard daily teaching cap for instructors.
        Checked from SC-02 / HC-09 parameter 'max_daily_classes', default 5.
        """
        p_sc02 = cls.get_constraint_parameters("SC-02")
        if "max_daily_classes" in p_sc02:
            return int(p_sc02["max_daily_classes"])
        p_hc09 = cls.get_constraint_parameters("HC-09")
        if "max_daily_classes" in p_hc09:
            return int(p_hc09["max_daily_classes"])
        return 5

    @classmethod
    def get_faculty_fatigue_threshold(cls) -> int:
        """
        Dynamically fetches the soft daily fatigue threshold for instructors.
        Checked from SC-02 parameter 'fatigue_threshold', default 4.
        """
        p_sc02 = cls.get_constraint_parameters("SC-02")
        if "fatigue_threshold" in p_sc02:
            return int(p_sc02["fatigue_threshold"])
        return 4

    @classmethod
    def get_minors_honors_config(cls) -> Dict[str, Any]:
        """
        Dynamically fetches the allowed days and periods for Minors/Honors slots from HC-09.
        Default: primary_slot and secondary_slot (THU, MON) or days config.
        """
        p_hc09 = cls.get_constraint_parameters("HC-09")
        days = []
        periods = []
        if "primary_slot" in p_hc09 and isinstance(p_hc09["primary_slot"], dict):
            days.append(p_hc09["primary_slot"].get("day", "WED"))
            periods.extend(p_hc09["primary_slot"].get("periods", [7, 8]))
        if "secondary_slot" in p_hc09 and isinstance(p_hc09["secondary_slot"], dict):
            days.append(p_hc09["secondary_slot"].get("day", "THU"))
            periods.extend(p_hc09["secondary_slot"].get("periods", [7, 8]))
        if not days:
            days = p_hc09.get("days", ["WED", "THU"])
        if not periods:
            periods = p_hc09.get("periods", [7, 8])
        return {"days": [str(d).upper() for d in days], "periods": [int(p) for p in sorted(set(periods))]}

    @classmethod
    def get_slel_config(cls) -> Dict[str, Any]:
        """
        Dynamically fetches the allowed slots for 4th-Year Self/Experiential Learning from HC-10.
        Default: weekday morning periods [1, 2], saturday periods [6, 7, 8].
        """
        p_hc10 = cls.get_constraint_parameters("HC-10")
        periods = p_hc10.get("periods", [1, 2])
        sat_periods = p_hc10.get("sat_periods", [6, 7, 8])
        return {"periods": [int(p) for p in periods], "sat_periods": [int(p) for p in sat_periods]}

    @classmethod
    def get_ghost_booking_config(cls) -> Dict[str, Any]:
        """
        Dynamically fetches ghost booking reclaim parameters from VENUE-04.
        Default: headcount < 5, elapsed >= 10 mins, confidence_gate 0.92.
        """
        p_v04 = cls.get_constraint_parameters("VENUE-04")
        return {
            "headcount_threshold": int(p_v04.get("headcount_threshold", 5)),
            "elapsed_minutes_threshold": float(p_v04.get("elapsed_minutes_threshold", 10.0)),
            "confidence_gate": float(p_v04.get("confidence_gate", 0.92)),
        }

    @classmethod
    def get_constraint_rule(cls, code: str) -> Optional[Dict[str, Any]]:
        return cls._state().get("constraints_by_code", {}).get(code.upper())

    @classmethod
    def is_constraint_active(cls, code: str, default: bool = True) -> bool:
        normalized_code = (code or "").strip().upper()
        if normalized_code in NON_RELAXABLE_HARD_CONSTRAINT_CODES:
            return True
        rule = cls._state().get("constraints_by_code", {}).get(normalized_code)
        if rule is not None:
            return rule.get("is_active", default)
        return default

    @classmethod
    def get_constraint_weight(cls, code: str, default: int = 1000) -> int:
        rule = cls._state().get("constraints_by_code", {}).get(code.upper())
        if rule is not None:
            w = rule.get("weight")
            if w is not None:
                try:
                    return int(w)
                except (ValueError, TypeError):
                    return default
        return default

    @classmethod
    def get_constraint_parameters(cls, code: str) -> Dict[str, Any]:
        rule = cls._state().get("constraints_by_code", {}).get(code.upper())
        if rule is not None:
            return rule.get("parameters", {})
        return {}


