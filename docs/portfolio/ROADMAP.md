# QnA RAG: portfolio development plan

Prepared on November 6, 2026, after completion of the course project. This is a plan: future capabilities and numeric targets below are not implemented results.

## Product and engineering story

Build a course discussion system whose answers can be checked against the exact version of their sources, whose retrieval quality can be measured, and whose background work survives failures. Keep the existing React/TypeScript, FastAPI, MySQL, Redis, Chroma, Infinity and Ollama foundation. The strongest interview story is a sequence of observed failures, design choices, experiments and verified improvements.

The original project was developed by Yanhao Ding and Jaycee Yu on a course-provided starter. Preserve that history and attribution. New work in this repository should identify its author through normal commits and small pull requests. A personal repository is a continuation of the team project, not a claim to have authored the entire codebase alone.

## Starting evidence and limits

| Evidence from the course version | What it establishes | What it does not establish |
|---|---|---|
| 182 passing unit tests in production image `96be0efb` | The packaged backend dependency set supported that test run. | All tests used live models; tests cannot fail; the current GitHub workflow has already passed. |
| 112 requests, eight configurations, 14 questions, zero HTTP errors | A complete original harness run on image `c85d5c4c`. | 112 correct answers, or a rerun on the final image. |
| Baseline source hit 10/13 | Expected file URL matches in the original harness. | Passage relevance, faithfulness or correctness; two history labels could not match real URLs. |
| Three frozen profiles at 200/245/200 chunks | Controlled text/metadata corpus for that comparison. | A vector/weights hash; reproducibility of every generated token or timing. |
| q05/q08 improved with gte; q06 missed in all eight runs | Context selection needs work before simply choosing a larger generator. | A general claim that gte, hybrid search or reranking will always win. |
| Citation chooser can return `frag_status=none` | A deliberate last-resort page link avoids a false highlight. | Every source can be located precisely. Versioned exact source spans are a useful next feature. |
| In-process background tasks and generation lock | Simple single-worker behavior and duplicate-attempt prevention. | Durable delivery, retry recovery or coordination between multiple API processes. |

Keep the existing official reports unchanged. Put new data, configurations and results under `eval/portfolio/` and `docs/portfolio/results/`. The former course VM and its frozen data are not the development environment for this continuation.

## Scope and sequence

The first portfolio release is approximately 40–60 focused hours, subject to labeling and deployment effort. Work in milestone order. Finish a small useful slice before adding another model or service.

| Milestone | Approximate effort | Deliverable | Completion evidence |
|---|---:|---|---|
| M0: independent repository | Migration session | Course baseline tags, attribution, clear README, research-backed plan and GitHub checks. | GitHub refs match recorded source SHAs; clean checkout; checks and their real status recorded. |
| M1: evaluation and exact citations | 10–16 h | A labeled benchmark and versioned source viewer that handles ambiguous text. | Reproducible baseline plus browser tests proving location and version preservation. |
| M2: retrieval experiments | 8–12 h | Broader candidates, lexical/dense fusion and optional reranking behind configuration. | Held-out ablation results, latency breakdown and a documented promotion or rejection. |
| M3: reliable tasks and tracing | 12–18 h | Durable job state, SQL outbox, worker retries and traceable failures. | Crash/redelivery experiments, zero duplicate visible answers in the test campaign, stage-level traces. |
| M4: portfolio release | 6–10 h | A polished demo, quickstart, architecture walkthrough and engineering case study. | Another person follows setup instructions; recorded five-minute demo; evidence-linked resume wording. |

M1 is the first implementation priority. If time becomes limited, ship M1 plus a careful evaluation before broadening the retrieval stack. Do not make Kubernetes, a vector-database migration, a fine-tuning pipeline or autonomous agents prerequisites for this release.

## M1A: establish an honest quality baseline

Create an initial 120-question benchmark using three self-authored synthetic course packs, with independently checked labels. Include at least 30 unanswerable questions and 15 adversarial or conflicting-source cases. Cases can overlap in category; publish the resulting counts. Include HTML, Markdown, PDF and accepted historical Q&A.

Each case records the question, answerability, expected facts, document version, source span IDs and relevance labels. Use stable document/span identifiers instead of URL-substring scoring. A generated draft label must be checked by a person before becoming ground truth. Do not put credentials, real student data or private course materials into a public dataset.

Freeze a 60-case development split and 60-case held-out split before tuning. Keep paraphrases of the same question in one split. The original q06 becomes a regression example, not the only headline evaluation question. Publish dataset/model/config hashes, hardware, concurrency, timeouts and model revisions with each run.

Report separate metrics:

