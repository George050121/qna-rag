# `frontend/student/src/lib/`

Non-visual code that every page relies on: the API client, the current-course
state, the response types and one class-name helper.

| File | Purpose |
|---|---|
| `api.ts` | `api.get/post/put/patch/delete`: a thin `fetch` wrapper around `/api` |
| `CourseContext.tsx` | `CourseProvider` and the `useCourse()` hook: the user's courses and which one is selected |
| `types.ts` | TypeScript interfaces for API responses |
| `utils.ts` | `cn(...)`: `clsx` combined with `tailwind-merge`, used by `components/ui` |

## `api.ts`

Every request goes to the relative path `/api/...`. In development the Vite
dev server proxies it to `http://localhost:8000` (see `vite.config.ts`). In
production nginx serves the app and the API from the same origin.

Each request includes these headers:
- `Authorization: Bearer <token>`, read from `localStorage.token` when the
  token exists.
- **`X-App-Surface: student`**. The backend uses this header to clamp the
  caller's course role to `STUDENT` (see
  `backend/app/common/dependencies.py`). Because of it, a staff member or
  admin signed into this app is treated exactly like a student. Staff-only
  actions return 403, and their posts are recorded with
  `author_role = STUDENT`.

Error handling: a non-2xx response throws `Error(message)`, using the
backend's `{"message": ...}` body when there is one, otherwise
`HTTP <status>`. An empty 2xx body resolves to `{}`.

**Token lifetime:** the app only ever stores the access token, which expires
after 2 hours. It never calls `/api/auth/refresh`, and a 401 doesn't clear the
token or redirect. After the token expires, pages show errors (or "You aren't
enrolled in any course yet", because the course list fails to load) until the
user logs out and back in.

## `CourseContext.tsx`

`CourseProvider` wraps the whole router (see `App.tsx`) and holds:
- `courses`: the result of `GET /api/courses/mine`, a list of `{id, name,
  semester, role}`.
- `courseId`: the selected course. It is saved in `localStorage.course_id` so
  it survives a page reload. If the saved course is no longer in the list,
  the first course is used instead.
- `refresh()`: reloads `courses`. The provider stays mounted across
  `/login` ↔ `/questions` navigation, so `LoginPage` and logout must call
  `refresh()` explicitly. Otherwise the previous user's courses would remain.

Every page reads `courseId` from `useCourse()` and builds its URLs from it
(`/courses/${courseId}/...`). The course id is never part of the browser URL.

## `types.ts`

Hand-written copies of the backend response schemas in
`backend/app/schemas/qa.py`: `MyCourse`, `Category`, `AuthorSummary`,
`QuestionSummary`, `Post` and `QuestionDetail`. Datetimes are `string` (ISO).
Nothing generates or checks these against the backend. **When a backend
response gains a field (for example, AI-answer citations on `Post`), this file
has to be updated by hand**, and so does the matching file in the staff app.
