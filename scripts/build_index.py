"""Embeds app/knowledge/dictionary/*.yaml into pgvector schema_chunks.

Run once after seed_db.py, and again whenever a dictionary file changes:
    python scripts/build_index.py
"""
import asyncio
from pathlib import Path

import yaml

from app.core.db import close_pools, get_app_pool
from app.core.embedder import embed_batch

DICTIONARY_DIR = Path(__file__).parent.parent / "app" / "knowledge" / "dictionary"


def chunk_text(entry: dict) -> str:
    lines = [f"table: {entry['table']}", (entry.get("description") or "").strip()]
    for col, meta in (entry.get("columns") or {}).items():
        lines.append(f"- {col} ({meta.get('type', '')}): {meta.get('desc', '')}")
    for gotcha in entry.get("gotchas") or []:
        lines.append(f"gotcha: {gotcha}")
    return "\n".join(line for line in lines if line)


async def main():
    pool = await get_app_pool()

    paths = sorted(DICTIONARY_DIR.glob("*.yaml"))
    entries = [yaml.safe_load(p.read_text()) for p in paths]
    contents = [chunk_text(e) for e in entries]
    embeddings = embed_batch(contents)

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("TRUNCATE schema_chunks RESTART IDENTITY")
            await conn.executemany(
                "INSERT INTO schema_chunks (table_name, content, embedding) VALUES ($1, $2, $3)",
                [(e["table"], c, emb) for e, c, emb in zip(entries, contents, embeddings)],
            )

    print(f"Indexed {len(entries)} table chunks into schema_chunks.")
    await close_pools()


if __name__ == "__main__":
    asyncio.run(main())
