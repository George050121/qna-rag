# Project Schedule

## Team

| Name | NetID |
|---|---|
| Jaycee Yu | jyu448 |
| Yanhao Ding | yding275 |

## Timeline

| Milestone | Tasks | Owner | Target date |
|---|---|---|---|
| GCP $50 credit claimed and redeemed by both members | T9 | both | 2026-10-12 |
| READMEs for `backend/app/routers/`, `services/`, `models/` written and verified | T3 | jyu448 | 2026-10-11 |
| READMEs for `backend/app/schemas/`, `common/` and `frontend/student/`, `staff/`, `admin/` written and verified | T3 | yding275 | 2026-10-11 |
| `docs/design-rag.md` drafted in the Elephant session | T3 | jyu448 | 2026-10-13 |
| Goldfish test run on `docs/design-rag.md`, document revised, and the A/B decisions filled in | T3 | yding275 | 2026-10-14 |
| `docs/design-rag.md` approved and merged to `main` | T3 | both | 2026-10-14 |
| Chunk metadata schema and per-profile ChromaDB collection naming fixed in `docs/design-rag.md` | T3, T4, T5 | both | 2026-10-14 |
| First deploy of the existing app: GCP VM, protected `production` branch and CI deploy stage working end to end | T9 | yding275 | 2026-10-15 |
| Ollama, Infinity and ChromaDB running in Docker Compose | T5 | yding275 | 2026-10-16 |
| Syllabus and schedule URL ingestion with Text Fragment citations, stored under a named ingestion profile from the start | T4 | jyu448 | 2026-10-17 |
| Semantic color tokens and a persistent light/dark toggle in all three apps | T8 | yding275 | 2026-10-18 |
| Repository ingestion (shallow clone, `.md` line ranges, `.pdf` pages), upload fallback, historical Q&A, re-sync of registered URLs | T4 | jyu448 | 2026-10-19 |
| Retrieval with threshold, tagged prompt, labeled AI answer posted with citation, staff acceptance | T5 | yding275 | 2026-10-19 |
| Additional ingestion profiles: `sliding-window` and `type-tailored` chunking, alternate embedding model | T4, T6 | jyu448 | 2026-10-20 |
| `POST /api/courses/{course_id}/rag/compare` dry-run endpoint matching the contract | T6 | jyu448 (implementation), yding275 (review/integration) | 2026-10-24 |
| Query-time comparison configs: alternative threshold, two hardened system prompts, second Ollama generation model | T6 | yding275 | 2026-10-22 |
| Integration tests for ingestion, profiles and `/rag/compare` | T7 | jyu448 | 2026-10-22 |
| Integration tests for answer posting, threshold behavior and access control | T7 | yding275 | 2026-10-22 |
| New T4–T6 surfaces themed, WCAG AA contrast checked, screenshots in `docs/ui/` | T8 | yding275 | 2026-10-23 |
| Full stack deployed with all models pulled; `DEPLOYMENT_URL.txt` committed | T9 | yding275 | 2026-10-24 |
| Sample data ingested on the VM, `eval/configs.json` set, `eval/report.json` and `eval/report.md` committed with analysis | T6 | yding275, jyu448 | 2026-10-24 |
| `docs/jyu448.md` written | T10 | jyu448 | 2026-10-26 |
| `docs/yding275.md` written | T10 | yding275 | 2026-10-26 |

## Check-ins

### Integration update, 2026-10-25

These are actual completion notes. The timeline above retains the original
and previously revised targets; a missed target is not a completed milestone.

- !18–!20 (ingestion/uploads/compare), !21 (posting, migration 003,
  course-scoped T4 wiring, AI Settings and freeze), !24 (clone/re-sync) and
  !25 (file-cookie configuration) have peer approval and are merged.
  The !24 review caught a globally sent Git authorization header; the
  corrected origin-scoped version passed an independent 175-test run.
- !23 restored the original 73 Claude session logs, preserving history.
- D.1 completed on the VM: seed once; course 1; all three resources DONE;
  profiles at 200/245/200 chunks; auto-answer off; all profiles frozen.
  The unmodified harness completed 112/112 requests, eight configurations,
  exit 0, no HTTP errors. !27 merged the official reports, raw run evidence
  and five-axis analysis to main on October 25.
- !26 deployed reviewed main to production using a merge commit. Pipeline
  1765385 passed build and deploy; backend/nginx run image e73f7a3a.
  Health endpoint and all three apps return 200. Real HTML, Markdown line
  and PDF page citations open after login. Frozen corpus hashes remained
  unchanged after deployment. Keep the VM running through October 27.
- Wrap-up branch now contains the reviewed yding275 personal document, actual Codex
  dialogue export, Resources light/dark screenshots and a 98-pair contrast
  audit. Real clone/re-sync/frozen-profile acceptance passed on the VM:
  one test, 4.03 seconds, no skips, isolated course 3. These require the
  wrap-up MR and peer approval before they count as on main; the personal
  wording was reviewed by its author on October 25.
- jyu448's personal document remains that member's responsibility. TA code
  review is not booked; booking entry is pending. No preliminary grading
  report has been obtained, so CI results are not reported as grading results.

| Date | What we will review |
|---|---|
| 2026-10-14 | Design doc merged; confirm the split and dates before implementation starts |
| 2026-10-18 | Progress against the timeline; first deploy working; move dates that have slipped |
| 2026-10-22 | Progress against the timeline; what is left before the eval run and the preliminary grading run (2026-10-25) |
| 2026-10-25 | Deployment and VM report verified; review preliminary results when available; final fixes; VM stays up through October 27 |
| 2026-10-26 | Both personal documents and final evidence merged; book TA review once the entry is available |
