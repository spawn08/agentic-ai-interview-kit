from __future__ import annotations

import hashlib
import os
import time
from enum import Enum
from typing import Any, Optional

import numpy as np
import redis.asyncio as redis
from pydantic import BaseModel, Field


def get_embedding_model() -> str:
    """Return the embedding model ID, read lazily (only the semantic cache upgrade needs it)."""
    try:
        return os.environ["AGENT_EMBEDDING_MODEL"]
    except KeyError:
        raise SystemExit(
            "AGENT_EMBEDDING_MODEL is not set; export it before enabling embedding-based caching."
        ) from None


class CachePolicy(str, Enum):
    """Controls caching behavior for a request."""

    AUTO = "auto"  # Cache if temperature == 0
    FORCE = "force"  # Always cache the response
    BYPASS = "bypass"  # Never cache, never check cache


class CacheEntry(BaseModel):
    """A cached LLM response with its prompt embedding."""

    prompt_hash: str
    embedding: list[float]
    model: str
    response: str
    token_usage: dict[str, int] = Field(default_factory=dict)
    created_at: float = 0.0
    ttl_seconds: int = 3600


class SemanticCache:
    """Cache LLM responses by semantic similarity of prompts.

    Why semantic, not exact match: "What's the return policy?" and
    "Tell me about returns" should hit the same cache entry.

    Why 0.95 threshold: at 0.90, "What's the return policy for electronics?"
    matches "What's the return policy for clothing?" -- semantically similar
    but factually different answers. 0.95 is tight enough to avoid this.

    Implementation uses a simple in-Redis approach: store embeddings as JSON
    arrays in Redis hashes, and compute cosine similarity in Python. For
    production at scale (>100K cached entries), replace with a vector database
    like Redis Stack with vector search, Pinecone, or Qdrant.
    """

    CACHE_PREFIX = "semcache"
    INDEX_KEY = f"{CACHE_PREFIX}:index"

    def __init__(
        self,
        redis_client: redis.Redis,
        similarity_threshold: float = 0.95,
        default_ttl: int = 3600,
        max_entries: int = 10_000,
    ) -> None:
        self._redis = redis_client
        self._threshold = similarity_threshold
        self._default_ttl = default_ttl
        self._max_entries = max_entries

    @staticmethod
    def _compute_embedding(text: str) -> list[float]:
        """Compute a lightweight embedding for cache lookup.

        In production, use a dedicated embedding model. Its ID is read lazily from
        AGENT_EMBEDDING_MODEL by get_embedding_model(), so the gateway starts
        without that variable unless you opt into the embedding upgrade.
        For the gateway cache, we use a fast hash-based embedding that captures
        token-level n-gram features. This avoids an additional API call per request
        while still providing reasonable semantic matching.

        For higher quality semantic matching, replace this with:
            response = await openai_client.embeddings.create(
                model=get_embedding_model(), input=text
            )
            return response.data[0].embedding
        """
        # Normalize text: lowercase, strip extra whitespace
        normalized = " ".join(text.lower().split())
        tokens = normalized.split()

        # Build character trigram and word bigram feature set
        features: set[str] = set()
        for token in tokens:
            for i in range(len(token) - 2):
                features.add(token[i : i + 3])
        for i in range(len(tokens) - 1):
            features.add(f"{tokens[i]}_{tokens[i + 1]}")

        # Hash features into a fixed-dimension vector (256-d)
        dim = 256
        vec = np.zeros(dim, dtype=np.float64)
        for feat in features:
            h = int(hashlib.md5(feat.encode()).hexdigest(), 16)
            idx = h % dim
            sign = 1.0 if (h // dim) % 2 == 0 else -1.0
            vec[idx] += sign

        # L2 normalize
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm

        return vec.tolist()

    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        """Compute cosine similarity between two vectors."""
        a_arr = np.array(a)
        b_arr = np.array(b)
        dot = np.dot(a_arr, b_arr)
        norm_a = np.linalg.norm(a_arr)
        norm_b = np.linalg.norm(b_arr)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(dot / (norm_a * norm_b))

    async def get(self, prompt: str, model: str) -> Optional[CacheEntry]:
        """Look up a semantically similar cached response.

        Returns the best matching CacheEntry if similarity >= threshold,
        or None if no match is found.
        """
        query_embedding = self._compute_embedding(prompt)

        # Get all cache entry keys for this model
        pattern = f"{self.CACHE_PREFIX}:entry:{model}:*"
        best_match: Optional[CacheEntry] = None
        best_similarity = 0.0

        async for key in self._redis.scan_iter(match=pattern, count=100):
            raw = await self._redis.get(key)
            if not raw:
                continue
            entry = CacheEntry.model_validate_json(raw)

            similarity = self._cosine_similarity(query_embedding, entry.embedding)
            if similarity >= self._threshold and similarity > best_similarity:
                best_similarity = similarity
                best_match = entry

        return best_match

    async def put(
        self,
        prompt: str,
        model: str,
        response: str,
        token_usage: dict[str, int],
        ttl: int | None = None,
    ) -> str:
        """Store a response in the cache. Returns the cache key."""
        embedding = self._compute_embedding(prompt)
        prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()[:16]
        cache_ttl = ttl or self._default_ttl

        entry = CacheEntry(
            prompt_hash=prompt_hash,
            embedding=embedding,
            model=model,
            response=response,
            token_usage=token_usage,
            created_at=time.time(),
            ttl_seconds=cache_ttl,
        )

        key = f"{self.CACHE_PREFIX}:entry:{model}:{prompt_hash}"
        await self._redis.set(
            key,
            entry.model_dump_json(),
            ex=cache_ttl,
        )

        # Track total entries for eviction
        await self._redis.zadd(
            self.INDEX_KEY,
            {key: time.time()},
        )

        # Evict oldest entries if over max
        total = await self._redis.zcard(self.INDEX_KEY)
        if total > self._max_entries:
            evict_count = total - self._max_entries
            oldest_keys = await self._redis.zrange(self.INDEX_KEY, 0, evict_count - 1)
            if oldest_keys:
                pipe = self._redis.pipeline()
                for old_key in oldest_keys:
                    pipe.delete(old_key)
                pipe.zrem(self.INDEX_KEY, *oldest_keys)
                await pipe.execute()

        return key

    async def invalidate(self, model: str, prompt_hash: str) -> bool:
        """Remove a specific cache entry."""
        key = f"{self.CACHE_PREFIX}:entry:{model}:{prompt_hash}"
        deleted = await self._redis.delete(key)
        await self._redis.zrem(self.INDEX_KEY, key)
        return deleted > 0

    async def stats(self) -> dict[str, Any]:
        """Return cache statistics."""
        total = await self._redis.zcard(self.INDEX_KEY)
        return {
            "total_entries": total,
            "max_entries": self._max_entries,
            "similarity_threshold": self._threshold,
            "default_ttl": self._default_ttl,
        }
