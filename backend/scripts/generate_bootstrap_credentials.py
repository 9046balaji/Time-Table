#!/usr/bin/env python3
"""
Automated Timetable Scheduler — Secure Bootstrap Credential Generator
=====================================================================
Generates cryptographically random passwords and Argon2id hashes for initial
institutional accounts. Zero hardcoded institution names or credentials.

To persist generated accounts into PostgreSQL (which `/api/v1/auth/login`
authenticates against via `public.resolve_login_user`), run:
    python backend/scripts/provision_accounts.py sync-bootstrap-env --institution-short-name <CODE>
"""

import argparse
import os
import sys

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.security import generate_temporary_password, hash_password, validate_password_strength


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Argon2id bootstrap credentials for the timetable platform."
    )
    parser.add_argument(
        "--role",
        choices=["SUPER_ADMIN", "ADMIN", "DEPT_COORDINATOR", "HOD"],
        default="ADMIN",
        help="Bootstrap role to configure",
    )
    parser.add_argument("--email", default=None, help="Explicit email address for single-role mode")
    parser.add_argument("--domain", default=None, help="Institution email domain for --all-roles (e.g. college.edu)")
    parser.add_argument(
        "--password",
        default=None,
        help="Optional explicit password for single-role mode (validated against strength policy)",
    )
    parser.add_argument(
        "--all-roles",
        action="store_true",
        help="Generate credentials for SUPER_ADMIN, ADMIN, DEPT_COORDINATOR, and HOD",
    )
    parser.add_argument(
        "--output-file",
        default=None,
        help="Optional file path (written with 0600 permissions) to save generated credentials",
    )
    args = parser.parse_args()

    print("=" * 80)
    print("Automated Timetable Scheduler — Bootstrap Credential Provisioning")
    print("Argon2id (RFC 9106: m=65536, t=3, p=4)")
    print("=" * 80)

    if args.all_roles:
        if not args.domain or "." not in args.domain:
            print("ERROR: --domain <institution-domain> is required with --all-roles.", file=sys.stderr)
            return 1
        domain = args.domain.strip().lower()
        roles_to_generate = [
            ("SUPER_ADMIN", f"superadmin@{domain}", "BOOTSTRAP_SUPER_ADMIN_EMAIL", "BOOTSTRAP_SUPER_ADMIN_PASSWORD_HASH"),
            ("ADMIN", f"admin@{domain}", "BOOTSTRAP_ADMIN_EMAIL", "BOOTSTRAP_ADMIN_PASSWORD_HASH"),
            ("DEPT_COORDINATOR", f"coordinator@{domain}", "BOOTSTRAP_COORDINATOR_EMAIL", "BOOTSTRAP_COORDINATOR_PASSWORD_HASH"),
            ("HOD", f"hod@{domain}", "BOOTSTRAP_HOD_EMAIL", "BOOTSTRAP_HOD_PASSWORD_HASH"),
        ]
    else:
        if not args.email or "@" not in args.email:
            print("ERROR: --email <address> is required in single-role mode.", file=sys.stderr)
            return 1
        key_prefix = {
            "SUPER_ADMIN": "SUPER_ADMIN",
            "ADMIN": "ADMIN",
            "DEPT_COORDINATOR": "COORDINATOR",
            "HOD": "HOD",
        }[args.role]
        roles_to_generate = [
            (
                args.role,
                args.email.strip().lower(),
                f"BOOTSTRAP_{key_prefix}_EMAIL",
                f"BOOTSTRAP_{key_prefix}_PASSWORD_HASH",
            )
        ]

    env_lines = []
    secret_lines = []
    for role, email, email_key, hash_key in roles_to_generate:
        if args.password and not args.all_roles:
            plaintext = validate_password_strength(args.password)
        else:
            plaintext = generate_temporary_password(20)
        argon_hash = hash_password(plaintext)

        print(f"\n[Role: {role}]")
        print(f"  Email:              {email}")
        print("  Generated Password: [redacted — pass --output-file to save securely]")
        print("  Argon2id Hash:      [written to .env snippet below]")

        env_lines.append(f"{email_key}={email}")
        env_lines.append(f"{hash_key}={argon_hash}")
        secret_lines.append(f"{role} | {email} | {plaintext}")

    if args.output_file:
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        with os.fdopen(os.open(args.output_file, flags, 0o600), "w", encoding="utf-8") as out:
            out.write("\n".join(secret_lines) + "\n")
        try:
            os.chmod(args.output_file, 0o600)
        except OSError:
            pass
        print(f"\nSaved generated credentials with 0600 permissions to: {args.output_file}")

    print("\n" + "=" * 80)
    print("SET THESE IN YOUR .env FILE, THEN PERSIST TO POSTGRESQL:")
    print("=" * 80)
    for line in env_lines:
        print(line)
    print("=" * 80)
    print("Next step: python backend/scripts/provision_accounts.py sync-bootstrap-env --institution-short-name <CODE>")
    print("IMPORTANT: Store the generated passwords securely. Do not commit .env to version control.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
