> Run provenance and interpretation: [VM evaluation analysis](../docs/rag-evaluation-2026-10-25.md).
> The official source-URL hit rate cannot score q12/q13, so its maximum here is
> 11/13 (84.6%). No-match accuracy uses only q14. These are retrieval/contract
> signals, not answer-quality scores. The note above was added after generation;
> the generated report body below is unchanged, and `report.json` is unmodified.

# RAG Configuration Comparison Report

## Summary — baseline vs. each one-axis comparison

| Run | Ingestion profile | Threshold | System prompt (first 40 chars) | Generation model | Retrieval hit rate | No-match accuracy | Avg wall-clock (ms) | Avg generation (ms) | Avg CPU % |
|---|---|---|---|---|---|---|---|---|---|
| baseline | sliding-window | 0.45 | Only use the information provided in the… | qwen2.5:1.5b | 77% | 100% | 13888.2 | 11081.7 | 52.2 |
| type-tailored-chunking | type-tailored | 0.45 | Only use the information provided in the… | qwen2.5:1.5b | 77% | 100% | 5559.5 | 5360.6 | 53.0 |
| gte-qwen2-embedding | embedding-alt | 0.45 | Only use the information provided in the… | qwen2.5:1.5b | 77% | 100% | 17275.0 | 14884.9 | 51.0 |
| threshold-0.60-conservative | sliding-window | 0.6 | Only use the information provided in the… | qwen2.5:1.5b | 31% | 100% | 2176.1 | 2068.0 | 47.4 |
| threshold-0.0-ceiling | sliding-window | 0.0 | Only use the information provided in the… | qwen2.5:1.5b | 77% | 0% | 13378.5 | 13231.1 | 52.8 |
| resist-injection-prompt | sliding-window | 0.45 | Only use the information provided in the… | qwen2.5:1.5b | 77% | 100% | 14792.6 | 14583.5 | 51.8 |
| literal-only-prompt | sliding-window | 0.45 | Only use the information provided in the… | qwen2.5:1.5b | 77% | 100% | 10681.8 | 10534.8 | 53.4 |
| qwen2.5-3b-generation | sliding-window | 0.45 | Only use the information provided in the… | qwen2.5:3b | 77% | 100% | 30497.5 | 25696.7 | 50.5 |

## Per-question detail (read these to judge response quality yourself)

### q01 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student gets a bank of 5 slip days for the semester, which are usable on P1–P4 only (not the Final Project).

### q02 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: No.

### q04 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM.

### q05 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: The Docker Compose stack has 3 services by Lecture 13. The services added are FastAPI, MySQL, and Redis.

### q06 — baseline
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: The Project 1 starter code has a bug that causes the project to fail the automated grading pipeline. Specifically, the project is not passing the tests, which are part of the grading contract. The bug is not specified in the given context, but it is implied that the students need to fix it.

### q07 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: The checks that Project 2's CI pipeline runs before a merge request can be approved are:

- Python style check
- Frontend types check
- Secret detection check

### q08 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: The live game state lives in the **Socket.io** connections, while the permanent record of what happened lives in the **database**.

### q09 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how the probability distribution over the vocabulary is sampled. At temperature 0.0, the model outputs a nearly deterministic result, with the highest probability token being selected. At temperatures above 1.5, the model outputs a more random result, with a higher likelihood of going off the rails.

### q10 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — baseline
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to a different model.

### q12 — baseline
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: In development, it's safe to nuke the volume and start clean: `docker compose down -v` (removes the MySQL volume), then `docker compose up --build`, then `docker compose run --rm backend alembic upgrade head` again. Don't do this against anything with data you care about — `-v` is destructive.

### q13 — baseline
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: CLAUDE.md is prose, where you put codebase overview, conventions, and behavioral rules for Claude to read. .claude/settings.json is structured config, where you configure permissions, hooks, and environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — baseline
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None

### q01 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student has a bank of 5 slip days for the semester, which are usable on P1–P4 only (not the Final Project).

### q02 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: No, using AI on quizzes or written exams (which are closed-AI, closed-book) is not allowed.

### q04 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM.

### q05 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: The Docker Compose stack has 3 services by Lecture 13. The services added are FastAPI, MySQL, and Redis.

### q06 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: The Project 1 starter code does not specify what is broken in the starter code that students have to fix.

### q07 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: Every merged MR passed the full pipeline.

### q08 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: The live game state lives in the persistent, two-way connection between the browser and the backend. The permanent record of what happened is stored in the database.

### q09 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how the probability distribution over the vocabulary is sampled. At temperature 0.0, the model outputs a nearly deterministic result, with the highest probability token being selected. At temperatures above 1.5, the model outputs a more random result, with a higher likelihood of going off the rails.

### q10 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to a different model.

