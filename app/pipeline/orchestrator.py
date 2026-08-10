from __future__ import annotations

import logging
import time

from app.core.db import get_reader_pool
from app.models import AskResponse
from app.pipeline.executor import (
    SQLExecutionError,
    execute_readonly,
)
from app.pipeline.generator import (
    extract_sql,
    generate_sql,
)
from app.pipeline.retriever import get_schema_context
from app.pipeline.validator import (
    UnsafeSQL,
    validate,
)


logger = logging.getLogger("nl2sql")


ALLOWED_TABLES = {
    "stores",
    "categories",
    "brands",
    "products",
    "suppliers",
    "staff",
    "inventory",
    "purchase_orders",
    "po_line_items",
    "invoices",
    "sale_line_items",
    "excise_rates",
}


def suggest_chart(
    rows: list[dict],
) -> str:

    if not rows:
        return "table"

    if len(rows) == 1 and len(rows[0]) <= 2:
        return "stat"

    if len(rows) <= 12:
        keys = list(rows[0].keys())

        numeric = False
        categorical = False

        for value in rows[0].values():

            if isinstance(
                value,
                (int, float),
            ):
                numeric = True

            elif isinstance(
                value,
                str,
            ):
                categorical = True

        if categorical and numeric:
            return "bar"

    return "table"


async def ask_question(
    question: str,
) -> AskResponse:

    started = time.monotonic()

    raw_sql = ""

    try:

        # ---------------------------
        # Stage 1: Retrieve schema context
        # ---------------------------

        pool = await get_reader_pool()
        schema_context = await get_schema_context(
            pool,
            question,
        )

        # ---------------------------
        # Stage 2: Generate SQL
        # ---------------------------

        raw_sql = await generate_sql(
            question,
            schema_context=schema_context,
        )

        raw_sql = extract_sql(
            raw_sql
        )

        # ---------------------------
        # Stage 3: Validate AST
        # ---------------------------

        sql = validate(
            raw_sql,
            ALLOWED_TABLES,
        )

        # ---------------------------
        # Stage 4: Execute
        # ---------------------------

        rows, row_count, execution_ms = (
            await execute_readonly(sql)
        )

        total_ms = int(
            (time.monotonic() - started) * 1000
        )

        logger.info(
            "query_success question=%r sql=%r "
            "rows=%s execution_ms=%s total_ms=%s",
            question,
            sql,
            row_count,
            execution_ms,
            total_ms,
        )

        return AskResponse(
            question=question,
            sql=sql,
            rows=rows,
            row_count=row_count,
            chart_hint=suggest_chart(rows),
            error=None,
        )

    except UnsafeSQL as exc:

        total_ms = int(
            (time.monotonic() - started) * 1000
        )

        logger.warning(
            "query_blocked question=%r sql=%r "
            "reason=%r total_ms=%s",
            question,
            raw_sql,
            str(exc),
            total_ms,
        )

        return AskResponse(
            question=question,
            sql=raw_sql,
            rows=[],
            row_count=0,
            chart_hint="table",
            error=f"Blocked by SQL guardrail: {exc}",
        )

    except SQLExecutionError as exc:

        total_ms = int(
            (time.monotonic() - started) * 1000
        )

        logger.error(
            "query_execution_error question=%r "
            "sql=%r error=%r total_ms=%s",
            question,
            raw_sql,
            str(exc),
            total_ms,
        )

        return AskResponse(
            question=question,
            sql=raw_sql,
            rows=[],
            row_count=0,
            chart_hint="table",
            error=str(exc),
        )

    except Exception as exc:

        total_ms = int(
            (time.monotonic() - started) * 1000
        )

        logger.exception(
            "query_unexpected_error "
            "question=%r sql=%r total_ms=%s",
            question,
            raw_sql,
            total_ms,
        )

        return AskResponse(
            question=question,
            sql=raw_sql,
            rows=[],
            row_count=0,
            chart_hint="table",
            error=f"Unexpected error: {exc}",
        )