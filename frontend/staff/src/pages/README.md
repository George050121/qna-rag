# `frontend/staff/src/pages/`

One component per route. The pages follow the same pattern as the student
app: read `courseId` from `useCourse()`, call `lib/api.ts`, and keep state
locally with `useState`. Three pages are almost unchanged from the student
app. `QuestionDetailPage` adds the staff controls, and `CategoriesPage`
exists only here.

| Page | Route | Compared with the student app |
|---|---|---|
| `LoginPage.tsx` | `/login` | Same flows (password login, and dev netid login → temp token → exchange); only the heading says "Staff Login" |
| `QuestionsPage.tsx` | `/questions` | Identical file: search, category and status filters, no debounce |
| `AskQuestionPage.tsx` | `/questions/new` | Same form; when the course has no categories, it says to add one from the Categories page |
| `QuestionDetailPage.tsx` | `/questions/:questionId` | Adds the close/reopen and verify controls; replies default to **Answer** |
| `CategoriesPage.tsx` | `/categories` | Staff only: list, create and delete categories |
| `ResourcesPage.tsx` | `/resources` | Staff only: ingestion profiles, URL and upload ingestion, and chunk citation links |
| `AiSettingsPage.tsx` | `/ai-settings` | Staff only: enable answers, select a course profile, generation model, threshold and system prompt |

For the shared pages, see
[`frontend/student/src/pages/README.md`](../../../student/src/pages/README.md).

## `QuestionDetailPage.tsx`: staff controls

| Control | Shown on | API call | Effect |
|---|---|---|---|
| **Close thread / Reopen** | The question card | `POST /courses/{id}/questions/{qid}/close` or `/reopen` | Toggles `status`. While a thread is closed, the reply form is replaced by "This thread is closed. Reopen it above to add more posts." |
| **Mark verified / Verified** | Every post where `kind === 'ANSWER'` | `PATCH .../posts/{pid}/accept {is_accepted}` | Toggles `is_accepted`. The backend keeps **at most one** accepted answer per question, so verifying one answer clears the others. Follow-ups never get this button. |

- Every call returns the whole updated question, which replaces the page
  state. Nothing is updated optimistically.
- One `busy` flag disables every control while a request is in flight.
- Errors from these actions and from posting show in one place, above the
  list of posts.
- The reply form starts on **Answer** (in the student app it starts on
  Follow-up), because staff replies are usually answers.

AI answers are labeled with a violet sparkle and show citations with match
scores. "Mark verified" accepts an AI answer just like a human answer; only
then is it eligible for historical Q&A ingestion.

## `AiSettingsPage.tsx`

Loads saved settings and the course's profiles together. Model availability
loads separately, so an unavailable Ollama does not block disabling answers.
The form starts disabled for a new course and requires a selected profile to
enable it. Changes are saved explicitly; the form shows unsaved changes,
save errors and the last save time, with a discard action. Switching courses
remounts the form to prevent late requests or drafts crossing course boundaries.
The prompt is collapsed initially, while the threshold's effect is explained
beside the input. The existing theme tokens style both light and dark mode.

## `CategoriesPage.tsx`

- Lists the course's categories (`GET /courses/{id}/categories`).
- **Create:** a name (required) and an optional description, sent with
  `POST`. A duplicate name in the same course returns 409, which is shown as
  the form error.
- **Delete:** the trash button calls `DELETE` **immediately, with no
  confirmation**. The request has no error handling, so a failure only shows
  up in the browser console. In the database, deleting a category also
  deletes its question links (cascade), so questions filed only under that
  category end up with no category at all.
- There is no rename or edit UI, although the backend supports
  `PATCH /courses/{id}/categories/{cid}`.
