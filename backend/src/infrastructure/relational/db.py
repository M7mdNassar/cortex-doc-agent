from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.core.config import settings

# NullPool prevents "attached to a different event loop" errors when this
# engine is shared between FastAPI (long-lived loop) and Celery workers
# (a fresh asyncio.run() per task). Every session opens a fresh connection,
# which is cheap for SQLite + aiosqlite and eliminates cross-loop pool reuse.
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    poolclass=NullPool,
)


@event.listens_for(engine.sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):  # type: ignore
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncSession:  # type: ignore
    """Dependency for FastAPI routes or use cases."""
    async with AsyncSessionLocal() as session:
        yield session
