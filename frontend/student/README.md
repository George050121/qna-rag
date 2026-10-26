# `frontend/student/`

The Student app is a React 18 + TypeScript single-page app built with Vite and
styled with Tailwind CSS. Students use it to browse a course's question board,
ask questions and reply in threads. It has no staff controls: accepting
answers, closing threads and managing categories all live in
`frontend/staff/`.

## Running it

```bash
npm run dev:student      # from the repo root, or `npm run dev` here
```

| | Development | Production |
|---|---|---|
| URL | http://localhost:5173 | `/student/` behind nginx (http://localhost:8080/student/ locally) |
| API | Vite proxies `/api` → `http://localhost:8000` | Same origin, routed by nginx |
| Base path | `/` | `/student/` (`base` in `vite.config.ts`, and `basename` on the router) |

`npm run build` runs `tsc -b` first, so the build fails on type errors. CI runs
`tsc --noEmit` for every app as well.

## Layout

```
student/
├── index.html            mounts #root, loads src/main.tsx
├── vite.config.ts        dev port 5173, /api proxy, production base path
├── tailwind.config.ts    semantic color utilities + system/serif font stacks
└── src/
    ├── main.tsx          createRoot + StrictMode
    ├── App.tsx           routes, auth guard, header layout
    ├── index.css         Tailwind layers + shared light/dark semantic RGB tokens
    ├── components/ui/    Button, Badge, Card, Input, Textarea   → see its README
    ├── lib/              api client, CourseContext, types, cn() → see its README
    └── pages/            one component per route                → see its README
```

## How `App.tsx` fits together

```
<BrowserRouter basename=BASE_URL>
  <CourseProvider>                  courses + selected course, shared by all pages
    /login                → LoginPage
    <RequireAuth>         redirects to /login if localStorage has no token
      <Layout>            header: course name, course picker (only when the user has >1 course), Logout
        /questions              → QuestionsPage
        /questions/new          → AskQuestionPage
        /questions/:questionId  → QuestionDetailPage
    *                     → redirect to /questions
```

- **Auth state** is the access token stored in `localStorage.token`.
  `RequireAuth` only checks that the token exists, not that it is still
  valid. Logout removes the token and reloads the course context.
- **Course scoping:** the selected course is kept in `CourseContext` and in
  `localStorage`, not in the URL. Every API path is built as
  `/courses/${courseId}/...`.
- **The student surface:** every API call sends `X-App-Surface: student`, so
  the backend treats the caller as a student even when the account is staff
  or admin (see `src/lib/README.md`).

## Things to know before changing it

- **Response types are hand-written** in `src/lib/types.ts`. Any backend
  change to a response shape needs a matching edit here and in
  `frontend/staff/src/lib/types.ts`.
- **The theme uses semantic tokens.** `index.css` defines light/dark RGB
  values, `tailwind.config.ts` maps them to utilities, and `lib/theme.ts`
  persists the choice under `qna-theme`. `index.html` applies it before
  first paint. Keep the corresponding tokens and primitives in all three
  apps consistent.
- **There is no token refresh.** The 2-hour access token isn't renewed, and
  a 401 doesn't redirect to login.
- **Relationship to the staff app:** `frontend/staff/` started as a copy of
  this app. `components/ui/`, `CourseContext.tsx`, `types.ts`, `utils.ts` and
  `QuestionsPage.tsx` are identical. Shared code is copied, not imported, so
  a fix in one app usually has to be repeated in the other.
