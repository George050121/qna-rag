"""
Background ingestion of registered resources (docs/design-rag.md, C.2, C.6, D.5).

Registering a resource commits it as QUEUED and schedules `run_ingestion`.
Jobs run one at a time behind `_lock`, which is separate from the generation
lock, and move the resource through RUNNING to DONE or FAILED. CPU-heavy
steps (parsing, chunking, fragment checks, ChromaDB calls) run in a worker
thread so the event loop keeps serving requests.

Each unfrozen profile of the course gets the resource's chunks. Writing
follows C.6: record the resource's old chunk ids, write the new chunks under
fresh random ids, then delete only the recorded ids. A first ingestion has no
old ids; re-sync (Oct 19) reuses the same path.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime, timezone

import httpx
import structlog
from sqlalchemy import select, update

from ..database import AsyncSessionLocal
from ..models.rag import IngestionProfile
from ..models.resource import Resource
from . import citations
from .chunking import Chunk, chunk_page
from .citations import Fragment
from .embeddings import embed
from .html_extract import Page, parse_page
from .tokens import count_tokens
from .url_fetch import FetchError, fetch
from .vector_store import CollectionWriter

logger = structlog.get_logger()

_lock = asyncio.Lock()  # one ingestion job at a time (D.5)

_HTML_TYPES = ("text/html", "application/xhtml+xml")

# Ingestion embeds a whole page, not one question: smaller requests and a
# longer timeout than embeddings.py's per-question default, since gte-Qwen2 on
# CPU takes seconds per chunk (B.7).
EMBED_BATCH = 16
EMBED_TIMEOUT = httpx.Timeout(600.0, connect=10.0)


async def _embed_all(model: str, texts: list[str], prefix: str) -> list[list[float]]:
    vectors: list[list[float]] = []
    async with httpx.AsyncClient(timeout=EMBED_TIMEOUT) as client:
        for i in range(0, len(texts), EMBED_BATCH):
            result = await embed(
                model, texts[i : i + EMBED_BATCH], prefix=prefix, client=client
            )
            vectors.extend(result.vectors)
    return vectors


class IngestionError(Exception):
    """A failure whose message is shown to staff as `sync_error`."""


def _sha256(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def chunk_metadata(resource: Resource, chunk: Chunk, fragment: Fragment) -> dict:
    """The C.3 fields. Every field is present on every chunk, so unused
    ones are "" or -1."""
    return {
        "resource_id": resource.id,
        "resource_type": resource.resource_type.lower(),
        # Stored so a link can be built from the chunk alone (D.6)
        "source_kind": "url" if resource.provided_via == "URL" else "upload",
        "source_base": resource.source_base,
        # The prompt's `source` attribute for web pages (D.8)
        "source_title": resource.title,
        "section_path": chunk.section_path,
        "chunk_index": chunk.chunk_index,
        "content_hash": _sha256(chunk.text),
        "frag_prefix": fragment.prefix,
        "frag_start": fragment.start,
        "frag_end": fragment.end,
        "frag_suffix": fragment.suffix,
        "frag_status": fragment.status,
        "frag_note": fragment.note,
        "rel_path": "",
        "commit_sha": "",
        "line_start": -1,
        "line_end": -1,
        "page_start": -1,
        "page_end": -1,
        "question_id": -1,
        "window_index": 0,
        "window_count": 1,
    }


def _chunks_and_fragments(
    page: Page, fallback: dict
) -> tuple[list[Chunk], list[Fragment]]:
    chunks = chunk_page(page, fallback, count_tokens)
    doc = citations.document(page)
    return chunks, [citations.choose_fragment(page, c, doc) for c in chunks]


async def _ingest_into_profile(
    resource: Resource, page: Page, profile: IngestionProfile
) -> int:
    fallback = profile.chunking[resource.resource_type.lower()]
    chunks, fragments = await asyncio.to_thread(_chunks_and_fragments, page, fallback)
    metadatas = [chunk_metadata(resource, c, f) for c, f in zip(chunks, fragments)]

    writer = await asyncio.to_thread(CollectionWriter, profile.collection_name)
    # Recorded BEFORE writing: new chunks share the resource_id (C.6).
    old = await asyncio.to_thread(writer.resource_entries, resource.id)
    old_ids = list(old["ids"])
    reuse = {}
    if old_ids and old.get("embeddings") is not None:
        for meta, vector in zip(old["metadatas"], old["embeddings"]):
            reuse[meta["content_hash"]] = [float(x) for x in vector]

    missing = [i for i, m in enumerate(metadatas) if m["content_hash"] not in reuse]
    vectors = await _embed_all(
        profile.embedding_model,
        [chunks[i].text for i in missing],
        profile.document_prefix,
    )
    fresh = dict(zip(missing, vectors))
    embeddings = [
        fresh[i] if i in fresh else reuse[m["content_hash"]]
        for i, m in enumerate(metadatas)
    ]

    # Random ids, never content-derived, or a reused chunk would share its
    # old id and be deleted with the old ones (C.3).
    new_ids = [uuid.uuid4().hex for _ in chunks]
    try:
        await asyncio.to_thread(
            writer.add, new_ids, [c.text for c in chunks], embeddings, metadatas
        )
    except Exception:
        await asyncio.to_thread(writer.delete, new_ids)
        raise
    await asyncio.to_thread(writer.delete, old_ids)

    logger.info(
        "resource_ingested",
        resource_id=resource.id,
        profile=profile.name,
        chunks=len(chunks),
        embedded=len(missing),
        replaced=len(old_ids),
        fragments_none=sum(f.status == "none" for f in fragments),
        fragments_trimmed=sum(f.status == "trimmed" for f in fragments),
    )
    return len(chunks)


async def _ingest(db, resource: Resource) -> list[str]:
    """Ingest into every unfrozen profile; return per-profile failures."""
    fetched = await fetch(resource.source_base)
    if not fetched.content_type.lower().startswith(_HTML_TYPES):
        raise IngestionError(
            f"Expected an HTML page, got {fetched.content_type or 'no content type'}"
        )
    page = await asyncio.to_thread(parse_page, fetched.content)
    if not page.units:
        raise IngestionError("No text was found in the page's main content")
    resource.last_synced_hash = _sha256(fetched.content)

    result = await db.execute(
        select(IngestionProfile)
        .where(
            IngestionProfile.course_id == resource.course_id,
            IngestionProfile.frozen.is_(False),
        )
        .order_by(IngestionProfile.id)
    )
    profiles = result.scalars().all()
    if not profiles:
        raise IngestionError("The course has no unfrozen ingestion profile")

    failures = []
    for profile in profiles:
        try:
            await _ingest_into_profile(resource, page, profile)
        except Exception as exc:
            logger.exception(
                "resource_ingest_failed", resource_id=resource.id, profile=profile.name
            )
            failures.append(f"{profile.name}: {exc}")
    return failures


async def run_ingestion(resource_id: int) -> None:
    """The background job for one resource."""
    async with _lock:
        async with AsyncSessionLocal() as db:
            resource = await db.get(Resource, resource_id)
            if resource is None:
                return
            resource.sync_status = "RUNNING"
            resource.sync_error = None
            await db.commit()

            try:
                failures = await _ingest(db, resource)
            except (FetchError, IngestionError) as exc:
                failures = [str(exc)]
            except Exception as exc:
                logger.exception("resource_ingest_error", resource_id=resource_id)
                failures = [f"Unexpected error: {exc}"]

            resource.sync_status = "FAILED" if failures else "DONE"
            resource.sync_error = "; ".join(failures)[:4000] or None
            if not failures:
                resource.last_synced_at = datetime.now(timezone.utc).replace(
                    tzinfo=None
                )
            await db.commit()


async def mark_interrupted_jobs() -> None:
    """At startup, fail jobs a restart cut off, so none stays QUEUED or RUNNING.

    Staff re-run them; that run deletes whatever chunks the cut-off job wrote,
    since it deletes the resource's old ids (D.5).
    """
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Resource)
                .where(Resource.sync_status.in_(("QUEUED", "RUNNING")))
                .values(
                    sync_status="FAILED",
                    sync_error="Interrupted by a backend restart; run it again",
                )
            )
            await db.commit()
    except Exception as exc:
        # A fresh database may not have the table yet; nothing to sweep.
        logger.warning("ingestion_sweep_skipped", error=str(exc).splitlines()[0])
