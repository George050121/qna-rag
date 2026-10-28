# Yanhao Ding — yding275

## Repository and Codebase Organization

QnA has three React/TypeScript apps in `frontend/` and a FastAPI backend in `backend/`. Student is for asking questions and replying. Staff adds moderation, Resources and AI Settings. Admin manages users, courses and access. In production, nginx serves all three apps under different paths and forwards `/api` to the backend. Since they share an origin, they also share token and theme storage. The separate development ports do not share that storage.

For T3, I wrote the READMEs for [schemas](../backend/app/schemas/README.md), [common helpers](../backend/app/common/README.md), [Student](../frontend/student/README.md), [Staff](../frontend/staff/README.md) and [Admin](../frontend/admin/README.md). One thing I learned was how much information is duplicated between the apps and backend. Pydantic schemas and TypeScript interfaces are maintained separately, so adding citation fields requires updating both. I also checked where permissions are enforced: showing a staff button does not grant permission. The backend checks course membership and role. Student requests carry an application-surface header so even an admin using that app gets the student view.

Jaycee's READMEs cover [routers](../backend/app/routers/README.md), [services](../backend/app/services/README.md) and [models](../backend/app/models/README.md). Routers handle requests and authorization, services implement the behavior, and models store application records in MySQL. Redis supports the existing shared application state. For RAG, Infinity creates embeddings, Chroma stores chunks in a collection per course/profile, and Ollama generates answers. Files are stored separately so citations can open their original content. Compose runs these services with persistent volumes.

When a student asks a question, the backend checks access and categories and saves it to MySQL. It then queues auto-answering with the question and course IDs. The background task opens its own database session. A unique `rag_runs.question_id` prevents duplicate AI answers. The task reads the course's settings and profile; `rag_sources.py` connects the actual `IngestionProfile` and `ChromaChunkReader` to the pipeline.

The pipeline embeds the title/body, retrieves five candidates and applies the threshold. If none qualifies, it leaves the question for a person. Otherwise, it puts the context inside resource-type tags and calls Ollama under a generation lock. A non-refusal is saved as an ANSWER by the protected AI system user, with the post and citations committed together. Students see an AI badge, disclaimer and source links, and staff can verify the answer. Disabled answering, overload, refusals and service failures have separate run statuses. Unaccepted AI answers are excluded from historical Q&A so the system does not immediately reuse its own unchecked output.

The evaluation harness calls `POST /api/courses/{course_id}/rag/compare` in [routers/rag.py](../backend/app/routers/rag.py). Staff can call it for their course, and admins can call it for any existing course. Its request contains `question`, `ingestion_profile`, `similarity_threshold`, `system_prompt` and `generation_model`, validated by [CompareRequest](../backend/app/schemas/rag.py). The router finds the named profile in that course, builds a `QueryConfig`, and calls the same [run_pipeline](../backend/app/services/pipeline.py) used by auto-answering, with a `ChromaChunkReader`. It returns `matched`, `retrieved_chunks`, `answer` and `metrics`, so the harness can compare the retrieved passages, generated answer and cost.

Compare is a dry run: it does not create a Question, Post or RagRun, or change the ingested chunks. The profile already holds the chunking and embedding-model choices; threshold, prompt and generation model come from each request. Sharing the pipeline with posting lets us evaluate those settings without adding test questions or AI answers to the board.

## Design Process (Elephant/Goldfish)

