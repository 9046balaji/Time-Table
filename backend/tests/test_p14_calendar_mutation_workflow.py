"""Pure contracts for the P14 occurrence proposal and decision workflow."""

from datetime import date, datetime, time, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.schemas.calendar_exception import OccurrenceMutationDecision, OccurrenceMutationProposal
from app.services.calendar_mutation_service import (
    CalendarMutationUnavailable,
    _proposal_idempotency_lock_key,
    _validate_occurrence,
    proposal_digest,
    persisted_proposal_digest,
)


def proposal(**overrides):
    values = {
        "occurrence_start": datetime(2026, 11, 18, 8, tzinfo=ZoneInfo("Asia/Kolkata")),
        "replacement_start": datetime(2026, 11, 18, 9, tzinfo=ZoneInfo("Asia/Kolkata")),
        "replacement_end": datetime(2026, 11, 18, 11, tzinfo=ZoneInfo("Asia/Kolkata")),
        "summary": "Database Systems",
        "room": "NB-204",
        "faculty": "Faculty 501",
        "reason": "Room maintenance",
    }
    values.update(overrides)
    return OccurrenceMutationProposal(**values)


def published_series(**overrides):
    values = {
        "id": 17,
        "timezone_name": "Asia/Kolkata",
        "weekdays_iso": "3",
        "starts_on": date(2026, 8, 1),
        "ends_on": date(2026, 12, 31),
        "local_start_time": "08:00:00",
        "local_end_time": "10:00:00",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_proposal_requires_explicit_timezone_and_positive_interval():
    with pytest.raises(ValidationError, match="explicit timezone"):
        proposal(occurrence_start=datetime(2026, 11, 18, 8))
    with pytest.raises(ValidationError, match="after"):
        proposal(replacement_end=datetime(2026, 11, 18, 8, 30, tzinfo=ZoneInfo("Asia/Kolkata")))


def test_proposal_digest_binds_all_fields_and_normalizes_equivalent_offsets():
    original = proposal()
    equivalent = proposal(
        occurrence_start=datetime(2026, 11, 18, 2, 30, tzinfo=timezone.utc),
        replacement_start=datetime(2026, 11, 18, 3, 30, tzinfo=timezone.utc),
        replacement_end=datetime(2026, 11, 18, 5, 30, tzinfo=timezone.utc),
    )
    assert proposal_digest(17, original) == proposal_digest(17, equivalent)
    assert proposal_digest(17, original) != proposal_digest(17, proposal(reason="Different reason"))
    assert proposal_digest(17, original) != proposal_digest(18, original)


def test_proposal_idempotency_lock_is_scoped_to_tenant_and_key_not_payload():
    first_request = _proposal_idempotency_lock_key(7, "retry-key")
    assert _proposal_idempotency_lock_key(7, "retry-key") == first_request
    assert _proposal_idempotency_lock_key(7, "other-key") != first_request
    assert _proposal_idempotency_lock_key(8, "retry-key") != first_request


def test_occurrence_must_match_weekday_range_and_original_local_start():
    row = published_series()
    good = proposal()
    _validate_occurrence(row, good)
    with pytest.raises(CalendarMutationUnavailable, match="does not identify"):
        _validate_occurrence(row, proposal(occurrence_start=datetime(2026, 11, 19, 8, tzinfo=ZoneInfo("Asia/Kolkata"))))
    with pytest.raises(CalendarMutationUnavailable, match="outside"):
        _validate_occurrence(row, proposal(occurrence_start=datetime(2027, 1, 6, 8, tzinfo=ZoneInfo("Asia/Kolkata"))))
    with pytest.raises(CalendarMutationUnavailable, match="does not identify"):
        _validate_occurrence(row, proposal(occurrence_start=datetime(2026, 11, 18, 8, 30, tzinfo=ZoneInfo("Asia/Kolkata"))))


def test_occurrence_change_preserves_canonical_duration_and_term_bounds():
    row = published_series()
    with pytest.raises(CalendarMutationUnavailable, match="preserve"):
        _validate_occurrence(row, proposal(
            replacement_end=datetime(2026, 11, 18, 10, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
        ))
    with pytest.raises(CalendarMutationUnavailable, match="academic date range"):
        _validate_occurrence(row, proposal(
            replacement_start=datetime(2027, 1, 1, 9, tzinfo=ZoneInfo("Asia/Kolkata")),
            replacement_end=datetime(2027, 1, 1, 11, tzinfo=ZoneInfo("Asia/Kolkata")),
        ))


def test_decision_contract_requires_revision_reference_and_provenance():
    with pytest.raises(ValidationError):
        OccurrenceMutationDecision(decision="APPROVED", expected_revision=0, reference="", provenance="")
    approved = OccurrenceMutationDecision(
        decision="APPROVED", expected_revision=1,
        reference="committee-42", provenance="signed academic committee record",
    )
    assert approved.decision == "APPROVED"


def test_persisted_digest_reconstructs_exact_immutable_proposal():
    expected = proposal()
    row = SimpleNamespace(
        series_id=17,
        occurrence_start=expected.occurrence_start.astimezone(timezone.utc),
        replacement_start=expected.replacement_start.astimezone(timezone.utc),
        replacement_end=expected.replacement_end.astimezone(timezone.utc),
        summary=expected.summary, room=expected.room, faculty=expected.faculty,
        proposal_reason=expected.reason,
    )
    assert persisted_proposal_digest(row) == proposal_digest(17, expected)
    row.room = "CHANGED"
    assert persisted_proposal_digest(row) != proposal_digest(17, expected)
