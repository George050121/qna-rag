# Final acceptance and theme evidence — 2026-10-25

## Deployment boundary

Production image `e73f7a3a` passed pipeline [1765385](https://git.doit.wisc.edu/cdis/cs/courses/aicoding/fa26/student-repos/p3/qna-79/-/pipelines/1765385). The official 112-call evaluation ran earlier on `c85d5c4c`; see the [evaluation analysis](rag-evaluation-2026-10-25.md). These acceptance checks do not replace that report or alter its frozen course 1 corpus.

## Resources UI and citations

The deployed Staff Resources page was used to create `acceptance-mini-20261025` in course 2, register `https://github.com/octocat/Spoon-Knife` by URL, wait for INGESTED, inspect its Markdown chunk, and confirm Re-sync through the real confirmation dialog. Its resource ID is 4 and its source base is `github.com/octocat/Spoon-Knife`. The README citation points to `/api/files/2/4/.../README.md?lines=1-9#L1`.

This small public fixture exercises real git/embedding/storage without ingesting the project's large AI logs. Private GitLab authentication was checked separately with the backend's origin-scoped git helper; public fixture ingestion does not establish a full private-repository UI ingestion result. Re-syncing the same upstream revision checks replacement and duplicate prevention; it does not simulate a newly published upstream commit.

| View | Evidence |
|---|---|
| Frozen eval profiles, light | [Resources light](ui/after/staff-resources-light.png) |
| Frozen eval profiles, dark | [Resources dark](ui/after/staff-resources-dark.png) |
| URL-cloned public repository and chunk | [Repository URL/re-sync](ui/after/staff-repository-url-resync.png) |

Screenshots show the actual deployed image before the small contrast adjustment in this MR. Switching theme and reloading preserved the selection. Keyboard Tab/Shift+Tab reached the Resources controls and profile Name input. Computed dark-theme focus styles showed a solid accent border on the input and a solid accent outer ring on buttons; the input's translucent decorative ring is not the sole focus indicator.

## Contrast audit

Run `python scripts/audit_theme_contrast.py`. It reads the CSS values directly, confirms shared tokens agree across all three apps (Admin intentionally has no AI-post token), computes sRGB relative luminance, and checks normal text/buttons/badges at 4.5:1 and component/focus boundaries at 3:1. It includes compositing 15% badge backgrounds over canvas, surface and surface-muted, plus hover states.

The audit exposed two marginal combinations: light warning on its tinted badge over surface-muted was 4.32:1; the dark line token against surface-muted was 2.80:1. The MR darkens light warning from `128 82 0` to `120 76 0` and lightens dark line from `118 108 90` to `126 116 98`, consistently across the apps. No layouts or interactions change.

| Theme | Checked pairs | Minimum text/badge | Minimum component/focus |
|---|---:|---:|---:|
| Light | 49 | 4.646:1 | 3.027:1 |
| Dark | 49 | 4.629:1 | 3.142:1 |

The Student, Staff and Admin production builds all pass, including TypeScript compilation. This token audit and the manual focus check cover the named combinations and controls; they are not a complete accessibility certification or a test of every possible alpha-composed page state. Disabled controls and decorative separators are not treated as text or interactive component boundaries.

## Live repository integration

The opt-in test in `tests/integration/test_repository_acceptance.py` uses real HTTP, git, MySQL, Chroma and Infinity with a fresh course. It checks an authenticated line citation, all-frozen resync rejection, backfill into an active profile, and resync replacement while preserving frozen chunks. It requires an explicit small public HTTPS repository and intentionally leaves its isolated course as an inert test record because the application has no course-delete endpoint.

```bash
python -m pytest tests/integration/test_repository_acceptance.py \
  --base-url http://127.0.0.1:8000 \
  --repository-url https://github.com/octocat/Spoon-Knife -s -q
```

Run from an environment with bootstrap admin credentials configured normally. Never put credentials in the command or repository URL. The original integration suite also uses development-only netid login, which production intentionally forbids; this acceptance test uses ordinary admin login and does not weaken production authentication.

**Actual VM result:** `1 passed in 4.03s`, no skips, 2026-10-25
23:56 UTC. The tests were checked out at `8f63cbd` inside the running backend
image, with no service restart. [Original downloaded log](verification/2026-10-25/repository-acceptance.log)
and [terminal screenshot](ui/after/repository-acceptance-vm.png) are preserved.

The isolated test used course **3**, resource **5**, frozen profile **5** and
active profile **6**. Both clones resolved to commit
`d0dd1f61b33d64e29d8bc1372a94ef6a2fee76a9`. The resource timestamp advanced
from `23:56:10` to `23:56:12`; the active profile kept one chunk with a new ID,
and the frozen profile retained its complete original chunk record. All-frozen
re-sync returned 409 and the authenticated Markdown viewer returned 200.
A fresh private GitLab shallow clone of the test branch also succeeded through
the actual runtime helper before the run; no token was printed or passed in argv.

## Final frozen-corpus recheck

After the acceptance test, the existing read-only manifest checker was run
again against the deployed backend. The [original downloaded JSON](verification/2026-10-25/final-corpus-check.json)
confirms all three eval profiles keep their original settings, freeze audit,
counts (200/245/200) and corpus hashes. All three eval resources are DONE,
auto-answer is off, and the grader account's ADMIN role/password hash matches
the unchanged startup setting. This checks configuration; only course staff
know the grader password, so no real grader-password login is claimed.

Both tests use new courses/resources outside course 1. No seed, deploy,
service restart or profile unfreeze occurred during this wrap-up.
