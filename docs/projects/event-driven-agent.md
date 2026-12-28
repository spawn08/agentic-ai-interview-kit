---
sidebar_position: 9
title: "Project: Real-Time Event-Driven Agent"
description: "Build a real-time event-driven agent with async Python — stream processing, stateful reasoning, anomaly detection, and graduated autonomous remediation"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import offlineCheck from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/check_events.py';
import source0 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/config.py';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/windows.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/rules.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/analysis.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/actions.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/switch.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/audit.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/history.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/intake.py';
import source9 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/cli.py';
import source10 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/events.py';
import source11 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/kafka.py';
import source12 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/incident_agent/receipts.py';
import source13 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/event_agent/event_agent.py';

# Project: Real-Time Event-Driven Agent

Consume a test Kafka stream, inspect Redis state and exercise the kill switch without deploying a real actuator. See the [observability platform](../architecture-design/observability-platform.md) for signal processing and [action gateway](../architecture-design/enterprise-action-gateway.md) for authorization and audit boundaries.

## Runtime architecture

```mermaid
flowchart TD
  K[(Kafka partition)] --> C
  subgraph Worker[Serial event processor]
    C[kafka.py - consume] --> I[intake.py - process]
    I --> D{receipts.py - duplicate?}
    D -->|yes| O[Commit offset]
    D -->|no| W[windows.py - aggregate]
    W --> R{rules.py - match?}
    R -->|no| P[Mark processed]
    R -->|yes| A[analysis.py - reason]
    A --> B[actions.py - simulated decision]
    B --> L[audit.py - record]
    L --> P
    P --> O
    I -. processing exception .-> X[Stop without commit]
  end
  D --> S[(Redis)]
  W --> S
  A --> M[Hosted model]
  O --> K
```

A quiet event has a marker but no decision audit. A crash after aggregation and before the marker can repeat the update. `history.py` supplies past incidents; `switch.py` handles the kill switch. The CLI does not provide a transactional outbox.

## Design for a burst during an outage

**Demo today.** `EventProcessor` awaits one event at a time. It checks the Redis marker, updates the window and evaluates rules. Quiet events get a marker but no decision audit. A match can invoke the reasoner and simulated actions **before** the audit, marker and Kafka commit. Stopping on a processing exception protects offset order, but a replay can repeat the window update or a future real action. Malformed messages take a separate skip-and-commit path.

**Target requirement.** Suppose operations needs a page within 30 seconds, even if the model is down, and allows at most one scale-out per incident without renewed approval. For a fixed threshold, keep the existing alert manager: a deterministic page is cheaper and easier to explain. Add reasoning only to correlate incidents and propose a response. Never make the page wait for that proposal.

At the example load of 10,000 events/minute and 5% matches, 500 analyses arrive per minute. With two seconds per analysis, a serial worker finishes at most 30/minute. Even 17 concurrent slots barely cover the mean (500 × 2 / 60 ≈ 16.7 busy slots), before retries. Partition by service to preserve window order, coalesce repeated matches into one incident and give analysis its own bounded queue. A hot service still has one ordered stream; adding partitions alone will not fix it. When oldest proposal age exceeds the response window, expire proposals and keep paging.

### Make recovery safe before enabling writes

Bind the producer's authenticated topic to permitted services rather than trusting `event.source`. Validate timestamp skew and schema; persist invalid records to restricted quarantine before advancing the offset. For valid events, use one transaction for a unique producer/event receipt, window update and any page or analysis outbox entries. Commit only contiguous Kafka offsets after durable acceptance. Rebuild Redis as a projection, not a second authority for completed work.

Give the reasoner redacted summaries, not raw logs or actuator credentials. At dispatch, check current incident state, service policy, approval and kill switch again. If any check is unavailable, withhold the action. Persist intent and pass a stable service/incident/action key to an idempotent actuator. After a lost acknowledgment, query that key before retrying. If the actuator cannot confirm the outcome, page a human rather than issuing another scale-out.

### Tests before enabling external effects

1. Replay a timestamped sequence with duplicates and late arrivals through `incident_agent/intake.py`. Compare rule matches against ordered, unique input.
2. Replace the Redis marker in `receipts.py` with a transactional receipt and outbox before enabling writes. Crash after persistence but before commit. Require one window contribution and one page intent. Add quarantine before accepting malformed messages.
3. Shadow proposed actions, then activate the switch while a proposal is queued. A production dispatcher must record a denial without calling the actuator.

**Go-live drill.** The streaming team owns partition lag and quarantine replay; demonstrate the page deadline with the model offline. Service owners sign off on each allowed action and its reversal. Incident command owns the switch: on duplicate effects, disable dispatch, reconcile outstanding intents against actuator receipts, then require explicit clearance before resuming. Do not drain stale proposals into a recovered service.

## Build path

From the repository root, activate a clean Python 3.11 environment. Stay in the example directory after installation. The listings below come from the checked-in files.

<CodeBlock language="python" title="event_agent.py">{source13}</CodeBlock>

