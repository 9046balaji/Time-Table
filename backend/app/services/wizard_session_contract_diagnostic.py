"""Honest P04 integration status for the legacy wizard generation route.

This module is deliberately diagnostic only: it does not construct canonical
identities from legacy rows or change the wizard's persistence behavior.
"""

WIZARD_SESSION_CONTRACT_UNAVAILABLE_REASONS = (
    "Wizard generation returns legacy candidate rows and does not produce a canonical session envelope.",
    "The wizard persists compact span rows, while the P04 bridge currently requires an expanded period-row projection and exact row links.",
    "Canonical recurrence bounds require AcademicYear.start_date and end_date; both are nullable and must not be guessed.",
    "Institution and TimeSlot rows do not persist a canonical calendar ID/version binding for this generation path.",
    "Request-provided and synthesized curriculum rows may lack persisted SectionSubject component identity.",
    "Incremental legacy rows do not retain source-component links needed to reconstruct canonical sessions safely.",
    "Roomless provisional class-coverage output has no canonical venue ID, but TeachingSession requires venue_id and legacy expansion requires room_id.",
    "Provisional class-coverage output intentionally has no assigned faculty, but TeachingSession requires faculty IDs with explicit roles.",
)


def wizard_session_contract_diagnostic() -> dict[str, object]:
    """Return the documented fail-closed status for ordinary wizard output."""
    return {
        "session_contract_status": "UNAVAILABLE_LEGACY",
        "session_contract_unavailable_reasons": list(WIZARD_SESSION_CONTRACT_UNAVAILABLE_REASONS),
    }
