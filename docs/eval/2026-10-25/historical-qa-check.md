Supplementary historical-Q&A check (our rule, design D.4).
Official harness source-URL scores are unchanged.
Enclosing double-quote delimiters are removed from expected thread titles.

| Run | Question | Title-based result |
|---|---|---|
| baseline | q12 | hit |
| baseline | q13 | hit |
| type-tailored-chunking | q12 | hit |
| type-tailored-chunking | q13 | hit |
| gte-qwen2-embedding | q12 | hit |
| gte-qwen2-embedding | q13 | hit |
| threshold-0.60-conservative | q12 | miss |
| threshold-0.60-conservative | q13 | hit |
| threshold-0.0-ceiling | q12 | hit |
| threshold-0.0-ceiling | q13 | hit |
| resist-injection-prompt | q12 | hit |
| resist-injection-prompt | q13 | hit |
| literal-only-prompt | q12 | hit |
| literal-only-prompt | q13 | hit |
| qwen2.5-3b-generation | q12 | hit |
| qwen2.5-3b-generation | q13 | hit |
