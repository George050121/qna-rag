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
from sqlalchemy.ext.asyncio import AsyncSession

from ..common.exceptions import NotFoundError
from ..database import AsyncSessionLocal
from ..models.rag import IngestionProfile
from ..models.resource import Resource, ResourceFile
from . import citations, file_store, historical_qa, repo_clone
from .chunking import (
    Chunk,
    EmbedUnits,
    chunk_markdown,
    chunk_page,
    chunk_pdf,
    pdf_pages,
)
from .citations import Fragment
from .embeddings import embed, endpoint_for
from .html_extract import Page, parse_page
from .tokens import REFERENCE_MODEL, count_tokens, truncate_for_model
from .url_fetch import FetchError, check_url, fetch
from .vector_store import CollectionWriter

logger = structlog.get_logger()

_lock = asyncio.Lock()  # one ingestion job at a time (D.5)


async def set_profile_frozen(
    db: AsyncSession, course_id: int, profile_id: int, user_id: str, frozen: bool
) -> IngestionProfile:
    """Wait for ingestion to finish before freezing an evaluated collection.

    Queued jobs re-read the frozen flag after taking the same lock. A locking
    read also sees the latest flag under MySQL's repeatable-read isolation.
    """
    async with _lock:
        result = await db.execute(
            select(IngestionProfile)
            .where(
                IngestionProfile.id == profile_id,
                IngestionProfile.course_id == course_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        profile = result.scalar_one_or_none()
        if profile is None:
            raise NotFoundError(f"Profile {profile_id} not found")
        if profile.frozen != frozen:
            profile.frozen = frozen
            profile.frozen_at = (
                datetime.now(timezone.utc).replace(tzinfo=None) if frozen else None
            )
            profile.frozen_by_user_id = user_id if frozen else None
        await db.commit()
        await db.refresh(profile)
        return profile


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
    commit_sha: str = ""  # a cloned repository's commit (C.3)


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
        "commit_sha": doc.commit_sha,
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


def _minilm_units() -> EmbedUnits:
    """Embeds sentence units for semantic chunking, always with MiniLM (D.5),
    so chunk boundaries don't depend on the profile's embedding model.
    Synchronous: chunking runs in a worker thread. Repeated units are
    embedded once."""
    cache: dict[str, list[float]] = {}
    url = endpoint_for(REFERENCE_MODEL) + "/embeddings"

    def embed_units(texts: list[str]) -> list[list[float]]:
        missing = list(dict.fromkeys(t for t in texts if t not in cache))
        with httpx.Client(timeout=EMBED_TIMEOUT) as client:
            for i in range(0, len(missing), 64):
                batch = missing[i : i + 64]
                inputs = [truncate_for_model(t, REFERENCE_MODEL, 256) for t in batch]
                response = client.post(
                    url, json={"model": REFERENCE_MODEL, "input": inputs}
                )
                response.raise_for_status()
                data = sorted(response.json()["data"], key=lambda d: d["index"])
                cache.update(zip(batch, (d["embedding"] for d in data)))
        return [cache[t] for t in texts]

    return embed_units


def _prepare(
    resource: Resource, docs: list[_Document], chunking: dict
) -> tuple[list[str], list[dict]]:
    """Every chunk of every document, with its metadata, for one profile."""
    embed_units = _minilm_units()
    texts: list[str] = []
    metadatas: list[dict] = []
    for doc in docs:
        fallback = chunking[doc.resource_type]
        if doc.page is not None:
            chunks = chunk_page(doc.page, fallback, count_tokens, embed_units)
            search = citations.document(doc.page)
            for chunk in chunks:
                fragment = citations.choose_fragment(doc.page, chunk, search)
                texts.append(chunk.text)
                metadatas.append(chunk_metadata(resource, chunk, fragment, doc))
            continue
        if doc.resource_type == "repo_markdown":
            located = chunk_markdown(
                doc.text,
                doc.rel_path or resource.title,
                fallback,
                count_tokens,
                embed_units,
            )
        else:
            located = chunk_pdf(doc.pages, fallback, count_tokens, embed_units)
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


async def _replace_entries(
    profile: IngestionProfile, where: dict, texts: list[str], metadatas: list[dict]
) -> tuple[int, int]:
    """Replace the profile's entries matching `where` with these (C.6).

    Records the old ids first, writes the new entries under random ids, then
    deletes only the recorded ids: new entries match `where` too. A chunk
    whose content_hash is unchanged reuses its stored vector. Returns
    (embedded, replaced).
    """
    writer = await asyncio.to_thread(CollectionWriter, profile.collection_name)
    old = await asyncio.to_thread(writer.entries, where)
    old_ids = list(old["ids"])
    reuse = {}
    if old_ids and old.get("embeddings") is not None:
        for meta, vector in zip(old["metadatas"], old["embeddings"]):
            reuse[meta["content_hash"]] = [float(x) for x in vector]

    missing = [i for i, m in enumerate(metadatas) if m["content_hash"] not in reuse]
    # Only the embedded text is cut to the model's limit; the stored text,
    # which the prompt and the citation use, stays whole (C.7).
    to_embed = await asyncio.to_thread(
        lambda: [
            truncate_for_model(
                texts[i], profile.embedding_model, profile.max_embed_tokens
            )
            for i in missing
        ]
    )
    vectors = await _embed_all(
        profile.embedding_model, to_embed, profile.document_prefix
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
    return len(missing), len(old_ids)


async def _ingest_into_profile(
    resource: Resource, docs: list[_Document], profile: IngestionProfile
) -> int:
    texts, metadatas = await asyncio.to_thread(
        _prepare, resource, docs, profile.chunking
    )
    embedded, replaced = await _replace_entries(
        profile, {"resource_id": resource.id}, texts, metadatas
    )
    logger.info(
        "resource_ingested",
        resource_id=resource.id,
        profile=profile.name,
        files=len(docs),
        chunks=len(texts),
        embedded=embedded,
        replaced=replaced,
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


async def _stored_files(db, resource: Resource) -> list[ResourceFile]:
    result = await db.execute(
        select(ResourceFile)
        .where(ResourceFile.resource_id == resource.id)
        .order_by(ResourceFile.rel_path)
    )
    return list(result.scalars().all())


async def _load_upload(db, resource: Resource) -> list[_Document]:
    files = await _stored_files(db, resource)
    if not files:
        raise IngestionError("The upload has no stored files")
    resource.last_synced_hash = _sha256("".join(f.content_hash for f in files))
    return await asyncio.to_thread(_parse_stored, resource, files)


async def _load_stored_clone(db, resource: Resource) -> list[_Document]:
    """A cloned repository's stored files, at the commit already ingested:
    used when backfilling a new profile, so every profile holds the same
    commit (re-cloning here could silently give one profile newer content)."""
    files = await _stored_files(db, resource)
    docs = await asyncio.to_thread(_parse_stored, resource, files)
    for doc in docs:
        doc.commit_sha = resource.last_synced_hash or ""
    return docs


async def _load_clone(
    resource: Resource,
) -> tuple[list[_Document], list[ResourceFile]]:
    """Shallow-clone the repository again; store its files under new keys.

    The new ResourceFile rows aren't added yet: `_swap_files` does that once
    the chunks are written (C.6).
    """
    clone_url, _ = repo_clone.repository_location("https://" + resource.source_base)
    await check_url(clone_url)
    try:
        repo = await asyncio.to_thread(repo_clone.clone, clone_url)
    except repo_clone.CloneError as exc:
        raise IngestionError(str(exc))

    rows: list[ResourceFile] = []
    try:
        for uploaded in repo.files:
            key, digest = await asyncio.to_thread(file_store.save, uploaded.data)
            rows.append(
                ResourceFile(
                    resource_id=resource.id,
                    rel_path=uploaded.rel_path,
                    storage_key=key,
                    content_hash=digest,
                    content_type=uploaded.content_type,
                    size_bytes=len(uploaded.data),
                )
            )
        docs = await asyncio.to_thread(_parse_stored, resource, rows)
    except Exception:
        _discard(rows)
        raise
    for doc in docs:
        doc.commit_sha = repo.commit_sha
    resource.last_synced_hash = repo.commit_sha
    logger.info(
        "repository_cloned",
        resource_id=resource.id,
        commit=repo.commit_sha,
        files=len(repo.files),
        skipped=repo.skipped,
    )
    return docs, rows


def _discard(rows: list[ResourceFile]) -> None:
    for row in rows:
        file_store.delete(row.storage_key)


async def _swap_files(db, resource: Resource, new_rows: list[ResourceFile]) -> None:
    """Point the resource at the newly stored files, then delete the old ones
    (C.6). Links in older answers open the new version."""
    old = await _stored_files(db, resource)
    for row in old:
        await db.delete(row)
    db.add_all(new_rows)
    await db.flush()
    await asyncio.to_thread(_discard, old)


async def _unfrozen_profiles(
    db, course_id: int, profile_id: int | None = None
) -> list[IngestionProfile]:
    query = select(IngestionProfile).where(
        IngestionProfile.course_id == course_id, IngestionProfile.frozen.is_(False)
    )
    if profile_id is not None:
        query = query.where(IngestionProfile.id == profile_id)
    result = await db.execute(query.order_by(IngestionProfile.id))
    return list(result.scalars().all())


async def _ingest(db, resource: Resource, profile_id: int | None = None) -> list[str]:
    """Ingest into every unfrozen profile (or just `profile_id`); return
    per-profile failures."""
    new_files: list[ResourceFile] = []
    if resource.provided_via == "UPLOAD":
        docs = await _load_upload(db, resource)
    elif resource.resource_type != "REPOSITORY":
        docs = await _load_url(resource)
    elif profile_id is not None and await _stored_files(db, resource):
        docs = await _load_stored_clone(db, resource)  # backfill: same commit
    else:
        docs, new_files = await _load_clone(resource)  # registration or re-sync
    if not any(
        (d.page and d.page.units) or d.text.strip() or any(p.strip() for p in d.pages)
        for d in docs
    ):
        raise IngestionError("No text was found in the uploaded or fetched content")

    profiles = await _unfrozen_profiles(db, resource.course_id, profile_id)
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

    if new_files:
        if len(failures) < len(profiles):
            await _swap_files(db, resource, new_files)
        else:
            _discard(new_files)  # nothing used them; keep the old files
    return failures


async def run_ingestion(resource_id: int, profile_id: int | None = None) -> None:
    """The background job for one resource, into every unfrozen profile or
    just `profile_id`."""
    async with _lock:
        async with AsyncSessionLocal() as db:
            await _run_resource(db, resource_id, profile_id)


async def _run_resource(db, resource_id: int, profile_id: int | None) -> None:
    resource = await db.get(Resource, resource_id)
    if resource is None:
        return
    resource.sync_status = "RUNNING"
    resource.sync_error = None
    await db.commit()

    try:
        failures = await _ingest(db, resource, profile_id)
    except (FetchError, IngestionError) as exc:
        failures = [str(exc)]
    except Exception as exc:
        logger.exception("resource_ingest_error", resource_id=resource_id)
        failures = [f"Unexpected error: {exc}"]

    resource.sync_status = "FAILED" if failures else "DONE"
    resource.sync_error = "; ".join(failures)[:4000] or None
    if not failures:
        resource.last_synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()


# ---------------------------------------------------------------------------
# Historical Q&A (C.2, E.4) and new-profile backfill (D.5)
# ---------------------------------------------------------------------------


async def _write_pairs(
    profile: IngestionProfile, where: dict, pairs: list[historical_qa.ThreadPair]
) -> None:
    metadatas = [historical_qa.pair_metadata(p) for p in pairs]
    embedded, replaced = await _replace_entries(
        profile, where, [p.text for p in pairs], metadatas
    )
    logger.info(
        "history_ingested",
        profile=profile.name,
        threads=len(pairs),
        embedded=embedded,
        replaced=replaced,
    )


async def _sync_history(db, profile: IngestionProfile) -> None:
    """Replace the profile's whole historical Q&A copy with the course's
    qualifying threads, embedded with the profile's own model (C.2)."""
    pairs = await historical_qa.course_pairs(db, profile.course_id)
    await _write_pairs(profile, {"resource_type": "historical_qa"}, pairs)


async def run_thread_reindex(course_id: int, question_id: int) -> None:
    """After accept, unaccept, close or reopen: replace the thread's entry in
    every unfrozen profile, or remove it if the thread no longer qualifies
    (E.4). Frozen profiles are skipped, which is what keeps an evaluated
    profile's history fixed (D.1)."""
    async with _lock:
        async with AsyncSessionLocal() as db:
            pair = await historical_qa.thread_pair(db, course_id, question_id)
            for profile in await _unfrozen_profiles(db, course_id):
                try:
                    await _write_pairs(
                        profile, {"question_id": question_id}, [pair] if pair else []
                    )
                except Exception:
                    logger.exception(
                        "thread_reindex_failed",
                        question_id=question_id,
                        profile=profile.name,
                    )


async def run_profile_backfill(profile_id: int) -> None:
    """Fill a profile with every resource of its course and the course's
    historical Q&A (D.5). Runs when a profile is created, and on request."""
    async with _lock:
        async with AsyncSessionLocal() as db:
            profile = await db.get(IngestionProfile, profile_id)
            if profile is None or profile.frozen:
                return
            result = await db.execute(
                select(Resource.id)
                .where(Resource.course_id == profile.course_id)
                .order_by(Resource.id)
            )
            for resource_id in result.scalars().all():
                await _run_resource(db, resource_id, profile_id)
            try:
                await _sync_history(db, profile)
            except Exception:
                logger.exception("history_sync_failed", profile=profile.name)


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
