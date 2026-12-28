---
sidebar_position: 5
title: "Project: LLM Gateway & Model Router"
description: "Build the foundational infrastructure layer between agents and LLM providers — with semantic caching, circuit breaking, request hedging, and cost controls"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import offlineCheck from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/check_gateway.py';
import source0 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/llm_gateway.py';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/routes.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/limiter.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/cache.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/breaker.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/contracts.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/accounting.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/telemetry.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/api.py';
import source9 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/client_demo.py';
import source10 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/llm_gateway/model_gateway/router.py';

# Project: LLM Gateway & Model Router

Start a local chat endpoint and trace a request through routing, cache lookup and spend accounting. See [cost-aware routing](../architecture-design/design-principles.md#cost-aware-model-routing) and [failure recovery](../architecture-design/error-handling-and-recovery.md) for provider selection and retry policy.

## Runtime architecture

```mermaid
flowchart TD
  A[client_demo.py] --> B
  subgraph Service[One Uvicorn worker]
    B[api.py - chat endpoint] --> R[router.py - generate]
    R --> C[cache.py]
    C -->|hit| B
    C -->|miss| P[routes.py - provider order]
    P --> L[limiter.py and breaker.py]
    L -->|open| F[Try next eligible provider]
    F --> L
    L -->|all failed| X[router.py - error metadata]
    U[accounting.py - record spend] -->|budget exceeded| Y[api.py - HTTP 429]
  end
  C --> S[(Redis)]
  L --> S
  L -->|admitted| M[Provider API]
  M -->|winner| U
  U --> S
```

`contracts.py` defines the internal response. `api.py` records metrics via `telemetry.py`; the all-failed path can still return an HTTP success envelope. A post-call budget rejection is not admission control. See [security observability](../cybersecurity/enterprise-security-observability.md).

## Design for a shared spend limit

**Demo today.** `chat_completions` flattens roles and forwards the caller's `user` value. `LLMGateway` can return a cache hit before routing. On a miss it can race two providers, cache the winning response and then call `CostTracker.record`. A budget exception at that point cannot prevent the purchase. A hash of client-supplied identity and settings is not proof of tenant membership.

**Target contract.** Suppose two business units share a provider account but each has a hard daily allocation and one may use only regional endpoints. Authenticate the workload before lookup, resolve the tenant and eligible routes server-side, and reject requests with no compliant route. Failover must respect the same restriction. Preserve ordered roles, tool definitions and parameters. For public FAQs start with exact matches on that canonical request plus tenant, authorization scope, policy revision and resolved model version. Bypass caching for personal or tool-bearing conversations. Similarity can confuse “can refund” with “cannot refund”; require labeled false-hit tests before enabling approximate reuse. Protect Redis like a response store and log attempt IDs and usage, not messages or provider credentials.

### Account for attempts, not just responses

Prefer sequential failover within one deadline. Enable hedging only for a measured tail-latency problem, and only if both attempts fit. For example, assume a verified upper bound of 2 cents per attempt including input and capped output. With 100 cents remaining, 40 simultaneous two-way races could cost 160 cents. An atomic ledger can admit at most 25 such races, or all 40 as single attempts for 80 cents. A token bucket protects provider throughput; it cannot make that allocation decision.

Reserve against the tenant and billing day before dispatch using a unique request and attempt ID. Price each route at its own pinned rates; reject unknown rates or unbounded output. Settle actual usage once and release unused funds. Keep a timed-out or cancelled attempt reserved until reconciled: losing the race does not prove zero spend. If the ledger is unavailable, stop new paid attempts. A single SDK wrapper is simpler for one trusted caller; shared admission becomes necessary when independent replicas can all spend the same balance.

### Test the next deployment boundary

1. Capture the response shape at `model_gateway/api.py` before changing the client contract. Test a cache hit and an exhausted provider list separately.
2. Before enabling regional failover, use fake providers to verify a denied region receives no traffic when the primary breaker opens. Repeat identical messages under two principals and verify isolated cache entries.
3. A reservation ledger would extend `accounting.py`. Shadow it against recorded attempts, race two workers for one remaining reservation and replay settlement. Expect one debit. Test a dropped response after provider acceptance separately from a connection failure.

**Release and incident ownership.** Gateway on-call canaries with hedging off, then compares p95 latency, paid attempts per miss and unresolved reservations with hedging on. Disable races if extra spend buys no latency improvement. Finance engineering reconciles by provider request ID and owns rate updates; unexplained debits block expansion. Security owns route allowlists and can invalidate a cache namespace independently of a code rollback.

## Build path

From the repository root, activate a fresh Python 3.11 virtual environment. Stay in the example directory for the remaining commands. The launcher imports the package below; there is nothing to concatenate.

```bash
cd examples/llm_gateway
python -m pip install -r requirements.txt
python check_gateway.py
```

**Offline check.** Load the API schema with fixture rates and advance a fake clock through breaker recovery. No credentials or running services are needed for this check.

<CodeBlock language="python" title="check_gateway.py">{offlineCheck}</CodeBlock>

<CodeBlock language="python" title="llm_gateway.py">{source0}</CodeBlock>

Create a `.env` file (you own this file; the gateway reads it through `load_dotenv()`):

```bash
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com
REDIS_URL=redis://localhost:6379/0

# Model IDs: one env var per routing role (see docs/_shared/models.md for current examples)
AGENT_MODEL=<standard-tier model id>
AGENT_MODEL_FAST=<fast-tier model id>
AGENT_MODEL_REASONING=<reasoning-tier model id>
AGENT_MODEL_ALT=<second-provider standard-tier model id>
AGENT_MODEL_ALT_FAST=<second-provider fast-tier model id>
AGENT_EMBEDDING_MODEL=<embedding model id>

# Prices: USD per 1M tokens, loaded from a file you maintain from each vendor's pricing page
GATEWAY_PRICING_FILE=./pricing.json
```

`pricing.json` maps provider name to its rates. The gateway exits with a clear message if a provider has no entry or any rate is not a finite, non-negative number -- there are deliberately **no default prices** and no zero fallback. The placeholders below are **not valid numbers**: replace each with the numeric USD-per-1M-token rate from the vendor's pricing page, or the gateway will refuse to start:

```json
{
  "openai": {"in_per_1m": "<from vendor pricing page>", "out_per_1m": "<from vendor pricing page>"},
  "anthropic": {"in_per_1m": "<from vendor pricing page>", "out_per_1m": "<from vendor pricing page>"},
  "azure_openai": {"in_per_1m": "<from vendor pricing page>", "out_per_1m": "<from vendor pricing page>"}
}
```

---

## Implementation

### Step 1: Configuration & Provider Registry

<CodeBlock language="python" title="model_gateway/routes.py">{source1}</CodeBlock>

---

### Step 2: Token Bucket Rate Limiter (Redis-Backed)

<CodeBlock language="python" title="model_gateway/limiter.py">{source2}</CodeBlock>

---

### Step 3: Semantic Cache

<CodeBlock language="python" title="model_gateway/cache.py">{source3}</CodeBlock>

---

### Step 4: Circuit Breaker per Provider

<CodeBlock language="python" title="model_gateway/breaker.py">{source4}</CodeBlock>

---

### Step 5: Request Router with Failover and Hedging

<CodeBlock language="python" title="model_gateway/contracts.py">{source5}</CodeBlock>

<CodeBlock language="python" title="model_gateway/router.py">{source10}</CodeBlock>

---

### Step 6: Cost Tracker

<CodeBlock language="python" title="model_gateway/accounting.py">{source6}</CodeBlock>

---

### Step 7: OpenTelemetry Instrumentation

<CodeBlock language="python" title="model_gateway/telemetry.py">{source7}</CodeBlock>

---

### Step 8: FastAPI Server

<CodeBlock language="python" title="model_gateway/api.py">{source8}</CodeBlock>

## How to Run

Check `AGENT_MODEL`, `AGENT_MODEL_FAST`, `AGENT_MODEL_REASONING`, `AGENT_MODEL_ALT`, `AGENT_MODEL_ALT_FAST` and all three pricing entries in `GATEWAY_PRICING_FILE`. Supply `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and `AZURE_OPENAI_API_KEY` for the routes you exercise. `AGENT_EMBEDDING_MODEL` is optional for this cache.

The server reads `.env` itself. If you also want these variables in Bash, source only a trusted, shell-compatible file you wrote yourself, with all placeholders replaced:

```bash
set -a
source .env
set +a
```

Use a fresh Redis database and a single worker:

```bash
docker run --rm -d --name gateway-redis -p 127.0.0.1:6379:6379 redis:7-alpine
uvicorn llm_gateway:app --host 127.0.0.1 --port 8000
```

In another terminal, `curl -i http://127.0.0.1:8000/v1/health` should return 200 and `redis: connected`. Run the included client with `python client_demo.py` twice (the first request can incur charges).

<CodeBlock language="python" title="client_demo.py">{source9}</CodeBlock>

**Acceptance:** expect a provider response with `Cache hit: False`, then `Provider: cache`, `Cache hit: True` and zero incremental cost. Inspect `/v1/stats`. Stop Redis and expect health 503; restore Redis before retrying. Health does not validate provider keys.

**Limits:** loopback demo only. It flattens chat roles, lacks authentication and uses hashed text features, not semantic embeddings. Similar prompts can produce incorrect hits. Do not share this cache across trust boundaries. Breakers are per worker; spend checks occur after dispatch and cannot enforce a hard cap.

For a cost check, let `C = 100000 * (500 * p_in + 300 * p_out) / 1000000` USD/day at one provider's rates. Assuming 30,000 hits and 10,000 additional fully billed hedge calls of equal size, daily model spend is `0.8 * C`. Subtract actual daily infrastructure cost from `0.2 * C` for net savings. Reconcile against provider bills: the winning response alone cannot price discarded attempts.
