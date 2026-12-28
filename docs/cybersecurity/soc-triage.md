---
title: Design a SOC triage assistant
description: Prioritize defensive alerts under load, preserve incomplete evidence and evaluate a read-only AI assistant against a baseline.
last_verified: 2026-12-28
---

import ArchitectureMap from '@site/src/components/ArchitectureMap';

# Design a SOC triage assistant

**Prompt:** A managed security team receives 120 alerts per second at peak. Analysts want critical alerts first and less time reading repetitive case notes. Customers share infrastructure but must never share evidence. How do you prioritize alerts if inventory is slow? Where would an LLM help?

Change the alert below, then click the inventory adapter. All three alerts start with the same severity. Which one can safely use the standard queue?

<ArchitectureMap />

## Separate triage from explanation

1. **Intake:** Resolve the tenant from an authenticated connector. Validate the envelope. Persist an inbox record keyed by tenant, source and event ID before acknowledging. Retain revised alerts as versions, not silent duplicates.
2. **Routing:** High severity goes straight to urgent. For other alerts, query the scoped inventory. A critical asset is urgent. Only an explicitly noncritical asset paired with low severity goes to standard. Unknown or missing evidence goes to manual review. No path closes an alert.
3. **Optional assistant:** After routing, give a summarizer only the authorized evidence for that case. Require references for factual claims and flag missing evidence. If the model is down, display the original case. It has no permission to change severity or take remedial action.
4. **Analyst:** A person reviews evidence and owns disposition. Store the chosen queue, policy version and rationale independently of the generated note.

## Capacity follow-up

Assume 25% of peak traffic is high severity and bypasses inventory. The remaining 90 lookups/s at 200 ms mean latency need about **18 concurrent requests** in steady state. If latency grows to two seconds, demand reaches 180. With 30 slots and two-second responses, throughput falls to 15/s. Without a fallback the backlog grows by 75/s.

Keep an independent urgent path. Bound inventory waits and route unresolved alerts to a visible review queue. This shifts load to people: monitor the age of the oldest unreviewed alert and escalate when staffing cannot keep up. A timeout is not a clean bill of health.

## Defend a rollout

| Interviewer asks | Evidence to bring |
|---|---|
| Did the model improve triage? | Routing is deterministic. Compare analyst time and unsupported claims with and without summaries on the same labeled cases. |
| What if urgent traffic spikes? | Report urgent recall and p95 time to analyst separately from overall throughput. Test the inventory outage at peak load. |
| Can one tenant influence another? | Reuse an asset ID across tenants and verify that the other inventory entry is never used. |
| What can ship independently? | Disable summaries without stopping ingestion or routing. Replay a fixed fixture set before changing policy. |

**Build it:** [Run the Python package](../projects/clean-architecture.md) and change `billing` from critical to noncritical. Predict A17 before running. The package implements routing only, not durable ingestion, authentication, model inference or a real analyst queue. For those extensions, study [event-driven processing](../projects/event-driven-agent.md) and [evaluation gates](../architecture-design/agent-evaluation-platform.md).
