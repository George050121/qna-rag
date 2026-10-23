"""
Background ingestion of registered resources (docs/design-rag.md, C.2, C.6, D.5).

A resource is a page fetched by URL, or uploaded files (one HTML page, or
the .md and .pdf files of a repository upload) read back from FILES_DIR.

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
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx
import structlog
from sqlalchemy import select, update

from ..database import AsyncSessionLocal
from ..models.rag import IngestionProfile
from ..models.resource import Resource, ResourceFile
from . import citations, file_store
from .chunking import Chunk, chunk_markdown, chunk_page, chunk_pdf, pdf_pages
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


@dataclass
class _Document:
    """One file of a resource, parsed: an HTML page, a markdown file or a PDF."""

    resource_type: (
        str  # chunk metadata value: syllabus, schedule, repo_markdown, repo_pdf
    )
    rel_path: str
    page: Page | None = None  # HTML
    text: str = ""  # markdown
    pages: list[str] = field(default_factory=list)  # PDF


def _base_metadata(
    resource: Resource, doc: _Document, section_path: str, text: str
) -> dict:
    """The C.3 fields every chunk has; unused ones are "" or -1."""
    return {
        "resource_id": resource.id,
        "resource_type": doc.resource_type,
        # Stored so a link can be built from the chunk alone (D.6)
        "source_kind": "url" if resource.provided_via == "URL" else "upload",
        "source_base": resource.source_base,
        # The prompt's `source` attribute for web pages (D.8)
        "source_title": resource.title,
        "section_path": section_path,
        "chunk_index": -1,
        "content_hash": _sha256(text),
        "frag_prefix": "",
        "frag_start": "",
        "frag_end": "",
        "frag_suffix": "",
        "frag_status": "",
        "frag_note": "",
        "rel_path": doc.rel_path,
        "commit_sha": "",
        "line_start": -1,
        "line_end": -1,
        "page_start": -1,
        "page_end": -1,
        "question_id": -1,
        "window_index": 0,
        "window_count": 1,
    }


def chunk_metadata(
    resource: Resource, chunk: Chunk, fragment: Fragment, doc: _Document | None = None
) -> dict:
    """Metadata of a syllabus or schedule chunk, with its Text Fragment (C.3, C.5)."""
    doc = doc or _Document(resource.resource_type.lower(), "")
    meta = _base_metadata(resource, doc, chunk.section_path, chunk.text)
    meta.update(
        frag_prefix=fragment.prefix,
        frag_start=fragment.start,
        frag_end=fragment.end,
        frag_suffix=fragment.suffix,
        frag_status=fragment.status,
        frag_note=fragment.note,
    )
    return meta


def _prepare(
    resource: Resource, docs: list[_Document], chunking: dict
) -> tuple[list[str], list[dict]]:
    """Every chunk of every document, with its metadata, for one profile."""
    texts: list[str] = []
    metadatas: list[dict] = []
    for doc in docs:
        fallback = chunking[doc.resource_type]
        if doc.page is not None:
            chunks = chunk_page(doc.page, fallback, count_tokens)
            search = citations.document(doc.page)
            for chunk in chunks:
                fragment = citations.choose_fragment(doc.page, chunk, search)
                texts.append(chunk.text)
                metadatas.append(chunk_metadata(resource, chunk, fragment, doc))
            continue
        if doc.resource_type == "repo_markdown":
            located = chunk_markdown(
                doc.text, doc.rel_path or resource.title, fallback, count_tokens
            )
        else:
            located = chunk_pdf(doc.pages, fallback, count_tokens)
        for chunk in located:
            meta = _base_metadata(resource, doc, chunk.section_path, chunk.text)
            meta.update(
                line_start=chunk.line_start,
                line_end=chunk.line_end,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
            )
            texts.append(chunk.text)
            metadatas.append(meta)
    # Order within the resource, across all its files (C.3)
    for i, meta in enumerate(metadatas):
        meta["chunk_index"] = i
    return texts, metadatas


async def _ingest_into_profile(
    resource: Resource, docs: list[_Document], profile: IngestionProfile
) -> int:
    texts, metadatas = await asyncio.to_thread(
        _prepare, resource, docs, profile.chunking
    )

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
        profile.embedding_model, [texts[i] for i in missing], profile.document_prefix
    )
    fresh = dict(zip(missing, vectors))
    embeddings = [
        fresh[i] if i in fresh else reuse[m["content_hash"]]
        for i, m in enumerate(metadatas)
    ]

    # Random ids, never content-derived, or a reused chunk would share its
    # old id and be deleted with the old ones (C.3).
    new_ids = [uuid.uuid4().hex for _ in texts]
    try:
        await asyncio.to_thread(writer.add, new_ids, texts, embeddings, metadatas)
    except Exception:
        await asyncio.to_thread(writer.delete, new_ids)
        raise
    await asyncio.to_thread(writer.delete, old_ids)

    logger.info(
        "resource_ingested",
        resource_id=resource.id,
        profile=profile.name,
        files=len(docs),
        chunks=len(texts),
        embedded=len(missing),
        replaced=len(old_ids),
        fragments_none=sum(m["frag_status"] == "none" for m in metadatas),
        fragments_trimmed=sum(m["frag_status"] == "trimmed" for m in metadatas),
    )
    return len(texts)


async def _load_url(resource: Resource) -> list[_Document]:
    fetched = await fetch(resource.source_base)
    if not fetched.content_type.lower().startswith(_HTML_TYPES):
        raise IngestionError(
            f"Expected an HTML page, got {fetched.content_type or 'no content type'}"
        )
    page = await asyncio.to_thread(parse_page, fetched.content)
    resource.last_synced_hash = _sha256(fetched.content)
    return [_Document(resource.resource_type.lower(), "", page=page)]


def _parse_stored(resource: Resource, files: list[ResourceFile]) -> list[_Document]:
    docs: list[_Document] = []
    for f in files:
        data = file_store.read(f.storage_key)
        if f.content_type == "text/html":
            page = parse_page(data)
            docs.append(
                _Document(resource.resource_type.lower(), f.rel_path, page=page)
            )
        elif f.content_type == "text/markdown":
            text = data.decode("utf-8", errors="replace")
            docs.append(_Document("repo_markdown", f.rel_path, text=text))
        elif f.content_type == "application/pdf":
            try:
                pages = pdf_pages(data)
            except Exception as exc:
                raise IngestionError(f"Could not read {f.rel_path or 'the PDF'}: {exc}")
            docs.append(_Document("repo_pdf", f.rel_path, pages=pages))
    return docs


async def _load_upload(db, resource: Resource) -> list[_Document]:
    result = await db.execute(
        select(ResourceFile)
        .where(ResourceFile.resource_id == resource.id)
        .order_by(ResourceFile.rel_path)
    )
    files = list(result.scalars().all())
    if not files:
        raise IngestionError("The upload has no stored files")
    resource.last_synced_hash = _sha256("".join(f.content_hash for f in files))
    return await asyncio.to_thread(_parse_stored, resource, files)


async def _ingest(db, resource: Resource) -> list[str]:
    """Ingest into every unfrozen profile; return per-profile failures."""
    if resource.provided_via == "URL":
        docs = await _load_url(resource)
    else:
        docs = await _load_upload(db, resource)
    if not any(
        (d.page and d.page.units) or d.text.strip() or any(p.strip() for p in d.pages)
        for d in docs
    ):
        raise IngestionError("No text was found in the uploaded or fetched content")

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
            await _ingest_into_profile(resource, docs, profile)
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