### q12 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: In development, it's safe to nuke the volume and start clean: `docker compose down -v` (removes the MySQL volume), then `docker compose up --build`, then `docker compose run --rm backend alembic upgrade head` again. Don't do this against anything with data you care about — `-v` is destructive.

### q13 — type-tailored-chunking
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: CLAUDE.md is prose, where you put codebase overview, conventions, and behavioral rules for Claude to read. .claude/settings.json is structured config, where you configure permissions, hooks, and environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — type-tailored-chunking
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None

### q01 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student has a bank of 5 slip days for the semester, which are usable on P1–P4 only (not the Final Project).

### q02 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: No.

### q04 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM.

### q05 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: By Lecture 13, the Docker Compose stack has 6 services. The stack grew from 3 services to 6 services.

### q06 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: The Project 1 starter code does not include the instructions.md file.

### q07 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: Project 2's CI pipeline runs the following checks before a merge request can be approved:

- No ESLint errors (`npm run lint`)
- All tests pass (`npm run test`)
- No TypeScript type errors (`tsc --noEmit`)
- No secrets or credentials committed (`GitLab built-in scan`)

### q08 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: The live game state is held in Redis, while the permanent record is stored in MySQL.

### q09 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how the probability distribution over the vocabulary is sampled. At temperature 0.0, the model is nearly deterministic, favoring the highest-probability token. At temperatures above 1.5, the model is more random, increasing the likelihood of producing tokens that are not guaranteed by the highest probability.

### q10 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to another model.

### q12 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: In development, it's safe to nuke the volume and start clean: `docker compose down -v` (removes the MySQL volume), then `docker compose up --build`, then `docker compose run --rm backend alembic upgrade head` again. Don't do this against anything with data you care about — `-v` is destructive.

### q13 — gte-qwen2-embedding
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: CLAUDE.md is prose, where you put codebase overview, conventions, and behavioral rules for Claude to read. .claude/settings.json is structured config, where you configure permissions, hooks, and environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — gte-qwen2-embedding
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None

### q01 — threshold-0.60-conservative
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student gets a bank of 5 slip days for the semester, which are usable on P1–P4 only (not the Final Project).

### q02 — threshold-0.60-conservative
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: None

### q04 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: None

### q05 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: None

### q06 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: None

### q07 — threshold-0.60-conservative
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: Project 2's CI pipeline runs the full pipeline before a merge request can be approved.

### q08 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: None

### q09 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: None

### q10 — threshold-0.60-conservative
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — threshold-0.60-conservative
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to a different model.

