"""
Token counting with the one reference tokenizer (docs/design-rag.md, D.5).

Chunk sizes are counted in MiniLM's tokens in every profile, so profiles that
differ only in embedding model cut identical chunks. The tokenizer is pinned
to the same Hugging Face revision as the `infinity-minilm` service, and cached
under HF_HOME (the `hf_cache` volume).
"""

from __future__ import annotations

from functools import lru_cache

from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

REFERENCE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# Keep in sync with `--revision` of infinity-minilm in both Compose files.
REFERENCE_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
# [CLS] and [SEP], added around every input MiniLM embeds
SPECIAL_TOKENS = 2


@lru_cache(maxsize=1)
def _reference_tokenizer() -> Tokenizer:
    path = hf_hub_download(
        REFERENCE_MODEL, "tokenizer.json", revision=REFERENCE_REVISION
    )
    tokenizer = Tokenizer.from_file(path)
    # tokenizer.json pads and truncates every input to 128 tokens, which
    # would make every count 128. Counting needs neither.
    tokenizer.no_padding()
    tokenizer.no_truncation()
    return tokenizer


@lru_cache(maxsize=65536)
def count_tokens(text: str) -> int:
    """Tokens in `text` without special tokens.

    BERT WordPiece splits on whitespace before anything else, so the count for
    a run of words is the sum of the counts of its words; chunking relies on
    that to count each word once.
    """
    return len(_reference_tokenizer().encode(text, add_special_tokens=False).ids)
