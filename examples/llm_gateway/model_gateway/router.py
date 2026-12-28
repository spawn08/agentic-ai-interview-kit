from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from typing import Any, Optional

import httpx
import redis.asyncio as redis
import tiktoken
from opentelemetry import trace
from opentelemetry.trace import StatusCode

from .accounting import CostTracker
from .breaker import CircuitBreakerRegistry
from .cache import CachePolicy, SemanticCache
from .contracts import GatewayResponse
from .limiter import RedisTokenBucketLimiter
from .routes import MODEL, MODEL_FAST, ProviderConfig, ProviderRegistry


def estimate_tokens(text: str, model: str = MODEL) -> int:
    """Estimate the number of tokens in a text string.

    Uses tiktoken for OpenAI models; falls back to a word-count heuristic
    for non-OpenAI models.
    """
    try:
        encoding = tiktoken.encoding_for_model(model)
        return len(encoding.encode(text))
    except (KeyError, Exception):
        # Fallback: rough estimate of ~0.75 tokens per word
        return max(1, int(len(text.split()) * 1.33))


class LLMGateway:
    """The main gateway class. Every agent in the system calls this instead of
    calling LLM providers directly.

    This is the single most important infrastructure component in a production
    agentic system. It gives you: cost control, provider independence,
    observability, and resilience -- without any agent needing to know about it.
    """

    def __init__(
        self,
        redis_client: redis.Redis,
        registry: ProviderRegistry | None = None,
    ) -> None:
        self._redis = redis_client
        self._registry = registry or ProviderRegistry()
        self._rate_limiter = RedisTokenBucketLimiter(redis_client)
        self._cache = SemanticCache(redis_client)
        self._circuit_breakers = CircuitBreakerRegistry()
        self._cost_tracker = CostTracker(redis_client)
        self._tracer = trace.get_tracer("llm-gateway")
        self._http_client = httpx.AsyncClient(timeout=60.0)

    async def close(self) -> None:
        """Clean up resources."""
        await self._http_client.aclose()

    async def generate(
        self,
        prompt: str,
        model: str = MODEL_FAST,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        session_id: str | None = None,
        user_id: str | None = None,
        cache_policy: str | CachePolicy = CachePolicy.AUTO,
        hedge: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> GatewayResponse:
        """Route an LLM request through the full gateway pipeline.

        Pipeline:
        1. Check semantic cache (if policy allows)
        2. Resolve providers for the model
        3. For each provider: rate limit -> circuit breaker -> send request
        4. On failure: failover to next provider
        5. On success: cache response, track cost, return

        If hedge=True, send to the top two providers concurrently and return
        the first response. The other request is cancelled.
        """
        request_id = uuid.uuid4().hex[:12]
        start_time = time.time()

        if isinstance(cache_policy, str):
            cache_policy = CachePolicy(cache_policy)

        with self._tracer.start_as_current_span("llm_gateway.generate") as span:
            span.set_attribute("llm.model", model)
            span.set_attribute("llm.request_id", request_id)
            span.set_attribute("llm.temperature", temperature)
            span.set_attribute("llm.max_tokens", max_tokens)
            span.set_attribute("llm.hedge", hedge)

            # --- Step 1: Check cache ---
            should_check_cache = cache_policy == CachePolicy.FORCE or (
                cache_policy == CachePolicy.AUTO and temperature == 0.0
            )

            scope = json.dumps([model, user_id, session_id, temperature, max_tokens])
            cache_scope = hashlib.sha256(scope.encode()).hexdigest()
            if should_check_cache:
                cached = await self._cache.get(prompt, cache_scope)
                if cached:
                    latency_ms = (time.time() - start_time) * 1000
                    span.set_attribute("llm.cache_hit", True)
                    span.set_attribute("llm.latency_ms", latency_ms)
                    return GatewayResponse(
                        request_id=request_id,
                        model=model,
                        provider="cache",
                        content=cached.response,
                        input_tokens=cached.token_usage.get("input", 0),
                        output_tokens=cached.token_usage.get("output", 0),
                        total_tokens=cached.token_usage.get("total", 0),
                        cost_usd=0.0,
                        latency_ms=latency_ms,
                        cache_hit=True,
                    )

            # --- Step 2: Resolve providers ---
            providers = self._registry.resolve(model)
            estimated_tokens = estimate_tokens(prompt, model)

            # --- Step 3: Hedge or sequential failover ---
            if hedge and len(providers) >= 2:
                response = await self._hedged_request(
                    request_id,
                    prompt,
                    model,
                    temperature,
                    max_tokens,
                    providers[:2],
                    estimated_tokens,
                    span,
                )
            else:
                response = await self._sequential_request(
                    request_id,
                    prompt,
                    model,
                    temperature,
                    max_tokens,
                    providers,
                    estimated_tokens,
                    span,
                )

            if response is None:
                latency_ms = (time.time() - start_time) * 1000
                span.set_status(StatusCode.ERROR, "All providers failed")
                return GatewayResponse(
                    request_id=request_id,
                    model=model,
                    provider="none",
                    content="Error: all providers failed for this request.",
                    latency_ms=latency_ms,
                    metadata={"error": "all_providers_failed"},
                )

            # --- Step 4: Post-processing ---
            response.latency_ms = (time.time() - start_time) * 1000
            response.request_id = request_id

            # Cache the response
            if should_check_cache and response.content:
                await self._cache.put(
                    prompt,
                    cache_scope,
                    response.content,
                    {
                        "input": response.input_tokens,
                        "output": response.output_tokens,
                        "total": response.total_tokens,
                    },
                )

            # Track cost
            await self._cost_tracker.record(
                provider=response.provider,
                model=model,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                cost_usd=response.cost_usd,
                session_id=session_id,
                user_id=user_id,
            )

            # Set final span attributes
            span.set_attribute("llm.provider", response.provider)
            span.set_attribute("llm.input_tokens", response.input_tokens)
            span.set_attribute("llm.output_tokens", response.output_tokens)
            span.set_attribute("llm.cost_usd", response.cost_usd)
            span.set_attribute("llm.cache_hit", response.cache_hit)
            span.set_attribute("llm.latency_ms", response.latency_ms)

            return response

    async def _sequential_request(
        self,
        request_id: str,
        prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
        providers: list[ProviderConfig],
        estimated_tokens: int,
        parent_span: trace.Span,
    ) -> Optional[GatewayResponse]:
        """Try providers sequentially until one succeeds."""
        last_error: Optional[str] = None

        for provider in providers:
            cb = self._circuit_breakers.get(provider.name)

            # Check circuit breaker
            if not cb.allow_request():
                parent_span.add_event(
                    f"circuit_open:{provider.name}",
                    {"circuit_state": cb.state.value},
                )
                continue

            # Check rate limiter
            rl_result = await self._rate_limiter.check(
                provider.name,
                estimated_tokens,
                request_id,
            )
            if not rl_result.allowed:
                parent_span.add_event(
                    f"rate_limited:{provider.name}",
                    {
                        "limiter_type": rl_result.limiter_type,
                        "retry_after": rl_result.retry_after_seconds,
                    },
                )
                continue

            # Send request
            try:
                response = await self._send_to_provider(
                    provider,
                    prompt,
                    model,
                    temperature,
                    max_tokens,
                )
                cb.record_success()
                response.circuit_state = cb.state.value
                return response
            except Exception as exc:
                cb.record_failure()
                last_error = str(exc)
                parent_span.add_event(
                    f"provider_error:{provider.name}",
                    {"error": last_error},
                )
                continue

        return None

    async def _hedged_request(
        self,
        request_id: str,
        prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
        providers: list[ProviderConfig],
        estimated_tokens: int,
        parent_span: trace.Span,
    ) -> Optional[GatewayResponse]:
        """Send to two providers concurrently, return the first response.

        Request hedging trades cost for latency. The caller pays for two LLM
        calls but gets the response in min(latency_A, latency_B) instead of
        latency_A (with failover adding latency_B on failure).

        This is appropriate for latency-critical paths like real-time chat
        where the user is waiting. It is NOT appropriate for batch processing
        where cost matters more than latency.
        """
        # Filter to providers that pass rate limit and circuit breaker checks
        eligible: list[ProviderConfig] = []
        for provider in providers:
            cb = self._circuit_breakers.get(provider.name)
            if not cb.allow_request():
                continue
            rl_result = await self._rate_limiter.check(
                provider.name,
                estimated_tokens,
                f"{request_id}:hedge",
            )
            if rl_result.allowed:
                eligible.append(provider)

        if not eligible:
            return await self._sequential_request(
                request_id,
                prompt,
                model,
                temperature,
                max_tokens,
                providers,
                estimated_tokens,
                parent_span,
            )

        if len(eligible) == 1:
            # Only one eligible -- just send normally
            try:
                response = await self._send_to_provider(
                    eligible[0],
                    prompt,
                    model,
                    temperature,
                    max_tokens,
                )
                self._circuit_breakers.get(eligible[0].name).record_success()
                return response
            except Exception:
                self._circuit_breakers.get(eligible[0].name).record_failure()
                return None

        # Send to both providers concurrently
        parent_span.add_event("hedged_request", {"providers": [p.name for p in eligible[:2]]})

        tasks = [
            asyncio.create_task(
                self._send_to_provider(p, prompt, model, temperature, max_tokens),
                name=f"hedge:{p.name}",
            )
            for p in eligible[:2]
        ]

        done, pending = await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Cancel the slower request
        for task in pending:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

        # Get the first completed result
        for task in done:
            try:
                response = task.result()
                provider_name = task.get_name().split(":")[1]
                self._circuit_breakers.get(provider_name).record_success()
                response.hedged = True
                parent_span.add_event("hedge_winner", {"provider": provider_name})
                return response
            except Exception:
                provider_name = task.get_name().split(":")[1]
                self._circuit_breakers.get(provider_name).record_failure()

        return None

    async def _send_to_provider(
        self,
        provider: ProviderConfig,
        prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> GatewayResponse:
        """Send a request to a specific LLM provider and parse the response.

        Handles the differences between OpenAI-style and Anthropic-style APIs.
        """
        with self._tracer.start_as_current_span(f"llm_gateway.provider.{provider.name}") as span:
            span.set_attribute("provider.name", provider.name)

            if provider.name == "anthropic":
                return await self._send_anthropic(
                    provider,
                    prompt,
                    model,
                    temperature,
                    max_tokens,
                )
            else:
                return await self._send_openai_compatible(
                    provider,
                    prompt,
                    model,
                    temperature,
                    max_tokens,
                )

    async def _send_openai_compatible(
        self,
        provider: ProviderConfig,
        prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> GatewayResponse:
        """Send a request to an OpenAI-compatible API (OpenAI, Azure)."""
        if provider.name == "azure_openai":
            url = (
                f"{provider.base_url}/openai/deployments/{model}"
                f"/chat/completions?api-version=2024-02-01"
            )
        else:
            url = f"{provider.base_url}/chat/completions"

        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        response = await self._http_client.post(
            url,
            headers=provider.auth_headers(),
            json=payload,
            timeout=provider.timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", input_tokens + output_tokens)

        cost = (
            input_tokens * provider.price_in_per_1m + output_tokens * provider.price_out_per_1m
        ) / 1_000_000

        return GatewayResponse(
            request_id="",
            model=model,
            provider=provider.name,
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_usd=round(cost, 6),
        )

    async def _send_anthropic(
        self,
        provider: ProviderConfig,
        prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> GatewayResponse:
        """Send a request to the Anthropic API."""
        url = f"{provider.base_url}/messages"

        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        # Anthropic does not support temperature=0 for all models;
        # only include if non-zero
        if temperature > 0:
            payload["temperature"] = temperature

        headers = provider.auth_headers()
        headers["anthropic-version"] = "2023-06-01"

        response = await self._http_client.post(
            url,
            headers=headers,
            json=payload,
            timeout=provider.timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()

        # Anthropic response format differs from OpenAI
        content_blocks = data.get("content", [])
        content = "".join(
            block.get("text", "") for block in content_blocks if block.get("type") == "text"
        )
        usage = data.get("usage", {})
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        total_tokens = input_tokens + output_tokens

        cost = (
            input_tokens * provider.price_in_per_1m + output_tokens * provider.price_out_per_1m
        ) / 1_000_000

        return GatewayResponse(
            request_id="",
            model=model,
            provider=provider.name,
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_usd=round(cost, 6),
        )