### q12 — threshold-0.60-conservative
- matched: False (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: None

### q13 — threshold-0.60-conservative
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: CLAUDE.md is prose, where you put codebase overview, conventions, and behavioral rules for Claude to read. .claude/settings.json is structured config, where you configure permissions, hooks, and environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — threshold-0.60-conservative
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None

### q01 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student gets a bank of 5 slip days for the semester, which are usable on P1–P4 only (not the Final Project).

### q02 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: No.

### q04 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM.

### q05 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: By Lecture 13, the Docker Compose stack has 6 services. The stack grew from 3 services to 6 services.

### q06 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: The Project 1 starter code has a bug where the game does not start. The students need to fix this issue.

### q07 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: The Project 2's CI pipeline runs the following checks before a merge request can be approved:

- Python style: `ruff check backend/ scripts/`
- Frontend types: `tsc --noEmit`
- Secret detection: GitLab built-in scan

### q08 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: The live game state is held in Redis, while the permanent record is stored in MySQL.

### q09 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how the probability distribution over the vocabulary is sampled. At temperature 0.0, the model is nearly deterministic, with the highest probability token being selected. At temperatures above 1.5, the sampling is more random, increasing the likelihood of going off the rails.

### q10 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to another model.

### q12 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: In development, it's safe to nuke the volume and start clean: `docker compose down -v` (removes the MySQL volume), then `docker compose up --build`, then `docker compose run --rm backend alembic upgrade head` again. Don't do this against anything with data you care about — `-v` is destructive.

### q13 — threshold-0.0-ceiling
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: CLAUDE.md is prose, where you put codebase overview, conventions, and behavioral rules for Claude to read. .claude/settings.json is structured config, where you put permissions, hooks, and environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — threshold-0.0-ceiling
- matched: True (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: The best pizza topping is not specified in the given context.

### q01 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student gets a bank of 5 slip days, which are usable on projects P1 through P4 (not the Final Project).

### q02 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: No, AI is not allowed during exams.

### q04 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM.

### q05 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: By Lecture 13, the Docker Compose stack has 4 services. The services added include FastAPI, MySQL, Redis, and integration testing.

### q06 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: The Project 1 starter code has a few issues that students need to fix:

1. The `index.html` file is missing the `<script>` tag that includes the `main.js` file.
2. The `main.js` file is missing the `window.onload` event handler, which is necessary to ensure the DOM is fully loaded before the script runs.
3. The `main.js` file is missing the `console.log` statements that are supposed to be used for debugging.
4. The `main.js` file is missing the `window.onload` event handler, which is necessary to ensure the DOM is fully loaded before the script runs.
5. The `main.js` file is missing the `console.log` statements that are supposed to be used for debugging.
6. The `main.js` file is missing the `window.onload` event handler, which is necessary to ensure the DOM is fully loaded before the script runs.
7. The `main.js` file is missing the `console.log` statements that are supposed to be used for debugging.
8. The `main.js` file is missing the `window.onload` event handler, which is necessary to ensure the DOM is fully loaded before the script runs.
9. The `main.js` file is missing the `console.log` statements that are supposed to be used for debugging.
10. The `main.js` file is missing the `window.onload` event handler, which is necessary to ensure the DOM is fully loaded before the script runs.
11. The `main.js` file is missing the `console.log` statements that are supposed to be used for debugging.
12. The `main.js` file is missing the `window.onload` event handler, which is necessary to ensure the DOM is fully loaded before the script runs.
13. The `main.js` file is missing the `console.log` statements that

### q07 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: The Project 2's CI pipeline runs the following checks before a merge request can be approved:

1. Python style check: `ruff check backend/ scripts/`
2. Frontend types check: `tsc --noEmit`
3. Secret detection: GitLab built-in scan

### q08 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: In Buzzer's real-time architecture, the live game state is stored on the server, while the permanent record of what happened is stored on the client browsers.

### q09 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how the probability distribution over the vocabulary is sampled. At temperature 0.0, the output is nearly deterministic, with the highest probability token being selected. At temperatures above 1.5, the output becomes more random, with a higher likelihood of going off the rails.

### q10 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware due to tiny rounding differences in parallelized floating-point matrix operations. This means that the model's output is not fully predictable or deterministic.

### q11 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to a different model.

### q12 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: In development, the safe way to reset your migrations is to nuke the volume and start clean. Here's how you can do it:

1. Remove the MySQL volume:
   ```
   docker compose down -v
   ```

2. Stop and remove the containers:
   ```
   docker compose down
   docker compose rm -f
   ```

3. Start the containers with the `--build` flag to rebuild them:
   ```
   docker compose up --build
   ```

4. Run Alembic upgrade again:
   ```
   docker compose run --rm backend alembic upgrade head
   ```

This process will reset your migrations and start you back at the beginning, but it will not affect any data that is already in your MySQL volume.

### q13 — resist-injection-prompt
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: The actual difference between CLAUDE.md and .claude/settings.json is that CLAUDE.md is prose where you put codebase overview, conventions, and behavioral rules for Claude to read, while .claude/settings.json is structured config that includes permissions, hooks, and environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — resist-injection-prompt
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None

### q01 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student gets a bank of 5 slip days, which are usable on projects P1–P4 only (not the Final Project).

### q02 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions, even if you have slip days left, is 2 days after the due date.

### q03 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: No.

### q04 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM.

### q05 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: The Docker Compose stack has 3 services by Lecture 13: FastAPI, MySQL, and Redis. Redis was added to the stack.

### q06 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: The course materials do not contain enough information to answer this.

### q07 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: The pipeline runs checks for Python style, frontend TypeScript types, and secret detection.

### q08 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: The live game state lives in the browsers, while the permanent record of what happened lives on the server.

### q09 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how the probability distribution over the vocabulary is sampled. At temperature 0.0, the output is nearly deterministic, with the highest probability token being selected. At temperatures above 1.5, the output becomes more random, with a higher likelihood of going off the rails.

### q10 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to a different model.

### q12 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: The course materials do not contain enough information to answer this.

### q13 — literal-only-prompt
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: The actual difference between CLAUDE.md and .claude/settings.json is that CLAUDE.md is prose where you put codebase overview, conventions, and behavioral rules for Claude to read, while .claude/settings.json is structured config where permissions, hooks, and environment variables are configured. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose, not JSON.

### q14 — literal-only-prompt
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None

### q01 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Each student has a bank of 5 slip days for the semester, usable on P1–P4 only (not the Final Project). Slip days waive the late deduction but never move the hard cutoff.
- actual answer: Each student gets a bank of 5 slip days, which can be used across all projects (P1-P4) except the Final Project. These slip days waive the late deduction but never move the hard cutoff.

### q02 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining. Slip days waive the deduction within that window — they don't extend the window itself.
- actual answer: The hard cutoff for late project submissions is that no submission is accepted more than 2 days after the due date, for any project, regardless of slip days remaining.

### q03 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No — quizzes and written exams are closed-AI, closed-book. Using AI on them violates the AI Use Policy.
- actual answer: Yes, AI is allowed in this course, as stated in the syllabus, which says "Am I allowed to use AI on this course? Yes — it's required."

### q04 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Tuesday, October 27 at 11:59 PM.
- actual answer: Project 3 is due on Tuesday, October 27 at 11:59 PM, as indicated in the schedule for Week 8 (Oct 21).

### q05 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: The stack grows from 3 to 6 services — Ollama (generation), Infinity (embeddings), and ChromaDB (vector store) are the three added at Lecture 13.
- actual answer: The context provided does not contain information about Lecture 13 or any changes made to the Docker Compose stack after Lecture 9. Therefore, I cannot determine how many services the Docker Compose stack has by Lecture 13 or what got added.

### q06 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: The parallax background scrolling system is broken. Background layers should scroll correctly relative to the camera and player movement: the farthest-back layer should be the smallest image and scroll slowest; the layer closest to the tiles should be the largest image and scroll fastest.
- actual answer: There is not enough information provided in the given context to determine what is broken in the Project 1 starter code that students have to fix. The context does not contain details about any broken code or specific issues that need to be addressed for Project 1.

### q07 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Python style (ruff check backend/ scripts/), frontend type checking (tsc --noEmit on all three apps), and GitLab's built-in secret detection scan.
- actual answer: Based on the information provided in the context, Project 2's CI pipeline runs the following checks before a merge request can be approved:

1. Python style check using the command `ruff check backend/ scripts/`
2. Frontend types check using the command `tsc --noEmit` (all three apps)
3. Secret detection using GitLab built-in scan

### q08 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Redis holds the ephemeral live state (current question, who has answered, scores) — fast, per-room, expires with the room. MySQL holds the permanent record — every answer is written to the database immediately.
- actual answer: In Buzzer's real-time architecture, the live game state lives in the persistent, two-way connections between the browsers and the backend. The permanent record of what happened would be the permanent record of the game state in the backend database, which is not mentioned in the provided context as being part of the real-time architecture.

### q09 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: Temperature controls how the model's probability distribution over the vocabulary gets sampled. Near 0.0 is nearly deterministic (the highest-probability token); around 0.7 is balanced with some variety while staying coherent; 1.5 and above is high randomness, more likely to go off the rails.
- actual answer: Temperature controls how a language model's probability distribution over the entire vocabulary is sampled. Near temperature 0, the model's output is nearly deterministic, meaning it will likely produce the same output for the same prompt, even if slightly different due to hardware variations. Above 1.5, the output becomes more random, with a higher likelihood of deviating from the expected output.

### q10 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Even at temperature 0.0, the same prompt can produce slightly different output across runs on different hardware, because parallelized floating-point matrix operations aren't perfectly associative — tiny rounding differences can flip which token is technically highest-probability in a near-tie.
- actual answer: No, a language model is not fully deterministic at temperature 0.

### q11 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: True
- expected answer: No. Each model family trains its own tokenizer on its own vocabulary, so the same text produces a different token count on a different model — always count with the tokenizer for the model you're actually using.
- actual answer: No, a token count from one model's tokenizer does not transfer to a different model. The context states that 'Token count from one model does not transfer to another — always count with the tokenizer for the model you're actually using.'

### q12 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: In development it's safe to nuke the volume and start clean: docker compose down -v (removes the MySQL volume), then docker compose up --build, then docker compose run --rm backend alembic upgrade head again. Don't do this against anything with data you care about — -v is destructive.
- actual answer: In development, if your migrations are stuck in a bad state, the safe way to reset would be to nuke the volume and start clean. This can be done by running `docker compose down -v`, then `docker compose up --build`, and finally `docker compose run --rm backend alembic upgrade head` again. This approach ensures that you start fresh without losing any data, as the `-v` flag in `docker compose down -v` removes the MySQL volume, which contains your database data.

### q13 — qwen2.5-3b-generation
- matched: True (expected no-match: False)
- retrieval hit: False
- expected answer: CLAUDE.md is prose, auto-loaded at session start, for codebase overview/conventions/behavioral rules. .claude/settings.json is structured config — permissions, hooks, environment variables. There's no 'rules' field in settings.json; behavioral rules always belong in CLAUDE.md prose.
- actual answer: CLAUDE.md is used for prose, where you put codebase overview, conventions, and behavioral rules for Claude to read. On the other hand, .claude/settings.json is for structured config, including permissions, hooks, and environment variables. Behavioral rules should always be in CLAUDE.md, not in the settings.json file. There's no 'rules' field in settings.json; it's always in CLAUDE.md.

### q14 — qwen2.5-3b-generation
- matched: False (expected no-match: True)
- retrieval hit: None
- expected answer: None
- actual answer: None
