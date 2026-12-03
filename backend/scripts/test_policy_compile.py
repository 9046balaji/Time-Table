import asyncio
from app.core.database import async_session_factory
from sqlalchemy import text
from app.services.academic_policy_compiler import compile_approved_policy_snapshot

async def test_policy_compile():
    async with async_session_factory() as session:
        await session.execute(text("SET app.current_institution_id = '1'"))
        try:
            snapshot = await compile_approved_policy_snapshot(
                db=session,
                institution_id=1,
            )
            print("Successfully compiled policy snapshot!")
            print(f"Snapshot digest: {getattr(snapshot, 'digest', getattr(snapshot, 'policy_digest', 'N/A'))}")
            topics = getattr(snapshot, "topics", {})
            print(f"Topics compiled: {len(topics)}")
            for k in list(topics.keys())[:5]:
                print(f"  - {k}")
        except Exception as e:
            print("Policy compilation error:", type(e), e)

if __name__ == "__main__":
    asyncio.run(test_policy_compile())
