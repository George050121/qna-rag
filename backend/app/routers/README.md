# `backend/app/routers/`

The FastAPI routers that make up the HTTP API. `main.py` mounts all four under
`/api`, and nginx forwards `/api/` from port 8080 to the backend. Each router
handles the HTTP side: path and query parameters, request and response schemas
(`app/schemas/`) and permissions (`common/dependencies.py`). It hands the
actual work to `app/services/`.

| File | Prefix | Who can call it |
|---|---|---|
| `health.py` | `/api/health` | Anyone. Returns `{"status": "ok"}`. It doesn't check the database. `deployment_instructions.md` uses it to confirm a deploy is up; Docker Compose doesn't call it. |
| `auth.py` | `/api/auth` | Anyone. Login, token exchange, refresh and logout. |
| `qa.py` | `/api` | Logged-in course members. Some actions are staff only. |
| `admin.py` | `/api/admin` | Global `ADMIN` only, on every route. |
| `rag.py` | `/api` | Course staff (and global admins), on every route. Ingestion profiles and course resources. |
| `files.py` | `/api/files` | Course members, by the `file_session` cookie only. Serves stored files for citation links. |

## How permissions are applied

Each handler declares a dependency instead of checking roles itself:

- `get_current_user`: any valid access token.
- `require_course_member`: the caller has a grant for the `course_id` in the
  path, or is a global admin. Returns a `CourseMember(user, course_role)`.
  If there's no grant, the response is 404, not 403.
- `require_course_staff`: the same, but `course_role` must be `STAFF`.
- `require_admin`: global `role == "ADMIN"`.

The Student and Staff apps send an `X-App-Surface` header with every request
(`frontend/*/src/lib/api.ts`). `student` lowers a staff user's `course_role`
to `STUDENT` for that request, and no value ever raises it. So who counts as staff depends on
which app made the request, not only on who is calling.

## `auth.py`: logging in

| Endpoint | What it does |
|---|---|
| `POST /auth/login` | Two modes. `{"username", "password"}` checks a local account and returns an **access token**, setting the **refresh cookie**. `{"netid"}` is the **dev login**, available only when `APP_ENV=development`: it creates the user if needed and returns a **temp token**. Rate limited to 5 per 15 minutes per IP (not enforced in development). |
| `GET /auth/oauth2-callback` | Campus SSO. Trusts the `X-Auth-Request-User` and `X-Auth-Request-Email` headers **only** when `X-Proxy-Shared-Secret` matches `OAUTH2_PROXY_SHARED_SECRET`, and fails closed if that isn't set. Returns a small HTML page that redirects to `/{student,staff,admin}/login` with a temp token in the URL fragment. |
| `POST /auth/exchange-temp` | Exchanges a temp token for an access token plus refresh cookie. |
| `POST /auth/refresh` | Uses the refresh cookie to issue a new access token and a new refresh cookie. |
| `POST /auth/logout` | Clears the refresh cookie. Access tokens aren't revoked; they simply expire after 2 hours. |

**`APP_ENV` defaults to `development`** (`app/config.py`), and
`docker-compose.yml` sets it explicitly. Whenever it's `development`, anyone
can sign in as any netid with no password, including a staff member's. The
deployed VM must set `APP_ENV=production` (`deployment_instructions.md`).

The refresh cookie is HttpOnly, scoped to `/api/auth`, and `Secure` outside
development. Netid and SSO logins both go **login → temp token →
`exchange-temp` → access token**. The first step also runs the roster sync in
`auth_service`, so a rostered student has course access by the time they
reach the course picker.

## `qa.py`: the Q&A board

