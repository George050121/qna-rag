"""
Token counting and input truncation (docs/design-rag.md, C.7 and D.5).

Chunk sizes are counted in MiniLM's tokens in every profile, so profiles that
differ only in embedding model cut identical chunks. Separately, every input
is cut to the profile model's own limit, counted with that model's own
tokenizer, before it's sent to Infinity: what Infinity does with an over-long
input isn't known (C.7). Tokenizers are pinned to the same Hugging Face
revisions as the Infinity services, and cached under HF_HOME (`hf_cache`).
"""

from __future__ import annotations

from functools import lru_cache

import structlog
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

logger = structlog.get_logger()

REFERENCE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# Keep in sync with `--revision` of the Infinity services in both Compose files.
MODEL_REVISIONS = {
    REFERENCE_MODEL: "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
    "Alibaba-NLP/gte-Qwen2-1.5B-instruct": "a9af15a6372d7d6b25e9fb07c2ccb9e1fe645644",
}
REFERENCE_REVISION = MODEL_REVISIONS[REFERENCE_MODEL]
# Tokens a model adds around every input: [CLS] and [SEP] for MiniLM. Also
# reserved for other models, which add one or two.
SPECIAL_TOKENS = 2


@lru_cache(maxsize=4)
def _tokenizer(model: str) -> Tokenizer:
    path = hf_hub_download(model, "tokenizer.json", revision=MODEL_REVISIONS[model])
    tokenizer = Tokenizer.from_file(path)
    # MiniLM's tokenizer.json pads and truncates every input to 128 tokens,
    # which would make every count 128. Counting needs neither.
    tokenizer.no_padding()
    tokenizer.no_truncation()
    return tokenizer


def _reference_tokenizer() -> Tokenizer:
    return _tokenizer(REFERENCE_MODEL)


@lru_cache(maxsize=65536)
def count_tokens(text: str) -> int:
    """Reference-tokenizer tokens in `text`, without special tokens.

    BERT WordPiece splits on whitespace before anything else, so the count for
    a run of words is the sum of the counts of its words; chunking relies on
    that to count each word once.
    """
    return len(_reference_tokenizer().encode(text, add_special_tokens=False).ids)


def truncate_for_model(text: str, model: str, max_embed_tokens: int) -> str:
    """`text` cut to what `model` can embed, counted with its own tokenizer.

    Only the embedded text is cut; the stored, prompted and cited text stays
    whole (C.7). A model without a pinned tokenizer is left uncut.
    """
    if model not in MODEL_REVISIONS:
        return text
    limit = max_embed_tokens - SPECIAL_TOKENS
    encoding = _tokenizer(model).encode(text, add_special_tokens=False)
    if len(encoding.ids) <= limit:
        return text
    logger.warning(
        "embedding_input_truncated", model=model, tokens=len(encoding.ids), limit=limit
    )
    return text[: encoding.offsets[limit - 1][1]]
