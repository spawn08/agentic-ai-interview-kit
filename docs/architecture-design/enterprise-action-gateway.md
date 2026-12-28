---
title: Enterprise action gateway
description: Control delegated actions, approvals and recovery across tenants with a refund case study.
last_verified: 2026-12-28
---

# Enterprise action gateway

[Design map](./design-map.md) · Intermediate → advanced · [Prerequisite: tool calls](../core-concepts/tools-and-function-calling.md)

**Design prompt:** A support agent can look up any order assigned to the current operator. Refunds above a tenant-specific limit require a supervisor. How do you keep that rule true when a worker restarts or permissions change?

A [model gateway](../projects/llm-gateway.md) controls which model runs. An **action gateway** controls which business changes take effect. Put every write path behind it, including scheduled jobs and specialist agents.

```mermaid
sequenceDiagram
    participant R as Agent runtime
    participant G as Action gateway
    participant P as Policy and approval service
    participant L as Payments ledger
    R->>G: Propose refund for order 42
    G->>L: Read refundable balance and version
    G->>P: Check actor, order, amount and purpose
    P-->>G: Approval required
    G-->>R: Paused with operation ID
    P->>G: Supervisor approves exact operation
    G->>P: Recheck current authority and expiry
    G->>L: Conditional refund with operation ID
    L-->>G: Receipt or version conflict
    G-->>R: Verified outcome
```

## Split policy from execution

| Boundary | Trusted input | What the model may provide |
|---|---|---|
| Identity | Authenticated user, workload identity, tenant membership | A request, never its own role or tenant |
| Resource | Order service checks membership and ownership | Candidate order reference |
| Policy | Versioned limits, current balance, separation of duties | Proposed amount in minor units and reason |
| Commit | Destination enforces precondition and deduplication | No raw payment credentials |

**Control plane:** publish versioned tool schemas, risk classes, allowed regions and policy bundles. Record who changed them. **Execution plane:** validate each proposal against the current rules. Fail closed on writes if authority cannot be established; keep independently authorized reads available.

For [MCP](../core-concepts/model-context-protocol.md) over HTTP, follow the [authorization specification](https://modelcontextprotocol.io/specification/latest/basic/authorization). Use a token intended for the MCP resource; the server needs separate downstream authorization. A delegated [A2A task](../core-concepts/agent-interop-protocols.md) conveys work, not automatic permission to move money.

## Walk one refund through a crash

1. **Propose.** For tenant North, order 42, create a durable operation `op-7` for USD 125.00 (`12500` cents). Associate it with a unique business request, not a model call ID. A regenerated proposal for that request finds the same operation.
2. **Pause.** The example limit is USD 100. Show the supervisor the destination, amount, reason and balance. Bind approval to the tenant, actor, operation, exact arguments, order version and expiry. A changed amount requires a new review.
3. **Commit.** Atomically claim the approved operation, recheck authorization and submit with key `North:op-7`. The ledger must enforce the version and balance check in the same transaction as the refund. Reject reuse of a key with different arguments.
4. **Recover.** The ledger commits, but the worker dies before recording the receipt. Mark stale in-flight work `unknown`. Query by key before resubmitting; if already committed, attach the receipt. Retry only under a still-valid destination deduplication contract and current authority. If neither lookup nor safe retry exists, route to manual reconciliation.

A local queue or lock alone cannot guarantee a single remote effect. Keep the operation record beyond the retry horizon and never treat a timeout as proof of failure.

## Acceptance tests

| Inject | Required result |
|---|---|
| Another tenant supplies order 42 | No data returned, no approval created |
| Supervisor loses permission before execution | Re-evaluate and pause or deny; no write |
| Two workers resume the same approval | One financial posting and one canonical receipt |
| Ledger becomes unavailable after submission | Visible pending state, no success message |

Track **duplicate postings**, oldest unresolved operation and approval wait by tenant. Log decision IDs, policy versions and receipt references rather than raw customer records. Assign an owner to clear unresolved operations. The [NIST Generative AI Profile](https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence) provides a wider risk-management framework, not a certification of this design.

**Next:** [What changes when the only interface is a screen?](./computer-use-agent.md)
