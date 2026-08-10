from __future__ import annotations

import logging

from fastapi import FastAPI

from app.core.config import settings
from app.core.db import (
    close_pools,
    database_health,
    get_reader_pool,
)
from app.models import (
    AskRequest,
    AskResponse,
    FeedbackRequest,
)
from app.pipeline.orchestrator import ask_question


logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s | "
        "%(levelname)s | "
        "%(name)s | "
        "%(message)s"
    ),
)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
)


@app.on_event("startup")
async def startup() -> None:

    # Validate that the reader DB can be reached
    # when the application starts.
    health = await database_health()

    if not health["connected"]:
        raise RuntimeError(
            "Reader database is unavailable: "
            f"{health.get('error')}"
        )

    logging.getLogger("nl2sql").info(
        "Application started. "
        "database=%s user=%s readonly=%s",
        health.get("database"),
        health.get("user"),
        health.get("transaction_read_only"),
    )


@app.on_event("shutdown")
async def shutdown() -> None:
    await close_pools()


@app.get("/health")
async def health():

    database = await database_health()

    return {
        "status": (
            "ok"
            if database["connected"]
            else "error"
        ),
        "database": database,
    }


@app.get("/schema")
async def schema():

    pool = await get_reader_pool()

    async with pool.acquire() as conn:

        rows = await conn.fetch(
            """
            SELECT
                table_name,
                column_name,
                data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
            ORDER BY
                table_name,
                ordinal_position
            """
        )

    result: dict[str, list] = {}

    for row in rows:

        table = row["table_name"]

        result.setdefault(
            table,
            [],
        ).append(
            {
                "column": row["column_name"],
                "type": row["data_type"],
            }
        )

    return result


@app.post(
    "/ask",
    response_model=AskResponse,
)
async def ask(
    request: AskRequest,
):

    return await ask_question(
        request.question
    )


@app.post("/feedback")
async def feedback(
    request: FeedbackRequest,
):

    logging.getLogger("nl2sql").info(
        "feedback question=%r verdict=%r note=%r",
        request.question,
        request.verdict,
        request.note,
    )

    return {
        "status": "recorded",
        "verdict": request.verdict,
    }