| Endpoint | Permission | Notes |
|---|---|---|
| `GET /courses/mine` | any user | The course picker: every course with your role. An admin sees **every** course as `STAFF`. |
| `GET /courses/{id}/categories` | member | |
| `POST /courses/{id}/categories` | staff | 409 on a duplicate name |
| `PATCH`, `DELETE /courses/{id}/categories/{cat_id}` | staff | |
| `GET /courses/{id}/questions` | member | Filters: `category_id`, `status=OPEN\|CLOSED`, `q` (keyword, at most 200 characters) |
| `POST /courses/{id}/questions` | member | Staff can ask questions too |
| `GET /courses/{id}/questions/{qid}` | member | Full thread with all posts |
| `POST /courses/{id}/questions/{qid}/posts` | member | `kind` is `ANSWER` or `FOLLOWUP`. `author_role` comes from `member.course_role`, never from the request body. 409 if the thread is closed. |
| `PATCH /courses/{id}/questions/{qid}/posts/{pid}/accept` | staff | Body `{"is_accepted": bool}`. Only answers can be accepted; at most one per thread. |
| `POST /courses/{id}/questions/{qid}/close` | staff | |
| `POST /courses/{id}/questions/{qid}/reopen` | staff | |

Every write that changes a thread returns the full updated `QuestionDetail`,
so the frontend can redraw the thread from the response. Accept, close and
reopen also queue `ingestion.run_thread_reindex` after their commit, so the
thread's historical Q&A entry follows it (docs/design-rag.md, E.4).

## `admin.py`: courses, rosters, staff and users

| Area | Endpoints |
|---|---|
| Courses | `GET`/`POST /admin/courses`, `GET`/`PUT /admin/courses/{id}`. There is no delete. |
| Roster | `GET /admin/courses/{id}/roster`; `POST …/roster` (Canvas CSV upload); `POST …/roster/import` (rows already mapped by the frontend); `PATCH …/roster/{roster_id}` (edit or deactivate one entry) |
| Staff | `GET /admin/courses/{id}/staff`; `POST …/staff` (staff CSV upload, takes effect immediately) |
| Users | `GET`/`POST /admin/users`; `GET`/`PUT`/`DELETE /admin/users/{id}`. `POST` creates a local username/password account. Admins can't be deleted. |
| Course access | `POST /admin/users/{id}/course-access` (grant a role, or change an existing one); `DELETE /admin/users/{id}/course-access/{course_id}` |

CSV uploads go through `read_upload_capped` in `common/uploads.py` (2 MB
default) before the roster or staff service parses them.

## `rag.py`: ingestion profiles and resources

| Endpoint | Notes |
|---|---|
| `GET`, `POST /courses/{id}/rag/profiles` | `POST` validates the model against `INFINITY_ENDPOINTS` and every chunk `size` against `max_embed_tokens` (422); 409 on a duplicate name. There's no edit endpoint (D.5). |
| `POST /courses/{id}/rag/compare` | The T6 dry run (D.6). Body: `question`, `ingestion_profile` (a name), `similarity_threshold`, `system_prompt`, `generation_model`; unknown fields are 422. 404 for an unknown profile; 422 `MODEL_NOT_AVAILABLE` for a model Ollama hasn't pulled, never a fallback; 503 if Infinity or Ollama is down. Returns `matched`, `retrieved_chunks` (at or above the threshold), `answer` (null when nothing matched) and `metrics` (never null). Writes nothing; logs one `rag_compare` line with the unfiltered top k. |
| `POST /courses/{id}/rag/profiles/{pid}/backfill` | **202**. Re-ingests every resource and the historical Q&A into one profile; 409 if it's frozen. Creating a profile does this automatically. |
| `PATCH /courses/{id}/rag/profiles/{pid}/freeze` | `{frozen: bool}`; course staff/admin only. Waits for active ingestion, records/clears `frozen_at` and `frozen_by_user_id`, and returns the profile. Queued ingestion and historical reindex skip frozen profiles. |
| `GET /courses/{id}/rag/resources` | Every resource with its `sync_status` |
| `POST /courses/{id}/rag/resources` | Registers a syllabus or schedule page, or a repository (`resource_type: REPOSITORY`, shallow-cloned with `GITLAB_TOKEN`), by URL and returns **202**. The URL is checked first (422 for a non-public host); 409 if the course has no unfrozen profile. It commits, then queues `services.ingestion.run_ingestion`. |
| `GET /courses/{id}/rag/resources/{rid}` | Poll this until `sync_status` is `DONE` or `FAILED` |
| `POST /courses/{id}/rag/resources/{rid}/resync` | **202**. Fetches a page again or re-clones a repository, and replaces its chunks in every unfrozen profile (C.6). 409 for an upload (upload again instead), a sync already queued or running, or no unfrozen profile. |
| `POST /courses/{id}/rag/resources/upload/preview` | Multipart: `file`, `resource_type`, `source_base`, optional `keep_top_folder`. Stores nothing; returns every file's link path and what was skipped (C.4). |
| `POST /courses/{id}/rag/resources/upload` | The same fields plus `title`. Stores the files under `FILES_DIR`, returns **202** and queues ingestion. A `.html` page for a syllabus or schedule; a `.md`, `.pdf` or `.zip` for a repository. |
| `GET /courses/{id}/rag/profiles/{pid}/resources/{rid}/chunks` | The resource's chunks in one profile, each with its `citation_url`, for checking fragments |

