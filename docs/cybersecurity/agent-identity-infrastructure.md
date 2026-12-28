---
title: Agent identity infrastructure
description: Separate users, deployed workloads and delegated jobs, then revoke authority while a workflow is asleep.
last_verified: 2026-12-28
---

# Agent identity infrastructure

A customer asks support to request a return. A reviewer approves it on Monday. On Tuesday the worker restarts, and the customer no longer has access to the account. **Which identity should the order service trust?** It needs both the worker's current identity and a current grant for the customer. Monday's approval is evidence of a decision, not a credential.

## Follow one request across the trust boundaries

```mermaid
flowchart TD
  U[Customer session] -->|authenticated subject| B[Support backend]
  W[Return worker] -->|workload proof| I[Workload identity issuer]
  I -->|short lived identity| W
  B -->|job reference and approval digest| Q[Durable queue]
  Q --> W
  W -->|job and worker identity| G[Delegation broker]
  G --> P{Current entitlement and approval?}
  P -->|yes| T[Order service grant]
  P -->|no or unknown| H[Hold job for review]
  T --> R[Order service checks grant and object]
  R --> A[Decision and receipt log]
  H --> A
```

The model can propose a return. It cannot select a tenant, mint a grant or attest that a review occurred. Keep those operations outside prompts and chat history.

| Principal or record | Authority | Lifetime and owner |
|---|---|---|
| Customer subject | Identity provider binds a stable subject to a session. Membership comes from the account service. | Session ends on logout; account access can end sooner. |
| Workload | Platform issuer attests the deployed service, environment and service account. | Rotate automatically; separate staging and production trust domains. |
| Delegated job | Broker records tenant, initiating subject, permitted worker, operation, exact resource and expiry. | Bound to one job; never inherit the worker's broader permissions. |
| Approval | Review service binds reviewer, policy version and normalized arguments to a decision. | Changed amount, destination or order requires a new review. |
| Execution receipt | Order backend records operation ID and result. | Survives process and token expiry; controls reconciliation. |

## Choose the infrastructure

A small service can authenticate at its gateway and make one direct, scoped backend call. Introduce a broker when multiple services need different audiences or jobs outlive sessions. Use the platform's managed workload identity or an attested workload system such as SPIFFE/SPIRE. Where supported, OAuth token exchange can issue an audience-specific grant. Token exchange alone does not decide which user may act on which order.

1. **Enroll.** Bind the workload to a deployment identity in infrastructure policy. Reject shared developer credentials. Publish issuer metadata through a trusted configuration path; monitor renewal failures and overlapping key rotations.
2. **Delegate.** Persist an opaque job reference, not a bearer token, in Temporal history. On pickup authenticate the worker and load the grant server-side. Intersect current user rights, worker permissions, job scope and approved arguments. Missing evidence means hold.
3. **Enforce.** The backend validates issuer, audience, expiry, actor and tenant using its standard identity middleware. It authorizes the specific order immediately before the write. A valid grant for order lookup cannot authorize a return. Bind retries to the original operation ID and payload.
4. **Retire.** Disable new issuance on offboarding. For sensitive writes, recheck the current revocation epoch at commit; waiting for short-lived credentials to expire leaves a window. If the decision service is unavailable, keep the intent pending and do not report success.

## Exercise: restart after revocation

In [customer support](../projects/customer-support-agent.md), `support/graph.py` selects a thread, not a security principal. In [Temporal](../projects/multi-agent-orchestration.md), `research_flow/workflow.py` accepts a reviewer string. Neither demo authenticates a production reviewer. Sketch a review service in front of the signal and a separate authorization check in the activity that performs the effect. Keep live policy reads out of deterministic workflow replay.

| Synthetic timeline | Expected result | Evidence to request |
|---|---|---|
| Approve at revision 7, revoke at 8, resume at 9 | No backend write; review required | Job ID, revision 9 denial and no dispatch event |
| Issuer unavailable during renewal | No fallback to a shared key | Held-job count, oldest wait and renewal alert |
| Receipt saved, worker dies before acknowledgement | Return the existing receipt after authorization; no second return | Same operation ID and one backend effect |

**Interview follow-up:** Who may cancel pending work? Give the incident operator a separate, audited cancellation permission, not permission to execute the original request. For evidence design, continue to [security observability](./enterprise-security-observability.md).
