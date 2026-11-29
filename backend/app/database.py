from __future__ import annotations
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()


class Base(DeclarativeBase):
    pass


def create_engine() -> AsyncEngine:
    # connect_args for Neon serverless: statement_cache_size=0 avoids pgbouncer issues
    connect_args = {}
    if "neon.tech" in settings.DATABASE_URL or "sslmode" in settings.DATABASE_URL:
        connect_args = {"statement_cache_size": 0, "ssl": "require"}
    return create_async_engine(
        settings.DATABASE_URL,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=1800,   # perf: recycle connections every 30min (Neon times out at 5min idle)
        pool_timeout=30,
        echo=False,           # perf: disable SQL echo even in dev (use DEBUG log level instead)
        connect_args=connect_args,
    )


engine: AsyncEngine = create_engine()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_context() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_database_health() -> dict:
    import time
    start = time.monotonic()
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text('SELECT 1'))
        latency_ms = round((time.monotonic() - start) * 1000, 2)
        return {'status': 'healthy', 'latency_ms': latency_ms}
    except Exception as e:
        return {'status': 'unhealthy', 'error': str(e)}


async def create_tables() -> None:
    import app.models  # noqa: F401 — registers all models with Base
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info('Database tables created')
