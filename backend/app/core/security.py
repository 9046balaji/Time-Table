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
    Guarantees legitimate administrator and coordinator access in Phase 0 prior
    to the introduction of the database users table.
    """
    accounts: Dict[str, BootstrapAccount] = {}

    # 1. Super / Institution Administrator
    admin_email = (getattr(settings, "BOOTSTRAP_ADMIN_EMAIL", None) or "admin@vfstr.ac.in").strip().lower()
    admin_hash = getattr(settings, "BOOTSTRAP_ADMIN_PASSWORD_HASH", None)
    if admin_email and admin_hash:
        accounts[admin_email] = BootstrapAccount(
            email=admin_email,
            role="ADMIN",
            dept_id=1,
            password_hash=admin_hash,
        )

    # 2. Department Timetable Coordinator
    coord_email = (getattr(settings, "BOOTSTRAP_COORDINATOR_EMAIL", None) or "coordinator@vfstr.ac.in").strip().lower()
    coord_hash = getattr(settings, "BOOTSTRAP_COORDINATOR_PASSWORD_HASH", None)
    if coord_email and coord_hash:
        accounts[coord_email] = BootstrapAccount(
            email=coord_email,
            role="DEPT_COORDINATOR",
            dept_id=1,
            password_hash=coord_hash,
        )

    # 3. Head of Department (HOD)
    hod_email = (getattr(settings, "BOOTSTRAP_HOD_EMAIL", None) or "hod@vfstr.ac.in").strip().lower()
    hod_hash = getattr(settings, "BOOTSTRAP_HOD_PASSWORD_HASH", None)
    if hod_email and hod_hash:
        accounts[hod_email] = BootstrapAccount(
            email=hod_email,
            role="HOD",
            dept_id=1,
            password_hash=hod_hash,
        )

    return accounts


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    """
    Authenticate credentials using Argon2id against the bootstrap account registry.
    
    Security Guarantees:
    - Rejects empty username or password immediately.
    - Constant-time verification on unknown users to prevent enumeration.
    - Role is strictly retrieved from the authorized account record (never inferred from username).
    - Returns authenticated user dictionary on success; None on failure.
    """
    if not username or not password:
        return None

    normalized_user = username.strip().lower()
    bootstrap_accounts = get_bootstrap_accounts()
    account = bootstrap_accounts.get(normalized_user)

    if account is None:
        # User not found — perform dummy hash verification for timing uniformity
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

