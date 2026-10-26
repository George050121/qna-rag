# `frontend/staff/`

The Staff app is the course staff's view of the question board. It does
everything the Student app does, and staff can also close and reopen threads,
mark answers as verified, manage categories and resources, and configure
automatic AI answers per course. It uses the same stack as
`frontend/student/`: React 18, TypeScript, Vite, Tailwind CSS and React
Router.

## Running it

```bash
npm run dev:staff        # from the repo root, or `npm run dev` here
```

| | Development | Production |
|---|---|---|
| URL | http://localhost:5174 | `/staff/` behind nginx (http://localhost:8080/staff/ locally) |
| API | Vite proxies `/api` → `http://localhost:8000` | Same origin, routed by nginx |

To use it locally, an admin has to grant your netid **STAFF** access to the
course in the Admin app (http://localhost:5175), or you can sign in as a
global admin.

## Layout

```
staff/
├── index.html, vite.config.ts, tailwind.config.ts   same as student except port 5174, base /staff/, page title
└── src/
    ├── main.tsx, index.css      identical to student
    ├── App.tsx                  routes + Questions / Categories / Resources / AI Settings nav
    ├── components/ui/           identical copy of the student primitives  → see its README
    ├── lib/                     identical except X-App-Surface: staff     → see its README
    └── pages/                   student pages + moderation, Categories, Resources and AI Settings → see its README
```

## How `App.tsx` differs from the student app

```
<CourseProvider>
  /login                    → LoginPage
  <RequireAuth>             (token present in localStorage?)
    <Layout>                header: "Course Q&A — Staff", NavLink tabs (Questions | Categories | Resources | AI Settings),
                            course picker (when the user has more than one course), Logout
      /questions               → QuestionsPage
      /questions/new           → AskQuestionPage
      /questions/:questionId   → QuestionDetailPage   (with staff controls)
      /categories              → CategoriesPage       (staff only)
      /resources               → ResourcesPage        (staff only)
      /ai-settings             → AiSettingsPage       (staff only)
  *                         → /questions
```

- The header shows a fixed "Course Q&A — Staff" title instead of the course
  name. With only one course there is no picker, so the page doesn't show
  which course it is.
- **The app doesn't check the user's role.** A student can sign in and see
  every staff button. Access control lives entirely in the backend: staff
  actions return 403 unless the caller's real course role is STAFF (or the
  caller is a global admin). See `src/lib/README.md`.

## Things to know before changing it

- **This app is a copy of the student app.** `components/ui/`,
  `lib/CourseContext.tsx`, `lib/types.ts`, `lib/utils.ts`,
  `pages/QuestionsPage.tsx`, `main.tsx` and `index.css` are identical between
  the two. A change to any of them, such as a new field in `types.ts` for AI
  answers or theme tokens for T8, has to be made in both apps.
- **Staff controls span four pages.** `QuestionDetailPage.tsx` handles
  acceptance/close/reopen, `CategoriesPage.tsx` manages categories,
  `ResourcesPage.tsx` handles profiles, ingestion, citations and freeze,
  and `AiSettingsPage.tsx` configures live answers. Backend course-role
  checks remain authoritative for all of them.
- **Light/dark themes use semantic tokens**, including the Resources and
  AI Settings surfaces. The choice persists under `qna-theme`; use the
  existing utilities rather than introducing raw palette classes.
- **Auth limitations remain:** no token refresh and no automatic redirect
  on a 401 response. Re-login also renews the file-link cookie.
