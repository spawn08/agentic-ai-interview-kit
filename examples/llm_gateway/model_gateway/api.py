from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Optional

import redis.asyncio as redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .accounting import BudgetExceededError
from .cache import CachePolicy
from .router import LLMGateway
from .routes import MODEL_FAST, PROVIDER_CONFIGS, REDIS_URL
from .telemetry import GatewayMetrics, configure_telemetry


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and clean up gateway resources."""
    redis_client = redis.from_url(REDIS_URL, decode_responses=False)
    gateway = LLMGateway(redis_client)
    metrics = GatewayMetrics(redis_client)

    configure_telemetry(export_to_console=True)

    app.state.gateway = gateway
    app.state.metrics = metrics
    app.state.redis = redis_client

    yield

    await gateway.close()
    await redis_client.aclose()


app = FastAPI(
    title="LLM Gateway",
    description="Infrastructure layer between agents and LLM providers",
    version="1.0.0",
    lifespan=lifespan,
)


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible chat completion request."""

    model: str = MODEL_FAST
    messages: list[dict[str, str]] = Field(min_length=1)
    temperature: float = 0.0
    max_tokens: int = 1024
    user: Optional[str] = None

    # Gateway-specific extensions
    session_id: Optional[str] = None
    cache_policy: CachePolicy = CachePolicy.AUTO
    hedge: bool = False


@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest):
    """OpenAI-compatible chat completions endpoint.

    Agents can use the standard OpenAI SDK pointed at this gateway:

        from openai import OpenAI
        client = OpenAI(base_url="http://gateway:8000/v1", api_key="unused")
        response = client.chat.completions.create(
            model=MODEL_FAST,
            messages=[{"role": "user", "content": "Hello"}],
        )

    The gateway handles provider routing, caching, rate limiting, circuit
    breaking, and cost tracking transparently.
    """
    gateway: LLMGateway = app.state.gateway
    metrics: GatewayMetrics = app.state.metrics

    # Flatten messages into a single prompt (simplified; production would
    # preserve the full message array)
    if any(not {"role", "content"} <= m.keys() for m in request.messages):
        raise HTTPException(status_code=422, detail="Each message needs role and content")
    prompt = "\n".join(f"{m['role']}: {m['content']}" for m in request.messages)

    try:
        response = await gateway.generate(
            prompt=prompt,
            model=request.model,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            session_id=request.session_id,
            user_id=request.user,
            cache_policy=request.cache_policy,
            hedge=request.hedge,
        )
    except BudgetExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "budget_exceeded",
                "scope": exc.scope,
                "current_spend": exc.current,
                "budget_limit": exc.limit,
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Record metrics
    await metrics.record_request(
        provider=response.provider,
        model=request.model,
        latency_ms=response.latency_ms,
        cache_hit=response.cache_hit,
        success="error" not in response.metadata,
        hedged=response.hedged,
    )

    # Return OpenAI-compatible response format
    return {
        "id": f"chatcmpl-{response.request_id}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": response.model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": response.content,
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": response.input_tokens,
            "completion_tokens": response.output_tokens,
            "total_tokens": response.total_tokens,
        },
        # Gateway-specific metadata (non-standard but useful)
        "gateway_metadata": {
            "provider": response.provider,
            "cost_usd": response.cost_usd,
            "latency_ms": response.latency_ms,
            "cache_hit": response.cache_hit,
            "hedged": response.hedged,
            "circuit_state": response.circuit_state,
        },
    }


@app.get("/v1/health")
async def health():
    """Health check endpoint for load balancers and Kubernetes probes."""
    gateway: LLMGateway = app.state.gateway
    redis_client = app.state.redis

    # Check Redis connectivity
    try:
        await redis_client.ping()
        redis_healthy = True
    except Exception:
        redis_healthy = False

    # Check circuit breaker states
    circuit_states = gateway._circuit_breakers.all_stats()
    open_circuits = [cs for cs in circuit_states if cs["state"] == "open"]

    healthy = redis_healthy and len(open_circuits) < len(PROVIDER_CONFIGS)

    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "healthy" if healthy else "degraded",
            "redis": "connected" if redis_healthy else "disconnected",
            "providers": {cs["provider"]: cs["state"] for cs in circuit_states},
            "open_circuits": len(open_circuits),
        },
    )


@app.get("/v1/stats")
async def stats():
    """Return gateway operational statistics."""
    gateway: LLMGateway = app.state.gateway
    metrics: GatewayMetrics = app.state.metrics

    metrics_summary = await metrics.get_summary()
    cost_stats = await gateway._cost_tracker.get_stats()
    cache_stats = await gateway._cache.stats()
    circuit_stats = gateway._circuit_breakers.all_stats()

    return {
        "metrics": metrics_summary,
        "costs": cost_stats,
        "cache": cache_stats,
        "circuit_breakers": circuit_stats,
        "registered_models": gateway._registry.all_models(),
    }
