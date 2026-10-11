# `frontend/admin/src/lib/`

The admin app's `lib/` is smaller than the student and staff versions. It has
only the API client and the class-name helper, with no `CourseContext` and no
`types.ts`.

| File | Purpose |
|---|---|
| `api.ts` | `api.get/post/put/patch/delete`, plus **`postForm`** for file uploads |
| `utils.ts` | `cn()`: `clsx` combined with `tailwind-merge` (identical to the other apps) |

## `api.ts`

The JSON methods behave like the other apps' clients: requests go to `/api`
with `Authorization: Bearer <localStorage.token>`, a non-2xx response throws
`Error(message)` using the backend's `message` field, and an empty body
resolves to `{}`.

Differences from the student and staff clients:

- **No `X-App-Surface` header.** Admin endpoints (`/api/admin/...`) are
  guarded by `require_admin`, which checks the global `ADMIN` role and doesn't
  use course roles, so the header would have no effect.
- **`postForm(path, FormData)`** sends `multipart/form-data` for the roster
  and staff CSV uploads. It deliberately leaves out `Content-Type`, so the
  browser can set the multipart boundary itself. Its error handling copies
  `apiFetch`. On the backend, these uploads are read with
  `read_upload_capped` (`backend/app/common/uploads.py`), which has a
  **2 MB limit by default**.

## Why there is no `CourseContext` or `types.ts`

The admin app isn't scoped to one course. Pages take the course or user id
from the URL (`/courses/:courseId/roster`, `/users/:userId`) instead of from a
selected-course context. Response types are declared as small interfaces at
the top of each page file. As in the other apps, they are hand-written copies
of the backend schemas in `backend/app/schemas/admin.py`.
