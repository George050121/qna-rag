from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RagSettingsFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    live_profile_id: int | None = Field(..., gt=0)
    similarity_threshold: float = Field(..., ge=0, le=1, allow_inf_nan=False)
    system_prompt: str = Field(..., min_length=1, max_length=8000)
    generation_model: str = Field(..., min_length=1, max_length=100)

    @field_validator("system_prompt", "generation_model")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must contain non-whitespace text")
        return value  # Prompts are used verbatim by both pipeline paths.


class RagSettingsUpdate(RagSettingsFields):
    @model_validator(mode="after")
    def require_live_profile(self) -> RagSettingsUpdate:
        if self.enabled and self.live_profile_id is None:
            raise ValueError("Choose a live profile before enabling AI answers")
        return self


class RagSettingsResponse(RagSettingsFields):
    model_config = ConfigDict(from_attributes=True)

    course_id: int
    updated_at: datetime | None
    updated_by_user_id: str | None