For live runs, use Bash and replace the `.env` placeholders. Keep credentials out of source control.

```bash
cd examples/event_agent
python -m pip install -r requirements.txt
python check_events.py
```

**Offline check.** Feed a quiet event, a duplicate and a storage timeout. The last offset must remain uncommitted. The error log is expected. No credentials or running services are needed for this check.

<CodeBlock language="python" title="check_events.py">{offlineCheck}</CodeBlock>

`.env`:
```bash
OPENAI_API_KEY=your-key
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
REDIS_URL=redis://localhost:6379/0
AGENT_MODEL=<standard-tier model id>   # see docs/_shared/models.md
# Token prices: USD per 1M tokens, from the vendor pricing page (required, no defaults)
PRICING_INPUT_PER_MILLION=<number>
PRICING_OUTPUT_PER_MILLION=<number>
```

---

## Implementation

### Step 1: Event Schema and Consumer

<CodeBlock language="python" title="incident_agent/config.py">{source0}</CodeBlock>

<CodeBlock language="python" title="incident_agent/events.py">{source10}</CodeBlock>

<CodeBlock language="python" title="incident_agent/kafka.py">{source11}</CodeBlock>

<CodeBlock language="python" title="incident_agent/receipts.py">{source12}</CodeBlock>

---

### Step 2: Sliding Window State Aggregator

<CodeBlock language="python" title="incident_agent/windows.py">{source1}</CodeBlock>

---

### Step 3: Rule Engine (Fast, Deterministic)

<CodeBlock language="python" title="incident_agent/rules.py">{source2}</CodeBlock>

---

### Step 4: LLM Reasoner (Complex Pattern Analysis)

<CodeBlock language="python" title="incident_agent/analysis.py">{source3}</CodeBlock>

---

### Step 5: Action Engine with Graduated Autonomy

<CodeBlock language="python" title="incident_agent/actions.py">{source4}</CodeBlock>

---

### Step 6: Kill Switch

<CodeBlock language="python" title="incident_agent/switch.py">{source5}</CodeBlock>

---

### Step 7: Observability and Audit Trail

<CodeBlock language="python" title="incident_agent/audit.py">{source6}</CodeBlock>

---

### Step 8: Historical Context Store

<CodeBlock language="python" title="incident_agent/history.py">{source7}</CodeBlock>

---

### Step 9: Event Processing Loop

<CodeBlock language="python" title="incident_agent/intake.py">{source8}</CodeBlock>

---

### Step 10: CLI and Configuration

<CodeBlock language="python" title="incident_agent/cli.py">{source9}</CodeBlock>

## How to Run

Start Redis 7 and Kafka separately. Create `infra.metrics`, `infra.alerts`, `infra.deploys` and `infra.incidents` on the configured broker before starting the consumer. Use a disposable group and Redis database.

```bash

# Create the services configuration
cat > services.yaml << 'EOF'
services:
  api-gateway:
    autonomy_level: 1
    oncall_channel: "#api-oncall"
    max_replicas: 20
  payment-service:
    autonomy_level: 1
    oncall_channel: "#payments-oncall"
    max_replicas: 10
  batch-processor:
    autonomy_level: 1
    oncall_channel: "#batch-oncall"
    max_replicas: 50
EOF

# Start the agent
python -m event_agent run --config services.yaml

# In another terminal: check status
python -m event_agent status

# Activate the kill switch
python -m event_agent kill-switch activate --reason "investigating false positive" --user "oncall-eng"

python -m event_agent status  # ACTIVE and the supplied reason

# Review recent decisions
python -m event_agent audit --service api-gateway --hours 24

# Deactivate kill switch after investigation
python -m event_agent kill-switch deactivate --user "oncall-eng"
```

**Acceptance:** confirm `INACTIVE` after deactivation. Once partitions are assigned, publish the same quiet metric twice from a second terminal:

```bash
for i in 1 2; do
  printf '{"event_id":"probe-1","event_type":"metric","source":"api-gateway","timestamp":"%s","payload":{"cpu_usage_pct":10}}\n' "$(date -u +%FT%TZ)"
done | kafka-console-producer.sh --bootstrap-server localhost:9092 --topic infra.metrics
redis-cli EXISTS dedup:probe-1
```

Expect `1` after processing, a duplicate log for the second delivery and no action. Quiet events skip the decision audit. With the switch active, exercise a simulated action and verify that execution is blocked, not that ingestion stops.

**Limits:** invalid records are logged and skipped; add durable quarantine before relying on replay. The Redis marker and Kafka offset are not atomic with actions. A crash before marking can repeat an effect; enforce idempotency at the actuator. Action and approval integrations are stubs. The serial loop can fall behind during slow calls.

At an assumed 10,000 events/minute and 5% rule match rate, plan for `10000 * 60 * 0.05 = 30000` calls/hour before retries or cache hits. At 2,000 input and 300 output tokens per call, the 720-hour model estimate is `21600000 * (2000 * p_in + 300 * p_out) / 1000000` USD using the configured per-million rates. This is a workload assumption, not measured throughput.
