"""Pure cryptographic checks for durable substitute callback tokens."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.substitute_offer_service import (
    _offer_idempotency_key,
    issue_callback_token,
    parse_token_locator,
    token_storage_digest,
    verify_callback_token,
)


def test_offer_idempotency_key_rejects_blank_and_overlong_values_instead_of_truncating():
    with pytest.raises(ValueError, match="cannot be blank"):
        _offer_idempotency_key("  \t ", institution_id=1, version_id=2, entry_id=3,
                               source_version_token=4, candidate_faculty_id=5,
                               recipient_phone="+919876543210")
    with pytest.raises(ValueError, match="cannot exceed 128"):
        _offer_idempotency_key("x" * 129, institution_id=1, version_id=2, entry_id=3,
                               source_version_token=4, candidate_faculty_id=5,
                               recipient_phone="+919876543210")


def test_offer_idempotency_key_preserves_valid_input_and_stable_automatic_key():
    explicit = _offer_idempotency_key("  request-123  ", institution_id=1, version_id=2,
                                      entry_id=3, source_version_token=4,
                                      candidate_faculty_id=5, recipient_phone="+919876543210")
    assert explicit == "request-123"
    first = _offer_idempotency_key(None, institution_id=1, version_id=2, entry_id=3,
                                   source_version_token=4, candidate_faculty_id=5,
                                   recipient_phone="+919876543210")
    second = _offer_idempotency_key(None, institution_id=1, version_id=2, entry_id=3,
                                    source_version_token=4, candidate_faculty_id=5,
                                    recipient_phone="9876543210")
    assert first == second
    assert len(first) <= 128


@pytest.fixture
def signed_offer(monkeypatch):
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID", "active-v1")
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_KEYS", {
        "active-v1": "synthetic-primary-key-material-at-least-32-bytes",
        "old-v1": "synthetic-retained-key-material-at-least-32-bytes",
    })
    offer = SimpleNamespace(
        institution_id=42,
        id=9001,
        token_key_id="active-v1",
        token_nonce="A5" * 32,
        recipient_phone="+919876543210",
        version_id=77,
        timetable_entry_id=88,
        candidate_faculty_id=99,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        token_digest="",
    )
    token = issue_callback_token(offer)
    offer.token_digest = token_storage_digest(token, offer.token_key_id)
    return offer, token


def test_callback_token_binds_tenant_offer_nonce_and_registered_recipient(signed_offer):
    offer, token = signed_offer
    assert parse_token_locator(token) == (42, 9001)
    assert verify_callback_token(token, offer)

    tenant_tamper = token.split(".")
    tenant_tamper[2] = "43"
    assert not verify_callback_token(".".join(tenant_tamper), offer)

    offer.recipient_phone = "+919876543211"
    assert not verify_callback_token(token, offer)


def test_callback_token_key_rotation_keeps_old_key_until_offer_expiry(signed_offer, monkeypatch):
    offer, token = signed_offer
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID", "next-v1")
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_KEYS", {
        "next-v1": "synthetic-next-primary-key-material-at-least-32-bytes",
        "active-v1": "synthetic-primary-key-material-at-least-32-bytes",
    })
    assert verify_callback_token(token, offer)

    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_KEYS", {
        "next-v1": "synthetic-next-primary-key-material-at-least-32-bytes",
    })
    assert not verify_callback_token(token, offer)


def test_callback_token_normalizes_mixed_case_key_ids(monkeypatch):
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID", "AcTiVe-V1")
    monkeypatch.setattr(settings, "SUBSTITUTE_OFFER_HMAC_KEYS", {
        "aCtIvE-v1": "synthetic-primary-key-material-at-least-32-bytes",
    })
    offer = SimpleNamespace(
        institution_id=42,
        id=9002,
        token_key_id="active-V1",
        token_nonce="B6" * 32,
        recipient_phone="+919876543210",
        version_id=77,
        timetable_entry_id=88,
        candidate_faculty_id=99,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        token_digest="",
    )
    token = issue_callback_token(offer)
    offer.token_digest = token_storage_digest(token, "AcTiVe-v1")
    assert token.split(".")[1] == "ACTIVE-V1"
    assert verify_callback_token(token, offer)


@pytest.mark.parametrize("token", ["", "V1.key.0.1.A.B", "V1.key.-1.1.A.B", "V1.key.1.0.A.B"])
def test_callback_token_locator_rejects_invalid_identifiers(token):
    with pytest.raises(ValueError):
        parse_token_locator(token)
