---
title: Cybersecurity and agentic AI
description: Practice identity, retrieval, delegation, incident response and SOC decisions with defensive design cases and Python labs.
last_verified: 2026-12-28
---

# Cybersecurity and agentic AI

Start with **one question**: are you protecting an agent that handles sensitive data, or helping a security analyst make decisions? The first track follows a support ticket through a production system. The second starts with alerts and ends with a release decision. The third connects both to enterprise infrastructure.

## Track 1 · Secure a customer-facing agent

| Interview round | What to produce |
|---|---|
| 1. [Model the trust boundaries](./threat-model.md) | A diagram showing where an instruction, identity and permission come from. |
| 2. [Authorize retrieval and delivery](./agent-security.md) | A decision for a user who loses access during generation. |
| 3. [Constrain tools and delegated work](./delegation.md) | An approval record and a plan for a worker that wakes after revocation. |
| 4. [Rehearse a disclosure incident](./incident-exercise.md) | A timeline, impact bounds and a recovery decision with named owners. |

**Apply it:** Open the [customer support project](../projects/customer-support-agent.md). Mark where an authenticated customer is bound to an order, where the model may propose an action and which service must confirm the result. If any boundary is only simulated, name the production component that must replace it.

## Track 2 · Build a security operations assistant

| Interview round | What to produce |
|---|---|
| 1. [Design a SOC triage assistant](./soc-triage.md) | A queue strategy that still works during an inventory outage. |
| 2. [Run the Python routing lab](../projects/clean-architecture.md) | Evidence that scope is checked before lookup. No network or model needed. |
| 3. [Evaluate analyst assistance](./soc-evaluation.md) | A confusion matrix, missed urgent cases and an explicit ship or hold decision. |

## Track 3 · Design enterprise controls

Trace a customer who withdraws permission while an agent is still working. Bring four artifacts to the review:

1. [Agent identity infrastructure](./agent-identity-infrastructure.md) — map the human, workload and delegated grant to one decision.
2. [Secure memory architecture](./secure-memory-architecture.md) — invalidate a remembered fact and its derivatives without losing unrelated history.
3. [Data governance](./data-governance.md) — show which copies can be retained, reused or sent to a model.
4. [Enterprise security observability](./enterprise-security-observability.md) — reconstruct what happened and distinguish a blocked attempt from delivery.

## Vocabulary for the interview

**Identity** tells the service who is asking. **Authorization** decides whether that identity may read this particular case now. **Isolation** limits what a worker can reach. **Audit evidence** lets an independent reviewer reconstruct a decision. A model's explanation is not evidence that any of these controls ran.

For reference, use [NIST CSF 2.0](https://www.nist.gov/cyberframework) to organize governance and incident outcomes, [NIST AI RMF](https://www.nist.gov/itl/ai-risk-management-framework) for AI risk decisions, and [OWASP GenAI](https://genai.owasp.org/) for application-specific risks. Compare your design with [first-party incident reports](../architecture-design/security-considerations.md#lessons-from-public-incidents) and [guardrails](../core-concepts/guardrails-and-safety.md). These exercises are not a compliance assessment.
