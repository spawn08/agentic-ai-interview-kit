---
title: Project build map
description: Pick one implementation, find its design rationale and define a useful acceptance check before connecting real services.
last_verified: 2026-12-28
---

# Project build map

**Start with [customer support](./customer-support-agent.md).** Follow one request from the entry point to the policy, order lookup and response. Then replace the order source: which modules change, and which tests should still pass?

**Choose one row.** The design explains what the system must guarantee; the project shows how to assemble a smaller implementation. A working demo does not imply the production guarantees are in place.

**No API key?** Try the [Python design labs](../architecture-design/design-labs.md) first. Route an outage, replay an inventory request and trace a product recall. Each lab starts with a question and ends with a check you can run locally.

## How to review the architecture

For each project write a one-page decision record **before** running the implementation. Use the support case as a worked example:

| Decision | Support example | What would change the design? |
|---|---|---|
| What needs a model? | Classify ambiguous language; use a direct lookup for a known order. | A structured form with known fields may not need a model. |
| Who owns the truth? | The order service owns status. An agent transcript is not an order record. | A second fulfillment system requires explicit precedence or reconciliation. |
| Where is the boundary? | The use case requests a scoped order; a concrete adapter performs the read. | A new provider should change the adapter and wiring, not eligibility rules. |
| What fails independently? | On lookup timeout, offer handoff without guessing a status. | If handoff fails too, preserve a pending request instead of promising a ticket. |
| What proves the change helped? | Compare correct resolutions, unsupported claims and cost per resolved case. | Roll back on unauthorized disclosures even if average resolution improves. |

The application guides start with user outcomes; the platform guides start with shared infrastructure. Every project has a runtime diagram and source listings imported from `examples/`. Proposed production changes are separate from the local implementation. The [SOC routing lab](./clean-architecture.md) is a smaller security example.

## Application builds

| Build guide | Design decision | Check before extending it |
|---|---|---|
| [Support](./customer-support-agent.md#runtime-architecture) | [Read versus commit](../architecture-design/customer-support-agent.md) | An unknown order should not yield a fabricated shipping status. |
| [Research](./research-agent.md#runtime-architecture) | [Source independence](../architecture-design/research-agent.md) | Trace one factual claim back to an actual source, then remove the source. |
| [Code assistant](./code-assistant-agent.md#runtime-architecture) | [Edit and verify](../architecture-design/code-assistant.md) | Try a disposable repository with a known failing test. Check the file diff and test result separately. |
| [Data analysis](./data-pipeline-agent.md#runtime-architecture) | [Data pipeline boundaries](../architecture-design/data-pipeline-agent.md) | Compare a generated aggregate against a hand-computed fixture including a null value. |

## Platform builds

| Build guide | Design decision | Check before extending it |
|---|---|---|
| [Retrieval](./production-rag-engine.md#runtime-architecture) | [Data ownership](../architecture-design/data-layer-design.md) | Remove a source. Check for stale hits in both retrieval and cached responses. |
| [Model gateway](./llm-gateway.md#runtime-architecture) | [Routing and spend](../architecture-design/design-principles.md) | Provide no valid price for a route. Confirm the service does not assume zero cost. |
| [Evaluation](./agent-evaluation-framework.md#runtime-architecture) | [Release gates](../architecture-design/agent-evaluation-platform.md) | Include a fluent answer with the wrong underlying state. The outcome check should fail. |
| [Temporal orchestration](./multi-agent-orchestration.md#runtime-architecture) | [Durable execution](../architecture-design/agent-orchestration-at-scale.md) | Restart a worker while waiting for approval. Check that the workflow resumes once. |
| [Event-driven agent](./event-driven-agent.md#runtime-architecture) | [Replay and ordering](../architecture-design/workflow-orchestrator.md) | Deliver a duplicate event to a simulation. Count downstream effects, not log messages. |

These are **acceptance goals**, not assertions that every demo already passes. Record missing behavior as a gap before enabling a new capability.

## From checkout to working change

1. **Start in the checkout.** Activate a fresh environment for one project and follow its build path. Source listings are read from real files, not fragments to concatenate.
2. **Check locally.** Compile the project files, import modules in the project environment and run one deterministic fixture. Syntax checks alone cannot catch missing packages, wrong API signatures or incorrect answers.
3. **Connect deliberately.** Use synthetic records and approved test destinations. Stub writes first. Set a run deadline and cost ceiling before calling hosted models. Record library versions and sanitized outcomes.
4. **Decide what can ship.** Compare the result against [enterprise safeguards](../architecture-design/security-considerations.md). Identify who can stop the workflow and how to reconcile pending work. For design review, return to the [system design map](../architecture-design/design-map.md).
