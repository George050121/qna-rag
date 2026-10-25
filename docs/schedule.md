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

- yding275 reviewed and approved jyu448's !18, !19 and !20; all three passed
  their pipelines and were merged to main in order. After each parent merged,
  the next stacked MR was retargeted to main and its pipeline rerun.
- Original-source unit tests independently rerun for review: !18 89 passed,
  !19 121 passed, !20 121 passed. The compare endpoint is jyu448's completed
  implementation; yding275 is integrating it rather than duplicating it.
- yding275's posting stack includes migration 003, course-scoped T4 wiring,
  live-answer settings UI/API, and the D.1 profile freeze UI/API. Combined
  unit/in-process flow suite: 165 passed. Posting still requires peer approval
  and a green MR pipeline before main/production deployment.
- VM confirmed RUNNING (e2-standard-4), public URL in DEPLOYMENT_URL.txt;
  deployment, VM ingestion/freeze and the actual VM harness report remain
  pending. Local harness results are not the final deployment report.
- T4 repository URL clone and re-sync remain separate outstanding work; the
  merged upload path covers the sample-data route required by the harness.

| Date | What we will review |
|---|---|
| 2026-10-14 | Design doc merged; confirm the split and dates before implementation starts |
| 2026-10-18 | Progress against the timeline; first deploy working; move dates that have slipped |
| 2026-10-22 | Progress against the timeline; what is left before the eval run and the preliminary grading run (2026-10-25) |
| 2026-10-25 | Preliminary grading results; final fixes; VM stays up through the 2026-10-27 deadline |
