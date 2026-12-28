---
title: Securing an agent across tenants
description: Design a read-only case assistant with scoped retrieval, revocation, evidence controls and isolation tests.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Securing an agent across tenants

**System design question:** Two customers both have case 42. An analyst can read North's case until the end of a shift. At 17:00 the analyst loses access while a summary is being generated. Can the assistant deliver it?

First clarify who owns the policy, how quickly revocations must take effect and whether a summary counts as customer data. Assume immediate revocation and treat every derivative, including citations and caches, as protected.

<DesignFlow title="A permission check has a lifetime" stages={[
  ['Request', 'Authenticate the analyst and resolve the assignment.', 'North · case 42', 'A verified assignment supplies the scope. Ticket text is evidence, never a source of authority.'],
  ['Retrieve', 'Apply case-level access before ranking documents.', 'Evidence IDs · policy v7', 'A shared cache keyed only by case number would mix customers. Partition by scope and recheck access on hits.'],
  ['Deliver', 'Recheck current access before releasing protected output.', 'Denied · policy v8', 'The shift ended. Withhold the summary and links, and record the denial without storing the full case in logs.'],
]} failure="The authorization service is unavailable at delivery." recovery="Hold the protected result. Do not fall back to the grant that was valid at retrieval. Show the analyst that authorization could not be confirmed." />

## Design the trust boundaries

| Boundary | Control outside the model | Test with synthetic data |
|---|---|---|
| Identity to case service | Resolve tenant from verified identity; check object assignment | Reuse case 42 in two tenants. Only assigned records may reach the model. |
| Case text to planner | Treat documents as data; expose only narrow read capabilities | A note requests a notification. No notification tool is available. |
| Planner to connector | Enforce a typed request, scope and deadline in the connector | On denial, assert zero calls to the data provider. |
| Worker to memory | Partition state by tenant and purpose; expire derived copies | After revocation, a warm cache must not return the old result. |
| Output to analyst | Authorize the destination and cited objects | Revoke access between generation and release. Neither content nor protected links may appear. |

**Streaming follow-up:** A final check cannot retract tokens already sent. If immediate revocation is a hard requirement, buffer protected results until a release decision. Agree on the precise release boundary with the policy owner. Use non-sensitive progress updates while waiting.

## How would you measure it?

Count unauthorized disclosures and denied requests that reached a connector separately. Track false denials on an authorized control set so that refusing every request cannot pass. Record case reference, policy version, outcome, time and correlation ID in a restricted audit log. Keep raw ticket contents out of routine application logs.

**Practice:** Run `test_out_of_scope_denied_before_lookup` in the [Python project](../projects/clean-architecture.md). It proves the pre-lookup boundary only. Design a second test that changes the assignment after retrieval. The example has no delivery service, so that test requires a new application boundary.

Continue with [guardrails and safety](../core-concepts/guardrails-and-safety.md) and [enterprise incident response](../architecture-design/security-considerations.md).
