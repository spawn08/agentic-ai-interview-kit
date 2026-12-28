---
sidebar_position: 7
title: "Project: Multi-Agent Orchestration with Temporal"
description: "Build a durable multi-agent orchestration system using Temporal for fault-tolerant, long-running agent workflows with human-in-the-loop approval"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import offlineCheck from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/check_workflow.py';
import source0 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/connection.py';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/retries.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/activities.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/saga.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/prompts.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/workers.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/client.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/contracts.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/research_flow/workflow.py';
import source9 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/multi_agent_orchestration/multi_agent_orchestration.py';

# Project: Multi-Agent Orchestration with Temporal

Start two Temporal workers, submit a research question and resume the workflow with a reviewer signal. See [durable execution and replay](../architecture-design/agent-orchestration-at-scale.md) and the [workflow orchestrator](../architecture-design/workflow-orchestrator.md) for recovery and compensation design.

## Runtime architecture

```mermaid
flowchart TD
  A[client.py - start or signal] --> T[(Temporal service and history)]
  subgraph Workers[workers.py - two pollers in one process]
    W[workflow.py - orchestrate] --> P[prompts.py - build inputs]
    W --> G{Awaiting approval?}
    G -->|rejection or timeout| X[Return status without report]
    W -. unhandled exception .-> S[saga.py - compensate]
    G -->|approved| R[Schedule final report]
    B[activities.py - model and simulated tools] --> M[Model call]
  end
  T -->|workflow queue| W
  W -->|schedule activity| T
  T -->|activity queue| B
  B -->|result| T
  M --> E[Hosted model]
```

`connection.py` selects the converter, `contracts.py` defines payloads and `retries.py` bounds activity retries. History survives a worker restart; the reviewer string is not proof of identity. Check [delegated authority](../cybersecurity/agent-identity-infrastructure.md) before resuming privileged work.

## Design for a review that outlives a deployment

**Demo today.** `ResearchAnalysisWorkflow` plans, fans out searches with `asyncio.gather`, iterates on synthesis and can wait for a decision before generating the report. The signal handler checks phase and ignores a second decision. The reviewer string does not establish identity. The 20% reserve is a check between calls, not a bound on the next bill. Search, notification and compensation are simulations.

**Target requirement.** A risk team needs a decision within 24 hours of requesting review, no release on timeout and an audit trail tying approval to the material reviewed. For a one-shot report with no external effects, use a queued job and a result row. Temporal earns its extra worker and history management here because reviewer signals, deadlines and completed activity results must survive deployments. A waiting workflow does not occupy an activity slot, but its history must remain readable by the next worker.

### Define exactly what approval permits

In this flow the reviewer sees synthesis before the report exists. Treat that as permission to **draft**, not to publish unseen prose. For publication, store the final report as an immutable revision and require a separate decision bound to tenant, workflow run, revision digest and expiry. An authenticated review service verifies assignment and separation of duties, records the decision ID and sends the signal through a restricted Temporal client. Reject stale revisions and duplicate decisions. Set the deadline when the review opens, so notification retries cannot extend it.

Keep search credentials and document access checks in activities. Activity inputs and results can enter history: use scoped artifact references instead of raw restricted documents, and fetch them only in authorized activities. Retain referenced revisions for the review and recovery period. A notification sent just before a worker crashes can be retried; use one delivery key per review and store the provider receipt. A real compensator closes that review or withdraws the link. It cannot unsend a message.

### Size the activity queue, not the waiting room

Assume 60 new reports/minute, six searches per plan and three seconds per search. Search alone needs 18 busy slots on average; at 75% utilization plan for 24 slots. If all activity slots serve search, a notification can wait behind the burst. Bound plan fan-out and reserve separate notification capacity before raising worker concurrency. For a five-dollar request with a one-dollar report reserve and 1.10 dollars left, a 40-cent synthesis call would breach the reserve. Preauthorize each attempt against the remaining 10 cents or stop synthesis; reconcile lost attempts outside workflow replay.

### Validate a deployment against existing histories

