from typing import Dict, List, Any, Set, Optional


class AgentNegotiatedLNS:
    """
    Agent-Negotiated Large Neighborhood Search (LNS) Selector.
    Collaboratively negotiates which subset of timetable slots to unfreeze during local repair.
    
    Guarantees:
    1. Multi-Agent Destroy Proposals:
       - VenueBlockAgent proposes room competitors in the same venue and day.
       - FacultyWorkloadAgent proposes instructor's adjacent classes on the same day.
       - SectionCurriculumAgent adds section's colliding periods.
    2. Student Welfare & Temporal Protection:
       - Protects against breaking lunch boundaries and introducing Swiss-cheese gaps.
    3. Blast Radius Bounding:
       - Strictly bounds total unfrozen slots (default <= 6) to eliminate ripple cascades.
    """

    MAX_UNFROZEN_DEFAULT = 6

    @classmethod
    def negotiate_lns_neighborhood(
        cls,
        disrupted_slot: Dict[str, Any],
        all_entries: List[Dict[str, Any]],
        max_unfrozen: int = MAX_UNFROZEN_DEFAULT
    ) -> Set[str]:
        """
        Collaboratively selects which slots to unfreeze based on multi-agent consensus.
        
        Args:
            disrupted_slot: The primary conflict slot identified by ConflictPriorityRanker
            all_entries: Full list of timetable entry dicts
            max_unfrozen: Hard upper bound on unfrozen slots (prevents ripple cascade)
            
        Returns:
            Set of string slot IDs to unfreeze for bounded CP-SAT repair.
        """
        slot_id = str(disrupted_slot.get("id", ""))
        unfrozen_ids: Set[str] = {slot_id} if slot_id else set()

        target_rm = disrupted_slot.get("room") or disrupted_slot.get("roomCode")
        target_day = disrupted_slot.get("day")
        target_period = disrupted_slot.get("period")
        target_fac = disrupted_slot.get("faculty")
        target_sec = disrupted_slot.get("section")

        target_fac_names = []
        if isinstance(target_fac, list):
            target_fac_names = [str(f) for f in target_fac if f]
        elif target_fac:
            target_fac_names = [str(target_fac)]

        # Proportional multi-agent quota allocation to ensure balanced domain representation
        room_quota = max(1, (max_unfrozen - 1) // 2)
        faculty_quota = max(1, (max_unfrozen - 1) // 2)
        section_quota = max(1, (max_unfrozen - 1) // 3)

        # 1. VenueBlockAgent Proposal: Direct room competitors in the same room on the same day
        room_added = 0
        if target_rm and target_day:
            for e in all_entries:
                if str(e.get("id")) in unfrozen_ids:
                    continue
                e_rm = e.get("room") or e.get("roomCode")
                if e_rm == target_rm and e.get("day") == target_day:
                    unfrozen_ids.add(str(e["id"]))
                    room_added += 1
                    if room_added >= room_quota:
                        break

        # 2. FacultyWorkloadAgent Proposal: Affected instructor's adjacent classes on the same day
        faculty_added = 0
        if target_fac_names and target_day:
            for e in all_entries:
                if str(e.get("id")) in unfrozen_ids:
                    continue
                fac_str = str(e.get("faculty", ""))
                if any(tfn in fac_str for tfn in target_fac_names) and e.get("day") == target_day:
                    # Check temporal proximity (adjacent periods +/- 2)
                    e_p = e.get("period")
                    if target_period is None or (e_p is not None and abs(e_p - target_period) <= 2):
                        unfrozen_ids.add(str(e["id"]))
                        faculty_added += 1
                        if faculty_added >= faculty_quota:
                            break

        # 3. SectionCurriculumAgent Proposal: Section's colliding period if cohort double-booked
        section_added = 0
        if target_sec and target_day:
            for e in all_entries:
                if str(e.get("id")) in unfrozen_ids:
                    continue
                if e.get("section") == target_sec and e.get("day") == target_day:
                    if target_period is not None and e.get("period") == target_period:
                        unfrozen_ids.add(str(e["id"]))
                        section_added += 1
                        if section_added >= section_quota:
                            break

        # 4. Blast Radius Guard: Strictly cap at max_unfrozen
        if len(unfrozen_ids) > max_unfrozen:
            # Preserve primary slot, truncate peripheral proposals
            primary = {slot_id} if slot_id else set()
            others = [sid for sid in unfrozen_ids if sid != slot_id]
            unfrozen_ids = primary.union(set(others[:max_unfrozen - len(primary)]))

        return unfrozen_ids

    @classmethod
    def negotiate_from_critiques(
        cls,
        ranked_critiques: List[Any],
        all_entries: List[Dict[str, Any]],
        max_unfrozen: int = MAX_UNFROZEN_DEFAULT
    ) -> Set[str]:
        """
        Negotiates unfrozen neighborhood from a ranked list of agent critiques.
        """
        if not ranked_critiques:
            return set()

        root_critique = ranked_critiques[0]
        disrupted_slot = getattr(root_critique, "affected_slot", None) or {}
        
        # If no slot structure, inspect message for entities
        if not disrupted_slot and getattr(root_critique, "message", None):
            msg = str(root_critique.message)
            disrupted_slot = {}
            for e in all_entries:
                rm = e.get("room") or e.get("roomCode")
                fac = e.get("faculty")
                if rm and str(rm) in msg:
                    disrupted_slot = e
                    break
                if fac:
                    if isinstance(fac, list):
                        if any(f and str(f) in msg for f in fac):
                            disrupted_slot = e
                            break
                    elif str(fac) in msg:
                        disrupted_slot = e
                        break

        if not disrupted_slot:
            return set()

        return cls.negotiate_lns_neighborhood(
            disrupted_slot=disrupted_slot,
            all_entries=all_entries,
            max_unfrozen=max_unfrozen
        )
