"""Local 384-dimensional embeddings using all-MiniLM-L6-v2."""

from __future__ import annotations

from functools import lru_cache

from sentence_transformers import SentenceTransformer


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    return SentenceTransformer(
        "all-MiniLM-L6-v2",
        device="cpu",
    )


def embed(text: str) -> list[float]:
    if not text or not text.strip():
        raise ValueError("Cannot embed empty text")

    vector = get_model().encode(
        text.strip(),
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    return [float(value) for value in vector.tolist()]


def embed_batch(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []

    vectors = get_model().encode(
        texts,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    return [[float(value) for value in vector] for vector in vectors.tolist()]
