# `frontend/student/src/pages/`

One component per route. Each page reads `courseId` from `useCourse()`, calls
the API through `lib/api.ts`, and keeps its own state with `useState`. There
is no global data cache. A page fetches when it mounts and again when
`courseId` changes.

| Page | Route | API calls |
|---|---|---|
| `LoginPage.tsx` | `/login` | `POST /auth/login`, then `POST /auth/exchange-temp` for dev login |
| `QuestionsPage.tsx` | `/questions` | `GET /courses/{id}/categories`, `GET /courses/{id}/questions?category_id&status&q` |
| `AskQuestionPage.tsx` | `/questions/new` | `GET /courses/{id}/categories`, `GET /courses/{id}/questions/similar?q`, `POST /courses/{id}/questions` |
| `QuestionDetailPage.tsx` | `/questions/:questionId` | `GET /courses/{id}/questions/{qid}`, `POST .../posts` |

## `LoginPage.tsx`

Two forms:
1. **Username and password** for local accounts. `POST /auth/login` returns
   an `access_token` directly.
2. **Dev Login with a netid**, which stands in for campus SSO.
   `POST /auth/login {netid}` returns a 15-minute `temp_token`, which is then
   exchanged at `/auth/exchange-temp` for an `access_token`. The exchange uses
   a raw `fetch` because it must send the temp token instead of the stored
   one. The backend rejects netid login outside development.

Both forms save the token to `localStorage.token`, call `refresh()` on the
course context, and navigate to `/questions`.

## `QuestionsPage.tsx`

This is the question board. It has a keyword search box, a category filter and a
status filter (Open, Closed or both). **Every change to a filter or a
keystroke in the search box sends a new request immediately; there is no
debounce.** The backend matches the search text against the question's title
and body only, using SQL `LIKE`. Category names and replies aren't searched,
so searching "git" finds nothing even though a "Git & CI/CD" category exists.
Each row shows the title, a green check when an answer has been
accepted, the author, the number of replies, the status badge and the
category badges. If the user has no courses, the page shows "You aren't
enrolled in any course yet."

## `AskQuestionPage.tsx`

While the student writes, links to similar resolved threads appear under the
title ([how they are chosen](../../../../docs/similar-questions.md)).

A form with a title, a body and category chips that can be toggled. At least
one category is required. The page refuses to submit without one ("Select at
least one category."), and the backend enforces the same rule with a 422. If
the course has no categories, the submit button is disabled and a message asks
the user to contact staff. On success the page navigates to the new
question's detail page.

## `QuestionDetailPage.tsx`

Shows the question, then every post in chronological order. Each post shows
the author's name, a **Course Staff** or **Student** badge taken from
`post.author_role` (the role recorded at posting time), whether it is an
**Answer** or a **Follow-up**, and a green border with "Verified by staff"
when `is_accepted` is true.

When the thread is `OPEN`, a reply form appears below the posts. A toggle
chooses between Follow-up (the default) and Answer, and the backend's response
(the whole updated question) replaces the page's state. When the thread is
`CLOSED`, the form is replaced by a lock message. Students have no controls
for accepting answers or closing threads; those exist only in the staff app.

**Where a RAG answer would appear:** an AI-generated answer would be a `Post`
in `question.posts`, so this page is where it gets displayed. Labeling it as
AI-generated and rendering its citations would need new fields in
`lib/types.ts` and new markup in the post card here.
