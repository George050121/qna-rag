# `frontend/admin/src/pages/`

One component per route. Each page defines its own response interfaces,
fetches when it mounts, and keeps state with `useState`. All calls go to
`/api/admin/...`, except login.

| Page | Route | API calls |
|---|---|---|
| `LoginPage.tsx` | `/login` | `POST /auth/login {username, password}` |
| `CoursesPage.tsx` | `/courses` | `GET`/`POST /admin/courses`, `PUT /admin/courses/{id}` |
| `RosterPage.tsx` | `/courses/:courseId/roster` | `GET`/`POST /admin/courses/{id}/roster`, `PATCH .../roster/{entryId}`, `GET`/`POST /admin/courses/{id}/staff` |
| `UsersPage.tsx` | `/users` | `GET`/`POST /admin/users` |
| `UserDetailPage.tsx` | `/users/:userId` | `GET /admin/users/{id}`, `GET /admin/courses`, `POST`/`DELETE /admin/users/{id}/course-access[/{courseId}]` |

## `LoginPage.tsx`

Username and password only. Unlike the student and staff apps, there is
**no dev netid login**, so SSO-style users such as `stu1` can't sign in here.
Admins use the local account created at startup from
`ADMIN_USERNAME`/`ADMIN_PASSWORD` in `.env`. The `grader` account is also a
global admin.

After a successful login it checks the token's role with `isAdminToken()`
(`src/lib/auth.ts`). A non-admin account, such as a local `USER`, gets "This
account doesn't have admin access." and its token is not stored.

## `CoursesPage.tsx`

Lists every course. **New Course** creates a course from a name and a
semester, and the pencil button edits them inline. Each row has a **Roster**
button that opens `RosterPage`. Courses can't be deleted; the backend has no
endpoint for it either.

## `RosterPage.tsx`: two ways to put people into a course

| | Student roster | Course staff |
|---|---|---|
| CSV format | Canvas gradebook export with `Student` and `SIS Login ID` columns | `netid`, `full_name` and `email` columns |
| When access is granted | **The next time that netid logs in** (`_sync_roster_course_access` in `auth_service.py`) | **Immediately**: accounts are created if missing and STAFF access is granted |
| Re-uploading | Entries whose netid is missing from the new file are set to **inactive** | Adds to the existing staff; nobody is removed |
| Result shown | imported / updated / deactivated, plus row errors | accounts created / grants added / already staff, plus row errors |

Sample files are in `sample_rosters/` at the repository root.

- Each roster entry has an **Active/Inactive** toggle, which sends
  `PATCH {is_active}`. That call has no error handling.
- **Deactivating a roster entry doesn't remove access.** The login-time sync
  only ever adds STUDENT access. A student who already has access keeps it
  until an admin revokes it on `UserDetailPage`. The text on the page ("access
  is granted automatically the next time a listed netid logs in") describes
  granting only.
- Both uploads use `api.postForm` and are limited to 2 MB on the backend.

## `UsersPage.tsx`

Lists every account (local and SSO) with its display name, `@username` or
netid, and its global role (`USER` or `ADMIN`). **New Local Account** creates a
username/password account for people without campus SSO. Usernames must be 3
or more characters of letters, digits, `_` or `-`, and passwords must be 8–72
characters (validated by the backend). Clicking a row opens `UserDetailPage`.

## `UserDetailPage.tsx`

Shows a user's details and their course access (course name and role):

- **Grant:** choose a course and a role (STUDENT or STAFF), then
  `POST .../course-access`. **If the user already has access to that course,
  the backend updates the role**, so the same form promotes a student to
  staff or the reverse.
- **Revoke:** the trash button sends `DELETE` **immediately, with no
  confirmation and no error handling**.

## Backend admin features with no UI

These endpoints exist in `backend/app/routers/admin.py` but no page calls
them. They can only be used from the API docs at
http://localhost:8000/api/docs or with `curl`:

- `PUT /admin/users/{id}`: edit a user, including changing the global role to
  `ADMIN`
- `DELETE /admin/users/{id}`: delete a user
- `POST /admin/courses/{id}/roster/import`: roster rows as JSON instead of CSV
- `PATCH .../roster/{entryId}` with `netid`, `full_name` or `email` (the UI
  only toggles `is_active`)
