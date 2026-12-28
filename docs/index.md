---
slug: /
sidebar_position: 1
sidebar_label: Start here
title: "Agentic AI Interview Kit"
description: "Choose a learning path, build an agent, or practice enterprise and frontier AI system design."
last_verified: 2026-12-28
---

import ModelsReference from './_shared/models.md';

# Agentic AI Interview Kit

[**System design map**](./architecture-design/design-map.md) · [**Cybersecurity**](./cybersecurity/overview.md) · [**Build a customer support agent**](./projects/customer-support-agent.md)

**Start with a decision:** A customer asks, “Where is my refund?” If you have the order ID and a status API, use a lookup. If the evidence spans several systems and the next check depends on what you find, an agent can choose the next step. Issuing a refund is a separate permission.

**Have 30 minutes?** [Practice a system design interview in Python](./architecture-design/design-labs.md). Choose an incident, inventory or recall case, defend a design, then run the failure scenario. No API key required.

## Choose your path

### Beginner · Explain one run

[LLM basics](./foundations/llm-fundamentals.md) → [The agent loop](./core-concepts/what-are-agents.md) → [Tool calls](./core-concepts/tools-and-function-calling.md) → [First walkthrough](./implementations/basic-react-agent.md)

**Try it:** Sketch what the agent observes, which tool it can call, and when it must stop. What if the order ID is missing?

### Intermediate · Build and test

[Retrieval](./foundations/rag-basics.md) → [Context engineering](./core-concepts/context-engineering.md) → [RAG with tools](./implementations/rag-agent-with-tools.md) → [Evaluation harness](./implementations/evaluation-harness.md)

**Try it:** Give the agent an expired policy and a current one. Check both the cited version and the action taken. Repeat with no authorized documents.

### Advanced · Design a production system

[System design map](./architecture-design/design-map.md) → [Enterprise actions](./architecture-design/enterprise-action-gateway.md) → [Inference serving](./architecture-design/inference-serving.md) → [Model release gates](./architecture-design/model-release-pipeline.md)

**Try it:** A model upgrade lowers latency but doubles duplicate requests. Show where you measure the regression, prevent a second refund and roll back safely.

## Find a topic

| I want to… | Start with | Then try |
|---|---|---|
| Pick a pattern | [Agent architectures](./core-concepts/agent-architectures.md) | [Plan and execute](./design-patterns/plan-and-execute.md) or [human review](./design-patterns/human-in-the-loop.md) |
| Connect systems | [MCP for tools and context](./core-concepts/model-context-protocol.md) | [Agent interoperability](./core-concepts/agent-interop-protocols.md) |
| Choose a framework | [Framework comparison](./frameworks/framework-comparison.md) | [LangGraph workflow](./implementations/langgraph-workflow.md) |
| Protect enterprise data | [Incident lessons and safeguards](./architecture-design/security-considerations.md) | [Control privileged actions](./architecture-design/enterprise-action-gateway.md) |
| Build a project | [Project build map](./projects/build-map.md) | [Research](./projects/research-agent.md) or [event-driven agent](./projects/event-driven-agent.md) |
| Operate a fleet | [Orchestration](./architecture-design/agent-orchestration-at-scale.md) | [Tracing](./architecture-design/observability-and-tracing.md) and [debugging](./architecture-design/production-issues-and-debugging.md) |
| Understand model development | [Reasoning models](./foundations/reasoning-models.md) | [Fine-tuning](./foundations/fine-tuning-overview.md) and [evaluation](./foundations/evaluation-metrics.md) |
| Prepare for an interview | [Concept questions](./interview-questions/foundational-qa.md) | [Architecture Q&A](./interview-questions/agent-architecture-qa.md) or [coding challenges](./interview-questions/coding-challenges.md) |

## Follow a request

```mermaid
flowchart TD
    A[Customer question] --> B{Known steps?}
    B -->|Yes| C[Run a fixed lookup]
    B -->|No| D[Model proposes a tool call]
    D --> E{Allowed and within budget?}
    E -->|No| F[Stop or ask for help]
    E -->|Yes| G[Run tool and check result]
    G -->|Missing evidence| D
    G -->|Resolved| H[Answer with evidence]
    C --> H
```

The model proposes; application code checks permissions and limits. A tool result updates this run, not the model's weights. For a write, add an [approval and reconciliation step](./architecture-design/enterprise-action-gateway.md).

## Model and Price Reference

No API key is needed to read the guide. Before running hosted examples, check the provider, set a spend limit and use test data. Treat the prices below as a dated snapshot.

<ModelsReference />
