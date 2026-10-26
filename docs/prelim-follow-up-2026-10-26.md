# Preliminary grading follow-up

Source: `origin/grading:student-score-run-minus-2.md`, graded **2026-10-26 11:34 UTC**,
75/90 before the ten-point TA review. This is a response to the actual report,
not a prediction of the final grade.

| Item | Report | Response |
|---|---|---|
| R8 | 3/8: 144 passed, 38 unit setup errors | !31 adds missing `aiosqlite` to the requirements actually installed by the backend Dockerfile. Independent full-suite verification using **only backend/requirements.txt**: 182 passed, zero errors, 4.58s. The earlier unit-requirements environment had masked the image dependency gap. |
| R9 | 0/8 because the model request exceeded 50 images | !33 reduces 59 images to 46 using lossless light/dark pairs. This follow-up removes redundant, unreferenced captures to reach **34**, retains key before/after comparisons across all three apps and RAG surfaces in both themes, and updates T10 and audit links. Original AI logs are unchanged; images named there are retained. See [evidence index](ui/README.md). |
| R1 | 4/5: same email under Jaycee and Jingxi | !32 uses `.mailmap` to show 133 existing commits under Jaycee Yu / jyu448@wisc.edu. Existing commit history is preserved. This is an identity mapping, not rewritten authorship. |
| R7 | 11/12: second member's findings missing | Jaycee still needs to provide `docs/jyu448.md` with all five sections and five-axis findings tied to the report. Her individual R11 is also affected by the missing document. Do not substitute someone else's account. |

R2, R3 and R12 received full points in this preliminary report. The earlier
handover's conservative estimates are not additional deductions in this run.

## Raise at TA review

R9 explicitly says the item **could not be graded** and records:

> Too many images in request: 51, maximum allowed: 50.

Bring the original grading-branch report, the compact evidence index and the
before/after theme screenshots. Ask for R9 to be evaluated on its rubric criteria
after this grading infrastructure failure. A failed model request does not itself
establish an accessibility or design failure, and it does not establish full
credit either. Show the semantic tokens, persisted toggles, 98-pair contrast audit
and Markdown viewer regression checks as supporting evidence.

R8 was a real dependency defect and is fixed separately; do not present it as the
same kind of grading error. Recheck the rebuilt backend image and keep the final
VM reachable through the grading window. Deployment of !31 requires another
reviewed main-to-production MR; source-only test results do not prove that the
currently running image contains the dependency.

The independent backend-requirements test run is saved in [the raw unit log](verification/2026-10-26/backend-requirements-unit.log). This run used the backend dependency file without the extra unit requirements; it was not a fresh Docker image build.
