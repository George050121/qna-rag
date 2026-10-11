# `backend/app/common/`

Cross-cutting infrastructure shared by every router: authentication and
course-scoped authorization, the error model, logging, rate limiting and safe
file uploads. None of it is specific to one feature.

| File | Purpose | Wired in at |
|---|---|---|
| `dependencies.py` | FastAPI dependencies for "who is calling, and what may they do here" | `Depends(...)` in every router |
| `exceptions.py` | Application error classes and the global exception handlers | `register_exception_handlers(app)` in `main.py` |
| `logging.py` | structlog setup (console output in dev, JSON in prod) | `configure_logging()` at import time in `main.py` |
| `rate_limit.py` | slowapi `limiter` instance | `app.state.limiter` in `main.py`; decorators in `routers/auth.py` |
| `uploads.py` | Read an `UploadFile` with a hard size cap | Roster and staff CSV uploads in `routers/admin.py` |

## `dependencies.py`: authentication and authorization

Dependencies are layered, and each one builds on the previous:

```
_token_from_request      Bearer header, else the access_token cookie
        ▼
get_current_user         decode RS256 JWT → token_type must be access|temp → load User (else 401)
        ├─▶ require_admin            global role == ADMIN (else 403)        — every /api/admin route
        ▼
require_course_member    course_id comes from the path → CourseMember(user, course_role)
        ▼
require_course_staff     course_role == STAFF (else 403)
```

`require_course_member` is the core rule for every course-scoped route:

- A global **ADMIN** is treated as `STAFF` in every course without needing a
  grant.
- Any other user needs a `UserCourseAccess` row for that `course_id`.
  Without one, the request gets a **404 instead of a 403**, so the response
  doesn't reveal whether the course exists.
- **The `X-App-Surface` header can only lower a role.** The Student app sends
  `X-App-Surface: student`, which clamps the effective role to `STUDENT`. As a
  result, staff and admins using the Student app act exactly like students.
  The header never grants a role that the real access row doesn't give.

Routers receive a `CourseMember` and pass `member.user` and
`member.course_role` into services. `course_role` is what `Post.author_role`
records at posting time.

`get_refresh_token` reads the `refresh_token` cookie for `/auth/refresh`.

## `exceptions.py`: error model

Services raise typed errors and never build HTTP responses themselves:

| Class | HTTP | `error` code |
|---|---|---|
| `NotFoundError` | 404 | `NOT_FOUND` |
| `UnauthorizedError` | 401 | `UNAUTHORIZED` |
| `ForbiddenError` | 403 | `FORBIDDEN` |
| `ConflictError` | 409 | `CONFLICT` |
| `PayloadTooLargeError` | 413 | `PAYLOAD_TOO_LARGE` |

All of these subclass `QnaError(code, message, status_code)`, and the handler
returns `{"error": code, "message": message}`. Two other handlers cover the
remaining cases:

- **Request validation failures** return 422
  `{"error": "VALIDATION_ERROR", "message": "...", "detail": [...]}`.
  `validation_message()` joins the errors into one readable line, such as
  `password: String should have at least 8 characters`, because all three
  frontends show only the `message` field of an error response. The errors
  go through `jsonable_encoder` because a raw `ValueError` in the error
  context would otherwise crash JSON encoding and turn a 422 into a 500.
- **Any other exception** is logged and returns a generic 500
  `INTERNAL_ERROR`, so no stack trace reaches the client.

To add a new error type, subclass `QnaError`. The existing handler picks it up
automatically.

## `rate_limit.py`

Limits are keyed by client IP. They currently apply to `POST /auth/login`
(5 per 15 minutes) and `POST /auth/exchange-temp` (10 per minute).

**In development the key is a random UUID per request, so limits never
fire.** All local traffic shares one Docker-internal IP, and real limits would
lock out the whole team. Rate-limit behavior can only be observed with
`APP_ENV` set to something other than development.

## `uploads.py`

`read_upload_capped(file, max_bytes=2 MB)` reads the upload in 64 KB chunks
and raises `PayloadTooLargeError` as soon as the total passes the cap. Plain
`await file.read()` has no limit, and a client's `Content-Length` header can't
be trusted. Any new upload endpoint, such as one for course materials, should
use this function. Pass a larger `max_bytes` if the files are legitimately
bigger than CSVs.

## `logging.py`

Configures structlog once, with an ISO timestamp, the log level and the
logger name. Output is a colored console format in development and one JSON
object per line otherwise. Uvicorn access logs are reduced to WARNING outside
development. Code logs structured events with
`logger.info("event_name", key=value)` rather than formatted strings.
