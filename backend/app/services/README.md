# `backend/app/services/`

Business logic that sits between the routers and the database. Routers handle
HTTP and permissions; services take an `AsyncSession` plus plain arguments,
read and write models, and raise typed errors from `common/exceptions.py`
(`NotFoundError`, `ConflictError`, …) instead of building HTTP responses.

| File | Responsibility | Called from |
|---|---|---|
| `qa_service.py` | Categories, questions, posts, accepting answers, closing threads, response serialization | `routers/qa.py` |
| `auth_service.py` | Password hashing, JWT creation and verification, user lookup, roster-based access sync | `routers/auth.py`, `common/dependencies.py`, `routers/admin.py`, `bootstrap.py` |
| `roster_service.py` | Import a student roster (Canvas CSV or pre-mapped rows) into `course_rosters` | `routers/admin.py` |
| `staff_service.py` | Import a staff CSV and grant `STAFF` access | `routers/admin.py` |
| `bootstrap.py` | Create the first admin, keep the `grader` account in sync and create or repair the AI system user at startup | the lifespan hook in `main.py` |
| `embeddings.py` | Infinity client: embed texts with a profile's model and prefix, timed on its own | the RAG pipeline and ingestion |
| `generation.py` | Ollama client: one generation at a time (process-wide lock), pulled-model check, Ollama's own timings | the RAG pipeline |
| `prompting.py` | The tagged context and question (one tag per resource type, `<`/`>` escaped), and the refusal check | the RAG pipeline, auto-answering |
| `pipeline.py` | `run_pipeline`: embed, retrieve, apply the threshold, prompt, generate; metrics and CPU sampling | `auto_answer.py`, `/rag/compare` |
| `auto_answer.py` | The background task that answers a new question with the course's live settings, posts it as the AI user with its citations, and records a `rag_runs` row | `routers/qa.py` (`create_question`) |
| `rag_sources.py` | Loads a same-course `IngestionProfile` as `ProfileRef`; returns the read-only chunk reader that `RAG_RETRIEVER` selects | `auto_answer.py`, `/rag/compare` |
| `ingestion.py` | The background ingestion job for a registered resource, and the startup sweep of interrupted jobs | `routers/rag.py`, the lifespan hook in `main.py` |
| `historical_qa.py` | Which threads qualify for historical Q&A, and the text of each pair (E.4) | `ingestion.py` |
| `repo_clone.py` | Shallow-clone a repository and read its `.md` and `.pdf` files. `GITLAB_TOKEN` goes only to the `GITLAB_URL` origin, as a URL-scoped header, never in the URL or arguments | `ingestion.py`, `routers/rag.py` |
| `file_store.py` | Upload checks (`source_base`, zip cleanup and limits) and file storage under `FILES_DIR` | `routers/rag.py`, `routers/files.py`, `ingestion.py` |
| `url_fetch.py` | Fetch a registered URL, refusing internal addresses on every redirect hop | `ingestion.py`, `routers/rag.py` |
| `html_extract.py` | Split a syllabus or schedule page into blocks and structural units | `ingestion.py` |
| `chunking.py` | Cut HTML units, markdown sections (with line ranges) and PDF pages into chunks with the profile's fallback chunker | `ingestion.py` |
| `citations.py` | Choose and check Text Fragment terms; build every citation link | `ingestion.py`, `routers/rag.py` |
| `tokens.py` | Count tokens with the reference (MiniLM) tokenizer | `chunking.py` via `ingestion.py`, `routers/rag.py` |
| `vector_store.py` | ChromaDB client: one collection per (course, profile); `ChromaChunkReader` is the pipeline's read-only `ChunkReader` | `ingestion.py`, `routers/rag.py`, the RAG pipeline |
| `faiss_store.py` | `FaissChunkReader`: the same `ChunkReader` over an in-memory Faiss copy of a collection, rebuilt after writes ([design and measurements](../../../docs/faiss-retrieval.md)) | `rag_sources.py` |
| `similar_questions.py` | Resolved threads similar to a question being written ([threshold and error rates](../../../docs/similar-questions.md)) | `routers/qa.py` |

## Transactions: services flush, callers commit

