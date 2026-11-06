# Migration validation

November 6, 2026. This page distinguishes checks performed during migration from historical course evidence.

## Fresh GitHub runner

[Portfolio checks run 42279782321](https://github.com/George050121/qna-rag/actions/runs/42279782321) passed on personal commit `9245eeafbe467495c9749e35d2d7b6c33565cf36`:

- The actual `backend/Dockerfile` built on an Ubuntu GitHub runner. The image ran the unit suite with tests/sample data mounted read-only and `/app` as the application import path. No test-only dependencies were installed into the image after building it: **182 passed, 14 warnings, 9.33 seconds**.
- Student, staff and admin each passed `npm ci` and their production build, including TypeScript compilation.
- Ruff 0.15.21 lint and formatting checks passed; the theme contrast audit passed.

The workflow also has a pinned, checksum-verified Gitleaks full-history job. See [current runs](https://github.com/George050121/qna-rag/actions/workflows/ci.yml) for the status of that addition and later revisions; the run above preceded that job.

These checks do not measure live-model answer accuracy, perform the full frozen comparison harness, or exercise every browser flow. The portfolio benchmark and citation browser tests are planned work, listed in [TASKS](TASKS.md).

## Local import checks

- All local links in the new portfolio documents and README resolve; `git diff --check` passed.
- The original encoded grader hash and decoded bcrypt value were absent from all **785 reachable blobs** of the first uploaded main and sanitized production baseline.
- Gitleaks 8.30.1 scanned the uploaded history; no unreviewed findings remained. Seventeen exact historical grep-regex false positives are fingerprinted individually. The real course grader hash was removed rather than allowlisted.
- The GitHub repository is private, its default branch is `main`, and the two sanitized baseline tags preserve original source traceability through [the commit map](course-commit-map.tsv).
- Course checkout and school deployment were not modified; no running service was stopped or restarted.

No scanner proves every possible secret is absent. Public release still requires the content/redistribution review described in [BASELINE](BASELINE.md).
