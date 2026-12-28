---
title: Enterprise security observability
description: Correlate agent decisions, provider egress and backend effects, detect missing evidence and rehearse containment.
last_verified: 2026-12-28
---

# Enterprise security observability

A support assistant says a return succeeded. The gateway reports HTTP 200 and the worker reports a timeout. **Did anything change?** An HTTP response proves transport, a model message proves generated text, and a backend receipt proves a recorded effect. Investigators need the three records joined without collecting the customer's conversation.

## Build two telemetry paths

```mermaid
flowchart TD
  A[Agent and worker] -->|sampled spans| T[Trace collector]
  T --> D[Latency and capacity dashboards]
  P[Policy service] -->|decision| O[Durable audit intake]
  G[Model gateway] -->|attempt and egress| O
  B[Order backend] -->|effect receipt| O
  O --> V{Schema and sequence valid?}
  V -->|yes| S[Restricted append-only archive]
  V -->|no or missing| H[Coverage incident]
  S --> J[Correlation and detection]
  J --> I[Analyst case and response]
```

Performance traces may be sampled. Required security decisions and write receipts must not depend on trace sampling. Use distinct writer identities, restricted reader roles and independent retention controls. Monitor collection freshness and audit access to the archive itself. The [gateway's `telemetry.py`](../projects/llm-gateway.md) exposes operational signals; it is not this audit pipeline.

## Specify an event contract

| Join key or field | Why it exists |
|---|---|
| `event_id`, producer, sequence, event time, ingest time | Deduplicate redelivery, detect gaps and separate clock skew from transport lag. |
| `run_id`, parent run, operation ID, attempt ID | Follow delegated work across queues; retries share an operation but have distinct attempts. |
| Tenant reference, pseudonymous subject, workload, grant reference | Attribute action without placing credentials or customer names in the log. |
| Resource reference, purpose, policy revision, decision ID, reason code | Explain what was permitted and why at the time. |
| Destination, outcome, receipt reference | Distinguish an attempted export, provider acceptance and confirmed business effect. |

Derive join keys at trusted boundaries. Drop unapproved fields before export. Do not attach bearer tokens, raw prompts, retrieved passages or full tool arguments to spans. Restrict the mapping from pseudonyms to people to authorized investigators. Treat resource references as potentially sensitive too.

## Reconstruct a disputed action

| Event time | Trusted producer | Observation for operation 42 |
|---|---|---|
| 09:00:00 | Policy service | Decision D7 permits the return at policy revision 18. |
| 09:00:01 | Worker | Attempt A1 dispatched with D7. |
| 09:00:03 | Worker | A1 timed out. Effect unknown. |
| 09:00:04 | Account service | Access revoked at revision 19. |
| 09:00:05 | Backend audit feed | Receipt R8 arrives for a commit at 09:00:02. |
| 09:00:06 | Policy service | New attempt A2 denied under revision 19. |

Count **one** confirmed effect, not zero because of the timeout or two because of the attempts. Reconcile against R8 rather than resubmitting. A receipt arriving after revocation is not necessarily a post-revocation write. Verify commit ordering with the backend and policy revision; do not rely on wall clocks alone.

## Alert on contradictions and blind spots

- **Receipt without an eligible decision:** join by operation, resource and actor. After the measured late-arrival allowance, open a high-severity case. Restrict the affected route and reconcile with the backend owner. A missing event alone does not establish misconduct.
- **Repeated denials across resources:** group by tenant and workload, compare with the normal deployment baseline and separate one retried job from distinct operations. Assign to identity operations for review.
- **Audit coverage loss:** compare independent dispatch counts with distinct received attempt IDs. If 995 of 1,000 expected events arrive, coverage is 99.5% and five are unexplained. A zero denominator means no measured traffic, not perfect coverage. Send a periodic synthetic event to distinguish silence from failure.

For mandatory audited writes, persist an intent before dispatch and record the receipt transactionally at the backend. If durable recording is unavailable, hold new writes. A collector outage can be buffered only within a monitored storage and age limit. Replaying the audit stream must never replay business actions.

**Run the drill:** In the [event agent](../projects/event-driven-agent.md), compare a duplicate, a quiet metric and a processing exception. `audit.py` does not record every consumed event. Identify which counters need an independent producer, then use the [incident exercise](./incident-exercise.md) to document confirmed exposure, unknowns, containment owner and evidence required to resume.
