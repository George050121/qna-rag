"""Course staff's live auto-answer settings (design D.7)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..common.dependencies import CourseMember, require_course_staff
from ..common.exceptions import NotFoundError
from ..config import settings
from ..database import get_db
from ..models.rag import CourseRagSettings, IngestionProfile
from ..schemas.rag_settings import RagSettingsResponse, RagSettingsUpdate
from ..services import generation, qa_service

router = APIRouter(tags=["rag"])


@router.get("/courses/{course_id}/rag/settings", response_model=RagSettingsResponse)
async def get_settings(
    course_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CourseRagSettings | dict:
    await qa_service.get_course(db, course_id)
    saved = await db.get(CourseRagSettings, course_id)
    if saved is not None:
        return saved
    # Reading never creates a row or silently enables student-facing answers.
    return {
        "course_id": course_id,
        "enabled": False,
        "live_profile_id": None,
        "similarity_threshold": settings.RAG_DEFAULT_THRESHOLD,
        "system_prompt": settings.RAG_DEFAULT_SYSTEM_PROMPT,
        "generation_model": settings.RAG_DEFAULT_MODEL,
        "updated_at": None,
        "updated_by_user_id": None,
    }


@router.get("/courses/{course_id}/rag/generation-models", response_model=list[str])
async def list_generation_models(
    course_id: int,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[str]:
    await qa_service.get_course(db, course_id)
    return sorted(await generation.pulled_models())


@router.put("/courses/{course_id}/rag/settings", response_model=RagSettingsResponse)
async def update_settings(
    course_id: int,
    body: RagSettingsUpdate,
    member: Annotated[CourseMember, Depends(require_course_staff)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CourseRagSettings:
    await qa_service.get_course(db, course_id)
    if body.live_profile_id is not None:
        profile = await db.get(IngestionProfile, body.live_profile_id)
        if profile is None or profile.course_id != course_id:
            raise NotFoundError(f"Profile {body.live_profile_id} not found")

    saved = await db.get(CourseRagSettings, course_id)
    previous_model = saved.generation_model if saved else settings.RAG_DEFAULT_MODEL
    # Enabling and model changes require a pulled model. Disabling must still
    # work when Ollama is offline or the currently saved model was removed.
    if body.enabled or body.generation_model != previous_model:
        await generation.ensure_model_available(body.generation_model)
    if saved is None:
        saved = CourseRagSettings(course_id=course_id)
        db.add(saved)
    for key, value in body.model_dump().items():
        setattr(saved, key, value)
    saved.updated_by_user_id = member.user.id
    await db.commit()
    await db.refresh(saved)
    return saved
