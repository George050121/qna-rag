# VM RAG evaluation — 2026-10-25

This run completed **112 calls across eight configurations**, using the course-provided, unmodified harness. It finished with exit code 0. The official baseline source-URL hit rate is **10/13 (76.9%)**; that measures retrieval of a file, not correctness of the generated answer. The harness cannot score the two historical-thread source strings, so its maximum here is **11/13 (84.6%)**. Its no-match accuracy uses just **one question, q14**.

## Run and reproducibility

- Machine: production `qna-yding275`, `production-web-server`, `us-central1-a`, e2-standard-4, four vCPUs; URL `http://34.172.90.165`.
- Backend image: `c85d5c4c`, deployed by successful production pipeline [1764882](https://git.doit.wisc.edu/cdis/cs/courses/aicoding/fa26/student-repos/p3/qna-79/-/pipelines/1764882). Later cloning/file-cookie fixes were reviewed on main while this run continued; the VM was not redeployed during it.
- Run: **18:34:02–18:59:19 UTC** (13:34:02–13:59:19 CDT), 25m17s. [Start](eval/2026-10-25/harness.started), [finish](eval/2026-10-25/harness.finished), [exit](eval/2026-10-25/harness.exit), and [console output](eval/2026-10-25/harness.log) are committed.
- Seeded once after checking the course table was empty. Course **1**, AI-Assisted Software Development, matches `eval/configs.json`.
- Created all three profiles through Staff Resources using design D.5. Uploaded the two HTML files and the repository ZIP through the same UI, preserving `eval/sample_data/web/...` and `eval/sample_data/repo/...` citation paths. Waited for all three resources to reach DONE and historical backfills to complete; saved auto-answer off, then froze all three profiles before the run. No ingestion ran during the harness.
- Both generation models were already present. The two embedding services and other health-checked services were healthy. The final preparation disk check had 14 GB free of 48 GB.
- Harness SHA256: `219ad0f4edd4f3dac53d62a28f35f0c6685a43f4fb3f170143f94172fd41df18`. Harness, configs and ground-truth hashes in the VM manifest match the submitted local files.
- [Before](eval/2026-10-25/deployment-manifest-before.json) and [after](eval/2026-10-25/deployment-manifest-after.json) manifests record profile settings, counts, freeze audit and corpus hashes. All three corpus hashes remained unchanged. The corpus hash covers sorted stored text and metadata, excluding random Chroma IDs and vectors; it establishes the evaluated text stayed fixed, not a hash of model weights or embeddings.
- The exported bundle SHA256 is `1d4f98f8395080678246b163d6b3973c948b15ac9f166f69a09df71020e85af7`, checked again after download. `report.json` is the exact generated file. `report.md` has an added limitation note; its generated body is unchanged.

| Profile | Syllabus | Schedule | Markdown | PDF | History | Total |
|---|---:|---:|---:|---:|---:|---:|
| sliding-window | 35 | 52 | 88 | 19 | 6 | 200 |
| type-tailored | 57 | 48 | 115 | 19 | 6 | 245 |
| embedding-alt | 35 | 52 | 88 | 19 | 6 | 200 |

Baseline and embedding-alt also have identical text/metadata corpus hashes, supporting that the embedding comparison kept chunking fixed. The alternate model uses its documented query instruction; other query settings stay at baseline.

## Results and cost

These are one-factor-at-a-time comparisons against the same baseline. They do not measure interactions between changes. Times below are seconds except the embedding column. “Matched generation” excludes unmatched rows; the harness's own average includes their zero generation times. CPU is the whole Docker host over the measured request window, not the backend container.

| Run | Official source hits /13 | q14 no-match /1 | Matched /14 | Mean wall s | Mean generation s, matched only | Mean embedding ms |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 10 | 1 | 13 | 13.89 | 11.93 | 31 |
| type-tailored-chunking | 10 | 1 | 13 | 5.56 | 5.77 | 59 |
| gte-qwen2-embedding | 10 | 1 | 13 | 17.28 | 16.03 | 2,199 |
| threshold-0.60-conservative | 4 | 1 | 6 | 2.18 | 4.83 | 37 |
| threshold-0.0-ceiling | 10 | 0 | 14 | 13.38 | 13.23 | 29 |
| resist-injection-prompt | 10 | 1 | 13 | 14.79 | 15.71 | 30 |
| literal-only-prompt | 10 | 1 | 13 | 10.68 | 11.35 | 30 |
| qwen2.5-3b-generation | 10 | 1 | 13 | 30.50 | 27.67 | 87 |

[Derived metrics](eval/2026-10-25/metrics.json) include per-run output lengths, model loads, cache counts and CPU. Config-average CPU ranged from 47.4% to 53.4% across four vCPUs. The maximum recorded generation-lock wait was below 0.03 ms, consistent with no meaningful queue contention; it is not literally zero.

This is one ordered pass, not a repeated benchmark. Baseline's first model load took 37.16 s and the 3b load took 64.23 s. `generation_time_ms` excludes those loads, but wall time includes them. Prompt-prefix reuse also differs: baseline logged 1,146 cached prompt tokens versus type-tailored's 3,533. Generation is not fully deterministic across hardware/runs, and order/cache/context/output length can influence timings; a twofold difference from this pass is not a universal speed claim.

## What changed on each axis

### Chunking

Type-tailored increased the corpus from 200 to 245 chunks while preserving the historical pairs and PDF page chunks. It did not improve the official hit count or recover q06's expected P1 instructions. Its q03 answer states that quizzes and written exams are closed-AI, whereas baseline only says “No.” However, q07 regresses from listing CI checks to the uninformative “Every merged MR passed the full pipeline”; q08 still misses Redis/MySQL. The observed lower generation time therefore accompanies mixed answer quality and a warmer cache, not a clean quality win.

### Embedding model

gte-Qwen2 produced the clearest useful context improvements in this pass. On q05, MiniLM returned only the Lecture 9 entry at 0.4859. gte also returned Lecture 13 at 0.4567, so the answer corrected the count from three to six services, though it still omitted the three added services' names. On q08, it retrieved additional Redis and MySQL passages and answered both storage roles correctly; baseline instead said Socket.io holds live state. Both runs receive the same file-level hit score, hiding this improvement in section relevance.

The tradeoff is substantial: mean query embedding rose from 31 ms to 2,199 ms, and wall time from 13.89 s to 17.28 s. Quality was still mixed: gte's q07 invents ESLint and test-suite requirements rather than giving the expected Ruff/type-check/secret-scan list. q06 remains wrong. These examples support a useful embedding improvement, not a claim that every answer improved or that gte is an overall winner.

### Similarity threshold

Raising 0.45 to 0.60 reduced matched questions from 13 to six and official hits from ten to four. It lost useful q03/q04/q05/q08/q09/q12 answers. For example, the correct migration-history chunk scores 0.5111 under MiniLM, below 0.60. The harness's 2.07 s average generation time at 0.60 counts eight unmatched zeros; the matched-only average is 4.83 s. Much of the apparent saving comes from declining to answer.

The threshold-0 diagnostic adds candidates but does not recover q06's missing expected source within top five. For q14 it returns `matched=true`, so the contract's no-match score is 0/1, although the generated text itself says the topping is not specified. That is a contract failure without a fabricated pizza recommendation. Zero is not a suitable default.

### System prompt

Neither prompt variant changes retrieval, as expected. The longer resist-injection prompt does not improve this ordinary question set: q06 repeats invented missing-JavaScript claims until the 384-token limit, and q12 falsely says deleting the MySQL volume will not affect its data. [Raw compare logs](eval/2026-10-25/rag-compare.jsonl), aligned with all 112 report rows by question/configuration, identify this q06 as the sole `done_reason=length` response. Its matched-only generation mean is 15.71 s and output length 75.1 tokens, versus baseline's 11.93 s and 36.3 tokens. This dataset has no dedicated adversarial-injection cases, so it cannot establish injection resistance.

Literal-only successfully declines to invent a q06 fix and averages 27.2 output tokens, but also refuses q12 despite retrieving the correct thread. It still gives incorrect q05/q08 answers. Stricter wording alone does not reliably ground this model.

### Generation model

3b gives a more complete slip-day answer on q01 and enumerates the CI checks on q07. It also answers the exam question q03 **incorrectly** by applying general course AI permission to closed-AI exams. On q12 it contradicts itself, claiming the reset avoids data loss while acknowledging that `down -v` removes the MySQL volume. Its matched-only generation mean is 27.67 s versus 11.93 s, with 56.2 versus 36.3 output tokens. The added cost does not justify choosing it as the default from this evidence.

## Retrieval limits, historical checks, and current choice

The official hit score checks a source-URL substring, not the target section or answer. This explains why q05 and q08 can be wrong despite “hit=true.” All eight runs miss q06's expected P1 instructions, including threshold zero; the baseline even retrieves a P1 rubric, which does not satisfy the expected instructions-file match. Better candidate retrieval is needed before expecting the generator to explain the parallax bug. We did not change the frozen corpus or tune answers to question IDs during this run.

q12/q13 use the literal expected-source string `in-app thread (seeded by scripts/seed_demo.py)`, while actual citations are real thread URLs. Their two official source hits remain false. The separately labeled [title-based historical check](eval/2026-10-25/historical-qa-check.md) finds both correct threads in every run except q12 at threshold 0.60. It strips the enclosing quote delimiters from expected titles and checks only historical-Q&A chunks. This does not alter the official score or prove answer correctness: literal-only's q12 refusal is an example of retrieval success with answer failure. No course-staff ruling on this scoring limitation has been obtained.

Keep MiniLM/window 200/40, threshold 0.45 and the baseline prompt/model as the tentative live defaults. The higher threshold loses useful coverage, the prompt variants introduce serious failures, and 3b costs more without consistently better answers. gte is the most promising tested change for context relevance, but requires more quality checks before promotion. Baseline itself has clear q05/q06/q08 failures and incomplete answers, so staff review and visible AI/source labels remain necessary. The eval course stays auto-answer off and frozen; demonstrations belong in another course.

Reproduce the derived checks without changing the harness or reports:

```bash
python docs/eval/2026-10-25/summarize.py .
python scripts/qa_hits.py
```

For a new benchmark run, use the official deployment overrides described in `eval/README.md`, ensure the same frozen profiles and downloaded models are present, and run `eval/compare_harness.py` unmodified. Changes to a profile's content require a new evaluation and report.