- Retrieval: Recall@5 and nDCG@5 on passage-level relevance, with per-resource breakdowns.
- Answer quality: expected-fact correctness and support for factual claims, using a documented manual rubric; an LLM judge is optional and must be checked against human labels.
- Citation: link resolves, target span exists, target text matches the stored version, and the cited evidence supports the answer. A 200 response alone is not a precise-citation test.
- Abstention: precision/recall on unanswerable cases, answer coverage and incorrect-answer rate. Show sample counts, not only percentages.
- Cost: p50/p95 end-to-end time, embedding/retrieval/reranking/generation/queue times, output length and peak memory. Separate cold starts from warm inference and repeat timed runs in randomized order.

Acceptance: one command creates a versioned report with per-case outputs; a failed case is visible rather than silently dropped; no schema calls file hits “answer accuracy.” Preserve the original course harness as a legacy experiment.

## M1B: make sources durable and precisely locatable

Current entry points: `services/citations.py`, `html_extract.py`, `ingestion.py`, `routers/files.py`, `models/resource.py`, `models/qa.py` and the two `AiAnswerNotes.tsx` components.

Store an immutable source version and explicit source spans during ingestion. Suggested records are a document version containing resource ID, content hash, original URL/repository commit and stored bytes; and spans containing version ID, normalized excerpt, offsets/block identity or Markdown lines/PDF page. A new re-sync creates a new version rather than replacing the content of previously cited answers.

Continue using an external Text Fragment when it has been verified. If text is ambiguous, link to an application-served snapshot with a deterministic span anchor and visible highlighted excerpt, while showing the original source URL and version. Do not invent a fragment, silently claim a page link is exact, or treat browser-specific highlight behavior as a universal guarantee.

Render untrusted content with the existing escaping/sandbox approach and preserve course authorization. Versioning must not turn stored source files into public URLs. Backward-compatible handling of existing citations is part of the migration design.

Acceptance fixtures include repeated paragraphs, repeated headings, hidden/navigation text, punctuation/entities, changed remote content, re-sync and deleted current resources. Old answer citations must continue to show their original version after re-sync. In the controlled fixture suite every citation marked “precise” must resolve to its actual stored span; unresolved cases must be explicitly labeled. Validate HTML, Markdown and PDF in Chromium and at least one additional browser.

Interview artifact: a short before/after video showing an ambiguous citation and a source update, with tests proving that the old answer still points to its original evidence.

## M2: improve retrieval with controlled experiments

The present reader retrieves at most five dense candidates before applying the threshold. Increasing a model's size or lowering the threshold cannot recover a source that never enters that candidate set.

Add a retrieval configuration independent of ingestion configuration: candidate depth, lexical retrieval enabled, fusion settings and reranker enabled. Keep course/profile filters in every candidate path, before fusion, and identify chunks by stable version/span IDs. Start with a small persisted BM25 index keyed to each corpus version; retain Chroma for dense retrieval. Treat the sparse index as a rebuildable derived artifact. This is a proposal to benchmark, not a commitment to install Elasticsearch or another large service.

Compare these stages while holding the generator, prompt and chunks constant:

1. Current dense top-five baseline.
2. Wider dense candidate pool, without reranking, as a candidate-depth control.
3. Wider dense pool followed by a small CrossEncoder reranker, returning five context chunks.
4. Dense plus lexical candidates combined with reciprocal rank fusion (RRF), without reranking.
5. The same fused candidate set followed by the same reranker.

Use RRF to combine ranks rather than adding incompatible BM25 and cosine values. Do not compare an RRF or reranker score directly with the old cosine threshold of 0.45; calibrate a new abstention rule on development data and record the score type. Benchmark CPU cost before adopting a reranker. Keep the baseline available as a rollback configuration.

Targets, not achieved claims: seek a 10 percentage-point held-out Recall@5 improvement or a 0.05 nDCG@5 gain without worsening incorrect-answer rate. Keep warm p95 end-to-end latency within 1.25 times the measured baseline unless the quality gain justifies a clearly documented tradeoff. Report confidence/sample-size limits. If no variant clears the gate, retain the simpler baseline and publish the negative result.

