"""
Physical Room Allocator Service (P20 / Milestone 2).

Assigns physical rooms to scheduled timetable entries adhering to:
- HC-01: Room Exclusivity (at most 1 class per room per slot)
- HC-05: Venue Capacity Fit (capacity >= section enrollment)
- HC-06: Venue Type Compatibility (Labs -> computer_lab/gpu_lab, Theory -> classroom)
- HC-08: 2-Hour Practical Continuity (identical room across continuous hours)
- SC-05/SC-07: Anchor Room Locality (prefer section anchor classroom)
Read-only preview using per-slot Hopcroft-Karp matching; no global optimality or latency guarantee.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from solver.constraints import ConstraintRules
from solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner

logger = logging.getLogger(__name__)


@dataclass
class RoomAllocationResult:
    total_entries: int
    allocated_count: int
    unallocated_count: int
    room_utilization: Dict[str, int] = field(default_factory=dict)
    unallocated_bottlenecks: Dict[str, int] = field(default_factory=dict)
    assignments: Dict[int, int] = field(default_factory=dict)  # entry_id -> room_id
    concurrency_by_slot: Dict[Tuple[str, int], Dict[str, int]] = field(default_factory=dict)
    excluded_count: int = 0
    excluded_entry_ids: List[int] = field(default_factory=list)
    unallocated_entry_ids: List[int] = field(default_factory=list)


class PhysicalRoomAllocator:
    """Production physical room allocation engine."""

    @classmethod
    async def allocate_rooms_for_version(
        cls,
        db: AsyncSession,
        version_id: int,
        institution_id: int = 1,
    ) -> RoomAllocationResult:
        """Preview room allocations without writing or claiming global optimality."""
        if institution_id <= 0 or version_id <= 0:
            raise ValueError("Positive tenant and version identities required")
        owner = await db.execute(text("SELECT id FROM timetable_versions WHERE id=:vid AND institution_id=:inst_id"),
                                 {"vid": version_id, "inst_id": institution_id})
        if owner.scalar_one_or_none() is None:
            raise ValueError("Timetable version unavailable in this institution")

        # 1. Fetch all active physical rooms
        r_res = await db.execute(text("""
            SELECT id, code, room_type, capacity, block, floor, gpu_capable
            FROM rooms
            WHERE institution_id = :inst_id AND is_available = true
            ORDER BY room_type, code
        """), {"inst_id": institution_id})
        rooms = [dict(r._mapping) for r in r_res.fetchall()]
        room_by_id = {r["id"]: r for r in rooms}
        room_by_code = {ConstraintRules.canonical_room_code(r["code"]): r for r in rooms}

        # 2. Fetch sections
        sec_res = await db.execute(text("""
            SELECT id, name, strength as student_count, anchor_room_code
            FROM sections
            WHERE institution_id = :inst_id AND is_active = true
        """), {"inst_id": institution_id})
        sections = {r.id: dict(r._mapping) for r in sec_res.fetchall()}

        # 3. Fetch version entries
        te_res = await db.execute(text("""
            SELECT te.id, te.section_id, te.subject_id, te.time_slot_id, te.entry_type,
                   ts.day, ts.period,
                   sec.name as section_name, sec.strength as student_count, sec.anchor_room_code,
                   sub.code as subject_code, sub.full_name as subject_name, sub.slot_type, sub.is_lab, sub.gpu_required
            FROM timetable_entries te
            JOIN time_slots ts ON ts.id = te.time_slot_id AND ts.institution_id = te.institution_id
            JOIN sections sec ON sec.id = te.section_id AND sec.institution_id = te.institution_id
            JOIN subjects sub ON sub.id = te.subject_id AND sub.institution_id = te.institution_id
            WHERE te.timetable_version_id = :vid AND te.institution_id = :inst_id
            ORDER BY ts.day, ts.period, te.section_id
        """), {"vid": version_id, "inst_id": institution_id})
        entries = [dict(r._mapping) for r in te_res.fetchall()]

        return preview_room_allocation(entries, rooms)


def preview_room_allocation(entries, rooms):
        """Pure conservative preview, accounting for every entry.

        Practical continuity requires exact section/subject/day identity. A
        room is reserved at both coordinates before another session can use it.
        """
        room_by_id = {r["id"]: r for r in rooms}
        room_by_code = {ConstraintRules.canonical_room_code(r["code"]): r for r in rooms}
        if len({e["id"] for e in entries}) != len(entries):
            raise ValueError("Duplicate entry identity")
        if len({(e["section_id"], e["day"], e["period"]) for e in entries}) != len(entries):
            raise ValueError("Section overlap in allocation input")
        def is_practical(e):
            kind = str(e.get("entry_type") or "").strip().upper()
            st = str(e.get("slot_type") or "").strip().upper()
            code = str(e.get("subject_code") or "").strip().upper()
            if kind in ("P", "LAB", "PRACTICAL"):
                return True
            if kind in ("L", "T", "THEORY", "TUTORIAL"):
                return code.endswith("(P)")
            return st in ("P", "LAB", "PRACTICAL") or bool(e.get("is_lab"))

        # Pools (normalize room_type to lowercase and align with ConstraintRules)
        lab_types = {"lab", "computer_lab", "gpu_lab", "project_lab"}
        classroom_types = {"classroom", "lecture_hall", "seminar_hall"}
        lab_rooms = [r for r in rooms if str(r.get("room_type") or "").strip().lower() in lab_types]
        classrooms = [r for r in rooms if str(r.get("room_type") or "").strip().lower() in classroom_types]

        slot_entries = defaultdict(list)
        for e in entries:
            slot_entries[(e["day"], e["period"])].append(e)

        lab_fixed_rooms = {}
        reserved = set()
        excluded = set()
        # Pair only an exact course's adjacent practical periods, never three.
        practical_rows = defaultdict(list)
        continuation = {}
        predecessor = {}
        invalid_labs = set()
        for e in entries:
            if is_practical(e):
                practical_rows[(e["section_id"], e["subject_id"], e["day"])].append(e)
        for rows in practical_rows.values():
            runs = []
            for e in sorted(rows, key=lambda e: e["period"]):
                if runs and e["period"] == runs[-1][-1]["period"] + 1:
                    runs[-1].append(e)
                else:
                    runs.append([e])
            for run in runs:
                if len(run) > 2 or (len(run) >= 1 and run[0]["period"] not in (1, 3, 4, 6, 7)):
                    invalid_labs.update(e["id"] for e in run)
                elif len(run) == 2:
                    continuation[run[0]["id"]] = run[1]
                    predecessor[run[1]["id"]] = run[0]["id"]
        allocated_rooms: Dict[int, int] = {}
        unallocated_entries: List[Dict[str, Any]] = []
        room_utilization: Dict[str, int] = defaultdict(int)
        bottlenecks: Dict[str, int] = defaultdict(int)
        concurrency_map: Dict[Tuple[str, int], Dict[str, int]] = {}

        for (day, period) in sorted(slot_entries.keys()):
            batch = slot_entries[(day, period)]
            used_room_ids_in_slot: Set[int] = set()

            # Record concurrency metrics
            labs_in_slot = sum(1 for e in batch if is_practical(e))
            theory_in_slot = sum(1 for e in batch if not is_practical(e) and e["entry_type"] in ("L", "T", "THEORY", "TUTORIAL"))
            concurrency_map[(day, period)] = {"labs": labs_in_slot, "theory": theory_in_slot, "total": len(batch)}

            # Step A: 2nd hour continuity for 2-hour labs
            for e in batch:
                is_lab = is_practical(e)
                if is_lab and period in (2, 4, 5, 7, 8):
                    prev_lab_room = lab_fixed_rooms.get(e["id"])
                    if prev_lab_room:
                        allocated_rooms[e["id"]] = prev_lab_room
                        used_room_ids_in_slot.add(prev_lab_room)
                        room_code = str(room_by_id[prev_lab_room]["code"])
                        room_utilization[room_code] += 1
                        continue

            # Step B: Fresh sessions
            remaining_sessions = [e for e in batch if e["id"] not in allocated_rooms]
            avail_classrooms = [r for r in classrooms if r["id"] not in used_room_ids_in_slot]
            avail_labs = [r for r in lab_rooms if r["id"] not in used_room_ids_in_slot]

            session_keys = [str(e["id"]) for e in remaining_sessions]
            e_by_key = {str(e["id"]): e for e in remaining_sessions}
            adj: Dict[str, List[str]] = {}

            for s_key in session_keys:
                e = e_by_key[s_key]
                is_lab = is_practical(e)
                successor = continuation.get(e["id"])
                is_gpu = bool(e.get("gpu_required") or (successor and successor.get("gpu_required")))
                entry_type = str(e.get("entry_type") or "").strip().upper()
                slot_type = str(e.get("slot_type") or "").strip().upper()
                sub_code = str(e.get("subject_code") or "").strip().upper()
                sec_count = e.get("student_count")
                req_cap = int(sec_count) if isinstance(sec_count, (int, float)) and not isinstance(sec_count, bool) else 0
                is_virtual = (
                    ConstraintRules.is_self_directed_subject(entry_type, sub_code)
                    or ConstraintRules.is_self_directed_subject(slot_type, sub_code)
                )

                if is_virtual:
                    excluded.add(e["id"])
                    adj[s_key] = []
                    continue

                if e["id"] in invalid_labs or e["id"] in predecessor:
                    adj[s_key] = []
                    continue

                def _cap_ok(r: Dict[str, Any]) -> bool:
                    rcap = r.get("capacity")
                    if not isinstance(rcap, (int, float)) or isinstance(rcap, bool):
                        return req_cap == 0
                    return rcap >= req_cap

                candidate_rooms: List[Dict[str, Any]] = []
                if is_gpu:
                    candidate_rooms = [r for r in avail_labs if r.get("gpu_capable") and _cap_ok(r)]
                elif is_lab:
                    candidate_rooms = [r for r in avail_labs if _cap_ok(r)]
                else:
                    anchor_code = ConstraintRules.canonical_room_code(e.get("anchor_room_code"))
                    anchor_r = room_by_code.get(anchor_code) if anchor_code else None
                    is_prog_tut = entry_type in ("T", "TUTORIAL") and ConstraintRules.is_programming_tutorial(sub_code)
                    fallback_pool = (avail_classrooms + avail_labs) if is_prog_tut else avail_classrooms
                    if (
                        anchor_r
                        and str(anchor_r.get("room_type") or "").strip().lower() in classroom_types
                        and anchor_r["id"] not in used_room_ids_in_slot
                        and _cap_ok(anchor_r)
                    ):
                        candidate_rooms = [anchor_r] + [r for r in fallback_pool if r["id"] != anchor_r["id"] and _cap_ok(r)]
                    else:
                        candidate_rooms = [r for r in fallback_pool if _cap_ok(r)]

                successor = continuation.get(e["id"])
                candidate_rooms = [r for r in candidate_rooms if (r["id"],day,period) not in reserved and (successor is None or (r["id"],day,successor["period"]) not in reserved)]
                adj[s_key] = [str(r["id"]) for r in candidate_rooms]

            # Hopcroft-Karp Maximum Bipartite Matching
            room_keys = [str(r["id"]) for r in rooms if r["id"] not in used_room_ids_in_slot]
            assigner = HopcroftKarpRoomAssigner(
                sessions=[k for k in session_keys if e_by_key[k]["id"] not in excluded],
                rooms=room_keys,
                compatibility_graph=adj,
            )
            _, matched, unplaced = assigner.compute_max_matching()

            for s_key, r_id_str in matched.items():
                r_id = int(r_id_str)
                e = e_by_key[s_key]
                allocated_rooms[e["id"]] = r_id
                used_room_ids_in_slot.add(r_id)
                room_code = str(room_by_id[r_id]["code"])
                room_utilization[room_code] += 1

                reserved.add((r_id,day,period))
                successor = continuation.get(e["id"])
                if is_practical(e) and successor:
                    lab_fixed_rooms[successor["id"]] = r_id
                    reserved.add((r_id,day,successor["period"]))

            for s_key in unplaced:
                unallocated_entries.append(e_by_key[s_key])
                e = e_by_key[s_key]
                if is_practical(e):
                    bottlenecks["lab_capacity_exceeded"] += 1
                else:
                    bottlenecks["classroom_capacity_exceeded"] += 1

        if len(allocated_rooms) + len(unallocated_entries) + len(excluded) != len(entries):
            raise ValueError("Allocation accounting mismatch")
        by_id = {e["id"]: e for e in entries}
        coordinates = [(rid,by_id[eid]["day"],by_id[eid]["period"]) for eid,rid in allocated_rooms.items()]
        if len(set(coordinates)) != len(coordinates):
            raise ValueError("Room overlap in allocation output")
        return RoomAllocationResult(
            total_entries=len(entries),
            allocated_count=len(allocated_rooms),
            unallocated_count=len(unallocated_entries),
            room_utilization=dict(room_utilization),
            unallocated_bottlenecks=dict(bottlenecks),
            assignments=allocated_rooms,
            concurrency_by_slot=concurrency_map,
            excluded_count=len(excluded), excluded_entry_ids=sorted(excluded),
            unallocated_entry_ids=sorted(e["id"] for e in unallocated_entries),
        )
