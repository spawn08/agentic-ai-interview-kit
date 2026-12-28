---
title: System design labs in Python
description: Practice three interviews with interactive traces, offline Python projects, failure drills and a scoring guide.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';
import CodeBlock from '@theme/CodeBlock';
import incident from '../../scripts/lib/lab-source-loader.cjs!@site/examples/design_labs/incident.py';
import replenish from '../../scripts/lib/lab-source-loader.cjs!@site/examples/design_labs/replenish.py';
import recall from '../../scripts/lib/lab-source-loader.cjs!@site/examples/design_labs/recall_review.py';

# System design labs in Python

Choose **one case per 30-minute interview**. Spend 5 minutes asking questions, 10 sketching a solution, 10 running and changing the example and 5 defending the trade-offs. Read the prompt before opening the walkthrough.

| Interview | Design skill | Local experiment |
|---|---|---|
| [Route an outage](#route-an-outage) | Choose the next tool from observations | Change the incident scope |
| [Restock a store](#restock-a-store) | Separate a proposal from an approved action | Replay a write after losing the response |
| [Trace a product recall](#trace-a-product-recall) | Discover new tasks without looping | Stop before all parts are checked |

**Setup:** Python 3.11+, standard library only. Copy a file into an empty folder using its displayed name, or run it from `examples/design_labs` in the repository. The examples use synthetic data and deterministic decisions so you can reproduce failures. They do not call an LLM, send pages or place orders. The first example models an agent loop; the others isolate controls that should work even if a model makes a bad proposal.

## Route an outage

**Prompt:** Checkout errors jump from 0.2% to 8%. On-call engineers have three read-only probes: traffic by region, recent rollouts and provider status. Each takes up to two seconds. You get two calls and five seconds to recommend an owner. What do you check first? What will you refuse to do?

<details>
<summary>Compare your decision tree and run the triage loop</summary>

Ask whether the deadline includes model latency and whether the same provider serves every region. Here it does. A regional spike makes a local rollout worth checking; a global spike makes the provider a better second probe. Neither proves causation.

<DesignFlow title="Follow alert INC-42" stages={[
  ['Observe', 'Query traffic before spending the second call.', 'Scope: one region', 'An isolated spike makes a global provider outage less likely. One call remains.'],
  ['Choose', 'Request the rollout history, not every available tool.', 'Rollout: recent', 'The host accepts rollout because it is a permitted read that has not been used.'],
  ['Route', 'Suggest a responder with the two observations.', 'Release owner', 'The operator sees a correlation. This does not authorize an automatic rollback.'],
]} failure="The second probe times out." recovery="Escalate with the traffic observation. A timeout is not evidence of a healthy provider." />

<CodeBlock language="python" title="incident.py">{incident}</CodeBlock>

Run `python incident.py`. Expect `traffic -> rollout -> page release owner`. Change the traffic probe to return `global`. The second probe should change to `upstream`, and the recommendation to `page provider liaison`. With `budget=1` the result must be `escalate`.

**Interviewer:** Why not use a model for every step? Two sequential probes can consume four seconds, leaving at most one second for routing and overhead. A rule is cheaper for these fixed choices. For free-text incident reports, replace `choose` with a model adapter returning one tool name. Keep the allowlist, observations, call limit and stop rule outside it. The demo limits calls, not wall time; production needs a shared deadline and per-request timeouts.

**Build next:** Add a fourth probe to the [tool-using agent](../implementations/basic-react-agent.md). Compare correct-owner rate, unnecessary pages and p95 latency against this baseline on the same incidents. See [DevOps design](./devops-agent.md) for the boundary between diagnosis and intervention.

</details>

## Restock a store

**Prompt:** A supermarket assistant proposes 12 boxes of tea. The buyer approves. The store app retries after losing the response, then an updated forecast proposes 20 boxes. What should appear in the buyer's draft list? Where should the design enforce that?

<details>
<summary>Trace the retry and inspect the SQLite transaction</summary>

Clarify the unit of approval. Assume one line per request and a maximum of 50 boxes. A retry keeps its request ID. A new forecast is not a retry. Ask whether the target is a local draft or an order already transmitted to a supplier.

<DesignFlow title="Follow store 7 · tea · request 42" stages={[
  ['Propose', 'A forecasting agent suggests a quantity.', '12 boxes', 'The proposal is untrusted. Reject invalid units before touching storage.'],
  ['Approve', 'Match the request and exact quantity to a buyer decision.', 'Request 42 · 12', 'The forecast changes to 20. Approval for 12 cannot authorize 20.'],
  ['Record', 'Insert a draft with a unique request key.', 'One saved draft', 'A retry of the original request finds the same 12 units. A different approved amount on the same key is a conflict.'],
]} failure="The first commit succeeds but the app never receives the result." recovery="Replay the same approved intent. Let the database arbitrate concurrent inserts instead of checking for existence in application memory." />

<CodeBlock language="python" title="replenish.py">{replenish}</CodeBlock>

Run `python replenish.py`. Expect `created`, `replayed`, then `review` on separate lines. Pass a fresh approval for 20 with the **same** request ID: expect `conflict`. To change the order, design an explicit amendment with a version check. The temporary database is removed when the script exits.

**Interviewer:** Can SQLite prevent duplicate supplier orders? No. The constraint governs only local drafts. A supplier call needs a durable intent, a destination idempotency contract and reconciliation after timeouts. The tuple stands in for a trusted approval record. Never accept it from the proposing model. Check identity, expiry and scope at commit time.

**Build next:** Bring the duplicate event to the [event-driven project](../projects/event-driven-agent.md). Apply the [enterprise action gateway](./enterprise-action-gateway.md) to a supplier adapter. Measure duplicate orders, unresolved intents by age and false rejections separately.

</details>

## Trace a product recall

**Prompt:** A maintenance kit contains a sensor and a spare. Both point to the same seal. One catalog entry points back to the kit. Specialists may discover further dependencies. After three checks, can you certify that the only affected item is the sensor?

<details>
<summary>Step through a work queue and test incomplete coverage</summary>

Ask whether the catalog is complete, whether it changes during the scan and whether missing data is acceptable. Here IDs are stable within one snapshot. A positive finding is useful immediately, but a negative claim requires complete evidence.

<DesignFlow title="Inspect the queue after each check" stages={[
  ['Kit', 'Discover the sensor and spare.', 'Queue: sensor, spare', 'Mark items seen when enqueued. Otherwise two parents can schedule the same work.'],
  ['Sensor', 'Record a hit. Ignore the kit back-edge and add the seal.', 'Queue: spare, seal', 'The cycle stops at the original kit. There is still one check left.'],
  ['Spare', 'Ignore the second reference to the seal.', 'Unresolved: seal', 'The budget is spent. Publish one confirmed finding and one open item, not a clearance report.'],
]} failure="The seal is missing from the catalog." recovery="Keep the seal in the unresolved list even when there is nothing left in the queue. Ask a catalog owner for evidence." />

<CodeBlock language="python" title="recall_review.py">{recall}</CodeBlock>

Run `python recall_review.py`. Both runs flag `sensor`. Only the four-check run has `unresolved=[]`. Delete the `seal` entry, not its references, and repeat. Now both runs must report `seal` as unresolved.

**Interviewer:** Should every item get an agent? Not for structured dependencies. Use the queue for known edges and a specialist only when an unstructured service bulletin might reveal another part. Verify proposed IDs against the snapshot. With four workers, an empty queue does not imply completion while a worker can still publish children. Atomically finish the parent and admit its children before checking for outstanding leases.

**Build next:** Adapt the [multi-agent orchestration project](../projects/multi-agent-orchestration.md) to the [swarm design](./agent-swarms.md). Compare recall on a labeled catalog, duplicate checks and cost per confirmed finding against this single-worker baseline.

</details>

## Score your answer

Award **one point per demonstrated behavior**, not per technology named:

1. State the user-visible outcome and one action the agent must not take.
2. Show a simpler baseline and explain which uncertainty would justify a model.
3. Trace one request through observations, decisions and the owner of the final state.
4. Change a fixture, predict the failure and verify the result.
5. Name a measurable release criterion and a condition that forces human review.

**Example feedback:** “I would use three agents” earns no points on its own. “After three checks I can flag the sensor, but the seal is still unresolved, so I cannot certify the kit” demonstrates both outcome and evidence. Improve the answer by showing the missing-entry test and explaining the cost of a fourth check.

From the repository root, run the regression suite with `python -m unittest discover -s examples/design_labs -v`. It covers bad tool proposals, timeouts, replay, changed approvals, missing records and cycles. For a longer mock interview, select a new constraint from the [system design map](./design-map.md) and a matching [project](../projects/build-map.md).
