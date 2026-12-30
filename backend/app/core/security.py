"""
VFSTR ACSE Automated Timetable Scheduler — Security & Cryptography Module
=============================================================================
Provides production-grade Argon2id password hashing, verification, timing-attack
mitigation, and secure bootstrap credential management for Phase 0.
"""

import logging
import re
import secrets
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

_SPECIAL_CHARS = "!@#$%^&*()-_=+[]{}|;:,.<>?/~"
_REPEATED_CHAR_RE = re.compile(r"(.)\1{3,}")


def validate_password_strength(password: str) -> str:
    """Enforce strong password policy for account provisioning and resets."""
    if not isinstance(password, str):
        raise ValueError("Password must be a string.")
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if password.strip() != password or not password.strip():
        raise ValueError("Password cannot be blank or have leading/trailing whitespace.")
    if not any(ch.isupper() for ch in password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("Password must contain at least one digit.")
    if not any(ch in _SPECIAL_CHARS for ch in password):
        raise ValueError("Password must contain at least one special character.")
    if _REPEATED_CHAR_RE.search(password):
        raise ValueError("Password cannot contain 4 or more identical consecutive characters.")
    return password


def generate_temporary_password(length: int = 20) -> str:
    """Generate a CSPRNG temporary password satisfying validate_password_strength."""
    target_len = max(16, min(64, int(length)))
    rng = secrets.SystemRandom()
    chars = [
        secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ"),
        secrets.choice("abcdefghijkmnopqrstuvwxyz"),
        secrets.choice("23456789"),
        secrets.choice("!@#$%^&*()-_=+"),
    ]
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%^&*()-_=+"
    while len(chars) < target_len:
        cand = secrets.choice(alphabet)
        if len(chars) >= 2 and chars[-1] == cand and chars[-2] == cand:
            continue
        chars.append(cand)
    rng.shuffle(chars)
    return validate_password_strength("".join(chars))


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not password:
        raise ValueError("Password cannot be empty")
    return _ph.hash(password)


def verify_password_needs_rehash(hashed_password: str) -> bool:
    """Return True when an Argon2id hash uses outdated parameters."""
    if not _is_valid_argon2_hash(hashed_password):
        return False
    try:
        return _ph.check_needs_rehash(hashed_password)
    except Exception:
        return False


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
        logger.warning("[Security] Unexpected error during password verification: %s", exc)  # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure -- logs exception only, never credential value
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
    def __init__(self, email: str, role: str, dept_id: Optional[int], password_hash: str):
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

    def _register(email_val: Optional[str], hash_val: Optional[str], role: str, dept_id: Optional[int] = None):
        if not hash_val:
            return
        if not email_val or not str(email_val).strip():
            logger.error("[Security Auth] Omitted bootstrap email for role %s; skipping registration.", role)
            return
        if not _is_valid_argon2_hash(hash_val):
            logger.error("[Security Auth] Invalid password hash format for %s (role: %s). Must be a valid Argon2id hash.", email_val, role)  # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure -- logs email and role only, never hash value
            return
        email = str(email_val).strip().lower()
        accounts[email] = BootstrapAccount(
            email=email,
            role=role,
            dept_id=dept_id,
            password_hash=hash_val.strip(),
        )

    _register(getattr(settings, "BOOTSTRAP_SUPER_ADMIN_EMAIL", None), getattr(settings, "BOOTSTRAP_SUPER_ADMIN_PASSWORD_HASH", None), "SUPER_ADMIN")
    _register(getattr(settings, "BOOTSTRAP_ADMIN_EMAIL", None), getattr(settings, "BOOTSTRAP_ADMIN_PASSWORD_HASH", None), "ADMIN")
    _register(getattr(settings, "BOOTSTRAP_COORDINATOR_EMAIL", None), getattr(settings, "BOOTSTRAP_COORDINATOR_PASSWORD_HASH", None), "DEPT_COORDINATOR")
    _register(getattr(settings, "BOOTSTRAP_HOD_EMAIL", None), getattr(settings, "BOOTSTRAP_HOD_PASSWORD_HASH", None), "HOD")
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
        logger.warning("[Security Auth] Authentication failure: invalid password for user '%s'", normalized_user)  # nosemgrep: python.lang.security.audit.logging.logger-credential-leak.python-logger-credential-disclosure -- logs username only, never password value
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

            # Must stay aligned with app.core.auth.VALID_INSTITUTIONAL_ROLES.
            if role in {
                "SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "RESOURCE_MANAGER",
                "DEPT_COORDINATOR", "HOD", "FACULTY", "STUDENT",
            }:
                user_id = membership.id if hasattr(membership, "id") else membership["id"]
                dept_id: Optional[int] = (
                    getattr(membership, "dept_id", None)
                    if hasattr(membership, "dept_id")
                    else membership.get("dept_id") if isinstance(membership, dict) else None
                )
                must_change_password = bool(
                    getattr(membership, "must_change_password", False)
                    if hasattr(membership, "must_change_password")
                    else membership.get("must_change_password", False) if isinstance(membership, dict) else False
                )
                # On PostgreSQL, resolve_login_user keeps its exact 6-column least-privilege
                # signature. Load dept_id/must_change_password under transaction-local tenant
                # RLS once the user's password is verified.
                if (
                    db is not None
                    and db.bind is not None
                    and db.bind.dialect.name == "postgresql"
                    and type(user_id) is int
                    and type(institution_id) is int
                ):
                    try:
                        from datetime import datetime, timezone as _tz
                        from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession
                        if isinstance(db, _AsyncSession):
                            async with db.begin_nested():
                                await db.execute(
                                    text("SELECT set_config('app.current_institution_id', :inst_id, true)"),
                                    {"inst_id": str(institution_id)},
                                )
                                meta = (
                                    await db.execute(
                                        text(
                                            "SELECT dept_id, must_change_password "
                                            "FROM public.users "
                                            "WHERE id = :uid AND institution_id = :inst_id"
                                        ),
                                        {"uid": user_id, "inst_id": institution_id},
                                    )
                                ).mappings().one_or_none()
                                if meta is not None:
                                    raw_dept = meta.get("dept_id")
                                    dept_id = int(raw_dept) if isinstance(raw_dept, int) and raw_dept > 0 else None
                                    must_change_password = bool(meta.get("must_change_password", False))
                                await db.execute(
                                    text(
                                        "UPDATE public.users SET last_login_at = :now "
                                        "WHERE id = :uid AND institution_id = :inst_id"
                                    ),
                                    {"now": datetime.now(_tz.utc), "uid": user_id, "inst_id": institution_id},
                                )
                    except Exception as exc:
                        # Savepoint isolates pre-migration metadata failures.
                        logger.warning("Login metadata unavailable (%s)", type(exc).__name__)
                return {
                    "id": int(user_id) if isinstance(user_id, int) else None,
                    "sub": email,
                    "role": role,
                    "dept_id": int(dept_id) if isinstance(dept_id, int) and dept_id > 0 else None,
                    "institution_id": institution_id,
                    "must_change_password": must_change_password,
                }

    # A bootstrap credential is not an institutional membership. Never infer
    # tenant 1 when the restricted database resolver returns no membership or
    # cannot be reached; all tenant JWTs must derive from a database row.
    verify_dummy_constant_time()
    return None

