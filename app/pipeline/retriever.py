"""Semantic schema retrieval using local embeddings and PostgreSQL pgvector."""

from __future__ import annotations

import asyncpg

from app.core.embedder import embed

ALLOWED_TABLES = {
    "stores", "categories", "brands", "products", "suppliers",
    "staff", "inventory", "purchase_orders", "po_line_items",
    "invoices", "sale_line_items", "excise_rates",
}

TOP_K = 6

FK_NEIGHBORS: dict[str, set[str]] = {
    "stores": {"staff", "inventory", "purchase_orders", "invoices"},
    "categories": {"brands", "excise_rates"},
    "brands": {"categories", "products"},
    "products": {"brands", "inventory", "po_line_items", "sale_line_items"},
    "suppliers": {"purchase_orders"},
    "staff": {"stores", "invoices"},
    "inventory": {"stores", "products"},
    "purchase_orders": {"stores", "suppliers", "po_line_items"},
    "po_line_items": {"purchase_orders", "products"},
    "invoices": {"stores", "staff", "sale_line_items"},
    "sale_line_items": {"invoices", "products"},
    "excise_rates": {"categories"},
}


async def _column_context(pool: asyncpg.Pool, tables: set[str]) -> str:
    rows = await pool.fetch(
        """
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = ANY($1::text[])
        ORDER BY table_name, ordinal_position
        """,
        list(tables),
    )

    by_table: dict[str, list[str]] = {}
    for row in rows:
        by_table.setdefault(row["table_name"], []).append(
            f"{row['column_name']} {row['data_type']}"
        )

    return "\n".join(
        f"{table}({', '.join(columns)})"
        for table, columns in sorted(by_table.items())
    )


async def get_schema_context(pool: asyncpg.Pool, question: str) -> str:
    index_exists = await pool.fetchval(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = 'schema_chunks'
        )
        """
    )

    if not index_exists:
        return await _column_context(pool, ALLOWED_TABLES)

    try:
        # db.py registers pgvector on every pooled connection. Keeping this
        # as a plain list[float] is intentional: pgvector's asyncpg codec
        # converts it to PostgreSQL vector.
        query_vector = embed(question)

        rows = await pool.fetch(
            """
            SELECT table_name, content
            FROM schema_chunks
            ORDER BY embedding <=> $1
            LIMIT $2
            """,
            query_vector,
            TOP_K,
        )
    except (asyncpg.UndefinedTableError, asyncpg.UndefinedColumnError):
        return await _column_context(pool, ALLOWED_TABLES)

    if not rows:
        return await _column_context(pool, ALLOWED_TABLES)

    selected = {r["table_name"] for r in rows}
    expanded = set(selected)
    for table in selected:
        expanded |= FK_NEIGHBORS.get(table, set())
    expanded &= ALLOWED_TABLES

    columns_block = await _column_context(pool, expanded)
    notes_block = "\n\n".join(r["content"] for r in rows)
    return f"{columns_block}\n\nRelevant notes:\n{notes_block}"
