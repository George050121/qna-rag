"""
Staff endpoints for ingestion profiles and course resources
(docs/design-rag.md, C.2, C.4, D.5).

Registering a resource returns 202: ingestion runs in the background and
staff poll the resource's `sync_status` (D.5).
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal
from urllib.parse import urldefrag

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..common.dependencies import CourseMember, require_course_staff
from ..common.exceptions import ConflictError, NotFoundError, QnaError
from ..common.uploads import read_upload_capped
from ..config import settings
from ..database import get_db
from ..models.rag import IngestionProfile
from ..models.resource import Resource, ResourceFile
from ..schemas.rag import (
    ChunkResponse,
    CompareRequest,
    CompareResponse,
    ProfileCreate,
    ProfileFreezeUpdate,
    ProfileResponse,
    ResourceResponse,
    UploadPreview,
    UrlResourceCreate,
)
from ..services import file_store, qa_service, rag_sources, repo_clone, vector_store
from ..services.citations import citation_url
from ..services.ingestion import run_ingestion, run_profile_backfill, set_profile_frozen
from ..services.pipeline import ProfileRef, QueryConfig, run_pipeline
from ..services.tokens import SPECIAL_TOKENS, count_tokens
from ..services.url_fetch import FetchError, check_url

router = APIRouter(tags=["rag"])
logger = structlog.get_logger()


class InvalidRequestError(QnaError):
    def __init__(self, message: str):
        super().__init__("VALIDATION_ERROR", message, 422)


# ---------------------------------------------------------------------------
# Ingestion profiles
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/rag/embedding-models", response_model=list[str])
async def list_embedding_models(
    course_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
) -> list[str]:
    """The models a profile can use: those the backend can reach (B.2)."""
    return list(settings.INFINITY_ENDPOINTS)


@router.get("/courses/{course_id}/rag/profiles", response_model=list[ProfileResponse])
async def list_profiles(
    course_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[IngestionProfile]:
    await qa_service.get_course(db, course_id)
    result = await db.execute(
        select(IngestionProfile)
        .where(IngestionProfile.course_id == course_id)
        .order_by(IngestionProfile.id)
    )
    return list(result.scalars().all())


@router.post(
    "/courses/{course_id}/rag/profiles",
    response_model=ProfileResponse,
    status_code=201,
)
async def create_profile(
    course_id: int,
    body: ProfileCreate,
    background: BackgroundTasks,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> IngestionProfile:
    """Create a profile. There is no edit endpoint: settings never change
    once created, so a profile name always means one configuration (D.5)."""
    await qa_service.get_course(db, course_id)
    if body.embedding_model not in settings.INFINITY_ENDPOINTS:
        raise InvalidRequestError(
            f"embedding_model must be one of: {', '.join(settings.INFINITY_ENDPOINTS)}"
        )
    prefix_tokens = (
        await asyncio.to_thread(count_tokens, body.document_prefix)
        if body.document_prefix
        else 0
    )
    limit = body.max_embed_tokens - prefix_tokens - SPECIAL_TOKENS
    for resource_type, fallback in body.chunking.model_dump().items():
        sizes = {"size": fallback.get("size")}
        if fallback["kind"] == "semantic":
            sizes = {
                "max_size": fallback["max_size"],
                "overflow.size": fallback["overflow"]["size"],
            }
        for field_name, size in sizes.items():
            if size > limit:
                raise InvalidRequestError(
                    f"chunking.{resource_type}.{field_name} is {size} tokens, but at "
                    f"most {limit} fit in max_embed_tokens after the prefix and the "
                    f"{SPECIAL_TOKENS} special tokens"
                )

    profile = IngestionProfile(
        course_id=course_id,
        name=body.name,
        embedding_model=body.embedding_model,
        query_prefix=body.query_prefix,
        document_prefix=body.document_prefix,
        max_embed_tokens=body.max_embed_tokens,
        chunking=body.chunking.model_dump(),
        created_by_user_id=member.user.id,
    )
    db.add(profile)
    try:
        await db.flush()
    except IntegrityError:
        raise ConflictError(f"A profile named {body.name!r} already exists")
    await db.commit()
    await db.refresh(profile)
    # A new profile gets every resource of the course and its historical Q&A
    # (D.5), so profiles don't silently differ in content.
    background.add_task(run_profile_backfill, profile.id)
    logger.info("ingestion_profile_created", course_id=course_id, name=body.name)
    return profile


@router.post("/courses/{course_id}/rag/profiles/{profile_id}/backfill", status_code=202)
async def backfill_profile(
    course_id: int,
    profile_id: int,
    background: BackgroundTasks,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Re-ingest every resource and the historical Q&A into one profile:
    for a profile created before a resource, or to rebuild after a lost volume.
    Refused for a frozen profile (D.1)."""
    profile = await _get_profile(db, course_id, profile_id)
    if profile.frozen:
        raise ConflictError("This profile is frozen; unfreeze it first")
    background.add_task(run_profile_backfill, profile.id)
    return {"queued": True}


