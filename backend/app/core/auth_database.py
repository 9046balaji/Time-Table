"""Authentication database dependency kept separate to avoid auth import cycles."""


async def get_auth_db():
    """Yield a database session for authentication and membership checks."""
    # Import lazily because database.py imports authentication dependencies.
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        yield session
