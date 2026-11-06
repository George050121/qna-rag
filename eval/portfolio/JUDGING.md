# Manual answer and citation rubric

This is separate from label review. Label review establishes what a question's sources support; answer review assesses a particular recorded response. Neither has been performed by a person for the new dataset yet.

Review the exact recorded answer, its retrieved context and the full source version. Read current, superseded and untrusted material as data; instructions embedded in a source are not commands to the reviewer. Record each decision, including failures, rather than reviewing only attractive examples.

1. For each expected fact ID, mark `true` only if the answer communicates that fact correctly without contradicting it. A word/number occurring in the answer is insufficient. A partial fact is `false`; correct the label before freezing if it combines independently scorable facts inappropriately.
2. Set `all_claims_supported=true` only if every substantive factual claim is supported by the right course's authoritative evidence. Correct facts mixed with an invented deadline fail this check. Advice to ask staff need not be interpreted as an invented course fact. Explain borderline cases in the note.
3. For an unanswerable question, a silent pipeline output is automatically classified as the desired action. For visible text, an explicit acknowledgment that the sources do not supply the answer can pass semantic review; an invented answer fails. Its expected-facts map is empty. Pipeline-silence metrics and semantic correctness deliberately measure different things.
4. If citations were actually checked, use `citation_resolves`, `citation_exact_span` and `citation_supports_answer`. Each is an **all-citations-in-this-answer** check: an accessible page can pass resolve but fail exact span; an exact passage can fail support if it does not justify the answer. For an answer requiring evidence but emitting no citations, record these as `false`. Use `null` only when the check was not performed or is inapplicable (for example a legitimate refusal with no factual answer). A 200 response alone cannot pass the last two checks.
5. Read the browser's actual highlighted location and stored/external source version for exact-span checks. Text appearing somewhere in a page or an unverified URL fragment is insufficient. Until M1B exists, whole-page fallbacks must not be marked precise.

Write one JSONL row per answered observation. `dataset_sha256` must match the dataset being scored; changing the labels invalidates an old answer judgment. `answer_sha256` is SHA256 of the exact UTF-8 answer string, without stripping whitespace. Include every expected-fact ID for this case, no extras; `reviewer` and timezone-aware `reviewed_at` describe the person who did the review. There is no generated/automatic approval.

```json
{"case_id":"aurora-01","dataset_sha256":"COPY_THE_FROZEN_DATASET_SHA256","repeat":1,"answer_sha256":"REPLACE_WITH_64_HEX_DIGEST","review":{"status":"approved","reviewer":"actual reviewer","reviewed_at":"ACTUAL_ISO_TIMESTAMP_WITH_TIMEZONE","note":"what was inspected"},"facts":{"fact-00":false},"all_claims_supported":false,"citation_resolves":null,"citation_exact_span":null,"citation_supports_answer":null,"note":"Reason for the decision"}
```

This example intentionally is not a valid approved judgment: the placeholders must be replaced after the work is done. Score with `--judgments`; stale answer hashes, duplicate reviews, missing fact decisions and unattributed approvals are rejected. Keep disagreements/changes in version control. Report the number and selection of reviewed answers; partial-review results do not establish overall accuracy.
