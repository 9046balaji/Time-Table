import os
import sys
import asyncio
import argparse

sys.path.insert(0, '.')
sys.path.insert(0, 'backend')

from app.core.database import AsyncSessionLocal, engine, ensure_database
from app.core.seed_safety import (
    DISPOSABLE_TARGET_ALLOWLIST_ENV,
    authorize_forced_seed,
)
from app.services.seed_service import SeedService


async def seed_database(
    force: bool = False,
    institution_id: int = 1,
    force_target_confirmation: str | None = None,
):
    if force:
        authorize_forced_seed(
            engine.url,
            confirmation=force_target_confirmation,
            allowlist=os.environ.get(DISPOSABLE_TARGET_ALLOWLIST_ENV),
        )

    print("=" * 80)
    print("VFSTR COMPLETE DATABASE SEEDING ENGINE")
    print("=" * 80)

    # PostgreSQL schema changes belong to Alembic. ensure_database() creates
    # metadata only for local, non-PostgreSQL development databases.
    await ensure_database()

    async with AsyncSessionLocal() as db:
        success = await SeedService.auto_seed_if_empty(
            db,
            force=force,
            institution_id=institution_id,
            force_target_confirmation=force_target_confirmation,
        )
        if success:
            print("\n" + "=" * 80)
            print("FULL DATABASE SEEDING COMPLETED SUCCESSFULLY!")
            print("=" * 80)
        else:
            print("\n[Seed] Database already fully seeded or seed skipped.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Seed the local VFSTR baseline dataset.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace baseline data for the selected institution after disposable-target checks pass.",
    )
    parser.add_argument(
        "--confirm-disposable-target",
        dest="force_target_confirmation",
        help=(
            "Exact credential-free DB identity to confirm. The identity must also appear in "
            f"{DISPOSABLE_TARGET_ALLOWLIST_ENV} (semicolon-separated)."
        ),
    )
    parser.add_argument("--institution-id", type=int, default=1)
    return parser


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()
    asyncio.run(seed_database(
        force=args.force,
        institution_id=args.institution_id,
        force_target_confirmation=args.force_target_confirmation,
    ))
