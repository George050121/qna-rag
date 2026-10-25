# `backend/app/schemas/`

Pydantic v2 models that define the HTTP API contract: what request bodies the
routers accept and what shapes they return. There is no business logic here.
The routers in `../routers/` use these as `body:` parameters and as
`response_model=`.

| File | Covers | Used by |
|---|---|---|
| `auth.py` | Login request, access/temp/refresh token responses | `routers/auth.py` |
| `qa.py` | Categories, questions, posts, accept toggle, course picker | `routers/qa.py` |
| `admin.py` | Courses, roster rows and CSV results, staff CSV results, local users, course-access grants | `routers/admin.py` |
| `rag_settings.py` | Full live-answer settings replacement and response audit fields | `routers/rag_settings.py` |

## Conventions

- **Request models forbid unknown fields.** Every `*Create`, `*Update`,
  `*Patch` and `*In` model sets `ConfigDict(extra="forbid")`, so a typo in a
  JSON key produces a 422, not a silently ignored field.
- **Validation happens here, not in services.** Length limits, regex patterns
  and enums are expressed as `Field(...)` constraints. The services assume
  they receive valid input. Examples:
  - `PostCreate.kind` must match `^(ANSWER|FOLLOWUP)$`.
  - `QuestionCreate.category_ids` needs **at least one** category
    (`min_length=1`). A question can't be posted without a category. The
    Ask Question pages also check this before sending ("Select at least one
    category."), so the backend's 422 only shows up for direct API calls.
  - `CourseAccessGrant.role` must be `STUDENT` or `STAFF`. `UserUpdate.role`
    must be `USER` or `ADMIN`, which is the global role and a separate concept
    from the course role.
  - Usernames are lowercased by a `field_validator`. Passwords are limited to
    8–72 characters, because bcrypt ignores bytes after 72.
- **`*Update` and `*Patch` models are partial.** Every field is optional, and
  services only apply the fields that are not `None`, except `RagSettingsUpdate`:
  its PUT replaces all five fields, rejects blank prompts and out-of-range
  thresholds, and requires a profile when enabling. Responses allow a null
  profile after a profile deletion has cleared the foreign key.
- **`LoginRequest`** accepts either `username`+`password` or `netid`, and a
  `model_validator` rejects requests that have neither. The `netid` path is
  dev-only. The router refuses it outside development.

## Two kinds of response models

1. **ORM-backed** (`model_config = ConfigDict(from_attributes=True)`):
   `CategoryResponse`, `CourseResponse`, `RosterEntryResponse` and
   `UserResponse`. The router returns the SQLAlchemy object directly, and
   Pydantic reads its attributes.
2. **Dict-backed**: `QuestionSummary`, `QuestionDetail`, `PostResponse` and
   `AuthorSummary`. These are filled from plain dicts built by the
   `serialize_*` functions in `services/qa_service.py`. Those functions
   flatten relationships, for example `author` → `{id, display_name}`, and
   compute derived fields such as `post_count` and `has_accepted_answer`.

**Practical consequence:** to add a field to a question or post response (for
example, AI-answer citations), update both the schema here **and** the
matching `serialize_*` function in `qa_service.py`. The response is validated
against the schema, so a field missing from either place is dropped or causes
a validation error.

`UserWithAccessResponse.course_access` is typed loosely as `list[dict]`, and
its shape is set by `routers/admin.py`.
