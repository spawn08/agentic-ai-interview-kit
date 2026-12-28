---
title: Data governance for agents
description: Turn purpose, lineage and retention requirements into enforceable decisions across prompts, tools and evaluation datasets.
last_verified: 2026-12-28
---

# Data governance for agents

A finance analyst may view an order dashboard. Does that also permit sending sample rows to a model, keeping the prompt in traces, or adding the conversation to an evaluation set? Treat each as a separate processing decision. The [data pipeline project](../projects/data-pipeline-agent.md) shows why: `schema.py` samples values **before** `queries.py` validates generated SQL. A read-only connection does not control where those samples go.

## Inventory the copies, not just the source

```mermaid
flowchart TD
  S[Orders database] --> V[Approved aggregate view]
  V --> C[Catalog with classification and owner]
  C --> P{Purpose and destination allowed?}
  P -->|no| B[Local template or hold]
  P -->|yes| M[Minimized model request]
  M --> A[Analyst answer]
  A --> E{Separate reuse approval?}
  E -->|yes| D[Versioned evaluation set]
  E -->|no| X[Exclude from training and evaluation]
  V -.-> L[Lineage register]
  M -.-> L
  D -.-> L
```

| Artifact | Default handling for this exercise | Decision owner |
|---|---|---|
| Raw orders, email, delivery notes | Restricted; stay in the source region. No schema samples to external services. | Commerce data owner |
| Status counts | Internal; release only approved dimensions, scopes and sufficiently large groups. | Analytics steward |
| Prompt and generated SQL | Inherit input restrictions; avoid raw tracing and unreviewed exports. | Application owner |
| Evaluation fixtures | Synthetic by default. Real examples need a separate purpose, review and expiry. | Evaluation lead |
| Audit receipts | Keep decision metadata separate from content; limit investigative access. | Security operations |

## Enforce a data contract

For each dataset revision publish an owner, permitted purposes, allowed fields, destination regions, processor list, retention schedule and policy revision. Missing labels block export. A new column is unavailable until reviewed. When combining sources, intersect purposes and allowed destinations, apply the most restrictive classification and use the earliest applicable expiry unless an authorized exception governs the copy.

**Worked decision.** The analyst asks for order counts by status. The reporting view returns four groups totaling 1,000. A local template can return that result without model egress. If narrative generation is justified, send only approved aggregates to an approved endpoint. For an illustrative minimum group size of ten, a group of four cannot be published. Hiding only that cell but publishing the total and the other groups reveals it by subtraction. Coarsen the grouping or withhold related totals; review repeated queries for disclosure risk. A threshold alone is not a privacy guarantee.

At the [gateway](../projects/llm-gateway.md), bind the decision to the resolved provider and region. Repeat it on failover. If only the primary is approved, an outage means local output or deferral. Record the policy revision, input snapshot, transformation, output ID and processor receipt. Do not put raw values in lineage tags.

## Rehearse withdrawal and legal hold

Suppose an analyst's authorization ends at noon. Losing access and deleting data are different operations. Deny new reads immediately, then use lineage to decide which existing copies need removal.

1. Identify affected source versions, prompt references, caches, reports and [evaluation datasets](../projects/agent-evaluation-framework.md). Suspend affected exports and downstream releases. A missing edge is an unresolved investigation, not proof of absence.
2. Apply the approved schedule per artifact. Segregate any record under a documented legal hold, restrict its readers and block ordinary reuse. Record the responsible reviewer and next review date. Do not promise deletion of a held copy.
3. Collect deletion confirmations, including from processors. Rebuild derived indexes from permitted versions. Publish a new evaluation dataset version rather than silently changing the baseline under the same ID.
4. Verify with a synthetic marker: it must disappear from search, prompts, exports and restored backups. Reconcile expected and confirmed copies; assign unresolved locations to owners with deadlines.

**Interview test:** A new provider offers lower cost but no evidence of regional processing or retention terms. Keep it outside the eligible route set until procurement and the data owner approve those terms. Show the reviewer the denied route event using [security observability](./enterprise-security-observability.md), not a screenshot of the final answer.
