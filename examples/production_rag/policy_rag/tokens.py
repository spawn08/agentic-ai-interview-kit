from __future__ import annotations

import tiktoken


def count_tokens(text: str) -> int:
    """Return the number of tokens in a string."""
    return len(tiktoken.get_encoding("o200k_base").encode(text))
