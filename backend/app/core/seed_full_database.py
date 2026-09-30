import os
import sys
import asyncio

sys.path.insert(0, '.')
sys.path.insert(0, 'backend')

from app.core.database import AsyncSessionLocal, engine, Base
from app.services.seed_service import SeedService


async def seed_database(force: bool = True):
    print("=" * 80)
    print("VFSTR COMPLETE DATABASE SEEDING ENGINE")
    print("=" * 80)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        success = await SeedService.auto_seed_if_empty(db, force=force)
        if success:
            print("\n" + "=" * 80)
            print("FULL DATABASE SEEDING COMPLETED SUCCESSFULLY!")
            print("=" * 80)
        else:
            print("\n[Seed] Database already fully seeded or seed skipped.")


if __name__ == "__main__":
    asyncio.run(seed_database(force=True))
