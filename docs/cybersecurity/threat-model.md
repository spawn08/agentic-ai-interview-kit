---
title: Threat model a support agent
description: Follow a ticket through identity, retrieval, model context, memory and delivery. Assign an owner and evidence to each control.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Threat model a support agent

**Prompt:** A support team wants an assistant to read orders and internal policy, draft a customer reply and remember useful preferences. A customer can attach a document. The policy team updates return windows daily. Can the assistant use both documents in the same conversation?

Start with two independent questions. **May this person read it?** determines confidentiality. **May this source define a rule?** determines integrity. A customer may be allowed to read a receipt without having authority to change the return policy. An internal note may be reliable evidence but inappropriate to quote to a customer.

<DesignFlow title="Trace ticket 42 · who can make each claim?" stages={[
  ['Case service', 'Resolve the customer and order before retrieving evidence.', 'Scoped order reference', 'The authenticated customer owns order 42. The uploaded receipt is a customer assertion, not the source of payment truth.'],
  ['Policy service', 'Resolve the version effective for the order and region.', 'Policy revision 17', 'The approved policy and order event establish eligibility. The model may explain the decision but may not replace it.'],
  ['Reply service', 'Check audience, evidence and current grants before delivery.', 'Delivery decision', 'The customer receives an eligible date and public policy citation. Internal notes stay in the analyst view.'],
]} failure="The receipt and order service disagree about the date." recovery="Keep the mismatch visible to a reviewer. Do not silently choose the date that produces the more convenient result." />

## Draw a trust boundary, not just a network diagram

On a whiteboard draw the customer, the application, the provider processing the prompt and the order system in separate boxes. Label each arrow with the minimum data that must cross it. The model provider is a separate processor even when the agent has no write tools.

| Asset and failure | Owner and enforcement point | Evidence to retain |
|---|---|---|
| Private order fields reach an unrelated customer | Case service checks tenant and object assignment before retrieval | Assignment version, decision, scoped reference |
| A user document is treated as an instruction | Orchestrator separates untrusted evidence from available actions; policy service computes eligibility | Source type, approved policy revision, decision code |
| A summary reveals internal notes | Reply service constructs an audience-specific view; customer-facing generation sees only approved fields | Field-set version and release decision |
| Old preferences outlive consent | Memory owner enforces purpose, expiry and deletion across stores | Source, expiry, purge acknowledgement per derived store |
| A scheduled retry acts after access ends | Worker checks grants at execution; destination validates the precise action | Current permission decision and destination receipt |

**Why a classifier alone is insufficient:** detecting suspicious text can help prioritize review, but a correct permission decision cannot depend on a probabilistic label. If the model is wrong, the data service must still deny an unrelated read. If a low-risk ticket is misclassified, preserve a path for a human to finish it.

## Worked design review: retrieval and memory

1. **At ingestion**, attach a source owner, tenant, classification, version and retention rule to each chunk. Hold records with incomplete ownership metadata outside the searchable set.
2. **At retrieval**, restrict candidates to authorized objects before ranking. An unrestricted top five followed by filtering can return zero useful passages even when five authorized ones exist. Never send unauthorized candidates to an external reranker.
3. **At generation**, pass only the evidence needed to explain this decision. Keep case IDs, citations and policy versions separate from free text. A summary is derived data with its own release check.
4. **At deletion**, suppress access synchronously at the source of authorization, then track index, cache and memory cleanup independently. Backups follow a documented retention and restore policy; a cache expiry is not proof of deletion.

**Follow-up:** An index update is delayed by 20 minutes. Can the service answer? For an ordinary product description, a labeled older revision might be acceptable. For current eligibility, require an authoritative policy read or defer. For revoked access, deny regardless of index freshness. These three requirements need different fallback rules.

## Interview exercise

Write three acceptance checks with paired allowed and denied cases. Example: keep the same order number in two synthetic tenants; expect the assigned order and no foreign fields in retrieval, model input, logs or output. Next, keep the tenant fixed but remove the assignment. Finally, restore the assignment and change the response audience. A blanket refusal fails the allowed cases.

Compare with [NIST Zero Trust Architecture](https://csrc.nist.gov/pubs/sp/800/207/final) and [OWASP guidance on LLM applications](https://genai.owasp.org/). Continue to [mid-run revocation](./agent-security.md) or the [retrieval project](../projects/production-rag-engine.md).