1. Round-trip saved payloads with the converter in `research_flow/connection.py`. Preserve defaults and registered names.
2. Replay recorded histories before changing command order in `workflow.py`. Route a new publication gate to a versioned workflow rather than inserting it into old runs.
3. In a Temporal test environment, cover rejection, timeout and late signals. Kill an activity worker after notification delivery but before completion. A real notification adapter must demonstrate one external receipt.

**Release ownership.** Workflow operators block rollout on replay failures and keep compatible workers polling until old runs drain. Monitor schedule-to-start delay separately from reviewer wait time. The review desk handles overdue decisions; it may open a new review, never reinterpret a timeout as approval. The delivery team reconciles ambiguous receipts before retrying compensation.

## Build path

From the repository root, activate a clean Python 3.11 environment. Stay in the example directory after installation. The listings below come from the checked-in files.

<CodeBlock language="python" title="multi_agent_orchestration.py">{source9}</CodeBlock>

For live runs, use Bash and replace the `.env` placeholders. Keep credentials out of source control.

```bash
# Install the Temporal CLI and start a local dev server
brew install temporal

# In a separate terminal, install Python dependencies
cd examples/multi_agent_orchestration
python -m pip install -r requirements.txt
python check_workflow.py
```

**Offline check.** Prepare the Temporal sandbox and send early, rejected and duplicate decisions. This is not a history replay. No credentials or running services are needed for this check.

<CodeBlock language="python" title="check_workflow.py">{offlineCheck}</CodeBlock>

`.env`:
```bash
OPENAI_API_KEY=your-key
TEMPORAL_HOST=localhost:7233
AGENT_MODEL=<standard-tier model id>   # see docs/_shared/models.md
# Token prices: USD per 1M tokens, from the vendor pricing page (required, no defaults)
PRICING_INPUT_PER_MILLION=<number>
PRICING_OUTPUT_PER_MILLION=<number>
```

---

## Implementation

### Step 1: Data Models

<CodeBlock language="python" title="research_flow/connection.py">{source0}</CodeBlock>

<CodeBlock language="python" title="research_flow/contracts.py">{source7}</CodeBlock>

---

### Step 2: Retry Policies

<CodeBlock language="python" title="research_flow/retries.py">{source1}</CodeBlock>

---

### Step 3: Activity Definitions (Agent Steps)

<CodeBlock language="python" title="research_flow/activities.py">{source2}</CodeBlock>

---

### Step 4: Saga Pattern -- Compensation on Failure

<CodeBlock language="python" title="research_flow/saga.py">{source3}</CodeBlock>

---

### Step 5: Workflow Definition -- Research Analysis Workflow

<CodeBlock language="python" title="research_flow/prompts.py">{source4}</CodeBlock>

<CodeBlock language="python" title="research_flow/workflow.py">{source8}</CodeBlock>

---

### Step 6: Worker Configuration

<CodeBlock language="python" title="research_flow/workers.py">{source5}</CodeBlock>

---

### Step 7: Client -- Starting and Interacting with Workflows

<CodeBlock language="python" title="research_flow/client.py">{source6}</CodeBlock>

## How to Run

```bash
# Terminal 1 (Temporal CLI)
temporal server start-dev
# Terminal 2 (leave both workers running)
python -m multi_agent_orchestration workers
# Terminal 3 (makes paid calls)
python -m multi_agent_orchestration start "How do retries affect duplicate notifications?"
# Set ID to the printed research-... value, not the Temporal run ID.
python -m multi_agent_orchestration status "$ID"
```

**Acceptance:** wait for `awaiting_approval`, stop only the workers, restart them and query the same ID. Check `http://localhost:8233` for completed activities: replay should not schedule the planning call again. Then run:

```bash
python -m multi_agent_orchestration approve "$ID" reviewer@example.org
python -m multi_agent_orchestration result "$ID"
```

Expect a completed report if the budget and provider allow it. Inspect the returned business status, not just Temporal's execution state.

**Limits:** search, notification and compensation are simulations. A search labeled “retract” does not undo an external effect. Use an idempotent provider operation before wiring in real notifications. In-flight activities can run again after a crash; reported cost excludes lost attempts. The budget is checked between calls, not reserved before dispatch. Reviewer strings are not authentication.
