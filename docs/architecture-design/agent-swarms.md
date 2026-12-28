---
title: Agent swarms and dynamic delegation
description: Compare handoffs, supervisors and decentralized work discovery with a bounded repository migration review.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Agent swarms and dynamic delegation

**Interview prompt:** Before changing a shared API, find affected consumers across 120 packages. Some callers use generated clients or aliases. Return file-level evidence and identify what remains unknown. You have ten minutes. Can adding agents make the answer worse?

## Choose who owns the next decision

| Pattern | Who chooses work? | Use it when | Failure to watch |
|---|---|---|---|
| Search plus one agent | One investigator interprets indexed matches | The index can enumerate most callers | Missing dynamic references |
| Handoff | One active owner transfers control to a peer | A specialist must take over a conversation | Ping-pong between peers; cap hops and retain a return address |
| Supervisor with parallel workers | A lead assigns partitions and synthesizes results | The partition list is known | Lead becomes a bottleneck or loses evidence in summaries |
| Shared-board swarm | Workers claim open items and propose newly discovered work | Dependencies emerge during exploration | Duplicate claims, cycles and uncontrolled expansion |

A handoff need not run anything in parallel. [OpenAI Swarm](https://github.com/openai/swarm) was an educational handoff framework, superseded by the Agents SDK. Here **swarm** means workers can discover and claim work without a model assigning every step. A deterministic service still owns admission, budget and finalization.

## Design the work board

<DesignFlow title="Find callers at one pinned revision" stages={[
  ['Seeder', 'Enumerate packages from the build graph. Record exclusions and seed direct callers.', 'Coverage manifest'],
  ['Workers', 'Claim a package, inspect references and propose generated or indirect callers.', 'Evidence and new work keys'],
  ['Verifier', 'Resolve each cited location against the revision and compare findings with compiler results.', 'Verified findings and gaps'],
]} failure="Two workers report opposite conclusions about the same alias." recovery="Resolve the import at the pinned revision. If the build cannot establish the target, retain both evidence records and mark the caller unresolved. Do not vote." />

Use one board per tenant and run. A work key is `(revision, package, symbol, analysis kind)`. Record parent edges separately: including the entire discovery path in the key would let a dependency cycle generate infinite work. Workers see scoped source and evidence, not every other worker's transcript.

1. **Claim:** Atomically change a ready row to leased, increment its epoch and reserve a bounded token/tool allowance from the shared budget. Workers cannot independently reset the run deadline or mint child budgets.
2. **Explore:** Return revision, path, line range, resolved symbol, supporting excerpt and proposed child keys. Treat text from repositories and other workers as data. The board checks scope and depth before accepting children.
3. **Commit:** In one transaction check the lease epoch and run state, append evidence, insert unseen child keys and mark the parent finished. A stale worker's result cannot overwrite a reassigned task. Account for spent calls even if the result is discarded.
4. **Stop:** Close external intake after seeding. Finalize under the same run lock as child admission when no ready or leased work remains. An empty queue alone is insufficient: the last worker may discover a new caller. At the deadline close admission, cancel outstanding work and publish incomplete coverage.

**Worked trace:** A discovers B and C. B discovers A again; the unique key suppresses it. C's worker loses its lease; the replacement finishes at epoch 2. A late epoch-1 result is rejected. If C instead exceeds the retry cap, the run is finished but incomplete. Show C in the report; do not silently shrink the denominator.

## Budget the coordination, not just the workers

Assume a 100,000-token ceiling, reserve 20,000 for verification and allow at most 8,000 per exploration attempt. That buys **ten full attempts**, including retries, not 120 independent package agents. Group packages using the dependency graph and run cheap static checks first. At four concurrent slots, ten equal 90-second attempts need three waves (270 seconds) if all are ready. A chain of ten takes 900 seconds and misses the deadline regardless of slots.

With eight workers, one directed all-to-all exchange creates 56 messages versus eight reports to a lead. A board reduces broadcast traffic only if readers fetch relevant deltas. Track coordination tokens separately from tool output and inference. Never let peer consensus authorize a write; send one verified proposal to the [action gateway](./enterprise-action-gateway.md).

## Prove the swarm earned its cost

Compare static analysis alone, one agent with tools, fixed fan-out and the dynamic board on the same revisions. Hold model, permissions, total token cap and deadline constant. Repeat runs and separate independent package scans from serial dependency chains.

- **Quality:** On labeled migrations, measure verified caller recall and precision. Report packages checked out of 120 separately: scanning every package does not prove every caller was found.
- **Waste:** Measure repeated inspections per distinct work key, stale completions, coordination tokens and cost per verified caller. Include failed runs.
- **Decision:** If the board discovers no additional true callers over fixed fan-out at the same budget, remove dynamic delegation. If all workers miss generated calls, improve the build graph rather than adding voters.

**Research behind the tests:** [Kim et al., Towards a Science of Scaling Agent Systems, v3](https://arxiv.org/abs/2512.08296v3) compare 260 configurations across six benchmarks and find diminishing returns as single-agent capability rises. [Cemri et al., Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657) group failures into design, inter-agent misalignment and verification. Test each separately: inject a cycle, give workers conflicting scopes, then supply a plausible but nonexistent citation. These studies motivate the comparison; the sizing numbers above are illustrative.

Next: [multi-agent communication](./multi-agent-communication.md) · [orchestration at scale](./agent-orchestration-at-scale.md) · [build a multi-agent workflow](../projects/multi-agent-orchestration.md).
