"""
backend/app/services/handoff_guard.py
Handoff Loop Breaker & Dead-Letter Queue (DLQ) for Autonomous Multi-Agent Scheduling.

Detects and halts circular handoff loops (ping-ponging between agents, e.g.,
FacultyWorkloadAgent <-> VenueBlockAgent) and safely offloads stuck agent states
to a Dead-Letter Queue (DLQ) for Human-in-the-Loop (Dean / HoD) triage.
"""

import time
import uuid
import logging
from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class DeadLetterRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    timestamp: float = Field(default_factory=time.time)
    reason: str  # e.g., "CIRCULAR_HANDOFF_DETECTED", "MAX_HOPS_EXCEEDED", "UNRESOLVABLE_HARD_CONFLICT"
    handoff_path: List[str] = Field(default_factory=list)
    total_hops: int = 0
    failing_conflict: Dict[str, Any] = Field(default_factory=dict)
    state_snapshot: Dict[str, Any] = Field(default_factory=dict)
    status: str = "PENDING_TRIAGE"  # PENDING_TRIAGE | RESOLVED | DISMISSED
    resolution_notes: Optional[str] = None
    resolved_by: Optional[str] = None


class DeadLetterQueue:
    """
    In-memory and persistent Dead Letter Queue for failed multi-agent workflows.
    Ensures no state is dropped when an agent loop hits safety guardrails.
    """

    _records: Dict[str, DeadLetterRecord] = {}

    @classmethod
    def enqueue(
        cls,
        session_id: str,
        reason: str,
        handoff_path: List[str],
        failing_conflict: Optional[Dict[str, Any]] = None,
        state_snapshot: Optional[Dict[str, Any]] = None,
    ) -> DeadLetterRecord:
        record = DeadLetterRecord(
            session_id=session_id,
            reason=reason,
            handoff_path=list(handoff_path),
            total_hops=len(handoff_path),
            failing_conflict=failing_conflict or {},
            state_snapshot=state_snapshot or {},
        )
        cls._records[record.id] = record
        logger.error(
            f"[DeadLetterQueue] Enqueued DLQ record {record.id} for session {session_id}. "
            f"Reason: {reason}. Total hops: {record.total_hops}. Path: {' -> '.join(handoff_path)}"
        )
        return record

    @classmethod
    def get_pending(cls) -> List[DeadLetterRecord]:
        return [r for r in cls._records.values() if r.status == "PENDING_TRIAGE"]

    @classmethod
    def get_by_session(cls, session_id: str) -> List[DeadLetterRecord]:
        sid = session_id
        return [r for r in cls._records.values() if r.session_id == sid]

    @classmethod
    def resolve(cls, record_id: str, notes: str, resolved_by: str = "Dean") -> Optional[DeadLetterRecord]:
        if record_id in cls._records:
            rec = cls._records[record_id]
            rec.status = "RESOLVED"
            rec.resolution_notes = notes
            rec.resolved_by = resolved_by
            return rec
        return None

    @classmethod
    def clear_all(cls) -> None:
        cls._records.clear()


class HandoffLoopBreaker:
    """
    Guards multi-agent workflows against infinite negotiation recursion.
    Detects ping-pong cycles and enforces maximum traversal hop depth.
    """

    DEFAULT_MAX_HOPS: int = 8
    DEFAULT_CYCLE_WINDOW: int = 4

    def __init__(self, max_hops: int = DEFAULT_MAX_HOPS, cycle_window: int = DEFAULT_CYCLE_WINDOW):
        self.max_hops = max_hops
        self.cycle_window = cycle_window
        # Map: session_id -> list of visited agent names in sequence
        self._session_paths: Dict[str, List[str]] = {}

    def reset_session(self, session_id: str) -> None:
        sid = session_id
        if sid in self._session_paths:
            del self._session_paths[sid]

    def clear_all(self) -> None:
        self._session_paths.clear()

    def get_path(self, session_id: str) -> List[str]:
        return list(self._session_paths.get(session_id, []))

    def record_transition(
        self,
        session_id: str,
        from_agent: str,
        to_agent: str,
        conflict_context: Optional[Dict[str, Any]] = None,
        state_snapshot: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, Optional[str], Optional[DeadLetterRecord]]:
        """
        Record an agent handoff and evaluate whether a loop occurred.
        Returns: (is_safe: bool, failure_reason: Optional[str], dlq_record: Optional[DeadLetterRecord])
        """
        sid = session_id
        if sid not in self._session_paths:
            self._session_paths[sid] = [from_agent]

        path = self._session_paths[sid]
        path.append(to_agent)

        # 1. Check Maximum Hops Ceiling
        if len(path) > self.max_hops:
            reason = f"MAX_HOPS_EXCEEDED: Handoff depth of {len(path)} exceeded ceiling of {self.max_hops}"
            dlq = DeadLetterQueue.enqueue(
                session_id=sid,
                reason=reason,
                handoff_path=path,
                failing_conflict=conflict_context,
                state_snapshot=state_snapshot,
            )
            return False, reason, dlq

        # 2. Check 2-Agent Ping-Pong Loop (e.g. A -> B -> A -> B)
        if len(path) >= 4:
            if path[-1] == path[-3] and path[-2] == path[-4]:
                reason = (
                    f"CIRCULAR_PING_PONG_DETECTED: Oscillating cycle between '{path[-2]}' and '{path[-1]}' "
                    f"detected in path: {' -> '.join(path[-4:])}"
                )
                dlq = DeadLetterQueue.enqueue(
                    session_id=sid,
                    reason=reason,
                    handoff_path=path,
                    failing_conflict=conflict_context,
                    state_snapshot=state_snapshot,
                )
                return False, reason, dlq

        # 3. Check 3-Agent Circular Cycle (e.g. A -> B -> C -> A)
        if len(path) >= 6:
            if path[-1] == path[-4] and path[-2] == path[-5] and path[-3] == path[-6]:
                reason = (
                    f"TRIANGULAR_CYCLE_DETECTED: Repeating 3-agent cycle between "
                    f"['{path[-3]}', '{path[-2]}', '{path[-1]}'] detected"
                )
                dlq = DeadLetterQueue.enqueue(
                    session_id=sid,
                    reason=reason,
                    handoff_path=path,
                    failing_conflict=conflict_context,
                    state_snapshot=state_snapshot,
                )
                return False, reason, dlq

        return True, None, None


# Global singleton instance
handoff_guard = HandoffLoopBreaker()
