# Submission audit — October 25, 2026

This checks the submission against `instructions.md` and `rubric.md`. It records
evidence and remaining work, rather than predicting a score. Times below are
America/Chicago unless marked UTC. The checked `main` is `d3c20f9c`; the running
backend and nginx are `e73f7a3a`. The fixes in this branch and !28 still need peer
approval, merging and a reviewed `main` → `production` deployment.

## Gaps addressed

- Added a repeatable, opt-in **live** acceptance suite for posting, staff
  acceptance, historical Q&A, compare, access control, URL ingestion and profile
  coexistence. It uses the production authentication flow and actual local model
  services. Earlier in-process tests alone did not demonstrate that wiring.
- Made **By URL** the initial Resources form and labeled upload as the fallback,
  matching T4. The repository option describes supported content rather than
  exposing a runtime variable name to staff.
- Fixed the Markdown citation viewer's highlighted line numbers. In dark mode
  they measured **3.797:1** against the highlight, below the 4.5:1 text target.
  Using the foreground token gives **8.523:1**; light mode gives **13.384:1**.
  Two regression cases inspect the generated viewer's actual CSS in both themes.
- Corrected the service transaction README and added the model services to the
  root architecture diagram. Added reproducible live-test instructions and a
  read-only frozen-corpus verifier.
- In **!28**, expanded the individual findings with reasons for each resource
  type's chunking and the measured CPU/runtime costs of all eight configurations.
  The original report, ground truth and harness were not adjusted to improve the
  apparent results.

## Rubric check

| Item | Evidence and remaining limits |
|---|---|
| R0 — Schedule | The deadline's first-parent `main` snapshot is `f5760845`. The required sections, columns, team ownership, T3–T10 coverage and dated check-ins are present. Later schedule updates do not change this historical check. |
| R1 — Version control | Features use descriptive branches and merge requests. Both members use their own `@wisc.edu` identities. This audit adds independent commits on `codex/final-audit`; no history rewriting. |
| R2 — CI and review | At the API snapshot, all **27 merged MRs** had a successful head pipeline that finished before merge and a nonauthor approval. **!18's first peer review was about 50h51m after the request**, a historical risk for its reviewer under R2. It cannot be repaired by backdating a review. !28 and this audit still need review of their current heads. |
| R3 — AI logs | A history-based proxy finds nearby own Claude logs for **4/6 yding275 code days** and **4/4 jyu448 code days**, above the required half. Both initial verification logs preceded their own code work. !28 also contains the actual Codex visible-dialogue export with a stated cutoff and source manifest. This is not a replacement for the original Claude logs. |
| R4 — Design | Bottom-up READMEs precede the design draft (`439a692`), the substantive Goldfish revision is `293911b`, and RAG implementation begins later (`4d385c3` / `3bc691d`). The design covers citation metadata, AI posts, services and ingestion/query configuration. Transaction documentation now matches the implementation. |
| R5 — Ingestion | Deployed sample uploads cover HTML, Markdown and PDF; the new live tests cover syllabus/schedule URLs, separate profile backfill and replacement on re-sync. The !28 live repository test covers clone, citation, frozen-profile rejection and re-sync. A separate private GitLab shallow clone succeeded using the runtime-only token. Historical Q&A is observed after actual staff acceptance in this suite. Source metadata and precise citations are asserted. The new URL-first form still needs deployment. |
| R6 — Pipeline | A real student question produced one labeled AI post with the five-slip-day answer and working authenticated citations. It was visible before staff acceptance; acceptance then created one atomic historical Q&A chunk. An unrelated question, a strict threshold and disabled auto-answering produced no AI post. Infinity, Chroma and Ollama are real services in these checks. |
| R7 — Comparison | The live suite checks exact response fields, numeric metrics, no-match behavior, missing model/profile errors, invalid input and student denial. SQL Question/Post/RagRun counts and Chroma contents remain unchanged across compare calls. The official report contains all five one-factor axes: **112/112 calls, zero HTTP errors**. Accuracy and answer-quality limitations are retained below. |
| R8 — Integration tests | The new live suite passed **3 tests in 17.55s, no skips**, against the production stack. The separate !28 repository suite passed **1 in 4.03s, no skips**. Original `test_qa_flow.py` and `test_security.py` are byte-identical to the template `fccb6a6`; they were not weakened. The existing development-login suite cannot run unchanged in production; earlier live-suite evidence is separate from these new acceptance results. The full current unit suite passed **182 tests in 4.97s**. |
| R9 — Themes | Existing semantic themes and toggles cover all three apps. !28 audits 98 token/color combinations and fixes two marginal pairs; this branch fixes the additional viewer case. Live AI-answer screenshots in both themes are included. A generated citation document follows OS color preference; app toggles persist separately. This is evidence for the checked surfaces, not a claim of a complete WCAG certification. Both contrast patches still need deployment. |
| R10 — Deployment | Public health/student/staff/admin pages responded successfully during this audit. At **20:04**, nginx/backend were `e73f7a3a`; the six dependency containers were healthy, both qwen models were installed, and disk had **14G free of 48G**. Grader ADMIN/hash and runtime configuration checks pass; we do not know the grader password and cannot claim a grader-password login. Production is protected against direct pushes/force pushes; its application updates are merge commits from main and pipeline-driven. Keep the VM up through October 27. |
| R11 — Individual documents | The user's reviewed five-section `docs/yding275.md`, honest tool disclosure and dialogue export are in **!28**, not yet main. **`docs/jyu448.md` is still absent from checked main**; its author must supply it. Do not invent a teammate's personal experience. |
| R12 — Contribution | A nonmerge diff proxy excluding AI logs and lockfiles attributes **62.25%** of changed lines to yding275 and **37.75%** to jyu448. Distinct-file counts differ (**183 versus 43**) and do not establish an official combined contribution score. The rubric also considers files and participation; retain this evidence for TA review rather than altering files to inflate counts. |
| R13 — TA review | **Not booked yet**; the user will provide the booking entry. Both members must attend and explain any part of the submission. Preparation notes exist outside the repo; no audit can substitute for the live discussion. |

