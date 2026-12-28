---
sidebar_position: 1
title: "Design Principles"
description: "Core engineering principles for building production-grade agentic AI systems"
last_verified: 2026-10-12
---

# Design Principles

A customer asks, "Can you refund the second item?" A model can help identify the item. The order service knows what was paid, the policy service decides eligibility, and the payment provider records the refund. **Which of those decisions needs a model?** Start there before choosing a framework or splitting the task among agents.

## Choose the smallest system that can meet the outcome

Define success in business terms: one authorized refund for the correct amount, an accurate customer message and no unrelated changes. Include a negative case: when two items match, ask for clarification and make no write. Measure both before adding autonomy.

| Decision | Start with | Move beyond it when | New failure to test |
|---|---|---|---|
| Known inputs and rules | Typed form and deterministic workflow | Free text or documents need interpretation | Plausible but wrong item ID |
| Ambiguous request | One structured extraction plus validation | The next lookup depends on what the previous one found | Unbounded search or repeated calls |
| Variable investigation | One agent with bounded read tools | Independent subtasks show a measured benefit from parallelism or need separate permissions | Conflicting evidence, multiplied spend |
| Irreversible action | Narrow service command with explicit authority | Policy requires review of the exact proposed change | Approval reused after an edit |

Keep a deterministic baseline. Compare verified completion, harmful actions, cost per success and tail latency on the same cases. A second agent may reduce elapsed time while increasing total calls and coordination failures. Separate modules need not be separate network services.

## Separate proposals from authority

Treat model output, retrieved text and tool responses as untrusted data. A schema checks shape; it cannot establish that an item belongs to the caller. A useful boundary looks like this:

```text
Model proposes:    item_ref=line_2, intent=refund
Server resolves:   tenant=T7, actor=A3, order=O9, version=12
Policy permits:    line_2, USD 2400 cents, original payment method
Reviewer approves: operation=R8, exact terms above, expiry=15:00 UTC
Executor returns:  status=pending, provider_ref=P4
```

1. **Planner:** expose only the read operations needed for this task. Validate the proposed tool name and typed arguments against a versioned contract. Reject unknown fields; never accept the tenant or credentials from a prompt.
2. **Policy and review:** derive identity from the authenticated session. Load current ownership and remaining refundable balance. Show the reviewer the resolved target, amount and destination. Bind approval to those terms, operation, actor, policy version and expiry.
3. **Executor:** reauthorize at dispatch. Atomically reserve the amount against the expected order version so concurrent requests cannot both spend the balance. If terms changed, stop and request a fresh decision. Give only this component scoped write access.
4. **Presenter:** render confirmed facts from the receipt. `pending` means accepted for processing, not refunded. If the model is unavailable, a status template still works.

## Idempotency and fault tolerance

Idempotency concerns the **effect** of repeating one logical operation. The response need not be identical. Two legitimate refunds can have equal arguments; two attempts at R8 can have different trace IDs. Neither an argument hash nor a trace ID identifies intent.

Persist the operation ID before dispatch. Enforce uniqueness within the tenant and action, and store a digest of the canonical terms. A repeat with identical terms reads the existing status; changed terms under the same ID are a conflict. A cache lookup followed by a write races other workers and cannot cover a crash after the provider commits.

| Failure | Safe response | Avoid |
|---|---|---|
| Transient read failure | Retry with jitter within the deadline; check freshness on return | Nested retries at every layer |
| Invalid proposal | Return a bounded validation error or ask the user | Guessing required fields |
| Authorization service unavailable | Hold the write; offer authorized read-only help if available | Delegating permission to a fallback model |
| Payment response lost | Reconcile R8 with the provider; show pending verification | Generating a new ID and resubmitting |

See [Agent Orchestration at Scale](./agent-orchestration-at-scale.md) for the crash windows between these steps.

## State, context and observability

Stateless workers can run a stateful workflow. Give each kind of state an owner and a recovery rule:

| State | Authority | Recovery |
|---|---|---|
| Balance and payment status | Order ledger and provider receipts | Reconcile disagreements before another write |
| Current step, approval, reservations | Versioned workflow record | Resume the last committed transition, not the last chat turn |
| Conversation and retrieved excerpts | Access-controlled sources with retention limits | Rebuild the minimum authorized context; summaries are lossy |
| Prefix cache and local buffers | Disposable acceleration | A cold start must preserve correctness |

Correlate run, step, attempt and operation IDs in traces. Record model, prompt, policy and tool versions, decision codes, queue wait, execution time, usage and receipt references. Redact before export; keep sensitive audit evidence separately with access and retention controls. Do not log credentials, unrestricted transcripts or private reasoning. Use bounded metric labels such as route and outcome, not customer IDs.

Alert on aging unresolved writes and duplicate effects as well as errors. A dashboard of successful HTTP requests can stay green while every refund remains pending.

## Cost-aware model routing

Filter by data residency, permitted providers, tool support and measured quality on the relevant task slice **before** ranking by cost. Check the remaining deadline against observed latency, including queueing. A percentile is a planning signal, not a timeout guarantee. If nothing qualifies, defer or escalate rather than silently dropping the quality floor.

This example ranks already eligible models for one call. It assumes validated nonnegative inputs, a common token count and simple per-million USD rates. In production, count the rendered messages and tool definitions with each model's tokenizer and include all billable categories from your pricing configuration.

```python
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class ModelConfig:
    name: str
    price_in_per_million: Decimal
    price_out_per_million: Decimal
    context_limit: int
    output_limit: int

def choose(eligible, input_tokens, output_cap, remaining_usd):
    offers = []
    for m in eligible:
        if output_cap > m.output_limit or input_tokens + output_cap > m.context_limit:
            continue
        cost = (input_tokens * m.price_in_per_million
                + output_cap * m.price_out_per_million) / 1_000_000
        if cost <= remaining_usd:
            offers.append((cost, m.name))
    return min(offers, default=None)
```

For 8,000 input and at most 500 output tokens, hypothetical rates of USD 2/8 per million input/output give USD 0.020. Rates of 3/4 give USD 0.026 despite cheaper output. With USD 0.021 left, only the first fits. Reserve the amount atomically before dispatch, enforce the output cap and reconcile actual usage afterward. A quote alone cannot prevent concurrent overspend.

### Prompt and KV caching

Where prefix reuse is supported, put stable instructions and tool schemas first, then request-specific evidence. Reusing attention keys and values can reduce prefill work; it does not reuse the answer or eliminate decoding. Eligibility, isolation, lifetime and billing depend on the serving system. Measure warm and cold latency, cached tokens and net spend including cache writes. Never retain stale permissions or obsolete evidence to preserve a hit. See [Context Engineering](../core-concepts/context-engineering.md).

## Interview Preparation

**What would you remove if p95 latency doubled?** Split queueing, prefill, generation and tool time first. Parallelize independent reads if tools dominate; trim redundant context if prefill dominates. Keep authorization and receipt checks. Test changes against [verified outcomes](./agent-evaluation-platform.md), including the ambiguous order and lost payment response.
