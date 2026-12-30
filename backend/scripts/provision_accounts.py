#!/usr/bin/env python3
"""Secure, idempotent PostgreSQL account provisioning CLI.

Commands:
  super-admin         Provision an initial SUPER_ADMIN account bound to an active institution.
  sync-bootstrap-env  Persist BOOTSTRAP_*_EMAIL / BOOTSTRAP_*_PASSWORD_HASH env vars into PostgreSQL.

Examples:
  python backend/scripts/provision_accounts.py super-admin \\
      --institution-short-name ACME --email root@acme.edu --password-env INITIAL_SUPER_ADMIN_PW

  python backend/scripts/provision_accounts.py sync-bootstrap-env \\
      --institution-short-name ACME

Never hardcodes credentials or institution names. Never logs plaintext passwords or hashes.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.database import AsyncSessionLocal
from app.services.provisioning_service import (
    ProvisionSpec,
    provision_bootstrap_accounts,
    provision_super_admin,
)


def _read_password_source(password_env: str | None, password_stdin: bool) -> str:
    if bool(password_env) == bool(password_stdin):
        raise ValueError("Specify exactly one of --password-env or --password-stdin.")
    if password_stdin:
        raw = sys.stdin.read().rstrip("\r\n")
    else:
        assert password_env is not None
        raw = os.getenv(password_env, "")
    if not raw:
        raise ValueError("Supplied password source is empty.")
    return raw


def _collect_bootstrap_env_specs() -> list[ProvisionSpec]:
    specs: list[ProvisionSpec] = []
    mapping = [
        ("BOOTSTRAP_SUPER_ADMIN_EMAIL", "BOOTSTRAP_SUPER_ADMIN_PASSWORD_HASH", "SUPER_ADMIN"),
        ("BOOTSTRAP_ADMIN_EMAIL", "BOOTSTRAP_ADMIN_PASSWORD_HASH", "ADMIN"),
        ("BOOTSTRAP_COORDINATOR_EMAIL", "BOOTSTRAP_COORDINATOR_PASSWORD_HASH", "DEPT_COORDINATOR"),
        ("BOOTSTRAP_HOD_EMAIL", "BOOTSTRAP_HOD_PASSWORD_HASH", "HOD"),
    ]
    for email_key, hash_key, role in mapping:
        email = os.getenv(email_key, "").strip()
        pw_hash = os.getenv(hash_key, "").strip()
        if not email and not pw_hash:
            continue
        if not email or not pw_hash:
            raise ValueError(f"Both {email_key} and {hash_key} must be set together.")
        specs.append(ProvisionSpec(email=email, role=role, password_hash=pw_hash))
    if not specs:
        raise ValueError(
            "No BOOTSTRAP_*_EMAIL / BOOTSTRAP_*_PASSWORD_HASH pairs found in environment."
        )
    return specs


async def _run(args: argparse.Namespace) -> int:
    async with AsyncSessionLocal() as db:
        if args.command == "super-admin":
            password = _read_password_source(args.password_env, args.password_stdin)
            result = await provision_super_admin(
                db,
                email=args.email,
                password=password,
                institution_id=args.institution_id,
                institution_short_name=args.institution_short_name,
                full_name=args.full_name,
                force_reset_password=bool(args.force_reset_password),
            )
            await db.commit()
            print(json.dumps(result.__dict__, indent=2))
            return 0

        if args.command == "sync-bootstrap-env":
            specs = _collect_bootstrap_env_specs()
            results = await provision_bootstrap_accounts(
                db,
                accounts=specs,
                institution_id=args.institution_id,
                institution_short_name=args.institution_short_name,
                force_reset_password=bool(args.force_reset_password),
            )
            await db.commit()
            print(json.dumps([r.__dict__ for r in results], indent=2))
            return 0

    raise ValueError(f"Unsupported command: {args.command}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent PostgreSQL account provisioning CLI (Argon2id + AuditLog)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sa_parser = sub.add_parser("super-admin", help="Provision initial SUPER_ADMIN account")
    target = sa_parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--institution-id", type=int, default=None)
    target.add_argument("--institution-short-name", type=str, default=None)
    sa_parser.add_argument("--email", required=True)
    sa_parser.add_argument("--full-name", default=None)
    sa_parser.add_argument("--password-env", default=None)
    sa_parser.add_argument("--password-stdin", action="store_true")
    sa_parser.add_argument("--force-reset-password", action="store_true")

    env_parser = sub.add_parser(
        "sync-bootstrap-env",
        help="Persist BOOTSTRAP_*_EMAIL / BOOTSTRAP_*_PASSWORD_HASH env vars into PostgreSQL",
    )
    env_target = env_parser.add_mutually_exclusive_group(required=True)
    env_target.add_argument("--institution-id", type=int, default=None)
    env_target.add_argument("--institution-short-name", type=str, default=None)
    env_parser.add_argument("--force-reset-password", action="store_true")

    args = parser.parse_args()
    try:
        return asyncio.run(_run(args))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