Jaycee led the Elephant draft of [design-rag.md](design-rag.md). I worked on the T5 posting and deployment decisions and ran the Goldfish review. The [saved prompt](../ai_log/2026-10-14_22-49-50_dd5bb763.md) told a fresh Claude session to read only the design, explain the system and identify anything an implementer would have to guess. I am using that log and [revision 293911b](https://git.doit.wisc.edu/cdis/cs/courses/aicoding/fa26/student-repos/p3/qna-79/-/commit/293911b83acb8635d459504d324e0e29a59db428) to describe the review; the saved log's summary is truncated.

One useful correction concerned chunk boundaries. If each embedding model used its own tokenizer to split the documents, changing the embedding model would also change the chunks. We switched to MiniLM as the reference tokenizer and checked each model's input limit separately. On the VM, baseline and embedding-alt ended up with the same 200 chunks and text/metadata hash, which let us check that this part of the comparison stayed fixed.

The review found several details that the first draft left open: the compare API contract, prompt tags, top-k, generation options, citation IDs, persistent file/tokenizer storage and model pulls. The revision specified these, including `num_ctx=4096`, `num_predict=384`, temperature 0 and an init container that pulls both generation models. It also corrected the CPU measurement window to include embedding time. These were easy details to overlook while focusing on the overall flow, but each could have caused an integration or evaluation failure.

We also simplified part of the plan. Instead of keeping a serving-generation table, re-sync writes replacement chunks and removes the old IDs, skipping frozen profiles. That allows a brief overlap but avoids another table and query dependency. The design discussion helped me focus implementation on the shared interfaces: profile ownership, reader fields, failure states and freeze behavior. Jaycee implemented ingestion and `/rag/compare`; my posting code uses those same components.

## RAG Configuration Findings

The [VM analysis](rag-evaluation-2026-10-25.md), [official report](../eval/report.md), [responses](../eval/report.json) and [request logs](eval/2026-10-25/rag-compare.jsonl) contain the results. The unmodified harness completed 112 calls across eight configurations with no HTTP errors. We seeded the eval course once, finished ingestion, turned auto-answering off and froze the profiles. The run used image `c85d5c4c`. Later deployment fixes did not change the frozen corpus.

Our baseline used MiniLM, 200-token windows with 40-token overlap, threshold 0.45, the baseline prompt and qwen2.5:1.5b. We changed one setting at a time: chunking, embedding model, threshold, system prompt or generation model. This was one ordered run, so it does not measure interactions or establish repeatable timing differences.

The clearest useful change was gte-Qwen2 embeddings. For q05, it retrieved the additional Lecture 13 passage and corrected the answer from three services to six, although the names were incomplete. For q08, it found the Redis/MySQL passages and answered their roles correctly; baseline incorrectly described Socket.io as storage. The cost was much slower query embedding: 31 ms to 2,199 ms on average, with wall time increasing from 13.89 s to 17.28 s. The official file-hit count stayed at 10/13, hiding those section-level improvements. gte still missed q06 and invented checks on q07.

For the type-tailored profile, we used semantic splitting at 0.25 for oversized syllabus sections and Markdown sections, capped at 200 tokens with a 200/40 sliding-window overflow. The syllabus is prose about several policies, and long Markdown instructions can change topic within one heading, so sentence/line similarity offered a way to keep related material together. Schedule entries use 250/30 windows because each dated entry already supplies a useful boundary; a larger window keeps more of that entry together. PDFs keep 200/40 windows within each page because slide text is short and fragmented, making sentence similarity less useful. Historical Q&A stays one atomic question/answer pair in every profile. These were reasons to try the choices, rather than evidence that they would outperform the baseline.

Type-tailored chunking increased the corpus from 200 to 245 chunks without improving the official hit count. It still missed q06's P1 instructions. Its lower wall time, 5.56 s, came with different answer lengths and more cached prompt tokens, so I would not treat it as a general speed improvement.

Threshold 0.60 reduced matched questions from thirteen to six and source hits from ten to four. The useful q12 migration-history chunk scored 0.5111, so the higher threshold discarded it. Threshold 0 had the opposite problem: q14 counted as matched even though the answer said the pizza topping was unspecified. Neither extreme looked like a better default.

The prompt and generation changes also had problems. The resist-injection prompt repeated invented q06 fixes until the token limit. Literal-only declined q06 but also refused q12 despite retrieving the right thread. The 3b model added useful detail to some answers but got the closed-AI exam policy wrong. Its matched-only generation time averaged 27.67 s, compared with 11.93 s for 1.5b.

The cost comparison below uses the [derived metrics](eval/2026-10-25/metrics.json) from the same 112 responses and request logs. CPU is the average busy percentage of the four-vCPU Docker host during each measured request, not process CPU or total CPU time. Unmatched requests do less work; model loads, cache state and output length also affect these single-pass timings.

| Configuration | Source hits /13 | Mean wall s | Mean CPU % |
|---|---:|---:|---:|
| baseline | 10 | 13.89 | 52.2 |
| type-tailored-chunking | 10 | 5.56 | 53.0 |
| gte-qwen2-embedding | 10 | 17.28 | 51.0 |
| threshold-0.60-conservative | 4 | 2.18 | 47.4 |
| threshold-0.0-ceiling | 10 | 13.38 | 52.8 |
| resist-injection-prompt | 10 | 14.79 | 51.8 |
| literal-only-prompt | 10 | 10.68 | 53.4 |
| qwen2.5-3b-generation | 10 | 30.50 | 50.5 |

I do not remember having a firm prediction before the run. The results gave me a reason to be cautious about choosing a bigger model or a longer prompt. I would keep MiniLM/200/40, threshold 0.45 and the baseline prompt/model for now, with staff review. Baseline itself got q05/q06/q08 wrong; keeping it is a temporary choice, not evidence that its answers are reliable.

There are limits to the scores. The official source hit rate is 10/13 (76.9%), with a ceiling of 11/13 (84.6%) here because two historical expected-source strings are not URLs. Our separate [historical-title check](eval/2026-10-25/historical-qa-check.md) leaves the official score unchanged; no course-staff ruling on this issue has been obtained. The two MiniLM chunking profiles retrieved the same historical threads with the same scores, as the design expected. No-match accuracy uses only q14, and the dataset has no dedicated adversarial questions. We still need to read answers and cited passages rather than relying on the aggregate scores.

## AI Tools Used

I used **Claude Code and Codex** for this project, including help drafting and editing this document.

**Claude Code:** the [saved sessions](../ai_log/) cover code exploration, READMEs, design, implementation and verification. The [Goldfish session](../ai_log/2026-10-14_22-49-50_dd5bb763.md) records the design-only review prompt. Claude was useful for tracing unfamiliar code and turning the feature requirements into concrete schemas and interfaces. I still needed to check its descriptions against the source. The design revision records findings that applied and others that did not. Some saved logs contain truncated summaries, so I would not describe them as complete raw transcripts.

**Codex:** the [dialogue export](yding275-codex-session-2026-10-24-25.md) and [manifest](yding275-codex-session-2026-10-24-25.manifest.json) contain this project thread's saved user/assistant text through the stated cutoff. They exclude tool payloads, binary media, system/developer instructions and private reasoning. The older [development note](yding275-codex-2026-10-24.md) is a summary, not a conversation export.

I asked Codex to continue from the handover, check requirements and history, review integration changes, validate deployment and run and analyze the harness. It helped wire posting to T4, restore the existing Claude logs with their history and collect the VM results. During review, it caught !24's global Git authorization header. Jaycee then scoped the token to the trusted origin and added tests that record the headers git actually sends.

Another useful catch came from opening citation links in the browser. API authentication tests passed, but ordinary file links still failed because the Secure cookie was not sent over our HTTP deployment. After the explicit configuration change and a fresh login, Markdown and PDF links worked. There were also limits to the assistance: skipped tests needed real reruns, SSH authorization needed my participation, and passing CI did not prove that deployed answers were correct. I had to check those claims separately.

## Best Practices Learned

I would agree on the shared data contract earlier in the next project. The T4/T5 work depended on profile IDs, chunk metadata and reader fields matching. Clear ownership and a small adapter made integration easier. The Goldfish tokenizer finding also showed why an experiment needs checks for what is supposed to stay constant. Freezing the corpus and recording its hash let us verify that later deployments had not changed the evaluated data.

I would also keep browser checks alongside service tests. Mocking generation helps test posting transactions and failure behavior, but it cannot tell us whether Infinity loaded or whether a browser sends a file cookie. The [final acceptance record](final-verification-2026-10-25.md) includes a real clone/re-sync test in a separate course, preserving the frozen profile while replacing active chunks. The [Resources light](ui/after/staff-resources-light.png) and [dark](ui/after/staff-resources-dark.png) screenshots document the new UI alongside the [before/after evidence index](ui/README.md), which maps the key screens across all three apps to both themes.

The preliminary run found a gap in our test setup: `aiosqlite` was in the unit-test requirements but missing from the backend image requirements, causing 38 setup errors. Testing with the extra unit dependencies had hidden that image mismatch. Jaycee added it to the backend requirements; an independent run using only that dependency file passed all 182 tests. I would check the same dependency set as the grader earlier.

Running local models made deployment details matter: model load time, tokenizer caches, stored files, free disk space and generation concurrency all affected the CPU VM. I would measure these early. Runtime credentials also need explicit boundaries; the git-header regression test was more convincing than just inspecting how we constructed the command.

Finally, I need to leave time for review as well as implementation. My review of !18 exceeded the 48-hour target. Smaller MRs and earlier review would have reduced the last-day dependency pileup. For AI-generated changes, I would keep the failing example, verify the fix on the path users take, and keep retrieval success, answer quality and staff verification separate in both the UI and the report.
