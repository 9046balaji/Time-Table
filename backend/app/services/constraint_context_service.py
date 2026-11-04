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
from backend.solver.custom_rules import CustomRule, parse_custom_rule

logger = logging.getLogger(__name__)


class ConstraintContextService:
    """
    Cached, database-backed provider for all domain constraints and entity topologies.
    Ensures zero hardcoding in solver constraints and multi-agent audits.
    """

    _cache_valid: bool = False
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
        cls._cache_valid = False

    @classmethod
    async def refresh_if_needed(cls, db: Optional[AsyncSession] = None, force: bool = False) -> None:
        """Loads all data from PostgreSQL tables if cache is cold or force is True."""
        if cls._cache_valid and not force:
            return

        if db is not None:
            await cls._load_from_db(db)
        else:
            async with async_session_factory() as session:
                await cls._load_from_db(session)

    @classmethod
    async def _load_from_db(cls, session: AsyncSession) -> None:
        try:
            from app.models.room import Room
            from app.models.section import Section
            from app.models.faculty import Faculty
            from app.models.combined_cohort import CombinedCohort
            from app.models.block_transit_cost import BlockTransitCost
            from app.models.institutional_slot_lock import InstitutionalSlotLock

            # 1. Rooms Classification, Blocks & Floors
            r_stmt = select(Room).where(Room.is_available == True)
            res_r = await session.execute(r_stmt)
            rooms = res_r.scalars().all()

            classrooms = set()
            labs = set()
            gpu_labs = set()
            room_blocks = {}
            room_floors = {}

            from solver.constraints import ConstraintRules

            for r in rooms:
                code_norm = str(r.code).strip().upper()
                rtype = str(r.room_type or "").lower()
                is_gpu = (
                    getattr(r, "gpu_capable", False)
                    or "AFTF" in code_norm
                    or "AFF" in code_norm
                    or code_norm in {"AFF-09", "AFF09", "AFF-10", "AFF10", "AFTF-7E", "AFTF7E", "AFTF-07E"}
                )
                is_practical = ConstraintRules.is_practical_eligible_room(code_norm)

                if is_gpu:
                    gpu_labs.add(code_norm)
                    labs.add(code_norm)
                elif "lab" in rtype or "practical" in rtype or "project" in rtype or is_practical:
                    labs.add(code_norm)

                if not ConstraintRules.is_dedicated_lab_only_room(code_norm, rtype):
                    classrooms.add(code_norm)

                # Track aliases if present
                for alias in (r.aliases or []):
                    a_norm = str(alias).strip().upper()
                    if is_gpu:
                        gpu_labs.add(a_norm)
                        labs.add(a_norm)
                    elif "lab" in rtype or "practical" in rtype or ConstraintRules.is_practical_eligible_room(a_norm):
                        labs.add(a_norm)
                    if not ConstraintRules.is_dedicated_lab_only_room(a_norm, rtype):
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
                    b_code = "NB"

                room_blocks[code_norm] = b_code
                try:
                    f_int = int(str(r.floor or "6").replace("Floor", "").strip())
                except ValueError:
                    f_int = 3 if "AFTF" in code_norm else 1
                room_floors[code_norm] = f_int

            cls._classroom_rooms = classrooms
            cls._lab_rooms = labs
            cls._gpu_lab_rooms = gpu_labs
            cls._room_to_block = room_blocks
            cls._room_to_floor = room_floors

            # 2. Section Anchor Rooms
            s_stmt = select(Section).where(Section.is_active == True)
            res_s = await session.execute(s_stmt)
            sections = res_s.scalars().all()
            anchors = {}
            for s in sections:
                if s.anchor_room_code:
                    anchors[s.name.strip().upper()] = s.anchor_room_code.strip().upper()
            cls._section_anchor_rooms = anchors

            # 3. Combined Cohorts
            cc_stmt = select(CombinedCohort).where(CombinedCohort.is_active == True)
            res_cc = await session.execute(cc_stmt)
            cohorts = res_cc.scalars().all()
            cls._combined_cohorts = [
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
            tc_stmt = select(BlockTransitCost)
            res_tc = await session.execute(tc_stmt)
            tcs = res_tc.scalars().all()
            t_map = {}
            for t in tcs:
                t_map[(t.from_block, t.to_block)] = t.penalty_cost
            cls._transit_costs = t_map

            # 5. Faculty Leadership & Workload Caps
            f_stmt = select(Faculty)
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
            cls._leadership_faculty = leaders
            cls._faculty_workload_caps = caps

            # 6. Institutional Slot Locks
            sl_stmt = select(InstitutionalSlotLock).where(InstitutionalSlotLock.is_active == True)
            res_sl = await session.execute(sl_stmt)
            locks = res_sl.scalars().all()
            cls._slot_locks = [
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
                c_stmt = select(ConstraintDefinition)
                res_c = await session.execute(c_stmt)
                defs = res_c.scalars().all()
                c_map = {}
                for d in defs:
                    params = {}
                    if d.parameters:
                        try:
                            params = json.loads(d.parameters)
                        except Exception:
                            params = {}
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
                cls._constraints_by_code = c_map
            except Exception as ce:
                logger.warning("Failed to load constraint_definitions: %s", ce)

            cls._cache_valid = True
            logger.info(
                "ConstraintContextService: Loaded %d classrooms, %d labs, %d anchors, %d combined cohorts, %d slot locks, %d constraints from PostgreSQL.",
                len(cls._classroom_rooms), len(cls._lab_rooms), len(cls._section_anchor_rooms),
                len(cls._combined_cohorts), len(cls._slot_locks), len(cls._constraints_by_code)
            )
        except Exception as ex:
            logger.warning("ConstraintContextService: Failed to query database, using fallbacks: %s", ex)

    # --- Synchronous Accessors with Graceful Fallback ---

    @classmethod
    def get_active_custom_rules(cls) -> list[tuple[CustomRule, int]]:
        rules = []
        for record in cls._constraints_by_code.values():
            if record["is_active"] and record.get("is_custom"):
                try:
                    rule = parse_custom_rule(record["type"], record["weight"], record["parameters"])
                except ValueError:
                    # Legacy custom records were metadata-only and may have arbitrary JSON.
                    logger.warning("Unsupported legacy custom constraint %s", record["code"])
                    continue
                rules.append((rule, record["weight"]))
        return rules

    @classmethod
    def get_classroom_rooms(cls) -> Set[str]:
        if cls._classroom_rooms:
            return cls._classroom_rooms
        # Fallback to defaults if DB not yet queried
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules._DEFAULT_CLASSROOM_ROOMS

    @classmethod
    def get_lab_rooms(cls) -> Set[str]:
        if cls._lab_rooms:
            return cls._lab_rooms
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules._DEFAULT_LAB_ROOMS

    @classmethod
    def get_section_anchor_rooms(cls) -> Dict[str, str]:
        if cls._section_anchor_rooms:
            return cls._section_anchor_rooms
        from backend.solver.combined_cohorts import _DEFAULT_SECTION_ANCHOR_ROOMS
        return _DEFAULT_SECTION_ANCHOR_ROOMS

    @classmethod
    def get_combined_cohorts(cls) -> List[Dict[str, Any]]:
        if cls._combined_cohorts:
            return cls._combined_cohorts
        from backend.solver.combined_cohorts import _DEFAULT_COMBINED_COHORTS
        return _DEFAULT_COMBINED_COHORTS

    @classmethod
    def get_transit_costs(cls) -> Dict[Tuple[str, str], int]:
        if cls._transit_costs:
            return cls._transit_costs
        from backend.solver.campus_spatial_matrix import _DEFAULT_TRANSIT_COST
        return _DEFAULT_TRANSIT_COST

    @classmethod
    def get_room_to_block(cls) -> Dict[str, str]:
        if cls._room_to_block:
            return cls._room_to_block
        from backend.solver.campus_spatial_matrix import _DEFAULT_ROOM_TO_BLOCK
        return _DEFAULT_ROOM_TO_BLOCK

    @classmethod
    def get_room_to_floor(cls) -> Dict[str, int]:
        if cls._room_to_floor:
            return cls._room_to_floor
        from backend.solver.campus_spatial_matrix import _DEFAULT_ROOM_TO_FLOOR
        return _DEFAULT_ROOM_TO_FLOOR

    @classmethod
    def get_leadership_faculty(cls) -> Set[str]:
        if cls._leadership_faculty:
            return cls._leadership_faculty
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules._DEFAULT_LEADERSHIP_FACULTY_NAMES

    @classmethod
    def get_faculty_max_hours(cls, faculty_name: str, designation: str = "Assistant Professor") -> int:
        fname = faculty_name.strip().upper()
        if fname in cls._faculty_workload_caps:
            return cls._faculty_workload_caps[fname]
        from backend.solver.constraints import ConstraintRules
        return ConstraintRules.get_max_faculty_hours(designation)

    @classmethod
    def get_slot_locks(cls) -> List[Dict[str, Any]]:
        return cls._slot_locks

    @classmethod
    def get_all_constraints(cls) -> Dict[str, Dict[str, Any]]:
        return cls._constraints_by_code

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
        return cls._constraints_by_code.get(code.upper())

    @classmethod
    def is_constraint_active(cls, code: str, default: bool = True) -> bool:
        rule = cls._constraints_by_code.get(code.upper())
        if rule is not None:
            return rule.get("is_active", default)
        return default

    @classmethod
    def get_constraint_weight(cls, code: str, default: int = 1000) -> int:
        rule = cls._constraints_by_code.get(code.upper())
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
        rule = cls._constraints_by_code.get(code.upper())
        if rule is not None:
            return rule.get("parameters", {})
        return {}


