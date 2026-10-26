# `frontend/admin/`

The Admin app is for global administrators. They use it to create courses,
load student rosters and staff lists, create local accounts, and grant or
revoke per-course access. It has no access to the question board itself. It
uses the same stack as the other apps: React 18, TypeScript, Vite, Tailwind
CSS and React Router.

## Running it

```bash
npm run dev:admin        # from the repo root, or `npm run dev` here
```

| | Development | Production |
|---|---|---|
| URL | http://localhost:5175 | `/admin/` behind nginx (http://localhost:8080/admin/ locally) |
| API | Vite proxies `/api` → `http://localhost:8000` | Same origin, routed by nginx |
| Sign in | `ADMIN_USERNAME` / `ADMIN_PASSWORD` from `.env` | the same account, or the `grader` ADMIN account (only course staff know its password) |

## Layout

```
admin/
├── index.html, vite.config.ts, tailwind.config.ts   port 5175, base /admin/, page title "QnA — Admin"
└── src/
    ├── main.tsx, index.css      identical to the student app
    ├── App.tsx                  routes, admin-role guard, sidebar layout
    ├── components/ui/           identical copy of the shared primitives        → see its README
    ├── lib/                     api client (+ postForm), token role check, cn() → see its README
    └── pages/                   courses, roster/staff, users, user detail       → see its README
```

## How `App.tsx` fits together

```
<BrowserRouter basename=BASE_URL>          (no CourseProvider: the admin app isn't course-scoped)
  /login                         → LoginPage
  <RequireAdmin>                 redirects to /login unless the stored token's role is ADMIN
    <AdminLayout>                left sidebar: Courses, Users, Logout
      /courses                   → CoursesPage
      /courses/:courseId/roster  → RosterPage
      /users                     → UsersPage
      /users/:userId             → UserDetailPage
  *                              → /courses
```

- **`RequireAdmin` checks the role inside the token, not just that a token
  exists.** `isAdminToken()` in `src/lib/auth.ts` decodes the JWT payload
  and requires `role === "ADMIN"`. `LoginPage` runs the same check right
  after login and shows "This account doesn't have admin access." instead of
  storing a non-admin token. The signature isn't verified in the browser, so
  this is only a UI guard: the backend's `require_admin` dependency is still
  the real check, and every `/api/admin/...` call from a non-admin returns 403.
- **Shared token storage:** all three apps store the token under the same
  `localStorage` key (`token`), but each dev server runs on its own port, so
  each app has separate storage. In production all three apps are served
  from one origin under different paths, so they share `localStorage`.
  Logging into one app then logs you into the others, and logging out of one
  logs you out of all three. This is why `RequireAdmin` checks the role: a
  student's token can be present in the admin app's storage too.

## How admin data flows into the other apps

```
Admin: create course ──▶ courses
Admin: upload roster CSV ──▶ course_rosters ──(on that netid's next login)──▶ user_course_access (STUDENT)
Admin: upload staff CSV ──▶ users + user_course_access (STAFF), immediately
Admin: grant on user page ──▶ user_course_access (STUDENT|STAFF), immediately; updates the role if a grant exists
                                          │
                                          ▼
            GET /api/courses/mine → course picker in the Student and Staff apps
```

Removing a student from the roster (by re-uploading or toggling the entry to
Inactive) doesn't revoke access they already have. Only **Revoke** on the user
detail page removes it.

## Things to know before changing it

- **No `X-App-Surface` header and no course context.** These matter only for
  course-scoped routes, and the admin app uses none.
- **Response types are inline interfaces** in each page file, hand-copied
  from `backend/app/schemas/admin.py`.
- **Some admin actions have no UI.** Editing or deleting users, promoting a
  user to global ADMIN, JSON roster import and editing a roster entry's
  fields exist only as API endpoints. See `src/pages/README.md`.
- **Uploads are limited to 2 MB** by `read_upload_capped` on the backend.
  Course-material uploads use the separate staff RAG routes with their
  own larger cap; do not change CSV limits to accommodate those files.
- **The same semantic light/dark tokens as the other apps** and a persistent
  `qna-theme` choice. Token refresh and automatic redirect on 401 are still
  absent.
