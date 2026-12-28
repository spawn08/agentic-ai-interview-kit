---
sidebar_position: 2
title: "Agent Orchestration at Scale"
description: "Patterns for dispatching, routing, and scaling agentic workloads in production"
last_verified: 2026-10-12
---

# Agent Orchestration at Scale

A worker sends refund R8. The payment service commits, the response times out, and the worker dies before acknowledging its message. The next worker sees an unfinished step. **What evidence lets it continue without paying twice?** Queue delivery, workflow progress and the external effect are three different facts.

## High-Level Architecture

```text
Client -> admission API -> workflow store + outbox (one transaction)
                              |                    |
Status API <------------------+                    v
                              |             relay -> ready queues
                              |                          |
                              +<-- guarded commits <-- workers -> model / tool gateway
                              ^                          |
                              +--- reconciler <--- provider receipts
```

Use synchronous execution for short, bounded reads when restarting is cheap. For long jobs, return `202 Accepted` with a run ID and an authorized status URL **after** durable admission. Streaming progress is optional: sequence events so a reconnect can resume, and do not treat a disconnected client as cancellation.

### Queue-Based Dispatching

1. Authenticate, check quotas and insert a run plus its first outbox event in one transaction. A unique `(tenant, client_request_id)` maps retries to the same run. Compare normalized request terms and reject conflicting reuse. Recheck access before returning the prior result.
2. A relay publishes committed events, marking them sent after broker confirmation. A crash between those actions can publish twice. Send references and expected versions, not credentials or full conversations.
3. Claim a ready step with a conditional update. Increment a monotonically increasing lease epoch, set an expiry using store time and heartbeat during long work. Ignore completed deliveries. If another owner is active, ensure a durable sweeper will requeue expired claims.
4. Commit the step result, usage record and next outbox event together. Acknowledge delivery only after durable handoff. If the worker crashes after commit, the old message cannot advance the step again.

An illustrative completion guard, inside the transaction in step 4:

```sql
UPDATE steps
SET state = 'completed', result_ref = :receipt, version = version + 1
WHERE run_id = :run AND step_id = :step AND state = 'running'
  AND version = :expected AND lease_epoch = :epoch
  AND lease_until > CURRENT_TIMESTAMP;
```

Require exactly one affected row before scheduling successors. Otherwise roll back and reload. Use a short transaction and the database's appropriate current-time function. A stale worker cannot overwrite the new owner's checkpoint, but this guard **cannot stop a remote payment**. Preserve late receipts for reconciliation by operation ID.

## Durable execution and replay

Persist the accepted plan, model response reference, tool arguments, policy decision, remaining budgets and workflow version at step boundaries. A retry of an unrecorded model call may cost money and produce a different proposal. Select one winner with a guarded commit **before** scheduling dependent writes. Do not ask the model to reconstruct completed work from a summary.

```text
ready -> running -> waiting_for_approval -> ready_to_send
ready_to_send -> dispatching -> confirmed | rejected | unknown
unknown -> reconciling -> confirmed | proven_not_sent | manual_review
```

- **Wait without a worker.** Persist a timer and expected approval reference. Consume an authenticated decision once, bound to the exact action and expiry. Race timeout, rejection and approval through one conditional transition. Recheck current policy and resource version before sending.
- **Record intent first.** Create a durable action row with a unique tenant-scoped operation ID, canonical payload digest and reserved amount. Commit `dispatching` before the network call. On recovery, an abandoned dispatch is ambiguous even if the process might have died before sending.
- **Separate cancellation from reversal.** Stop scheduling new work, invalidate pending approvals and signal active workers. Reconcile in-flight effects before releasing holds. A confirmed payment remains a fact; any permitted compensation is a new authorized operation that can itself fail.

### Crash recovery for R8

| Evidence after restart | Next transition |
|---|---|
| Intent exists, dispatch never claimed | Claim once, check cancellation and authorization, then dispatch |
| Provider confirms R8 for the expected amount | Store receipt, settle the reservation once and advance; do not resend |
| Provider says pending or lookup is eventually consistent | Keep `unknown`, back off and query again; a missing row may lag the write |
| Provider guarantees deduplication for the same key and payload | If still authorized and within the guaranteed retention window, a same-key retry may be safe |
| No reliable lookup or deduplication, or key expired | Hold for reconciliation by an operator; never replay the queue blindly |

Only treat a write as unsent when there is definitive evidence and no old sender can still submit it. Set a reconciliation deadline and alert on unresolved age. A dead-letter queue isolates failed deliveries; it does not establish business failure. Redrive through the same state checks.

### Workflow engines

A database state machine and outbox can suffice for a short sequence. Durable workflow engines earn their operational cost when many runs wait on signals, timers or fan-in. In a history-replay engine, keep network I/O and nondeterministic model calls in activities. Use workflow-provided clocks and timers, and replay recorded results. Activities may run more than once. Version changed control flow or drain old runs on compatible workers; test a saved history before deployment.

For parallel reads, persist branch IDs and a join rule. For example, await both the order and payment records, but allow optional recommendations to time out. Deduplicate completions by branch and schedule the join once. Never interpret a missing required record as permission to proceed.

## Dispatch strategy and horizontal scaling

| Choice | Useful when | Failure to plan for |
|---|---|---|
| Pull with bounded prefetch | Workers vary in speed and tasks vary in length | Excess prefetch hides backlog; renew leases or use the broker's acknowledgement model |
| Push to a selected worker | Model locality or specialized hardware matters | Stale capacity reports; require acceptance and reassignment on expiry |
| Separate interactive and batch queues | Deadlines differ | Strict priority can starve batch; reserve capacity or use weighted fair scheduling |

Route by required tool access, region and capability before load. Enforce per-tenant concurrency and shared provider limits across replicas. Work stealing is safe only across compatible queues. Scale on oldest ready age, arrival and completion rates, active slots and downstream headroom. Pending approvals do not require more workers.

**Capacity example.** At 6 steps/s and 4 seconds mean active time, steady-state demand averages 24 occupied slots. With 8 slots per worker and a target of 75% occupancy, start with 4 workers and load-test bursts. At 2,000 metered tokens per step, demand is 720,000 tokens/minute. A shared 600,000-token/minute allowance supports only 5 steps/s at that mix, before retries. Adding workers cannot close the gap.

## Backpressure and the budget-aware agent loop

Bound queue size and age. Defer batch admission or reject excess requests with retry guidance before accepting work that cannot meet its deadline. Reserve capacity for reconciliation so a traffic spike cannot strand uncertain writes.

```text
Before each attempt:
  stop on cancellation, expired deadline, step cap or repeated lack of progress
  reserve bounded call cost and quota atomically across parallel branches
  set timeout from remaining time; enforce output and tool limits
After each attempt:
  persist outcome and settle measured usage; retain holds for unknown charges
  retry only transient, safe operations within the remaining retry budget
```

Give one layer ownership of retries. Respect provider retry hints, add jitter and use durable timers rather than sleeping in a worker. Track progress by newly resolved facts or state changes, not text equality. Reserve final-response capacity up front or use a deterministic status message; an exhausted budget cannot fund an unconditional synthesis call.

## Interview Preparation

**How would you prove recovery works?** Inject crashes before publish, after the provider commits and after the local checkpoint but before acknowledgement. Deliver duplicate approval events and let a stale worker finish late. Check the provider ledger, workflow transitions and reservations, not just the final reply. Turn each failure into a case in the [evaluation platform](./agent-evaluation-platform.md).
