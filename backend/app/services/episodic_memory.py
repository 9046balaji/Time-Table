"""
backend/app/services/episodic_memory.py
Episodic Memory & Verbal Reflexion Buffer for Autonomous Timetable Scheduling.

Stores historical conflict resolutions, failed solver attempts, and verbal self-critiques (Reflexion)
to ensure that the ReAct solver and Master Arbiter never repeat past mistakes (e.g., attempting
to place a 3-hour lab across lunch or re-assigning overloaded faculty).
"""

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional, Set
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class EpisodicMemoryRecord(BaseModel):
    """
    A single episodic memory record encapsulating a scheduling conflict encounter,
    the attempted action, outcome, and verbal self-critique.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    conflict_type: str  # e.g., "HC-01_ROOM", "HC-02_FACULTY", "HC-08_LAB_LUNCH", etc.
    signature: str  # Compact hash or normalized string of conflict attributes
    disrupted_slot: Dict[str, Any] = Field(default_factory=dict)
    attempted_action: str  # e.g., "MOVE_SLOT", "SWAP_ROOM", "SWAP_FACULTY", "LNS_REPAIR"
    action_parameters: Dict[str, Any] = Field(default_factory=dict)
    success: bool
    clash_count_before: int = 0
    clash_count_after: int = 0
    verbal_critique: str  # Reflexion: qualitative analysis of why it succeeded or failed
    generalized_rule: str  # Distilled actionable constraint rule to prevent repeat mistakes
    context_tags: List[str] = Field(default_factory=list)


class EpisodicMemoryBuffer:
    """
    In-memory and file-backed episodic memory buffer for reflexive learning.
    Provides relevance-based semantic/heuristic retrieval for ReAct agent prompts.
    """

    MAX_RECORDS: int = 500

    def __init__(self, persistence_path: Optional[str] = None):
        self.persistence_path = persistence_path
        self._records: List[EpisodicMemoryRecord] = []
        self._seed_foundational_memories()
        if self.persistence_path and os.path.exists(self.persistence_path):
            self.load_from_disk()

    def _seed_foundational_memories(self) -> None:
        """Seed verified institutional rules into memory buffer as foundational reflections."""
        foundational = [
            EpisodicMemoryRecord(
                conflict_type="HC-08_LAB_LUNCH",
                signature="LAB_3H_PERIOD_4_SPLIT",
                disrupted_slot={"is_lab": True, "duration": 3, "period": 4},
                attempted_action="MOVE_SLOT",
                action_parameters={"target_period": 4},
                success=False,
                clash_count_before=1,
                clash_count_after=2,
                verbal_critique="Attempted to place a 3-hour practical starting at Period 4 (11:00-11:50). This crossed the mandatory institutional lunch break (12:40-13:40), generating severe HC-08 violations.",
                generalized_rule="3-hour lab practicals must strictly start ONLY at Period 3 (10:10) or Period 6 (13:40). Never start at Period 4 or Period 7.",
                context_tags=["lab", "lunch", "hc-08", "duration-3"]
            ),
            EpisodicMemoryRecord(
                conflict_type="HC-11_LEADERSHIP_MORNING",
                signature="LEADERSHIP_P1_P2_DEAN_HOD",
                disrupted_slot={"cadre": "DEAN", "period": 1},
                attempted_action="SCHEDULE_LECTURE",
                action_parameters={"period": 1},
                success=False,
                clash_count_before=1,
                clash_count_after=1,
                verbal_critique="Assigned administrative leader (Dean/HoD) to Period 1 lecture. Violates statutory zero-teaching constraint in morning executive slots (08:15-09:55 AM).",
                generalized_rule="Deans, HoDs, and Academic Leads have 0.0% teaching in P1-P2. Schedule them strictly at Period 3 or later.",
                context_tags=["leadership", "dean", "hod", "hc-11", "morning"]
            ),
            EpisodicMemoryRecord(
                conflict_type="HC-10_4TH_YEAR_SL_EL",
                signature="YR4_CORE_LECTURE_P1_P2",
                disrupted_slot={"year": 4, "period": 2},
                attempted_action="SCHEDULE_THEORY",
                action_parameters={"period": 2},
                success=False,
                clash_count_before=1,
                clash_count_after=1,
                verbal_critique="Attempted to schedule regular theory class in 4th Year Period 2. 4th Year P1-P2 slots are exclusively locked for Self-Learning / Experiential Learning (SL/EL).",
                generalized_rule="4th Year students cannot have core lectures in P1-P2 on Mon-Sat. Only SL/EL or project courses allowed.",
                context_tags=["year4", "sl_el", "hc-10", "morning"]
            ),
            EpisodicMemoryRecord(
                conflict_type="HC-09_MINORS_HONORS",
                signature="MINORS_HONORS_P3_P4",
                disrupted_slot={"subject_type": "HONORS", "day": "WED", "period": 3},
                attempted_action="SCHEDULE_HONORS",
                action_parameters={"day": "WED", "period": 3},
                success=False,
                clash_count_before=1,
                clash_count_after=1,
                verbal_critique="Scheduled Minors/Honors subject at Wednesday P3. Institution-wide cross-department sync requires Minors/Honors strictly on Wed P7-P8 and Thu P7-P8.",
                generalized_rule="Minors and Honors courses must only be placed in Wednesday P7-P8 or Thursday P7-P8.",
                context_tags=["minors", "honors", "hc-09", "wednesday", "thursday"]
            ),
            EpisodicMemoryRecord(
                conflict_type="HC-01_ROOM",
                signature="ROOM_OVERLAP_RESOLVED_BY_LNS",
                disrupted_slot={"room": "NB607", "day": "MON", "period": 3},
                attempted_action="LNS_REPAIR",
                action_parameters={"target_room": "NB608"},
                success=True,
                clash_count_before=1,
                clash_count_after=0,
                verbal_critique="Resolved room overlap in NB607 by reallocating to parallel section classroom NB608 on the same floor with matching 70-student capacity.",
                generalized_rule="When resolving room collisions, prioritize rooms in the same building wing with equal or greater capacity.",
                context_tags=["room", "nb607", "hc-01", "lns_success"]
            )
        ]
        self._records.extend(foundational)

    def record_experience(self, record: EpisodicMemoryRecord) -> None:
        """Stores a new experience and maintains capacity."""
        self._records.append(record)
        if len(self._records) > self.MAX_RECORDS:
            # Prune oldest non-foundational entries
            self._records.pop(5)  # Preserve the initial 5 foundational seeds
        if self.persistence_path:
            self.save_to_disk()

    def search_relevant_memories(
        self,
        conflict_type: str,
        context: Dict[str, Any],
        limit: int = 3
    ) -> List[EpisodicMemoryRecord]:
        """
        Retrieves top relevant episodic memories based on conflict type and context token similarity.
        """
        norm_type = conflict_type.upper()
        context_tokens: Set[str] = set()
        for k, v in context.items():
            if isinstance(v, str):
                context_tokens.update(v.upper().replace("-", " ").replace("_", " ").split())
            elif isinstance(v, (int, float)):
                context_tokens.add(str(v))

        scored_records: List[tuple[float, EpisodicMemoryRecord]] = []
        for rec in self._records:
            score = 0.0
            # Conflict type match
            if rec.conflict_type.upper() in norm_type or norm_type in rec.conflict_type.upper():
                score += 3.0

            # Token overlap in signature and tags
            rec_tokens = set(rec.signature.upper().replace("_", " ").split())
            rec_tokens.update(t.upper() for t in rec.context_tags)
            overlap = context_tokens.intersection(rec_tokens)
            score += len(overlap) * 0.8

            # Slightly favor records that provide clear warnings or verified successes
            if not rec.success:
                score += 0.5  # Critical warnings are essential to prevent mistakes
            else:
                score += 0.3

            if score > 0.5:
                scored_records.append((score, rec))

        scored_records.sort(key=lambda x: x[0], reverse=True)
        return [r for _, r in scored_records[:limit]]

    def synthesize_guidance_prompt(
        self,
        conflict_type: str,
        context: Dict[str, Any]
    ) -> str:
        """
        Generates a concise prompt addendum of lessons learned and cautionary advice
        for the ReAct thought loop.
        """
        relevant = self.search_relevant_memories(conflict_type, context, limit=3)
        if not relevant:
            return "No previous episodic memories found for this conflict pattern."

        lines = ["### Episodic Reflection & Lessons Learned:"]
        for i, rec in enumerate(relevant, 1):
            status = "CRITIQUE (Past Failure)" if not rec.success else "GUIDELINE (Past Success)"
            lines.append(f"{i}. [{status}] {rec.conflict_type}: {rec.verbal_critique}")
            lines.append(f"   *Rule:* {rec.generalized_rule}")
        return "\n".join(lines)

    def save_to_disk(self) -> None:
        """Persists records to disk as JSON."""
        if not self.persistence_path:
            return
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.persistence_path)), exist_ok=True)
            data = [r.model_dump() for r in self._records]
            with open(self.persistence_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to persist episodic memory: {e}")

    def load_from_disk(self) -> None:
        """Loads records from disk."""
        if not self.persistence_path or not os.path.exists(self.persistence_path):
            return
        try:
            with open(self.persistence_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            loaded = [EpisodicMemoryRecord(**item) for item in data]
            # Merge with foundational seeds
            existing_ids = {r.id for r in self._records}
            for l in loaded:
                if l.id not in existing_ids:
                    self._records.append(l)
        except Exception as e:
            logger.warning(f"Failed to load episodic memory: {e}")


# Global default instance
_default_memory_buffer: Optional[EpisodicMemoryBuffer] = None


def get_episodic_memory_buffer() -> EpisodicMemoryBuffer:
    """Returns the singleton episodic memory buffer instance."""
    global _default_memory_buffer
    if _default_memory_buffer is None:
        cache_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "models", "laya-typed-decisions", "episodic_memory.json"
        )
        _default_memory_buffer = EpisodicMemoryBuffer(persistence_path=cache_path)
    return _default_memory_buffer
