from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from .cache import CachePolicy
from .routes import MODEL_FAST


class GatewayRequest(BaseModel):
    """Incoming request to the LLM Gateway."""

    prompt: str
    model: str = MODEL_FAST
    temperature: float = 0.0
    max_tokens: int = 1024
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    cache_policy: CachePolicy = CachePolicy.AUTO
    hedge: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class GatewayResponse(BaseModel):
    """Response from the LLM Gateway."""

    request_id: str
    model: str
    provider: str
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    cache_hit: bool = False
    hedged: bool = False
    circuit_state: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
