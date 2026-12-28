---
sidebar_position: 1
title: "Project: Customer Support Agent"
description: "Run five LangGraph conversations offline. Separate intent, tool evidence and escalation across small Python modules."
last_verified: 2026-12-28
---

import CodeBlock from '@theme/CodeBlock';
import domain from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/domain.py';
import application from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/application.py';
import fixtures from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/fixtures.py';
import adapters from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/adapters.py';
import live from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/live.py';
import graph from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/graph.py';
import main from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/support/__main__.py';
import toolTests from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/tests/test_support.py';
import graphTests from '../../scripts/lib/lab-source-loader.cjs!@site/examples/customer_support/tests/test_graph.py';

# Project: Customer Support Agent

“Where is my order ORD-12345?” and “What happened to order ORD-99999?” both score **0.95** with the local intent router. Only the first gets a shipping status. The router knows which question to ask the order system; it cannot know whether that system has an answer.

Run five conversations, follow the evidence into a reply or a ticket, then change the language adapter without changing the business rules. The default run uses a real LangGraph graph with synthetic data and no model calls. A ticket is an in-memory record, not a live transfer.

[Project layout](#project-layout) · [Run locally](#run-from-the-repository-root) · [Browse files and tests](#implementation)

## Runtime architecture

```mermaid
flowchart TD
  subgraph Local[Support process]
    A[__main__.py - scripted turn] --> G[graph.py - route and clear old evidence]
    G --> U[application.py - order lookup]
    U --> M[adapters.py - in-memory orders]
    M --> D{domain.py - evidence sufficient?}
    D -->|yes| R[graph.py - append reply]
    D -->|no| E[adapters.py - record ticket]
    E --> R
  end
  G -. optional language adapter .-> L[live.py - OpenAI]
```

Compare ORD-12345 with ORD-99999. Both reach the same specialist. Only the second creates a ticket; no external desk receives it. A restart loses local tickets and checkpoints. See [secure memory](../cybersecurity/secure-memory-architecture.md).

## Why a graph instead of a single agent?

For a signed-in customer clicking **Track my order**, use the order API directly. A model adds latency without resolving uncertainty. In free-form chat, the same sentence might be a policy question, a request to start a return or a demand for a manager. Let a router interpret the language. Keep the allowed transitions and evidence requirements explicit in the graph. A general-purpose agent choosing arbitrary tools would make it harder to show that a failed lookup cannot turn into a refund.

Start with one deployable package. The graph and policy change together, so separate services would add network failures without improving ownership. Keep the existing order system authoritative. Split ticket dispatch into a worker only when the help desk needs independent retries or a separate availability target. A queued request is not proof that a human accepted the case.

## Follow one turn

1. **Route the latest message.** Keep conversation history but clear the last turn's evidence, scores, reply and ticket. A manager request goes straight to escalation, even if it mentions a refund.
2. **Ask one specialist.** FAQ searches five articles by keyword. Order normalizes `ord-12345`, `#12345` or `12345`, then checks the order and its tracking projection. Return without an ID gives the policy and asks for an ID. With an ID, only a delivered order can produce a mock receipt.
3. **Check evidence.** A specialist score below `0.60` sends the case to review. A missing order scores `0.40`; the graph never publishes the specialist's draft. The cutoff applies to the hard-coded tool heuristic, not the router score. Neither is a calibrated probability of correctness.
4. **Respond once.** Escalation includes a conversation summary, reason and current tool evidence. Order and return cases get high priority; direct requests and FAQ misses get normal priority. The final node appends one assistant message, whether the outcome is an answer or a ticket.

## Design decisions before connecting real systems

| Decision | What the example does | What changes in production |
| --- | --- | --- |
| Identity and privacy | A thread key selects history. Anyone with a fixture ID can look it up. Status omits email, but the transcript can still contain tracking details. | Derive tenant and customer from the authenticated session. Authorize thread access and each order operation in the backend. Give the same public response for missing and unauthorized orders. Redact summaries and set retention limits on checkpoints. |
| Escalation | A weak lookup always creates a ticket. That avoids a fabricated status but can flood the queue over typos. | Try one clarification for a missing ID, never delay an explicit human request, and track queue acceptance, owner and review deadline. A summary failure should fall back to a minimal case, not block handoff. |
| Return eligibility | Delivery alone unlocks a simulated receipt. The keyboard is an old, fixed fixture, not proof that a return window is still open. | Check delivery date, product exceptions, sale status and condition against a versioned policy. Confirm the exact order, items and amount with the customer before a write. Never take a model's intent label as consent. |
| Durable execution | Restarting loses history and tickets. A persistent graph checkpoint alone cannot make an external write atomic. | If a worker crashes after a return succeeds but before saving state, replay can duplicate it. Persist a stable operation ID before the call, enforce it at the backend and reconcile the original receipt before retrying. Record ticket dispatch with an outbox and deduplicate delivery. |
| Scale | The runner processes five threads serially. Each worker would otherwise keep a different copy of the history. | Partition by tenant and thread, serialize turns within a thread and bound concurrency across threads. Share a checkpoint store, cap history and apply queue limits per tenant. Watch queue age as well as response latency. |
| Reliability | A lookup miss is a normal result. An adapter exception stops the run. Two fixture reads agree because the data never changes. | Distinguish not-found from timeout. Use a consistent order snapshot, deadlines and bounded retries for transient reads. On an ambiguous write, report pending rather than success. Keep ticket and return IDs out of generated prose. |

### Size the handoff queue

Assume 5,000 active sessions and one turn per session every 50 seconds: **100 turns/s**, not 5,000 requests/s. At a 3% escalation rate, intake sees 180 tickets/minute. If the desk can accept 150/minute, a ten-minute burst leaves 300 tickets waiting. At a 5% escalation rate the same burst leaves 1,500. Measure queue age and missed urgent handoffs before tuning the evidence threshold. Never suppress explicit human requests to improve the dashboard.

**Failure drill:** A carrier times out after the order record loads. Which evidence is still usable? Preserve the verified order reference but do not infer a shipment. In production, distinguish unavailable tracking from an unknown order, offer review and confirm the ticket separately. Test with a failing adapter before adding a retry. For the larger deployment see [customer support design](../architecture-design/customer-support-agent.md) and the [security review](../cybersecurity/threat-model.md).

### How would you evaluate a change?

Start with the two order questions. A router can get both intents right while an answer invents a shipment. Label the expected route, allowed tools, supporting facts and permitted outcome separately. Compare the rate of unsupported status claims on missing orders with the rate of unnecessary handoffs on known orders. Track missed human requests and duplicate writes separately: a lower ticket count can hide either failure.

Before a rollout, add paraphrases, conflicting IDs, cross-tenant requests, stale data and timeout-after-write cases. Replay against a sandbox, not a live refund system. Compare by intent and model version, including p95 latency and cost per resolved case. The five fixtures are regression examples, not an accuracy estimate.

## Project layout

```text
examples/customer_support/
├── requirements.txt
├── support/
│   ├── __init__.py
│   ├── domain.py        # Rules and value types
│   ├── application.py   # Use cases and the interfaces they need
│   ├── fixtures.py      # Policies, orders and scripted questions
│   ├── adapters.py      # In-memory tools and local language behavior
│   ├── live.py          # Optional OpenAI adapter
│   ├── graph.py         # State, nodes, edges and checkpoints
│   └── __main__.py      # Construct dependencies and stream updates
└── tests/
    ├── test_support.py  # Standard library only
    └── test_graph.py    # Actual graph, local adapters
```

**Read dependencies inward.** The application imports the domain and describes its needs as Python protocols. It knows nothing about messages, environment variables or model clients. The graph translates framework state into use-case arguments. Only the runner chooses which implementations to connect. You can test the return rule before installing LangGraph.

## Run from the repository root

Use Python 3.11+ with a virtual environment active. Stay in the example directory after the first command. The install needs packages from an index or local cache; the demo and tests need no credentials. Leave external tracing disabled and use only synthetic messages.

```bash
cd examples/customer_support
python -m unittest discover -s tests -p test_support.py -v
python -m pip install -r requirements.txt
python -m support
python -m unittest discover -s tests -v
python -m compileall -q support tests
```

### Read the trace

Compare the tool names and outcomes, not the random IDs. If a trace differs, inspect `[Router]` first, then check the specialist's evidence.

| Thread | Expected local evidence |
| --- | --- |
| `session-001` | `lookup_order` and `get_order_status`, score `0.90`, headphones shipped via UPS |
| `session-002` | `search_knowledge_base`, score `0.85`, 30 days generally but 15 for electronics |
| `session-003` | Delivered keyboard, `initiate_return`, score `0.88`, `RET-` receipt for a simulated $129.99 return; no refund |
| `session-004` | Manager request bypasses specialists and creates a `TKT-` ticket |
| `session-005` | Unknown order, score `0.40`, then a high-priority ticket instead of a status |

**Try a second turn.** Pass `[QUESTIONS[0], QUESTIONS[3]]` to `run_conversation` with one thread ID. The escalation transcript includes the earlier answer, but the new ticket ends with `Tool results: []`. Only the escalation summary reads history; repeat the order ID in follow-ups. The graph tests check both history and isolation.

### Optional live language adapter

Install `python -m pip install "langchain-openai>=1,<2"`. Set `OPENAI_API_KEY` and `AGENT_MODEL_FAST` in the process environment, choosing a chat model supporting structured output and temperature. Run `python -m support --live`. This can incur charges and sends synthetic messages, selected facts and escalation transcripts to OpenAI. Classification, FAQ and order wording, and summaries may vary. Returns and tickets still use local tools and deterministic receipt templates.

## Implementation

These listings come from the runnable files. Open the module you want to change; there is nothing to concatenate.

### 1. Domain: decide without I/O

The threshold comparison is strict: exactly `0.60` passes. Notice that extracting an ID is separate from checking whether the order exists.

<CodeBlock language="python" title="support/domain.py">{domain}</CodeBlock>

### 2. Application: choose tools and evidence

`Tools` and `Language` are ports: an adapter satisfies a port by providing its methods. Follow the early returns in `request_return`. A denied request cannot reach the write, and the reviewer gets the reason.

<CodeBlock language="python" title="support/application.py">{application}</CodeBlock>

### 3. Adapters: supply data and language behavior

Compare the shipped, processing and delivered orders. The keyword search returns an article once even if two terms match. A hit is not proof that the article answers the question.

<CodeBlock language="python" title="support/fixtures.py">{fixtures}</CodeBlock>

<CodeBlock language="python" title="support/adapters.py">{adapters}</CodeBlock>

The local adapter echoes facts and excerpts recent conversation. The optional adapter validates a structured intent and asks a model to summarize. Neither decides whether a return is allowed.

<CodeBlock language="python" title="support/live.py">{live}</CodeBlock>

### 4. Graph: connect partial state updates

`add_messages` merges new messages into thread history. Other fields are replaced. Trace the two conditional edges: one chooses a specialist or direct handoff; the other chooses whether to publish the specialist answer. The ticket does not overwrite the failing score.

<CodeBlock language="python" title="support/graph.py">{graph}</CodeBlock>

### 5. Composition: select adapters and stream the run

One graph serves all five thread IDs. Importing the core does not read credentials or construct a model.

<CodeBlock language="python" title="support/__main__.py">{main}</CodeBlock>

### 6. Verify rules and workflow separately

The first suite checks the tools and application without the graph. The second invokes the compiled graph and inspects persisted turns, ticket contents and the actual customer-visible reply.

<CodeBlock language="python" title="tests/test_support.py">{toolTests}</CodeBlock>

<CodeBlock language="python" title="tests/test_graph.py">{graphTests}</CodeBlock>
