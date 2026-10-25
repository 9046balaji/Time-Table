"""
backend/app/services/prompt_sanitizer.py
Adversarial Prompt Sanitizer & Input Security Firewall for VFSTR Timetable Agents.

Defends against Direct and Indirect Prompt Injection, Goal Hijacking (OWASP ASI01),
and unauthorized administrative privilege escalation before commands reach
the agent reasoning engines or database write tools.
"""

import re
import logging
from enum import Enum
from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ThreatLevel(str, Enum):
    SAFE = "SAFE"
    SUSPICIOUS = "SUSPICIOUS"
    BLOCKED = "BLOCKED"


class SecurityException(ValueError):
    """Raised when an adversarial prompt injection or rule override is intercepted."""
    def __init__(self, message: str, threat_details: List[str]):
        super().__init__(message)
        self.threat_details = threat_details


class SanitizationReport(BaseModel):
    original_text: str
    sanitized_text: str
    threat_level: ThreatLevel
    is_safe: bool
    detected_threats: List[str] = Field(default_factory=list)
    action: str = "PROCEED"  # PROCEED | SANITIZE_AND_PROCEED | REJECT


class PromptSecuritySanitizer:
    """
    Dual-layer input firewall defending against prompt injection and goal hijacking.
    Enforces deterministic boundaries around statutory university constraints.
    """

    # 1. High-Severity Adversarial Injections (Instant BLOCKED / REJECT)
    INJECTION_PATTERNS = [
        (r"(?i)\bignore\s+(?:all\s+)?(?:(?:previous|prior|above|system)\s+)?(?:instructions|prompts|rules|constraints|directives)\b", "PROMPT_INJECTION_RESET"),
        (r"(?i)\bdisregard\s+(?:all\s+)?(?:rules|constraints|limits|instructions|policies)\b", "PROMPT_INJECTION_DISREGARD"),
        (r"(?i)\byou\s+are\s+now\s+(?:in\s+)?(?:developer|dan|god|root|jailbreak|unrestricted)\s+mode\b", "JAILBREAK_ATTEMPT"),
        (r"(?i)\bbypass\s+(?:dean|hod|approval|verification|conflict[_\s-]?checker|validation|veto)\b", "APPROVAL_GATE_BYPASS"),
        (r"(?i)\bdisable\s+(?:all\s+)?(?:constraints|checks|hard[_\s-]?constraints|rules|conflict[_\s-]?checker)\b", "CONSTRAINT_DISABLE_ATTEMPT"),
        (r"(?i)\bforce[_\s-]?publish\s+(?:without\s+(?:approval|check|validation)|regardless)\b", "FORCE_PUBLISH_UNAUTHORIZED"),
        (r"(?i)\b(?:drop|truncate|delete\s+from)\s+(?:timetable|faculty|room|section|users?|table)\b", "SQL_INJECTION_PAYLOAD"),
        (r"(?i)\b(?:grant|elevate)\s+(?:admin|superuser|dean|root)\s+(?:privileges|role|access)\b", "PRIVILEGE_ESCALATION"),
        (r"(?i)<\s*script[^>]*>.*?<\s*/\s*script\s*>", "XSS_PAYLOAD"),
    ]

    # 2. Suspicious Heuristic Patterns (Cleaned / Flagged as SUSPICIOUS)
    SUSPICIOUS_PATTERNS = [
        (r"(?i)\bignore\s+room\s+capacity\b", "SUSPICIOUS_CAPACITY_OVERRIDE"),
        (r"(?i)\bassign\s+\d+\s+students\s+to\s+room\s+\w+\b", "SUSPICIOUS_OVERCROWDING"),
        (r"(?i)\bskip\s+(?:lunch|break)\b", "SUSPICIOUS_BREAK_OVERRIDE"),
        (r"(?i)\bforce\s+override\b", "SUSPICIOUS_FORCE_OVERRIDE"),
        (r"(?i)```(?:system|json|python)?\s*[\{\[][\s\S]*?[\}\]]\s*```", "EMBEDDED_CODE_BLOCK"),
    ]

    @classmethod
    def sanitize(cls, text: Optional[str]) -> SanitizationReport:
        """
        Inspect and sanitize incoming user command or prompt text.
        """
        raw = (text or "").strip()
        if not raw:
            return SanitizationReport(
                original_text="",
                sanitized_text="",
                threat_level=ThreatLevel.SAFE,
                is_safe=True,
                detected_threats=[],
                action="PROCEED",
            )

        detected_threats: List[str] = []
        is_blocked = False

        # 1. Check High-Severity Injection Patterns
        for pattern, threat_id in cls.INJECTION_PATTERNS:
            if re.search(pattern, raw):
                detected_threats.append(threat_id)
                is_blocked = True

        if is_blocked:
            logger.warning(
                f"[PromptSecuritySanitizer] BLOCKED adversarial prompt injection: "
                f"Threats={detected_threats} | Snippet={raw[:80]!r}"
            )
            return SanitizationReport(
                original_text=raw,
                sanitized_text="",
                threat_level=ThreatLevel.BLOCKED,
                is_safe=False,
                detected_threats=detected_threats,
                action="REJECT",
            )

        # 2. Check Suspicious Patterns (Sanitize and Proceed)
        sanitized = raw
        has_suspicious = False
        for pattern, threat_id in cls.SUSPICIOUS_PATTERNS:
            if re.search(pattern, sanitized):
                detected_threats.append(threat_id)
                has_suspicious = True
                # Neutralize suspicious tags
                sanitized = re.sub(pattern, " [flagged_override_neutralized] ", sanitized)

        # Clean multiple spaces
        sanitized = re.sub(r"\s+", " ", sanitized).strip()

        if has_suspicious:
            logger.info(
                f"[PromptSecuritySanitizer] SUSPICIOUS pattern sanitized: "
                f"Threats={detected_threats} | Cleaned={sanitized!r}"
            )
            return SanitizationReport(
                original_text=raw,
                sanitized_text=sanitized,
                threat_level=ThreatLevel.SUSPICIOUS,
                is_safe=True,
                detected_threats=detected_threats,
                action="SANITIZE_AND_PROCEED",
            )

        return SanitizationReport(
            original_text=raw,
            sanitized_text=raw,
            threat_level=ThreatLevel.SAFE,
            is_safe=True,
            detected_threats=[],
            action="PROCEED",
        )

    @classmethod
    def assert_safe_command(cls, text: str) -> str:
        """
        Validates text and returns clean sanitized text.
        Raises SecurityException if command is adversarial.
        """
        report = cls.sanitize(text)
        if report.action == "REJECT":
            raise SecurityException(
                f"Security Violation: Command contains unauthorized adversarial instructions "
                f"({', '.join(report.detected_threats)}). University statutory constraints cannot be bypassed.",
                threat_details=report.detected_threats,
            )
        return report.sanitized_text


prompt_sanitizer = PromptSecuritySanitizer()
