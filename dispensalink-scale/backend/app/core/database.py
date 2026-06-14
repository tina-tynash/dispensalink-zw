"""
Async SQLAlchemy with PgBouncer-aware connection pooling.
Write sessions go to primary; read sessions go to replica.
NullPool + PgBouncer transaction mode = optimal connection efficiency.
"""
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncSession, AsyncEngine,
    create_async_engine, async_sessionmaker,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool
from .config import settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        url,
        echo=settings.DEBUG,
        pool_pre_ping=True,
        poolclass=NullPool,      # PgBouncer manages the pool
    )


write_engine = _make_engine(settings.DATABASE_URL)
read_engine  = _make_engine(settings.DATABASE_READ_REPLICA_URL or settings.DATABASE_URL)

AsyncWriteSession = async_sessionmaker(write_engine, class_=AsyncSession, expire_on_commit=False)
AsyncReadSession  = async_sessionmaker(read_engine,  class_=AsyncSession, expire_on_commit=False)


async def get_write_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncWriteSession() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_read_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncReadSession() as session:
        yield session