## `rag_settings.py`: live automatic answers

All three endpoints require course staff (or global admin); the student app
surface remains forbidden even for a staff account.

| Endpoint | Notes |
|---|---|
| `GET /courses/{id}/rag/settings` | Saved settings, or disabled `RAG_DEFAULT_*` values without creating a row. Does not depend on Ollama. |
| `PUT /courses/{id}/rag/settings` | Full replacement: `enabled`, `live_profile_id`, `similarity_threshold`, `system_prompt`, `generation_model`. Requires a same-course profile when enabling; model availability is checked when enabling or changing the model. Turning off an unchanged model works offline. Commits and returns the settings with audit fields. |
| `GET /courses/{id}/rag/generation-models` | Sorted names from Ollama's pulled models; 503 if unavailable. |

## `files.py`: citation links to stored files

`GET /files/{course_id}/{resource_id}/{path}`, where `path` is the resource's
`source_base`, plus `/rel_path` inside a repository. The path is compared as a
string with the stored `resource_files` rows, never used on the filesystem.
Authentication is the `file_session` cookie that `auth.py` sets at login,
temp-token exchange and refresh (`Path=/api/files`), read by
`file_session_user` in `common/dependencies.py`. No cookie gives a 401 "sign in
again" page; no access to the course gives 404. HTML and the generated
markdown line viewer are sent with `Content-Security-Policy: sandbox`; PDFs
are not (C.4).

## Commits

Most write handlers call `await db.commit()` themselves. Several don't: the
category update and delete handlers, `PUT /admin/courses/{id}`,
`PATCH …/roster/{roster_id}`, and `PUT` and `DELETE /admin/users/{id}`. (The
two course-access endpoints commit explicitly since 2026-10-24: relying on
`get_db` let a request sent right after the 204 miss the new access.) Those rely on `get_db`, which commits when the request
finishes without an error. Both behave the same for the client. A new handler
should call `commit()` explicitly, because it's easier to see what happens.

## Where the RAG feature touches this directory

- **A new router** (for example `rag.py`, included in `main.py` with
  `prefix="/api"`) for T4 resource management (register a URL, upload a file,
  re-sync, choose an ingestion profile) and the T6 contract
  `POST /api/courses/{course_id}/rag/compare`. Both are staff only:
  `require_course_staff` already lets global admins through, which matches
  "staff/admin-only".
- **`/rag/compare` must be a dry run.** It must not call `create_question` or
  `create_post`, so nothing is written to the board.
- **Auto-answering:** `create_question` in `qa.py` is where a new question is
  committed. Starting the RAG pipeline after that commit, for example with a
  FastAPI `BackgroundTasks`, keeps the student's request fast. A background
  task needs its own database session, because the request's session closes
  when the response is sent.
- **Uploads:** the upload fallback for course files can reuse
  `read_upload_capped`, with a larger `max_bytes` for PDFs.
