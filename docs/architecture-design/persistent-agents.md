---
title: Persistent and always-on agents
description: Design a repository watcher that survives restarts, waits for approval and reconciles uncertain writes.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Persistent and always-on agents

**Interview prompt:** Watch 10,000 repositories for failing builds. Prepare a fix, wait up to two days for review and open one draft PR for the approved patch. The developer may close the editor. A worker may disappear after the PR is created but before it saves the response.

Separate three decisions before drawing boxes:

| Requirement | What lasts | Counterexample |
|---|---|---|
| Persistent agent | Identity, scoped preferences and work state across sessions | A personal assistant can remember a preference yet never wake itself. |
| Durable execution | One run's progress across crashes or long waits | A one-off migration can resume without retaining any personal memory. |
| Always-on agent | A subscription or schedule that can start work without a user turn | A fresh, stateless classifier can handle each incoming alert. |

For this design, keep a subscription and durable runs. Do not retain chat history by default. A standing instruction to watch a repo is **not** standing permission to publish code.

## Wake on evidence, not on a model timer

<DesignFlow title="Build failure to reviewed draft" stages={[
  ['Event router', 'Verify the source, map the installation to a tenant and persist the event before acknowledging.', 'Inbox record'],
  ['Run owner', 'Claim a lease, check the current branch head and test a patch in isolation. Park the run for review.', 'Checkpoint and patch digest'],
  ['Publisher', 'Recheck authority and revision, then reconcile or create the draft.', 'Remote PR identifier'],
]} failure="The worker dies after the destination accepts the draft." recovery="Read the pending intent. Find the draft by its stable operation identity and store its receipt. If the destination cannot disambiguate the result, stop for review." />

Use webhooks for latency and a periodic reconciliation scan for missed deliveries. Advance the scan cursor only after durably recording the page. Feed both paths through the same logic:

1. **Deduplicate delivery** by tenant, source and event ID. In one transaction insert the inbox row and a dispatch outbox row. A dispatcher may publish twice; enforce one active investigation per tenant, repo, revision and failing check. Distinct events can describe the same failure.
2. **Filter without inference.** Ignore bot-generated branches, coalesce repeated failures, and check the current head rather than trusting arrival order. Preserve cancellation and review events even when coalescing build notifications.
3. **Schedule fairly.** Limit active runs per tenant. Give approval and cancellation messages a separate queue so one noisy repo cannot starve the control path. A pause switch blocks new work; a revocation also blocks pending writes.

**Sizing exercise (hypothetical):** Polling 10,000 repos every minute costs 14.4 million checks/day. At 20,000 events/day with 5% surviving filters, only 1,000 investigations/day need a model. At 90 worker-seconds each, mean occupancy is about 1.04 workers. A sustained 12× peak needs 12.5 worker equivalents, or 18 slots at 70% utilization, before retries. Measure oldest eligible event age; do not count two-day approval waits as occupied slots.

## Recover a run without replaying the world

| Durable record | Write boundary | Recovery rule |
|---|---|---|
| Subscription | Owner changes scope or schedule | Check current grants on every wake. Disable on uninstall. |
| Run | Each committed step | Save version, next step, model/tool versions, evidence references and remaining budget. Reject stale writes by run version and lease epoch. |
| Review | Before parking | Bind reviewer, repo, base revision, patch digest and expiry. Persist the timer and the wait before notifying. |
| Effect ledger | Before and after external I/O | Persist intent with a stable key, then receipt. Never key by worker attempt. |

A waiting run releases its worker. Store early replies in the inbox. On wake, atomically consume the reply and transition from `waiting` only if the review is still valid. Timeout and approval compete for the same transition. A changed base invalidates the patch and requires new tests and approval.

A checkpoint records **what was decided**. Reconstruct a short working context from the goal, last verified result, open issues and immutable artifact references. Persist completed model outputs instead of sampling them again during replay. If a new runtime cannot read the checkpoint, route to a compatible worker or explicitly migrate the state. Expire artifacts by policy; missing evidence requires revalidation, not a confident summary.

### Crash drill: the write is ambiguous

Suppose run 42 records `open-draft:repo7:base8:patch9`, sends the request and loses its lease. Worker B can fence worker A out of local state with a higher epoch. That cannot recall an HTTP request already in flight.

- **Receipt found:** verify the destination, revision and digest, attach the receipt and finish without a second create.
- **No receipt, destination enforces an idempotency key:** retry the same intent within the destination's retention window and only while authorized.
- **No reliable lookup or deduplication:** mark the effect unknown. An empty, eventually consistent list is not proof of failure. Escalate rather than promise exactly-once delivery.
- **Canceled after dispatch:** stop new work but still reconcile. Closing an existing PR is a separate authorized action.

## What would block release?

Replay duplicate and out-of-order webhooks, kill workers on both sides of dispatch, race expiry against approval and uninstall the integration during review. Require zero unauthorized or duplicate drafts in these tests. Report missed failures against the scan, false wakes per repo-day, p95 wake-to-start, unresolved intents by age and cost per accepted fix. Compare against plain CI notifications before enabling autonomous triage.

**Implementation references:** [Temporal message passing](https://docs.temporal.io/encyclopedia/workflow-message-passing) distinguishes read-only queries, asynchronous signals and updates with results. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) describes thread checkpoints. Neither replaces the destination receipt. Continue with the [code assistant](./code-assistant.md), [action gateway](./enterprise-action-gateway.md) or [event-driven project](../projects/event-driven-agent.md).
