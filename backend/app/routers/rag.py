"""
Staff endpoints for ingestion profiles and course resources
(docs/design-rag.md, C.2, C.4, D.5).

Registering a resource returns 202: ingestion runs in the background and
staff poll the resource's `sync_status` (D.5).
"""

from __future__ import annotations

import asyncio
from typing import Annotated
from urllib.parse import urldefrag

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..common.dependencies import CourseMember, require_course_staff
from ..common.exceptions import ConflictError, NotFoundError, QnaError
from ..config import settings
from ..database import get_db
from ..models.rag import IngestionProfile
from ..models.resource import Resource
from ..schemas.rag import (
    ChunkResponse,
    ProfileCreate,
    ProfileResponse,
    ResourceResponse,
    UrlResourceCreate,
)
from ..services import qa_service, vector_store
from ..services.citations import citation_url
from ..services.ingestion import run_ingestion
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
        if fallback["size"] > limit:
            raise InvalidRequestError(
                f"chunking.{resource_type}.size is {fallback['size']} tokens, but at "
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
    logger.info("ingestion_profile_created", course_id=course_id, name=body.name)
    return profile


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
    """Register a syllabus or schedule page by URL and ingest it into every
    unfrozen profile of the course (C.2). Poll the resource for the result."""
    await qa_service.get_course(db, course_id)
    url, _ = urldefrag(body.url.strip())  # source_base never has a fragment (C.4)
    try:
        await check_url(url)
    except FetchError as exc:
        raise InvalidRequestError(str(exc))

    result = await db.execute(
        select(IngestionProfile.id).where(
            IngestionProfile.course_id == course_id,
            IngestionProfile.frozen.is_(False),
        )
    )
    if not result.first():
        raise ConflictError("Create an ingestion profile for this course first")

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
            "frag_status": row["metadata"]["frag_status"],
            "frag_note": row["metadata"]["frag_note"],
            "citation_url": citation_url(
                row["metadata"], course_id, settings.FRONTEND_URL
            ),
            "text": row["text"],
        }
        for row in rows
    ]
