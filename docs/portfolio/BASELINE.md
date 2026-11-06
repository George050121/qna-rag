# Imported baseline

Personal continuation started November 6, 2026. Repository visibility is private.

- Original source: https://git.doit.wisc.edu/cdis/cs/courses/aicoding/fa26/student-repos/p3/qna-79
- Course main: `649308ab56bdbacf279e1d0f688649a15544cbd6`; tag `course-submission-2026-10-26`.
- Course production: `96be0efbd2001a0b0d115115ec0db7b70e437b4d`; tag `course-production-2026-10-26`.
- Personal starting point: `de5dc203dec634ca2ff63cdae3b28f3767993ae1`. This adds the previously written `/rag/compare` explanation to Yanhao's document; it was not merged into course main as of migration. Original course tags exclude it.
- Original commits and both contributors' authorship are retained. Only selected main history and the two baseline tags are published; course grading branches and runtime configuration are not imported.
- The running local course checkout and school production deployment were not changed by migration.

## Historical evidence

The final production image passed **182 unit tests**, including the packaged aiosqlite dependency. This was a separate October 26 verification, not a new GitHub run.

The original harness made **112 requests across eight configurations and 14 questions with zero HTTP errors** on image `c85d5c4c`; it was not rerun on final image `96be0efb`. Baseline expected-source URL hits were **10/13**, not 76.9% answer accuracy. Two historical-Q&A labels did not match real source URLs. See [the original evaluation](../../eval/README.md) and [the roadmap](ROADMAP.md) for limits and replacement metrics. Legacy reports stay unchanged.

## Import checks

Gitleaks v8.30.1 scanned all ancestors of the personal starting point and production tag: 309 nonempty scanned commits, about 9 MB. It reported 18 candidates: 17 shell grep patterns in historical AI logs and one base64-encoded bcrypt password hash supplied in the course environment template. Each was checked without printing its value. Exact fingerprints are documented in `.gitleaksignore`; new matches remain detectable. A clean scan is evidence from this scanner, not proof that every possible secret or personal detail is absent.

No `.env`, local credentials, runtime databases, model volumes, virtual environments or node_modules were copied. Before making the repository public, review course/template redistribution requirements, private course content and AI logs. No blanket license is added for inherited material.
