"""
Ollama client (docs/design-rag.md, D.3 and D.8).

Every generation, from auto-answering and from /rag/compare, goes through one
lock in this process, so only one runs at a time. On a CPU-only machine two
concurrent generations are each slower, and they would distort each other's
timings. The lock lives in this process, so the backend must run a single
uvicorn worker (D.3).

Timings come from Ollama itself: `generation_time_ms` is prompt evaluation
plus token generation only, with the lock wait and the model load reported
separately.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import structlog
from fastapi import status

from ..common.exceptions import QnaError
from ..config import settings

logger = structlog.get_logger()

_generation_lock = asyncio.Lock()


class GenerationError(QnaError):
    """Ollama is unreachable or the call failed."""

    def __init__(self, message: str):
        super().__init__(
            "GENERATION_UNAVAILABLE", message, status.HTTP_503_SERVICE_UNAVAILABLE
        )


class ModelNotAvailableError(QnaError):
    """The requested model isn't pulled. Never fall back to another (D.6)."""

    def __init__(self, model: str):
        super().__init__(
            "MODEL_NOT_AVAILABLE",
            f"Generation model {model!r} is not pulled in Ollama",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


@dataclass(frozen=True)
class GenerationResult:
    text: str
    generation_time_ms: float  # prompt_eval_duration + eval_duration
    model_load_ms: float  # load_duration
    queue_wait_ms: float  # time spent waiting for _generation_lock
    output_tokens: int  # eval_count
    prompt_tokens: int  # prompt_eval_count
    # Prompt tokens Ollama reused from its cache of the previous call's prefix
    # (prompt_eval_cached_count). Nonzero means prompt_eval_duration is lower
    # than a cold call's.
    prompt_cached_tokens: int
    done_reason: str  # "stop", or "length" when cut at num_predict


def generation_options() -> dict:
    """Ollama `options`, identical on every call (D.8)."""
    return {
        "num_ctx": settings.OLLAMA_NUM_CTX,
        "num_predict": settings.OLLAMA_NUM_PREDICT,
        "temperature": settings.OLLAMA_TEMPERATURE,
        "seed": settings.OLLAMA_SEED,
    }


def _ns_to_ms(value: int | None) -> float:
    return (value or 0) / 1_000_000


async def pulled_models(client: httpx.AsyncClient | None = None) -> set[str]:
    """Names of the models Ollama has pulled, e.g. {"qwen2.5:1.5b"}."""
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=10)
    try:
        resp = await client.get(settings.OLLAMA_URL.rstrip("/") + "/api/tags")
        resp.raise_for_status()
        return {m["name"] for m in resp.json().get("models", [])}
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise GenerationError(f"Could not list Ollama models: {exc}") from exc
    finally:
        if own_client:
            await client.aclose()


async def ensure_model_available(
    model: str, client: httpx.AsyncClient | None = None
) -> None:
    if model not in await pulled_models(client):
        raise ModelNotAvailableError(model)


async def generate(
    model: str,
    system_prompt: str,
    user_message: str,
    *,
    on_lock_requested: Callable[[], None] | None = None,
    on_lock_acquired: Callable[[], None] | None = None,
    client: httpx.AsyncClient | None = None,
) -> GenerationResult:
    """
    One non-streaming chat call. The system prompt is passed through verbatim,
    so T6's prompt axis compares exactly the texts in configs.json (D.8).

    The two callbacks let the pipeline sample host CPU when it starts waiting
    for the lock and once it holds it, so `cpu_percent` leaves out the wait
    (D.3).
    """
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "stream": False,
        "options": generation_options(),
    }

    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT_SECONDS)
    try:
        if on_lock_requested:
            on_lock_requested()
        wait_start = time.perf_counter()
        async with _generation_lock:
            queue_wait_ms = (time.perf_counter() - wait_start) * 1000
            if on_lock_acquired:
                on_lock_acquired()
            try:
                resp = await client.post(
                    settings.OLLAMA_URL.rstrip("/") + "/api/chat", json=payload
                )
            except httpx.HTTPError as exc:
                raise GenerationError(f"Ollama call failed: {exc}") from exc
    finally:
        if own_client:
            await client.aclose()

    if resp.status_code == status.HTTP_404_NOT_FOUND:
        # Ollama answers 404 for a model that isn't pulled.
        raise ModelNotAvailableError(model)
    try:
        resp.raise_for_status()
        data = resp.json()
        text = data["message"]["content"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise GenerationError(f"Ollama returned an unusable response: {exc}") from exc

    result = GenerationResult(
        text=text,
        generation_time_ms=_ns_to_ms(data.get("prompt_eval_duration"))
        + _ns_to_ms(data.get("eval_duration")),
        model_load_ms=_ns_to_ms(data.get("load_duration")),
        queue_wait_ms=queue_wait_ms,
        output_tokens=data.get("eval_count") or 0,
        prompt_tokens=data.get("prompt_eval_count") or 0,
        prompt_cached_tokens=data.get("prompt_eval_cached_count") or 0,
        done_reason=data.get("done_reason") or "",
    )
    if result.done_reason == "length":
        logger.info("generation_truncated", model=model, tokens=result.output_tokens)
    return result
