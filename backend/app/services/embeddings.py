"""
Infinity client (docs/design-rag.md, B.2 and B.4).

The backend calls Infinity itself, rather than letting ChromaDB do it, so that
ingestion and querying share one embedding path keyed by the profile's model,
and so the embedding step is timed on its own (`embedding_time_ms`, D.3).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx
import structlog
from fastapi import status

from ..common.exceptions import QnaError
from ..config import settings

logger = structlog.get_logger()


class EmbeddingError(QnaError):
    """Infinity is unreachable, or doesn't serve the requested model."""

    def __init__(self, message: str):
        super().__init__(
            "EMBEDDING_UNAVAILABLE", message, status.HTTP_503_SERVICE_UNAVAILABLE
        )


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    elapsed_ms: float


def endpoint_for(model: str) -> str:
    """The Infinity container serving `model` (one container per model, B.2)."""
    try:
        return settings.INFINITY_ENDPOINTS[model].rstrip("/")
    except KeyError:
        raise EmbeddingError(f"No Infinity endpoint is configured for {model!r}")


async def embed(
    model: str,
    texts: list[str],
    *,
    prefix: str = "",
    client: httpx.AsyncClient | None = None,
) -> EmbeddingResult:
    """
    Embed `texts` with `model`, prepending `prefix` to each one.

    `prefix` is the profile's `query_prefix` or `document_prefix` (D.5); it's
    empty for MiniLM. Vectors come back in the same order as `texts`.
    """
    if not texts:
        return EmbeddingResult(vectors=[], elapsed_ms=0.0)

    url = endpoint_for(model) + "/embeddings"
    payload = {"model": model, "input": [prefix + t for t in texts]}

    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=settings.EMBEDDING_TIMEOUT_SECONDS)
    start = time.perf_counter()
    try:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()["data"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("embedding_failed", model=model, error=str(exc))
        raise EmbeddingError(f"Embedding with {model!r} failed: {exc}") from exc
    finally:
        if own_client:
            await client.aclose()
    elapsed_ms = (time.perf_counter() - start) * 1000

    # The OpenAI-style response carries an index per item; don't rely on order.
    vectors = [item["embedding"] for item in sorted(data, key=lambda d: d["index"])]
    if len(vectors) != len(texts):
        raise EmbeddingError(
            f"Infinity returned {len(vectors)} vectors for {len(texts)} texts"
        )
    return EmbeddingResult(vectors=vectors, elapsed_ms=elapsed_ms)
