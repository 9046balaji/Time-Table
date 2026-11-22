"""
VFSTR ACSE Automated Timetable Scheduler — Security & Cryptography Module
=============================================================================
Provides production-grade Argon2id password hashing, verification, timing-attack
mitigation, and secure bootstrap credential management for Phase 0.
"""

import logging
from typing import Optional, Dict, Any
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHash
from app.core.config import settings

logger = logging.getLogger(__name__)

# Standard RFC 9106 recommended parameters for Argon2id
_ph = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

# Constant-time target hash for non-existent users (prevents timing side-channel attacks)
_DUMMY_ARGON2_HASH: str = _ph.hash("dummy_constant_time_comparison_target")


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not password:
        raise ValueError("Password cannot be empty")
    return _ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plaintext password against an Argon2id hash string.
    Returns True on exact match; False on mismatch or corrupted hash.
    """
    if not plain_password or not hashed_password:
        return False
    try:
        return _ph.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHash):
        return False
    except Exception as exc:
        logger.warning("[Security] Unexpected error during password verification: %s", exc)
        return False


def verify_dummy_constant_time() -> None:
    """
    Perform a dummy Argon2id verification when a username is not found.
    Ensures execution latency is indistinguishable between existent and
    non-existent user accounts (mitigates user enumeration timing attacks).
    """
    try:
        _ph.verify(_DUMMY_ARGON2_HASH, "dummy_guess_mismatch")
    except VerifyMismatchError:
        pass


def _is_valid_argon2_hash(hash_str: Any) -> bool:
    """Validate that the hash string possesses the standard RFC 9106 Argon2id prefix."""
    if not isinstance(hash_str, str) or not hash_str:
        return False
    return hash_str.startswith("$argon2id$v=19$")


class BootstrapAccount:
    """Defines an institutional bootstrap account record."""
    def __init__(self, email: str, role: str, dept_id: int, password_hash: str):
        self.email = email.strip().lower()
        self.role = role
        self.dept_id = dept_id
        self.password_hash = password_hash


def get_bootstrap_accounts() -> Dict[str, BootstrapAccount]:
    """
    Load the authorized bootstrap credential registry from environment settings.
    Enforces strict fail-closed security:
    - If no environment variables are set, returns empty registry (all logins rejected).
    - If a hash is malformed (not Argon2id), logs an error and rejects registration.
    """
    accounts: Dict[str, BootstrapAccount] = {}

    def _register(email_val: Optional[str], hash_val: Optional[str], default_email: str, role: str):
        if not hash_val:
            return
        if not _is_valid_argon2_hash(hash_val):
            logger.error("[Security Auth] Invalid password hash format for %s (role: %s). Must be a valid Argon2id hash.", default_email, role)
            return
        email = (email_val or default_email).strip().lower()
        accounts[email] = BootstrapAccount(
            email=email,
            role=role,
            dept_id=1,
            password_hash=hash_val.strip(),
        )

    _register(getattr(settings, "BOOTSTRAP_ADMIN_EMAIL", None), getattr(settings, "BOOTSTRAP_ADMIN_PASSWORD_HASH", None), "admin@vfstr.ac.in", "ADMIN")
    _register(getattr(settings, "BOOTSTRAP_COORDINATOR_EMAIL", None), getattr(settings, "BOOTSTRAP_COORDINATOR_PASSWORD_HASH", None), "coordinator@vfstr.ac.in", "DEPT_COORDINATOR")
    _register(getattr(settings, "BOOTSTRAP_HOD_EMAIL", None), getattr(settings, "BOOTSTRAP_HOD_PASSWORD_HASH", None), "hod@vfstr.ac.in", "HOD")
    if not accounts:
        logger.warning(
            "[Security Auth] FAIL-CLOSED WARNING: No bootstrap accounts with valid Argon2id hashes are configured. "
            "Authentication endpoints will reject all credentials until BOOTSTRAP_*_PASSWORD_HASH is set in the environment."
        )

    return accounts


def has_active_bootstrap_accounts() -> bool:
    """Check whether at least one bootstrap administrator/coordinator account is active."""
    return len(get_bootstrap_accounts()) > 0


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    """
    Authenticate credentials using Argon2id against the bootstrap account registry.

    Security Guarantees:
    - Rejects empty username or password immediately.
    - Constant-time verification on unknown users to prevent enumeration.
    - Fails closed when no bootstrap accounts are configured.
    - Role is strictly retrieved from the authorized account record (never inferred from username).
    - Returns authenticated user dictionary on success; None on failure.
    """
    if not username or not password:
        return None

    normalized_user = username.strip().lower()
    bootstrap_accounts = get_bootstrap_accounts()

    if not bootstrap_accounts:
        verify_dummy_constant_time()
        logger.warning("[Security Auth] Authentication rejected: no active bootstrap accounts configured (fail-closed mode).")
        return None

    account = bootstrap_accounts.get(normalized_user)

    if account is None:
        verify_dummy_constant_time()
        logger.warning("[Security Auth] Authentication failure: user '%s' not found", normalized_user)
        return None

    if not verify_password(password, account.password_hash):
        logger.warning("[Security Auth] Authentication failure: invalid password for user '%s'", normalized_user)
        return None

    logger.info("[Security Auth] Authentication successful for user '%s' (role: %s)", account.email, account.role)
    return {
        "sub": account.email,
        "role": account.role,
        "dept_id": account.dept_id,
        "institution_id": 1,
    }


async def authenticate_membership(db, username: str, password: str) -> Optional[Dict[str, Any]]:
    """Authenticate against the tenant membership record returned by the restricted DB resolver."""
    from sqlalchemy import func, select, text

    normalized_user = (username or "").strip().lower()
    if not normalized_user or not password:
        return None

    candidates = []
    if db is not None:
        try:
            if db.bind is not None and db.bind.dialect.name == "sqlite":
                # SQLite is used only by local development and isolated unit tests.
                from app.models.user import User

                result = await db.execute(
                    select(User).where(func.lower(User.email) == normalized_user).limit(2)
                )
                candidates = result.scalars().all()
            else:
                result = await db.execute(
                    text("SELECT id, institution_id, email, password_hash, role, is_active "
                         "FROM public.resolve_login_user(:email)"),
                    {"email": normalized_user},
                )
                candidates = result.mappings().all()
        except Exception as exc:
            logger.warning("[Security Auth] Database membership lookup failed or unmigrated: %s", exc)
            candidates = []

    if len(candidates) == 1:
        membership = candidates[0]
        is_active = membership.is_active if hasattr(membership, "is_active") else membership["is_active"]
        password_hash = membership.password_hash if hasattr(membership, "password_hash") else membership["password_hash"]
        role = membership.role if hasattr(membership, "role") else membership["role"]
        email = membership.email if hasattr(membership, "email") else membership["email"]
        institution_id = membership.institution_id if hasattr(membership, "institution_id") else membership["institution_id"]
        if is_active and verify_password(password, password_hash):
            # PostgreSQL's SECURITY DEFINER resolver already joins the parent
            # institution and filters on i.is_active. The runtime app role has
            # no direct SELECT privilege on institutions, so do not repeat that
            # lookup outside the function. SQLite has no resolver and retains
            # the explicit parent-status check for local/unit-test auth.
            if (db is not None and institution_id
                    and db.bind is not None and db.bind.dialect.name == "sqlite"):
                try:
                    from app.models.institution import Institution
                    inst_active = (await db.execute(
                        select(Institution.is_active).where(Institution.id == institution_id)
                    )).scalar_one_or_none()
                    if inst_active is not True:
                        logger.warning("[Security Auth] Inactive institution login rejected: inst_id=%s, email=%s", institution_id, email)
                        verify_dummy_constant_time()
                        return None
                except Exception as exc:
                    logger.warning("[Security Auth] Institution status lookup failed: %s", exc)
                    verify_dummy_constant_time()
                    return None

            if role in {
                "SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR",
                "HOD", "FACULTY", "STUDENT",
            }:
                return {
                    "sub": email,
                    "role": role,
                    "dept_id": 1,
                    "institution_id": institution_id,
                }

    # A bootstrap credential is not an institutional membership. Never infer
    # tenant 1 when the restricted database resolver returns no membership or
    # cannot be reached; all tenant JWTs must derive from a database row.
    verify_dummy_constant_time()
    return None

