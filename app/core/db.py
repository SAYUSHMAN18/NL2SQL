from __future__ import annotations

from typing import Optional

import asyncpg
from pgvector.asyncpg import register_vector

from app.core.config import settings


_app_pool: Optional[asyncpg.Pool] = None
_reader_pool: Optional[asyncpg.Pool] = None


async def _init_connection(connection: asyncpg.Connection) -> None:
    """Register PostgreSQL vector codec for every pooled asyncpg connection."""
    await register_vector(connection)


async def get_app_pool() -> asyncpg.Pool:
    global _app_pool

    if _app_pool is None:
        _app_pool = await asyncpg.create_pool(
            dsn=settings.database_url_app,
            min_size=1,
            max_size=5,
            command_timeout=settings.statement_timeout_ms / 1000,
            init=_init_connection,
        )

    return _app_pool


async def get_reader_pool() -> asyncpg.Pool:
    global _reader_pool

    if _reader_pool is None:
        _reader_pool = await asyncpg.create_pool(
            dsn=settings.database_url_reader,
            min_size=1,
            max_size=5,
            command_timeout=settings.statement_timeout_ms / 1000,
            init=_init_connection,
        )

    return _reader_pool


async def close_pools() -> None:
    global _app_pool, _reader_pool

    if _app_pool is not None:
        await _app_pool.close()
        _app_pool = None

    if _reader_pool is not None:
        await _reader_pool.close()
        _reader_pool = None


async def database_health() -> dict:
    try:
        pool = await get_reader_pool()

        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    current_database() AS database_name,
                    current_user AS current_user,
                    current_setting('transaction_read_only') AS transaction_read_only
                """
            )

        return {
            "connected": True,
            "database": row["database_name"],
            "user": row["current_user"],
            "transaction_read_only": row["transaction_read_only"],
        }

    except Exception as exc:
        return {
            "connected": False,
            "error": str(exc),
        }