## What ran, and what it changed

Run inside the deployed backend runtime, with the new tests checked out there:

```bash
PYTHONPATH=/app python -m pytest tests/integration/test_live_rag_acceptance.py \
  --live-rag --base-url http://127.0.0.1:8000 -s -q -o log_cli=false
```

The suite shares three real authenticated sessions across the module, respecting
the production login limit. Its first attempt had two passes and one setup error
after repeated logins hit HTTP 429. The initial log is retained. The fixture was
corrected to reuse sessions; authentication, rate limits and `APP_ENV` were not
weakened. The successful rerun uses the backend's normal internal HTTP address.

All application writes go through normal HTTP endpoints. SQL and Chroma reads
observe completion and verify absence of unintended writes. The cases use fresh
courses **7, 8 and 9**; teardown disables auto-answering even after a failure.
Test accounts and courses remain as isolated records because there is no course
deletion endpoint. No seed, deployment, restart or evaluation-course unfreeze
was performed.

Afterward, the actual Staff AI Settings page enabled auto-answering only in
**course 7, “RAG acceptance f4ec473c (Test)”**, with MiniLM, threshold 0.45 and
`qwen2.5:1.5b`. This provides a usable demonstration without touching evaluation
course 1. Question **21**, AI post **18**, displays the accepted answer and three
citations. The live screenshots below were captured before either pending
contrast adjustment was deployed.

![Live accepted AI answer, dark](ui/after/live-ai-answer-dark.png)

![Live accepted AI answer, light](ui/after/live-ai-answer-light.png)

The settings surface is shown in the [light](ui/after/staff-ai-settings-light.png) and [dark](ui/after/staff-ai-settings-dark.png) theme evidence. The saved course-7 state remains recorded in `post-audit-corpus.json`.

## Evaluation integrity and quality limits

At **20:02**, the read-only verifier found evaluation course 1 still disabled
for auto-answering, its three resources DONE and all profiles frozen with
unchanged settings, freeze audit, counts and corpus hashes:

| Profile | Chunks | Corpus SHA-256 |
|---|---:|---|
| sliding-window | 200 | `95322a6651c696d39e1fe760f45d96d1cd13fe7722323e555189c6447186586a` |
| type-tailored | 245 | `6702a1e34d8f381004be59520b0005e05d1e1ce728d7af96ee96e8d605a1d60b` |
| embedding-alt | 200 | `95322a6651c696d39e1fe760f45d96d1cd13fe7722323e555189c6447186586a` |

The official harness ran on image **c85d5c4c**, before the deployed file-cookie
and clone-origin fixes. It has not been rerun on e73f7a3a; the frozen inputs were
rechecked instead. Baseline source hits are **10/13**, not perfect. Two historical
ground-truth source labels are not URL substrings; a separate title check does
not replace the official score. Question 6 misses the P1 instructions in all
eight configurations. The larger embedding model helps some retrieval cases but
costs far more CPU time; the larger generator can still misstate exam policy.
Prompt comparisons are not an adversarial injection-resistance evaluation.

These are genuine limitations to explain at TA review. Changing ground truth,
hardcoding sample answers, relabeling a failed retrieval as a pass or silently
changing the frozen corpus would invalidate the comparison.

## Evidence and next actions

Raw evidence is under [verification/2026-10-25](verification/2026-10-25/):

- `live-rag-acceptance.log` and `live-rag-first-attempt.log`: successful run and
  the earlier login-limit error, both preserved without removing failures.
- `post-audit-corpus.json` and `runtime-health.json`: VM checks after acceptance.
- `gitlab-mr-audit.json` and `git-history-audit.json`: sanitized API/history
  snapshots used for the rubric checks; these are timestamped, not live status.
- `viewer-contrast.json` and `unit.log`: before/after CSS measurements and unit
  results. `artifact-manifest.json` records exact artifact digests.
- `check_frozen_corpus.py`: repeatable read-only verifier. Run it in the backend
  environment with `PYTHONPATH=/app` and the original frozen manifest path.

Next: peer-review and merge !28 and this audit, review/merge the teammate's
individual document, then use an approved main-to-production MR for deployment.
Verify health, authenticated citations and unchanged frozen inputs after deploy.
Book TA review when the entry is supplied and keep the VM running through the
grading window. A green CI result alone does not complete these pending steps.
