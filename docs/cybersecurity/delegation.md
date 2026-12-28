---
title: Secure tools and background agents
description: Separate identity, delegated authority and business approval across an MCP tool, A2A reviewer and scheduled worker.
last_verified: 2026-12-28
---

# Secure tools and background agents

**Prompt:** A support assistant drafts a replacement shipment. A remote reviewer checks the address and a warehouse worker may dispatch it hours later. Can the worker rely on the conversation, the reviewer's approval or the original user's permissions?

**Answer:** None is sufficient alone. The worker must be allowed to call the destination, the request must be valid under the current business policy and the approved details must match the shipment. A reviewer can verify an address without having authority to dispatch a parcel.

## Separate four decisions

| Decision | Authority | Example |
|---|---|---|
| Who started this request? | Identity service | Verified operator assigned to North |
| What may this workload do? | Service policy | Address reviewer can validate, not ship |
| What did a human approve? | Approval service | One replacement, order 42, address revision 3, expires 14:00 |
| What actually happened? | Warehouse | Dispatch receipt or unresolved intent |

A role such as `support` narrows the starting set. Attributes such as region, order ownership, case assignment and current shift narrow it further. Approval cannot expand the workload's permitted actions. Store a reference to the decision and retrieve current authority when a queued job wakes.

## Walk the boundaries

1. **Tool boundary:** The host exposes a narrow order lookup rather than unrestricted record access. Validate the object and operation in the service. A tool name and schema describe a capability; they do not grant it.
2. **Remote reviewer:** Select an approved peer for this data class. Send only the address fields required for validation. Bind its response to the order and address revision. Reject a stale review even if the task status says completed.
3. **Worker boundary:** Persist the validated intent, decision reference, deadline and stable operation ID. Do not persist the initiating user's active login as workflow state. Re-evaluate current policy on wake.
4. **Destination:** Confirm the expected revision and current permission at the commit boundary. If the resource can change between an application check and a write, use a conditional write or an atomic destination policy check. A preflight read alone leaves a race.

See the [MCP authorization specification](https://modelcontextprotocol.io/specification/latest/basic/authorization) and [A2A specification](https://a2a-protocol.org/latest/specification/). Transport authorization, task state and business approval solve different problems. Neither protocol implements your company's shipment policy.

## Production change review

A connector update introduces a new destination and now returns a full customer profile instead of a delivery region. The API is backward compatible. Should rollout be automatic?

**No.** Compare the reviewed tool manifest, field set, destination, permissions and retention terms with the proposed release. Pin the reviewed version for new runs, test it on synthetic records and obtain a data-owner decision for the new fields. If the old connector becomes unsafe, suspend affected runs rather than silently keeping them pinned. An emergency stop must cover workers and retries as well as the UI.

## Interview drill: decide before revealing the answer

| Time | Event | Question |
|---|---|---|
| 13:50 | Revision 3 approved | What is bound to the approval? |
| 13:55 | Customer changes address to revision 4 | Is the approval portable? |
| 13:58 | Worker wakes with revision 3 | Is a valid expiry sufficient? |
| 14:01 | The queue redelivers the job | Can a retry extend approval? |

<details>
<summary>Review the decision and the harder timeout case</summary>

Bind tenant, order, action, quantity, address revision, approving principal and expiry. Revision 4 requires review again. Reject revision 3 at 13:58 because the destination has changed. At 14:01 the original approval is also expired. Neither attempt should submit a new shipment.

Change one fact: the warehouse already accepted a shipment at 13:54 but the receipt was lost. A later denial cannot establish that no shipment exists. Reconcile the original operation through an authorized read, retain an unknown state if the outcome cannot be established and require separate authority for a cancellation. Measure the age of unresolved operations, not just the count of denied retries.

</details>

**Practice:** Compare [persistent agents](../architecture-design/persistent-agents.md), the [action gateway](../architecture-design/enterprise-action-gateway.md) and [Temporal orchestration](../projects/multi-agent-orchestration.md). Mark where permission is checked again after a wait. If the demo lacks a destination policy service, record it as a production gap.