The ordinary board/auth CRUD services flush changes and leave the commit to
the router or `get_db`. A failed request rolls back. Background services
`auto_answer.py`, `ingestion.py` and `bootstrap.py` own their sessions and
commit their work explicitly. Auto-answering commits the run before model
work, then commits the AI post and citations together. The freeze helper
also commits while holding the ingestion lock, so queued jobs observe the
new frozen state before they start.

## `qa_service.py`: the Q&A board

**Loading a thread.** `_get_question` loads a question with its author,
categories and posts (with their authors and accepters) in one go, using
`selectinload`, and always filters by **both** `question_id` and `course_id`.
A question id from another course returns 404, never the other course's data.
It uses `populate_existing=True`. Write functions load the question once to
check its state and again to build the response, and without this the second
load would return the stale `posts` list cached from the first.

**Writes and their rules:**

| Function | Rule enforced |
|---|---|
| `create_question` | Every `category_id` must belong to this course (404 lists the unknown ids) |
| `create_post` | A `CLOSED` thread rejects new posts (409). `author_role` is passed in by the router from the caller's course role. |
| `set_post_accepted` | Only `ANSWER` posts can be accepted (409). Accepting one un-accepts any other, so there is **at most one accepted answer per question**. Accepting does not close the thread. |
| `close_question` / `reopen_question` | Closing an already-closed thread, or reopening an open one, is a 409. Closing records who and when; reopening clears both. |
| `create_category` | Category names are unique within a course (409). |

`list_questions` returns newest first and can filter by category, status and
a keyword (`LIKE %q%` over title and body).

**Serialization.** `serialize_question_summary`, `serialize_question_detail`
and `serialize_post` turn models into the dicts the routers return.
`author_summary` exposes only an author's `id` and display name, never their
email. The display name falls back from `display_name` to `username` to
`netid`, so **a user with no display name is shown by their netid**. That's
the case for anyone who signed in by netid and was never on a staff CSV.

## `auth_service.py`: identity and tokens

- **Passwords:** bcrypt with 12 rounds via passlib.
- **JWTs are RS256**, signed with `JWT_PRIVATE_KEY` and verified with
  `JWT_PUBLIC_KEY` (both base64-encoded PEM in `.env`). A key that is missing
  or can't be decoded is replaced by one from a throwaway in-memory pair, with
  a logged warning, so every token becomes invalid on restart. Set both keys
  or neither: if only one falls back, the private and public keys don't match
  and every login fails.
- **Three token types**, told apart by the `token_type` claim:

  | Type | Lifetime | Used for |
  |---|---|---|
  | `access` | 2 hours | API calls. Also carries the global `role`, which the admin frontend reads. |
  | `refresh` | 7 days | Getting a new access token. Sent as an HttpOnly cookie. |
  | `temp` | 15 minutes | Handed out by netid and SSO login, then exchanged for a real pair. |

- **Users:** `get_or_create_user_by_netid` (used by SSO and the dev netid
  login) creates a `USER` on first login. `authenticate_local` checks
  username and password for local accounts.
- **`_sync_roster_course_access`** runs on every netid login. For each course
  whose active roster lists the netid, it adds a `STUDENT` grant if the user
  has no grant there yet. It only ever adds: taking someone off the roster
  does not revoke access.

## `roster_service.py`: student rosters

Two entry points with the same upsert logic:

- `process_roster_csv` reads a **Canvas gradebook export**. It needs the
  `Student` (`"Last, First"`) and `SIS Login ID` (`"NETID@WISC.EDU"`) columns,
  matched case-insensitively. It skips the "Points Possible" row and keeps
  only the given name as the display name. The netid is the part of the SIS
  login before `@`.
- `process_roster_rows` takes rows the admin frontend has already mapped to
  `netid`, `full_name` and `email`.

Both upsert by `(course_id, netid)`, then **deactivate every active entry not
in this upload**, so each upload replaces the roster. An upload with no valid
rows deactivates nothing. They stop at 1,000 rows
and return a `RosterUploadResult` with imported, updated and deactivated
counts plus per-row errors. Bad rows are skipped, not fatal. Neither touches
`users`; access is granted later, on login, by `auth_service`.

