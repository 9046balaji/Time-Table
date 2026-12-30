"""Shared monotonic end-to-end deadline helper for solver workflows.

Provides a single monotonic clock budget passed across preflight, variable/model
construction, objective assembly, warm-start generation, CP-SAT solving,
fallback/repair, and validation so total elapsed time honors the caller's
budget instead of resetting independently at each stage.
"""

from __future__ import annotations

import time
from typing import Optional


class SolverDeadlineExceeded(TimeoutError):
    """Raised when a solver phase hits the shared monotonic deadline."""

    def __init__(self, phase: str, elapsed_seconds: float, budget_seconds: float) -> None:
        self.phase = phase
        self.elapsed_seconds = elapsed_seconds
        self.budget_seconds = budget_seconds
        super().__init__(
            f"Solver deadline exceeded during '{phase}' "
            f"({elapsed_seconds:.3f}s elapsed >= {budget_seconds:.3f}s budget)"
        )


class MonotonicDeadline:
    """Monotonic wall-clock deadline tracker."""

    __slots__ = ("budget_seconds", "start_monotonic", "deadline_monotonic")

    def __init__(
        self,
        budget_seconds: float,
        *,
        deadline_monotonic: Optional[float] = None,
        start_monotonic: Optional[float] = None,
    ) -> None:
        now = time.monotonic()
        self.start_monotonic = now if start_monotonic is None else float(start_monotonic)
        self.budget_seconds = max(0.0, float(budget_seconds))
        computed = self.start_monotonic + self.budget_seconds
        if deadline_monotonic is not None:
            self.deadline_monotonic = min(computed, float(deadline_monotonic))
        else:
            self.deadline_monotonic = computed

    @classmethod
    def from_optional(
        cls,
        timeout_seconds: float,
        deadline_monotonic: Optional[float] = None,
    ) -> "MonotonicDeadline":
        if deadline_monotonic is None:
            return cls(timeout_seconds)
        now = time.monotonic()
        remaining = max(0.0, float(deadline_monotonic) - now)
        effective_budget = min(max(0.0, float(timeout_seconds)), remaining)
        return cls(
            effective_budget,
            deadline_monotonic=float(deadline_monotonic),
            start_monotonic=now,
        )

    def elapsed(self) -> float:
        return max(0.0, time.monotonic() - self.start_monotonic)

    def remaining(self) -> float:
        return max(0.0, self.deadline_monotonic - time.monotonic())

    def is_expired(self, *, reserve_seconds: float = 0.0) -> bool:
        return self.remaining() <= max(0.0, float(reserve_seconds))

    def check(self, phase: str, *, reserve_seconds: float = 0.0) -> None:
        if self.is_expired(reserve_seconds=reserve_seconds):
            raise SolverDeadlineExceeded(phase, self.elapsed(), self.budget_seconds)

    def child_timeout(self, requested_seconds: float, *, min_seconds: float = 0.0) -> float:
        rem = self.remaining()
        if rem <= 0.0:
            return 0.0
        return max(min(min_seconds, rem), min(max(0.0, float(requested_seconds)), rem))