@router.patch(
    "/courses/{course_id}/rag/profiles/{profile_id}/freeze",
    response_model=ProfileResponse,
)
async def freeze_profile(
    course_id: int,
    profile_id: int,
    body: ProfileFreezeUpdate,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> IngestionProfile:
    return await set_profile_frozen(
        db, course_id, profile_id, member.user.id, body.frozen
    )


async def _get_profile(
    db: AsyncSession, course_id: int, profile_id: int
) -> IngestionProfile:
    profile = await db.get(IngestionProfile, profile_id)
    if not profile or profile.course_id != course_id:
        raise NotFoundError(f"Profile {profile_id} not found")
    return profile


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------


async def _require_unfrozen_profile(db: AsyncSession, course_id: int) -> None:
    result = await db.execute(
        select(IngestionProfile.id).where(
            IngestionProfile.course_id == course_id,
            IngestionProfile.frozen.is_(False),
        )
    )
    if not result.first():
        raise ConflictError("Create an ingestion profile for this course first")


async def _get_resource(db: AsyncSession, course_id: int, resource_id: int) -> Resource:
    resource = await db.get(Resource, resource_id)
    if not resource or resource.course_id != course_id:
        raise NotFoundError(f"Resource {resource_id} not found")
    return resource


@router.get("/courses/{course_id}/rag/resources", response_model=list[ResourceResponse])
async def list_resources(
    course_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[Resource]:
    await qa_service.get_course(db, course_id)
    result = await db.execute(
        select(Resource).where(Resource.course_id == course_id).order_by(Resource.id)
    )
    return list(result.scalars().all())


@router.post(
    "/courses/{course_id}/rag/resources",
    response_model=ResourceResponse,
    status_code=202,
)
async def register_url_resource(
    course_id: int,
    body: UrlResourceCreate,
    background: BackgroundTasks,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Resource:
    """Register a page or a repository by URL and ingest it into every
    unfrozen profile of the course (C.2). Poll the resource for the result."""
    await qa_service.get_course(db, course_id)
    url, _ = urldefrag(body.url.strip())  # source_base never has a fragment (C.4)
    try:
        if body.resource_type == "REPOSITORY":
            # source_base is host/path, e.g. git.doit.wisc.edu/group/project
            clone_url, url = repo_clone.repository_location(url)
            await check_url(clone_url)
        else:
            await check_url(url)
    except (FetchError, repo_clone.CloneError) as exc:
        raise InvalidRequestError(str(exc))

    await _require_unfrozen_profile(db, course_id)

    resource = Resource(
        course_id=course_id,
        resource_type=body.resource_type,
        title=body.title,
        provided_via="URL",
        source_base=url,
        sync_status="QUEUED",
        created_by_user_id=member.user.id,
    )
    db.add(resource)
    # Committed before the job is scheduled, so the job can read it.
    await db.commit()
    await db.refresh(resource)
    background.add_task(run_ingestion, resource.id)
    logger.info("resource_registered", course_id=course_id, resource_id=resource.id)
    return resource


@router.post(
    "/courses/{course_id}/rag/resources/{resource_id}/resync",
    response_model=ResourceResponse,
    status_code=202,
)
async def resync_resource(
    course_id: int,
    resource_id: int,
    background: BackgroundTasks,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Resource:
    """Fetch a registered page again, or re-clone a repository, and replace
    its chunks in every unfrozen profile (C.6). The resource keeps its id,
    so it never has to be deleted and re-added (T4). Frozen profiles keep
    what they have (D.1)."""
    resource = await _get_resource(db, course_id, resource_id)
    if resource.provided_via != "URL":
        raise ConflictError("Uploaded resources are updated by uploading again")
    if resource.sync_status in ("QUEUED", "RUNNING"):
        raise ConflictError("This resource is already being synced")
    await _require_unfrozen_profile(db, course_id)
    resource.sync_status = "QUEUED"
    resource.sync_error = None
    await db.commit()
    await db.refresh(resource)
    background.add_task(run_ingestion, resource.id)
    logger.info("resource_resync", course_id=course_id, resource_id=resource.id)
    return resource


@router.get(
    "/courses/{course_id}/rag/resources/{resource_id}",
    response_model=ResourceResponse,
)
async def get_resource(
    course_id: int,
    resource_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Resource:
    return await _get_resource(db, course_id, resource_id)


@router.get(
    "/courses/{course_id}/rag/profiles/{profile_id}/resources/{resource_id}/chunks",
    response_model=list[ChunkResponse],
)
async def list_resource_chunks(
    course_id: int,
    profile_id: int,
    resource_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict]:
    """A resource's chunks in one profile, each with the link a citation of
    it would use, so staff can check the fragments."""
    profile = await _get_profile(db, course_id, profile_id)
    await _get_resource(db, course_id, resource_id)
    rows = await asyncio.to_thread(
        vector_store.resource_chunks, profile.collection_name, resource_id
    )
    return [
        {
            "id": row["id"],
            "chunk_index": row["metadata"]["chunk_index"],
            "section_path": row["metadata"]["section_path"],
            "rel_path": row["metadata"].get("rel_path", ""),
            "frag_status": row["metadata"]["frag_status"],
            "frag_note": row["metadata"]["frag_note"],
            "citation_url": citation_url(
                row["metadata"], course_id, settings.FRONTEND_URL
            ),
            "text": row["text"],
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Upload fallback (C.4)
# ---------------------------------------------------------------------------

ResourceTypeForm = Annotated[Literal["SYLLABUS", "SCHEDULE", "REPOSITORY"], Form()]


async def _plan(
    file: UploadFile, resource_type: str, source_base: str, keep_top_folder: bool
) -> tuple[str, file_store.UploadPlan]:
    try:
        source_base = file_store.check_source_base(source_base)
        data = await read_upload_capped(file, file_store.MAX_UPLOAD_BYTES)
        plan = await asyncio.to_thread(
            file_store.plan_upload,
            file.filename or "",
            data,
            resource_type,
            keep_top_folder,
        )
    except file_store.UploadError as exc:
        raise InvalidRequestError(str(exc))
    return source_base, plan


def _preview(source_base: str, plan: file_store.UploadPlan) -> dict:
    return {
        "source_base": source_base,
        "files": [
            {
                "rel_path": f.rel_path,
                "link_path": file_store.link_path(source_base, f.rel_path),
            }
            for f in plan.files
        ],
        "skipped": [{"name": n, "reason": r} for n, r in plan.skipped],
    }


@router.post(
    "/courses/{course_id}/rag/resources/upload/preview", response_model=UploadPreview
)
async def preview_upload(
    course_id: int,
    file: Annotated[UploadFile, File()],
    resource_type: ResourceTypeForm,
    source_base: Annotated[str, Form()],
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
    keep_top_folder: Annotated[bool, Form()] = False,
) -> dict:
    """Every file's full link path, before anything is stored. A typo in
    `source_base` shows here, not later as a low harness hit rate (C.4)."""
    await qa_service.get_course(db, course_id)
    source_base, plan = await _plan(file, resource_type, source_base, keep_top_folder)
    return _preview(source_base, plan)


@router.post(
    "/courses/{course_id}/rag/resources/upload",
    response_model=ResourceResponse,
    status_code=202,
)
async def upload_resource(
    course_id: int,
    file: Annotated[UploadFile, File()],
    resource_type: ResourceTypeForm,
    source_base: Annotated[str, Form()],
    title: Annotated[str, Form(min_length=1, max_length=255)],
    background: BackgroundTasks,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
    keep_top_folder: Annotated[bool, Form()] = False,
) -> Resource:
    """Upload a page, a repository file or a zip of a repository, store it,
    and ingest it into every unfrozen profile. Poll the resource for the result."""
    await qa_service.get_course(db, course_id)
    await _require_unfrozen_profile(db, course_id)
    source_base, plan = await _plan(file, resource_type, source_base, keep_top_folder)

    resource = Resource(
        course_id=course_id,
        resource_type=resource_type,
        title=title,
        provided_via="UPLOAD",
        source_base=source_base,
        sync_status="QUEUED",
        created_by_user_id=member.user.id,
    )
    db.add(resource)
    await db.flush()

    saved: list[str] = []
    try:
        for uploaded in plan.files:
            key, digest = await asyncio.to_thread(file_store.save, uploaded.data)
            saved.append(key)
            db.add(
                ResourceFile(
                    resource_id=resource.id,
                    rel_path=uploaded.rel_path,
                    storage_key=key,
                    content_hash=digest,
                    content_type=uploaded.content_type,
                    size_bytes=len(uploaded.data),
                )
            )
        # Committed before the job is scheduled, so the job can read it.
        await db.commit()
    except Exception:
        for key in saved:
            file_store.delete(key)
        raise
    await db.refresh(resource)
    background.add_task(run_ingestion, resource.id)
    logger.info(
        "resource_uploaded",
        course_id=course_id,
        resource_id=resource.id,
        files=len(plan.files),
        skipped=len(plan.skipped),
    )
    return resource


# ---------------------------------------------------------------------------
# POST /rag/compare: the T6 dry run (D.6)
# ---------------------------------------------------------------------------


@router.post("/courses/{course_id}/rag/compare", response_model=CompareResponse)
async def rag_compare(
    course_id: int,
    body: CompareRequest,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Run one question through the pipeline with the given configuration and
    return what it retrieved and answered. A dry run: it never creates a
    Question or Post and never ingests (T6). The profile must already exist
    (404); a generation model that isn't pulled gives 422, never a fallback."""
    await qa_service.get_course(db, course_id)
    result = await db.execute(
        select(IngestionProfile).where(
            IngestionProfile.course_id == course_id,
            IngestionProfile.name == body.ingestion_profile,
        )
    )
    profile = result.scalar_one_or_none()
    if profile is None:
        raise NotFoundError(f"Ingestion profile {body.ingestion_profile!r} not found")

    config = QueryConfig(
        profile=ProfileRef(
            id=profile.id,
            name=profile.name,
            embedding_model=profile.embedding_model,
            query_prefix=profile.query_prefix,
        ),
        similarity_threshold=body.similarity_threshold,
        system_prompt=body.system_prompt,
        generation_model=body.generation_model,
    )
    # The pipeline only reads: its chunk reader can only query (D.6, layer 2),
    # and it never calls qa_service (layer 1).
    outcome = await run_pipeline(
        course_id, body.question, config, rag_sources.chunk_reader()
    )

    # The full unfiltered top k goes to the log, not a table: a row could be
    # read as "persisted", which T6 forbids (D.2, D.6).
    logger.info(
        "rag_compare",
        course_id=course_id,
        profile=profile.name,
        similarity_threshold=body.similarity_threshold,
        generation_model=body.generation_model,
        system_prompt=body.system_prompt[:80],
        question=body.question[:200],
        matched=outcome.matched,
        candidates=[
            {
                "similarity": round(c.similarity, 4),
                "resource_type": c.resource_type,
                "section_path": c.metadata.get("section_path", ""),
                "source_url": c.source_url,
            }
            for c in outcome.candidates
        ],
        metrics=outcome.metrics,
        done_reason=outcome.done_reason,
    )
    return {
        "matched": outcome.matched,
        "retrieved_chunks": [
            {
                "resource_type": c.resource_type,
                "source_url": c.source_url,
                "similarity_score": round(c.similarity, 4),
                "text": c.text,
            }
            for c in outcome.retrieved
        ],
        "answer": outcome.answer if outcome.matched else None,
        "metrics": outcome.metrics,
    }
