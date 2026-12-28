---
title: SOC lab — route alerts in Python
description: Build an offline SOC triage package with domain rules, an application port, an inventory adapter and executable tests.
last_verified: 2026-12-28
---

import CodeBlock from '@theme/CodeBlock';
import domain from '../../scripts/lib/lab-source-loader.cjs!@site/examples/soc_triage/triage/domain.py';
import application from '../../scripts/lib/lab-source-loader.cjs!@site/examples/soc_triage/triage/application.py';
import adapters from '../../scripts/lib/lab-source-loader.cjs!@site/examples/soc_triage/triage/adapters.py';
import main from '../../scripts/lib/lab-source-loader.cjs!@site/examples/soc_triage/triage/__main__.py';
import tests from '../../scripts/lib/lab-source-loader.cjs!@site/examples/soc_triage/tests/test_triage.py';

# SOC lab: route alerts in Python

**What you are building:** a read-only component that sends synthetic alerts to urgent, manual review or standard queues. This is a rules-based baseline, not an AI classifier. Compare it with a proposed assistant before trusting any model with prioritization.

**Looking for the real-world agent project?** [Build customer support as a Python package](./customer-support-agent.md) to see how the same separation of concerns applies to tools, model calls and a graph.

A security operations team wants a new inventory provider next quarter. Should that change how the team prioritizes alerts? **No.** Keep policy independent of the provider, framework and delivery channel. This is the runnable baseline for the [SOC design interview](../cybersecurity/soc-triage.md).

## Runtime architecture

```mermaid
flowchart TD
  subgraph Local[Local triage process]
    A[__main__.py - synthetic alert] --> B{application.py - tenant matches?}
    B -->|no| X[PermissionError before lookup]
    B -->|high severity| D[domain.py - urgent]
    B -->|other authorized alert| C[adapters.py - inventory]
    C -->|known| E[domain.py - route]
    C -. timeout .-> R[domain.py - manual review]
  end
```

The inventory is local. Replace the adapter with a remote client only after proving that unknown criticality is not treated as a negative result.

## Run the package

Use Python 3.11+ from the repository root. No API key, network or packages are required.

```bash title="Terminal · repository root"
cd examples/soc_triage
python -m triage
python -m unittest discover -s tests -v
```

Expect `A17: urgent`, `A18: manual review`, `A19: standard` and five passing tests. Run the package with `-m`, not `python triage/__main__.py`, so relative imports resolve.

```text title="examples/soc_triage/"
soc_triage/
├── triage/
│   ├── __init__.py      # package marker
│   ├── domain.py        # alert, queue and routing rules
│   ├── application.py   # use case and inventory contract
│   ├── adapters.py      # local implementation of the contract
│   └── __main__.py      # construct dependencies and run the CLI
└── tests/
    └── test_triage.py   # policy, orchestration and isolation checks
```

If building manually, create an empty `triage/__init__.py` and save each block below at the path shown. Every block is imported from the file exercised by CI.

## 1. Domain: what must always be true?

`None` means unknown. Converting it to `False` would silently downgrade an alert during an outage. The policy knows nothing about HTTP, model SDKs or storage.

<CodeBlock language="python" title="triage/domain.py">{domain}</CodeBlock>

## 2. Application: who may ask for evidence?

The caller provides a trusted tenant separately from the incoming alert. The use case checks it **before** performing a read. `Inventory` is a port: the application specifies the one capability it needs. A high-severity alert never waits for that capability.

<CodeBlock language="python" title="triage/application.py">{application}</CodeBlock>

## 3. Adapter: how is evidence retrieved?

Python's structural typing lets a class satisfy the port without inheriting from it. A future service adapter must enforce the same tenant scope, set a real timeout and distinguish missing evidence from a confirmed negative. The local adapter simulates a lookup, not authentication.

<CodeBlock language="python" title="triage/adapters.py">{adapters}</CodeBlock>

## 4. Entry point: where do dependencies meet?

Only the entry point constructs the concrete adapter. A queue worker or API can call the same use case without importing CLI fixtures. Replace the hardcoded tenant with verified identity at that boundary.

<CodeBlock language="python" title="triage/__main__.py">{main}</CodeBlock>

## 5. Tests: prove the boundaries

A correct final label alone cannot show that a forbidden lookup never happened. Check both the result and which calls were made.

<CodeBlock language="python" title="tests/test_triage.py">{tests}</CodeBlock>

## Apply the same structure to an agent

| Change request | Where it belongs | Regression to catch |
|---|---|---|
| Add an LLM summary | Application defines a summarizer port; a provider adapter implements it after routing | A model timeout must not block an urgent decision. |
| Switch from CLI to an event worker | New entry point with verified scope and durable delivery handling | A duplicate event must not create a second case. |
| Require review for a new asset category | Domain policy and table-driven tests | Changing an adapter must not alter the policy. |
| Add a second inventory source | Separate adapter and shared contract tests | Missing data must remain unknown for both providers. |

**Next exercise:** [Compare routing policies](../cybersecurity/soc-evaluation.md) using precision, recall and analyst workload. Then compare this inventory timeout with an order timeout in the [support project](./customer-support-agent.md). Why is inventing a delivery status worse than returning an explicit unknown?

For a larger codebase, split modules into packages when different teams or release cycles require it. Keep prompts and evaluation fixtures versioned alongside their owning use case. Build deployment configuration at the entry point, never inside the domain. A directory named `services` alone does not enforce any of these boundaries.
