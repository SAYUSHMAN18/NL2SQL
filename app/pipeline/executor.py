from __future__ import annotations

import time
from typing import Any

import asyncpg

from app.core.config import settings
from app.core.db import get_reader_pool


class SQLExecutionError(Exception):
    pass


async def execute_readonly(
    sql: str,
) -> tuple[list[dict[str, Any]], int, int]:

    pool = await get_reader_pool()

    start = time.monotonic()

    try:

        async with pool.acquire() as conn:

            async with conn.transaction(
                isolation="read_committed",
                readonly=True,
            ):

                await conn.execute(
                    f"""
                    SET LOCAL statement_timeout =
                    '{settings.statement_timeout_ms}ms'
                    """
                )

                records = await conn.fetch(sql)

        elapsed_ms = int(
            (time.monotonic() - start) * 1000
        )

        rows = [
            dict(record)
            for record in records
        ]

        # Hard application-side protection.
        if len(rows) > settings.max_rows:
            rows = rows[:settings.max_rows]

        return (
            rows,
            len(rows),
            elapsed_ms,
        )

    except Exception as exc:

        elapsed_ms = int(
            (time.monotonic() - start) * 1000
        )

        raise SQLExecutionError(
            f"SQL execution failed after "
            f"{elapsed_ms}ms: {exc}"
        ) from exc