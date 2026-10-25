"""
backend/app/services/token_governor.py
Token Spend Governor & Cost Circuit Breaker for Autonomous AI Agents.

Provides real-time token tracking, per-session financial cost ceilings,
and a 3-state circuit breaker (CLOSED, OPEN, HALF_OPEN) to prevent runaway
reasoning loops from burning API budgets.
"""

import time
import logging
from enum import Enum
from typing import Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):
    CLOSED = "CLOSED"        # Normal operation: requests allowed
    OPEN = "OPEN"            # Tripped: all external LLM calls blocked
    HALF_OPEN = "HALF_OPEN"  # Recovery probe: single limited test allowed


# Cost per 1M tokens (USD) - Pricing for Gemini 1.5 Pro / Flash
MODEL_COSTS_PER_1M = {
    "gemini-3.5-flash": {"input": 0.075, "output": 0.30},
    "gemini-3.5-flash-lite": {"input": 0.0375, "output": 0.15},
    "gemini-3.6-flash": {"input": 0.075, "output": 0.30},
    "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
    "default": {"input": 0.10, "output": 0.40},
}


class SessionSpendRecord(BaseModel):
    session_id: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    call_count: int = 0
    state: CircuitState = CircuitState.CLOSED
    last_call_timestamp: float = Field(default_factory=time.time)
    tripped_reason: Optional[str] = None
    trip_timestamp: Optional[float] = None


class TokenSpendGovernor:
    """
    Enterprise-grade Token Spend Governor & Circuit Breaker.
    Guarantees no surprise API bills by enforcing hard ceilings per agent session.
    """

    DEFAULT_MAX_TOKENS_PER_SESSION: int = 35_000
    DEFAULT_MAX_COST_USD_PER_SESSION: float = 0.25
    DEFAULT_MAX_CALLS_PER_SESSION: int = 8
    DEFAULT_COOLDOWN_SECONDS: float = 60.0

    _session_records: Dict[str, SessionSpendRecord] = {}

    def __init__(
        self,
        max_tokens: int = DEFAULT_MAX_TOKENS_PER_SESSION,
        max_cost_usd: float = DEFAULT_MAX_COST_USD_PER_SESSION,
        max_calls: int = DEFAULT_MAX_CALLS_PER_SESSION,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
    ):
        self.max_tokens = max_tokens
        self.max_cost_usd = max_cost_usd
        self.max_calls = max_calls
        self.cooldown_seconds = cooldown_seconds

    @classmethod
    def get_session_record(cls, session_id: str) -> SessionSpendRecord:
        sid = session_id
        if sid not in cls._session_records:
            cls._session_records[sid] = SessionSpendRecord(session_id=sid)
        return cls._session_records[sid]

    @classmethod
    def reset_session(cls, session_id: str) -> None:
        sid = session_id
        if sid in cls._session_records:
            del cls._session_records[sid]

    @classmethod
    def clear_all(cls) -> None:
        cls._session_records.clear()

    def check_can_execute(
        self, session_id: str, estimated_tokens: int = 1000
    ) -> Tuple[bool, Optional[str]]:
        """
        Pre-flight check before making an external LLM call.
        Returns: (can_execute: bool, trip_reason: Optional[str])
        """
        record = self.get_session_record(session_id)
        now = time.time()

        if record.state == CircuitState.OPEN:
            if record.trip_timestamp and (now - record.trip_timestamp) >= self.cooldown_seconds:
                record.state = CircuitState.HALF_OPEN
                logger.info(f"[TokenSpendGovernor] Session {session_id} state transition OPEN -> HALF_OPEN probe.")
                return True, None
            return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

        if (record.total_tokens + estimated_tokens) > self.max_tokens:
            self._trip_circuit(
                record,
                f"Token budget exceeded ({record.total_tokens} + ~{estimated_tokens} > {self.max_tokens} cap)",
            )
            return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

        if record.estimated_cost_usd >= self.max_cost_usd:
            self._trip_circuit(
                record,
                f"Cost budget exceeded (${record.estimated_cost_usd:.4f} >= ${self.max_cost_usd:.4f} cap)",
            )
            return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

        if record.call_count >= self.max_calls:
            self._trip_circuit(
                record,
                f"Max LLM call limit reached ({record.call_count} >= {self.max_calls} calls)",
            )
            return False, f"CIRCUIT_BREAKER_OPEN: {record.tripped_reason}"

        return True, None

    def record_usage(
        self,
        session_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        model_name: str = "gemini-3.5-flash",
    ) -> Dict[str, Any]:
        """
        Post-flight settlement of actual tokens consumed and dollar cost calculated.
        """
        record = self.get_session_record(session_id)
        total = prompt_tokens + completion_tokens

        pricing = MODEL_COSTS_PER_1M.get(model_name, MODEL_COSTS_PER_1M["default"])
        cost = (prompt_tokens * pricing["input"] + completion_tokens * pricing["output"]) / 1_000_000.0

        record.prompt_tokens += prompt_tokens
        record.completion_tokens += completion_tokens
        record.total_tokens += total
        record.estimated_cost_usd += cost
        record.call_count += 1
        record.last_call_timestamp = time.time()

        if record.state == CircuitState.HALF_OPEN:
            record.state = CircuitState.CLOSED
            logger.info(f"[TokenSpendGovernor] Probe call succeeded for {session_id}. Resetting circuit to CLOSED.")

        if record.total_tokens >= self.max_tokens:
            self._trip_circuit(record, f"Post-call token limit reached ({record.total_tokens} >= {self.max_tokens})")
        elif record.estimated_cost_usd >= self.max_cost_usd:
            self._trip_circuit(record, f"Post-call cost limit reached (${record.estimated_cost_usd:.4f} >= ${self.max_cost_usd:.4f})")
        elif record.call_count >= self.max_calls:
            self._trip_circuit(record, f"Post-call call count reached ({record.call_count} >= {self.max_calls})")

        return {
            "session_id": session_id,
            "session_total_tokens": record.total_tokens,
            "session_cost_usd": round(record.estimated_cost_usd, 6),
            "session_call_count": record.call_count,
            "circuit_state": record.state.value,
        }

    def _trip_circuit(self, record: SessionSpendRecord, reason: str) -> None:
        record.state = CircuitState.OPEN
        record.tripped_reason = reason
        record.trip_timestamp = time.time()
        logger.warning(
            f"[TokenSpendGovernor] TRIP! Session {record.session_id} circuit opened: {reason}. "
            "Routing future requests to local System 1 (ModernBERT / CP-SAT)."
        )


token_governor = TokenSpendGovernor()