Research rationale: [OpenSearch's RRF explanation](https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/rrf/) describes rank-based fusion of incomparable lexical/vector scores. [Sentence Transformers' retrieve-and-rerank documentation](https://www.sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html) motivates retrieving a candidate pool before pairwise reranking. These are candidate designs, not evidence of improvement on this project's dataset. [BEIR](https://github.com/beir-cellar/beir) provides established passage-retrieval evaluation conventions such as nDCG, recall and MRR; adopting those definitions does not require running every BEIR dataset.

## M3: durable answers, bounded retries and useful traces

Write the question and an outbox event in the same MySQL transaction. A dispatcher publishes pending events to a worker queue, marking delivery without assuming that publication happens exactly once. Start with the existing Redis service and evaluate Celery as the worker implementation. Avoid replacing the database or introducing a second broker just for the demo.

Redesign the current one-attempt `RagRun` claim into a persistent job plus attempt records. Use a lease/atomic claim to prevent concurrent workers from owning the same attempt, bounded retries with backoff for transient failures, and an explicit terminal state for permanent failures. A missing model, a closed thread, disabled answers and a valid refusal are not all retryable outages.

Use database uniqueness for final answer delivery and commit the visible Post, its citations and successful job status atomically. Recheck thread state and relevant authorization/configuration before the final write, using a transaction/locking design shared with thread closing. An LLM call may execute more than once after a crash; the promise is idempotent visible effects, not exactly-once external inference.

Test failures at these boundaries: after question/outbox commit, before queue publication, after worker claim, after generation, before post commit and after post commit but before acknowledgement. In an isolated 100-question redelivery/crash campaign, each expected successful job must eventually produce one visible answer, with no duplicates or orphan citations. Terminal failures must explain why they stopped. Test at least two workers and one API restart; keep model concurrency bounded independently of API worker count.

Add request/job/attempt IDs and stage spans for embed, retrieve, rerank, generate and persist. Record versions, score types, selected spans, model options and queue/load times. Use [OpenTelemetry's GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai) where appropriate, pin the chosen convention revision, and keep the mapping in one module because the conventions are evolving. Store prompt/source content only with an explicit local debug setting; normal traces should not contain credentials or private course text.

Acceptance: a user-visible job state replaces “refresh and guess,” a trace explains a failed answer, and restart/redelivery tests prove recovery. [Celery's task documentation](https://docs.celeryq.dev/en/stable/userguide/tasks.html) explicitly connects late acknowledgement and redelivery with idempotent task design; enabling `acks_late` alone does not provide this guarantee.

## M4: finish a product people can inspect

- Create a clean synthetic demonstration course with limited demo accounts and resettable demo data. Keep a deterministic replay mode available when live model latency or hosting budget would spoil a walkthrough; label replay output so it cannot be confused with live inference.
- Show the question, answer status, sources, exact excerpt, source version and a simple explanation of refusal/retrieval. A staff comparison view can display the selected configurations and report link without exposing backend implementation jargon to students.
- Give the new personal deployment its own HTTPS domain/configuration, secure production cookies, rate limits, persistent volumes and backup/restore procedure. The old IP address and school deployment credentials are historical context, not the new hosting configuration. Choose hosting only after measuring the model memory/latency budget; no paid service is provisioned by this plan.
- Run the packaged-image unit suite, frontend builds, role-isolation checks and a deterministic integration smoke test in GitHub Actions. Put heavyweight live-model evaluation in an explicit manual/release workflow that reports model readiness and skips honestly.
- Write one engineering case study with the baseline, failure, competing designs, results and rollback decision. Include an architecture diagram, reproducible benchmark command, raw result artifact, short demo recording and limitations.
- Before public release, review course/template redistribution requirements, collaborator attribution, dataset permissions and historical AI logs. The repository is initially private and no new blanket license is assumed for inherited code. A history-preserving private import does not by itself establish public redistribution permission.

## Resume evidence, not planned claims

An already-supported description is: “Co-developed and deployed a course Q&A application with local RAG, source citations, staff controls and eight-configuration evaluation.” Attribute the team baseline and explain Yanhao's posting, UI, deployment and verification work separately.

After the relevant milestones pass, replace placeholders using the published report: “Improved held-out passage Recall@5 from [A] to [B] across [N] labeled questions while keeping warm p95 latency at [T]; implemented versioned citations and idempotent answer delivery verified through [F] crash/redelivery cases.” Do not fill these with aspirational targets, count 112 requests as 112 correct answers, or report the original 76.9% file-hit rate as generation accuracy.

Release checklist: independent fresh-clone setup; passing checks; evidence for every quantitative claim; a working or clearly labeled recorded demo; accurate individual contribution; no known credentials in the intended public history; a cost/rollback note.

## First three pull requests after this migration

1. Benchmark schema, new synthetic packs and a baseline report; keep legacy files unchanged.
2. Versioned document/span migration, viewer fallback and ambiguity/re-sync regression tests.
3. Wider candidate retrieval plus a configurable lexical/dense experiment; add reranking only after the simpler comparison is measured.

Durable jobs and tracing follow as separate designed changes. Each pull request should have one concrete before/after behavior, meaningful tests and a measured acceptance result. The import and this plan do not implement those milestones.
