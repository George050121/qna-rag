# Passage-level portfolio benchmark (M1A)

This is separate from the unmodified course harness and reports. **The 120 labels are AI-authored drafts, with zero human approvals. No live-model baseline has been measured using this dataset.** The first change provides formats, synthetic sources, review packets, collection/replay, scoring and failure tests. It does not close [Issue #1](https://github.com/George050121/qna-rag/issues/1).

## Install and exercise the evaluator

From the repository root, using Python 3.12:

```bash
python3.12 -m venv .venv-eval
source .venv-eval/bin/activate
python -m pip install -r eval/portfolio/requirements.lock
python -m eval.portfolio validate
python -m pytest tests/portfolio -q
python -m eval.portfolio score --allow-draft \
  --config eval/portfolio/config.example.json \
  --responses eval/portfolio/fixtures/smoke-responses.jsonl \
  --case aurora-01 --case aurora-02 --case aurora-31 --case aurora-32 \
  --output /tmp/qna-portfolio-smoke-1
```

Choose a new output directory for every run; existing results are never overwritten. The four smoke responses are handwritten fixtures with synthetic timing, not model outputs. Their 0.5 recall is a scoring check, not application performance. Replay provenance says `mode=replay`; all reports currently set `publishable_quality_claim=false`. Exit code 2 signals invalid input, a refused operation, or a report containing failed/missing calls; inspect the report when one was written.

## Sources, labels and review

[Dataset v1](datasets/v1/) has three entirely fictional packs: Aurora Data Systems, Harbor Robotics Studio and Cedar Environmental Analytics. Each has current syllabus/schedule HTML, repository Markdown, one-page lab PDF, accepted staff-Q&A Markdown, a superseded draft and an explicitly untrusted pasted note. No real student data or private course materials are used. The accepted Q&A are fixture documents, not posts secretly added to a running application.

There are 40 cases per pack: 20 direct questions, six paraphrases, four conflict/adversarial questions and ten unanswerable questions. One direct case per pack also has a conflicting source, giving **120 cases / 30 unanswerable / 15 conflict-or-adversarial**, with 60 dev and 60 test. The six paraphrase families and related conflict questions stay in the same split across all three packs. Shared templates across packs are grouped too, to avoid leaking a renamed version of a dev question into test.

This is a small, deliberately structured synthetic benchmark, not an independent sample of real student questions. One authoring process produced sources and draft labels; correlated mistakes and limited language variety remain risks. Generalization to real courses is not established.

- Start with [12-case review packet](datasets/v1/REVIEW_SEED.md); [full 120-case review](datasets/v1/REVIEW.md) includes links to the complete source packs.
- For every case, check answerability against the whole pack, expected facts, every positive relevance label, source authority, version and location. For negative questions, confirm that no source supplies the requested fact. Quote existence alone is insufficient.
- Correct `cases.jsonl` as needed. A person who actually checked a case may set its `review` to `{"status":"approved","reviewer":"their name","reviewed_at":"2026-11-06T15:00:00-06:00","note":"what was checked","subject_sha256":"COPY_THIS_CASE_SUBJECT_HASH_FROM_REVIEW_PACKET"}`. The timestamp is illustrative; use the actual time. Copy the case subject hash from the review packet; it binds the question, labels and complete corpus. Editing approved labels or sources invalidates that approval. No generator/CLI command approves labels on a person's behalf.
- Re-export packets after changing labels, using a new output filename: `python -m eval.portfolio review-packet --output /tmp/review-v2.md`. Relative source links in an exported packet need to be viewed alongside the dataset or adjusted; the committed packets already have working links.
- Only after all 120 reviews: `python -m eval.portfolio freeze --reviewer "actual reviewer"`. This writes an exclusive content-hashed `dataset.lock.json`; subsequent changes invalidate it. `--allow-draft` permits provisional dev work, never held-out test runs. Freeze before tuning and keep test data out of configuration selection.

The [draft card](datasets/v1/AUTHORED.json) records provenance, not review approval; per-case reviews are authoritative. `validate` checks source byte hashes, exact normalized evidence text, PDF page locations, source/version references, course isolation and paraphrase split isolation. These are mechanical checks, not semantic review. HTML ID/Markdown section locators are descriptive in this first version; a browser-level exact-location test belongs to M1B.

Generate interchange JSON Schemas with `python -m eval.portfolio schemas`. All records use `schema_version=1.0`, strict types and forbidden extra fields. SHA256 hashes cover source bytes, canonical corpus/labels, query configuration and observations. Changing a document produces a different version and span ID.

## Collect from the existing read-only API

The collector only invokes `/api/courses/{id}/rag/compare`. It does not seed, create courses/profiles, upload, freeze/unfreeze server data, pull models or post answers. Prepare three isolated **personal-development** courses and the baseline profile through the normal app first, wait for ingestion DONE and freeze profiles. Never use the original frozen course or school VM for these fixtures.

Copy `config.example.json` to a new config, recording actual server hardware and model revisions/digests. The prompt, model and threshold in the example retain the old course baseline; the profile name is new so it cannot accidentally name the original eval profile. No model revision is inferred from its display name. Keep a record of actual chunking/profile options alongside your results.

Create a local bindings JSON:

```json
{
  "courses": {"aurora": 101, "harbor": 102, "cedar": 103},
  "documents": {
    "aurora/syllabus.html": {
      "source_url": "http://localhost:8080/api/files/101/RESOURCE_ID/portfolio/aurora/syllabus.html",
      "version_sha256": "COPY_THE_FULL_SHA256_FROM_CORPUS_JSON"
    }
  }
}
```

Those IDs/URL are illustrative; bind each actual document. URLs are exact identities, not substring checks. Fragments and a single valid `?lines=start-end` annotation on the app file route are presentation details; other query parameters are preserved. A historical-Q&A `/student/questions/ID?course=ID` binding is allowed only with the matching numeric course scope. The declared source hash must match the dataset, but the old API does not prove the server serves that version. **Bindings are operator declarations; server versions and model digests remain unverified in the report.**

Supply your own short-lived staff/admin access token in `QNA_EVAL_TOKEN` locally, without committing it or putting it in a config/command-line argument. The collector reads no `.env`, uses no default password, refuses redirects and does not persist request headers or failure bodies. Use your trusted personal HTTPS endpoint when credentials travel off the local machine.

```bash
python -m eval.portfolio collect --allow-draft \
  --base-url http://localhost:8080 --bindings /tmp/my-portfolio-bindings.json \
  --config /tmp/my-portfolio-config.json --split dev --repeats 3 --seed 639 \
  --output /tmp/qna-dev-baseline-1
```

Remove `--allow-draft` after label freeze. `--split test` requires the frozen dataset. Calls run with concurrency 1 and deterministic randomized order per repeat; this does not prevent another process from sharing the server. Source contents/answers appear in raw results, so use only the synthetic packs. The first implementation saves collected responses at run completion, with no resumable checkpoint; an interrupted long run must be recollected.

The old compare contract returns **post-threshold context**, not unfiltered retrieval candidates. Mapping requires an exact normalized full-span text match in the bound source. Normal sliding-window chunks often contain more than one labeled span, so they can remain unmapped. Do not trim a chunk to an expected answer or choose a best match using labels. An unmapped/ambiguous top-five slot makes that case's passage metrics unavailable and reduces scoring coverage. A production span-ID mapping is follow-up work, not a reason to report zero recall or use URL hits. No live result from this adapter is yet a publishable retrieval baseline.

## Metric definitions and judgments

Use [the manual judgment rubric](JUDGING.md) for fact and citation decisions.

- Recall@5 is unique relevant span IDs in the first five returned slots divided by all positively labeled spans. Duplicate IDs keep their positions and contribute no extra gain. nDCG@5 uses gain `2^grade - 1` and discount `log2(rank + 1)` with ranks starting at 1. Unknown identities make the case unscorable; known irrelevant spans score zero. Unanswerable and failed calls have no retrieval denominator.
- Summary means include a `retrieval_scorable_calls` count; resource-format groups can overlap on multi-source questions. Compare reports only with comparable mapping/label coverage. This explicit graded-gain choice is not a claim of exact pytrec_eval equivalence. [BEIR](https://github.com/beir-cellar/beir) is the evaluation reference for separating retrieval metrics from generation quality.
- In this responder, abstention means **no visible answer emitted**. A textual refusal still counts as a visible answer; its semantic correctness needs review. Precision is true unanswerable silences / all successful silences; recall is unanswerable silences / successful unanswerable calls. Errors are counted separately, not converted to silence. Coverage is reported over successful calls and over all expected calls.
- An answerable silence is a known miss; an unanswerable silence is a known correct action. Any visible answer needs a human judgment for correctness, even a polite refusal. Missing judgments yield `null`, not a perfect score or automatic substring proxy. `incorrect_rate_on_known` is a partial-subset rate, not overall answer accuracy; inspect `correctness_known`, `correctness_unknown` and errors.
- A `Judgment` binds to dataset SHA256, case ID, repeat and the exact answer SHA256; it assesses every expected fact and whether all factual claims are supported. An appropriate textual refusal on an unanswerable case can be judged supported with an empty expected-facts map. Exact source/citation judgments are separate booleans. Citation rates are per judged **answer**, with each boolean meaning all its citations passed that check; they are not per-link rates and do not imply that a 200 response proves support. There is no automatic LLM judge.
- Latencies have per-stage sample counts and interpolated p50/p95, separated by declared phase. The HTTP collector always uses `uncontrolled`: it never calls the first request cold, silently clears caches or assumes warm-up. Queue, model load, embedding, retrieval and generation times remain separate when returned by the API. Replay timing is synthetic. Peak memory stays unavailable rather than zero; record hardware/model digests and cold/warm protocol before a real comparison.

To score reviewed real observations: `python -m eval.portfolio score --config /tmp/config.json --responses /tmp/observations.jsonl --judgments /tmp/judgments.jsonl --split dev --repeats 3 --output /tmp/reviewed-run`. The source observation phase must reflect the measured protocol. The evaluator validates judgment attribution, exact-answer freshness, complete fact coverage and duplicate IDs.

## Rebuilding fixtures and next work

Committed source files are authoritative. Rebuilding is optional and must target a new directory:

```bash
python -m pip install reportlab==4.4.9
python eval/portfolio/tools/build_dataset.py --output /tmp/portfolio-draft-rebuilt
```

PDFs use fixed metadata and were visually inspected at generation. Generation always creates draft reviews. It never overwrites a frozen dataset or grants approval.

Issue #1 remains open for human review/freeze, proper app passage/corpus binding, verified model/hardware provenance, controlled cold/warm repetitions and the measured baseline with human fact/citation assessments. Retrieval tuning belongs to M2 after the baseline; exact source viewers belong to M1B. Legacy `eval/report.*`, `eval/ground_truth.json`, `eval/configs.json` and the school deployment remain outside this change.


## Read-only preflight before collecting answers

This check is independent of label approval. It queries only the existing staff GET endpoints for profiles, resources and per-resource chunks. It does not call compare, ingest, approve/freeze labels or change a running course. After creating your own isolated personal-development courses and a local bindings file, run:

```bash
python -m eval.portfolio preflight \
  --config /tmp/my-portfolio-config.json --bindings /tmp/my-portfolio-bindings.json \
  --base-url http://localhost:8080 --output /tmp/portfolio-preflight-1.json
```

Use `--pack aurora` to inspect one pack; default is all three. `QNA_EVAL_TOKEN` supplies the authorization header to the explicitly selected API origin. Citation URLs are inspected as strings, never fetched, so an unrelated citation host does not receive that token. Redirects are refused; response bodies/headers and raw chunk text are not persisted in this report. The file is created exclusively; choose a new filename on each run.

Preflight checks an unambiguous profile in the right course, frozen state, embedding-model agreement, DONE resources, unique resource/chunk IDs, bound sources and the presence of chunks for each dataset document. It checks profile/resource state again at the end and reports visible changes. The catalog fingerprint covers profile settings, chunk IDs, source-identity hashes and text hashes; the report includes per-document exact-span coverage. Contained subspans are diagnostic only and never silently promoted into scored passage identities. It does not use relevance labels to select a mapping.

Exit 0 means only `ready_for_provisional_collection=true`. Missing/failing prerequisites return 2 with structured error codes. It **never** means the benchmark is ready for publishable quality claims: raw per-file versions, all historical-Q&A windows, vectors/model weights and browser citation precision are not proven by this existing API. No API sequence is claimed to be a transactional snapshot, and an ABA change can escape the before/after check. A stable preflight fingerprint also does not establish identical embeddings.

This catches operational mistakes and exposes alignment gaps before spending time on model calls. It does not remove the manual-review/freeze requirement or solve the remaining source-version and passage-binding work in Issue #1.
