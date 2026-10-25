# `backend/app/models/`

SQLAlchemy 2.0 ORM models (typed `Mapped[...]` columns) for every table in the
MySQL database. All of them inherit `Base` from `app/database.py`. Alembic
autogenerates migrations from these classes, so a schema change starts here.

| File | Models | Tables |
|---|---|---|
| `user.py` | `User` | `users` |
| `course.py` | `Course`, `CourseRoster`, `UserCourseAccess` | `courses`, `course_rosters`, `user_course_access` |
| `qa.py` | `Category`, `Question`, `QuestionCategory`, `Post`, `PostCitation` | `categories`, `questions`, `question_categories`, `posts`, `post_citations` |
| `resource.py` | `Resource`, `ResourceFile` | `resources`, `resource_files` |
| `rag.py` | `IngestionProfile`, `CourseRagSettings`, `RagRun` | `ingestion_profiles`, `course_rag_settings`, `rag_runs` |
| `__init__.py` | Re-exports all models | |

## Entity relationships

`A ──< B` means one `A` has many `B`.

```
User   ──< UserCourseAccess >──  Course        (a user's role in a course)
Course ──< CourseRoster                        (imported student list; no FK to users)
Course ──< Category
Course ──< Question ──< Post                   (a thread and its replies)
Question ──< QuestionCategory >── Category     (many-to-many tags)
User   ──< Question                            (author; also closed_by)
User   ──< Post                                (author; also accepted_by)
```

Deleting a `Course` cascades to its roster, access grants, categories and
questions. Deleting a `Question` cascades to its posts and category links.
Deleting a `User` cascades only to their access grants. The foreign keys from
questions and posts to `users` (author, `closed_by` and `accepted_by`) have no
`ON DELETE`, so deleting a user who has posted, closed a thread or accepted an
answer fails.

## Two kinds of role

- **`User.role`** is global: `ADMIN` or `USER`. Only admins can use the admin
  API, and an admin counts as `STAFF` in every course without needing a grant
  (enforced in `common/dependencies.py`, not here).
- **`UserCourseAccess.role`** is per course: `STUDENT` or `STAFF`. The table's
  primary key is `(user_id, course_id)`, so a user has at most one role in each
  course.

## `user.py`: `User`

One row per person or local account. `id` is a UUID string, not an integer.
There are two ways to identify a user, and both are nullable:

- `netid` (and `email`): set for campus users, created on first login through
  SSO or the dev netid login.
- `username` + `password_hash` (bcrypt): set for local accounts: the
  bootstrap admin, the `grader` account and users an admin creates.

`display_name` is optional. The services fall back to username, then netid,
when showing an author.

## `course.py`: courses and who can see them

- **`Course`**: just `name` and `semester`.
- **`CourseRoster`**: the student list imported from a Canvas CSV. It is
  bookkeeping, not access: a roster row has no link to `users`, only a
  `netid`. Access comes from `UserCourseAccess`, which the auth service adds
  automatically the next time a rostered netid logs in.
  `(course_id, netid)` is unique. Removing a student from a later upload sets
  `is_active = False` instead of deleting the row.
- **`UserCourseAccess`**: the grant that actually lets a user into a course.

## `qa.py`: the thread model

- **`Question`** is the root of a thread: `title`, `body` and `status`
  (`OPEN` or `CLOSED`). When staff close a thread, `closed_at` and
  `closed_by_user_id` are filled in, and reopening clears them. Indexed on
  `(course_id, status)` for the filtered list view.
- **`Post`** is every reply in the thread. `question.posts` is always ordered
  by `created_at`.
  - `kind`: `ANSWER` (tries to resolve the question) or `FOLLOWUP` (plain
    discussion). Only answers can be accepted.
  - `author_role`: `STUDENT` or `STAFF`, **copied from the author's course
    role at the moment of posting**. A "staff answer" badge never changes
    later if that person's access changes.
  - `is_accepted`, `accepted_by_user_id`, `accepted_at`: set by staff. The
    "at most one accepted answer per question" rule is enforced in
    `services/qa_service.py`, not by a database constraint.
- **`Category`**: a staff-managed tag, unique by name within a course.
- **`QuestionCategory`**: many-to-many join, so a question can carry several
  categories.

The `Enum` columns are MySQL `ENUM` types. Adding a value, such as a new
`author_role`, needs an Alembic migration, not just a code change.

## Where the RAG feature touches this directory

- **An AI-written answer:** `Post.author_role` has the value `AI` (migration
  003), and AI posts belong to the system user `AI_USER_ID` in `user.py`,
  which `services/bootstrap.py` creates at startup (design A.1). Its sources
  are `PostCitation` rows, `post.citations` in order (A.2).
- **Staff acceptance:** if the AI post's `kind` is `ANSWER`, the existing
  `is_accepted` fields and accept endpoint work unchanged. That's what T5's
  "same mechanism" requirement asks for.
- **Historical Q&A ingestion:** the source is `Question` rows that are
  `CLOSED` or have an accepted `Post`.
- **New tables:** ingested resources and their ingestion profiles will be new
  models here. Export each one from `__init__.py` **and** add it to the import
  list in `app/migrations/env.py`, which imports models by name. Otherwise
  `alembic revision --autogenerate` won't see the table.

## `resource.py` and `rag.py`: ingestion (T4)

Added in migration `002` (`docs/design-rag.md`, C.2 and D.5).

- **`Resource`** is one registered source in a course: `resource_type`
  (`SYLLABUS`, `SCHEDULE`, `REPOSITORY`), how it was `provided_via` (`URL` or
  `UPLOAD`), and the `source_base` its citations are built from.
  `sync_status` (`QUEUED`, `RUNNING`, `DONE`, `FAILED`) and `sync_error` are
  what the staff page polls. Its chunks aren't rows here: they live in
  ChromaDB, one copy per ingestion profile.
- **`ResourceFile`** is one stored file of a resource (an upload, or a file of
  a clone or zip), kept in `FILES_DIR` so it can be served back. Used from the
  upload work on Oct 19.
- **`IngestionProfile`** is a named chunking and embedding configuration in
  one course. Its collection is `collection_name`, `c{course_id}-p{id}`. There
  is no update endpoint: settings never change once created (D.5).