## `staff_service.py`: staff lists

`process_staff_csv` reads a CSV with `netid`, `full_name` and `email` (see
`sample_rosters/sample_staff.csv`). Unlike the roster, **it takes effect
immediately**: it creates the `User` if needed, then grants `STAFF` or
upgrades an existing `STUDENT` grant. Staff don't have to log in first. It
rejects duplicate netids within a file, stops at 200 rows and never removes
existing staff.

## `bootstrap.py`: startup accounts

`bootstrap_admin()` runs once from the FastAPI lifespan hook:

1. **First admin:** if `ADMIN_USERNAME` and `ADMIN_PASSWORD` are set and no
   admin other than `grader` exists, it creates one. Once any admin exists,
   these variables are ignored, so changing `ADMIN_PASSWORD` later does
   nothing.
2. **Grader account:** on **every** startup it makes sure an `ADMIN` user named
   `grader` exists, with the bcrypt hash from `GRADER_PASSWORD_HASH`. Course
   staff use this account to grade the deployment, so the hash must stay
   unchanged.

If the schema isn't there yet, or MySQL isn't reachable, it logs a warning and
retries every 5 seconds instead of crashing, so startup simply waits for
`alembic upgrade head`.

## Where the RAG feature touches this directory

- **Answering new questions:** the `create_question` route queues
  `auto_answer` after its commit (design E.1). The task opens its own session,
  commits as it goes, and posts through `create_post` with `kind="ANSWER"` and
  `author_role="AI"`, so the closed-thread check and serialization are the
  usual ones. It is the one service that commits, because it has no caller.
- **Acceptance comes for free:** `set_post_accepted` works for any `ANSWER`
  post. There should be no separate path for AI answers (T5).
- **Historical Q&A ingestion (T4)** can reuse `_question_load_options()` and
  `serialize_question_detail` to read closed or accepted threads.
- **The AI system account** is created by `_ensure_ai_user` in
  `bootstrap.py` and found by the fixed `AI_USER_ID` (design A.1).
- **New services:** ingestion, chunking, embedding and retrieval belong here as
  new modules, following the same rule: take a session, flush, don't commit.
  `embeddings.py`, `generation.py` and `prompting.py` touch no database at
  all; their errors (`EmbeddingError`, `GenerationError`: 503;
  `ModelNotAvailableError`: 422) are `QnaError`s, so a router can let them
  propagate.
- **One backend worker.** The generation lock in `generation.py` only works
  within one process, so uvicorn must run without `--workers` (design D.3).


## Ingestion (T4)

The design is `docs/design-rag.md`, sections C and D.5; this is how the code
maps onto it.

- **`ingestion.run_ingestion` is the one service that commits.** It runs as a
  background job after the request has finished, so there is no caller left
  to commit. It opens its own session (`AsyncSessionLocal`) and commits each
  `sync_status` change (`RUNNING`, then `DONE` or `FAILED`) so staff can poll
  them.
- **One job at a time**, behind a lock in `ingestion.py` that is separate from
  the generation lock. Parsing, chunking, fragment checks and every ChromaDB
  call run in a worker thread (`asyncio.to_thread`); the chromadb client is
  synchronous.
- **The pipeline of one page:** `url_fetch.fetch` → `html_extract.parse_page`
  (blocks and units) → `chunking.chunk_page` (spans of blocks) →
  `citations.choose_fragment` per chunk → `embeddings.embed` → a
  `vector_store.CollectionWriter` per unfrozen profile.
- **Writing a resource's chunks** records its old chunk ids, adds the new
  chunks under random ids, then deletes the recorded ids (C.6). A chunk whose
  `content_hash` is unchanged reuses its stored vector instead of calling
  Infinity.
- **Every link comes from `citations.citation_url`**, built from a chunk's
  metadata alone, so answering never needs a MySQL lookup (D.6).
- **Tests:** `tests/unit/test_citations.py` reproduces the C.5 table against
  `eval/sample_data/web/syllabus.html`; `test_chunking.py` and
  `test_url_fetch.py` cover units, windows and the URL guard. They need no
  running services.
