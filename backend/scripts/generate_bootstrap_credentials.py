#!/usr/bin/env python3
"""
VFSTR ACSE Automated Timetable Scheduler — Secure Bootstrap Credential Generator
================================================================================
Generates cryptographically random passwords and Argon2id hashes for initial
institutional administrator setup in Phase 0.

Usage:
    python backend/scripts/generate_bootstrap_credentials.py
    python backend/scripts/generate_bootstrap_credentials.py --role ADMIN --email admin@college.edu
"""

import sys
import os
import argparse
import secrets

# Ensure backend root is on sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.security import hash_password


def main():
    parser = argparse.ArgumentParser(description="Generate Argon2id bootstrap credentials for the timetable system.")
    parser.add_argument("--role", choices=["ADMIN", "DEPT_COORDINATOR", "HOD"], default="ADMIN", help="Bootstrap role to configure")
    parser.add_argument("--email", default=None, help="Email address for the bootstrap account")
    parser.add_argument("--password", default=None, help="Plaintext password (if omitted, a 24-character cryptographic password will be generated)")
    parser.add_argument("--all-roles", action="store_true", help="Generate credentials for all three bootstrap roles at once")
    args = parser.parse_args()

    print("=" * 80)
    print("VFSTR Automated Timetable Scheduler — Bootstrap Credential Provisioning")
    print("Argon2id (RFC 9106: m=65536, t=3, p=4)")
    print("=" * 80)

    roles_to_generate = []
    if args.all_roles:
        roles_to_generate = [
            ("ADMIN", args.email or "admin@vfstr.ac.in", "BOOTSTRAP_ADMIN_EMAIL", "BOOTSTRAP_ADMIN_PASSWORD_HASH"),
            ("DEPT_COORDINATOR", "coordinator@vfstr.ac.in", "BOOTSTRAP_COORDINATOR_EMAIL", "BOOTSTRAP_COORDINATOR_PASSWORD_HASH"),
            ("HOD", "hod@vfstr.ac.in", "BOOTSTRAP_HOD_EMAIL", "BOOTSTRAP_HOD_PASSWORD_HASH"),
        ]
    else:
        env_email_key = f"BOOTSTRAP_{args.role}_EMAIL"
        env_hash_key = f"BOOTSTRAP_{args.role}_PASSWORD_HASH"
        default_email = f"{args.role.lower()}@vfstr.ac.in"
        roles_to_generate = [(args.role, args.email or default_email, env_email_key, env_hash_key)]

    env_lines = []
    for role, email, email_key, hash_key in roles_to_generate:
        plaintext = args.password if (args.password and not args.all_roles) else secrets.token_urlsafe(20)
        argon_hash = hash_password(plaintext)

        print(f"\n[Role: {role}]")
        print(f"  Email:              {email}")
        print(f"  Generated Password: {plaintext}")
        print(f"  Argon2id Hash:      {argon_hash}")

        env_lines.append(f"{email_key}={email}")
        env_lines.append(f"{hash_key}={argon_hash}")

    print("\n" + "=" * 80)
    print("COPY THE FOLLOWING LINES INTO YOUR .env FILE:")
    print("=" * 80)
    for line in env_lines:
        print(line)
    print("=" * 80)
    print("IMPORTANT: Store the generated passwords securely. Do not commit .env to version control.\n")


if __name__ == "__main__":
    main()

