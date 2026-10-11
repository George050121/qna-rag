# `frontend/staff/src/lib/`

Non-visual code shared by the staff pages. `CourseContext.tsx`, `types.ts` and
`utils.ts` are **identical** to `frontend/student/src/lib/`. `api.ts` differs
in one constant. The student version's README,
[`frontend/student/src/lib/README.md`](../../../student/src/lib/README.md),
describes all four files in detail. In short:

| File | Purpose |
|---|---|
| `api.ts` | `api.get/post/put/patch/delete` over `fetch('/api' + path)`, with the bearer token from `localStorage.token`. Non-2xx responses throw `Error(message)`. |
| `CourseContext.tsx` | `useCourse()` returns `{courses, courseId, setCourseId, refresh}`. The selected course is saved in `localStorage.course_id`. |
| `types.ts` | Hand-written copies of the backend response schemas. They must be kept in sync with `backend/app/schemas/qa.py` and with the student copy. |
| `utils.ts` | `cn()` for merging class names. |

## The difference: `X-App-Surface: staff`

`api.ts` sends `X-App-Surface: staff` instead of `student`. **This header
doesn't grant staff rights.** The backend (`require_course_member` in
`backend/app/common/dependencies.py`) first looks up the caller's real course
role, and the header can only lower that role to `STUDENT`. The value `staff`
therefore means "don't lower it":

| Account | Effective role in this app |
|---|---|
| Course STAFF | `STAFF`: can close and reopen threads, verify answers and manage categories |
| Global ADMIN | `STAFF` in every course |
| Course STUDENT | `STUDENT`: the staff controls are visible, but the backend rejects them with 403 |

Posts written here record `author_role` as the effective role, so a staff
member's reply shows the **Course Staff** badge. The same person's reply from
the Student app shows **Student**.

The same limitations as the student app apply: the access token is never
refreshed, and a 401 doesn't redirect to login.
