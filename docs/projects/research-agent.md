---
sidebar_position: 2
title: "Project: Deep Research Agent"
description: "Build an autonomous research agent with LangGraph — plan-and-execute, multi-source search, synthesis with citations, and iterative deepening"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/research_agent/state.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/research_agent/tools.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/research_agent/nodes.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/research_agent/graph.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/research_agent/research_agent.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/research_agent/check_research.py';

# Project: Deep Research Agent

Build a command-line researcher that turns one question into a report. Trace a claim from its inline number back to a search result, then check whether the text actually supports it. See the [research agent design](../architecture-design/research-agent.md) for retrieval architecture, scaling and quality metrics.

## Runtime architecture

```mermaid
flowchart TD
  subgraph Local[LangGraph process]
    A[research_agent.py] --> B[graph.py - plan]
    B --> C[nodes.py - search and extract]
    C --> D[tools.py]
    C --> G{graph.py - gaps and budget?}
    G -->|deepen| C
    G -->|stop| R[nodes.py - write report]
  end
  D --> T[Tavily]
  D --> S[Semantic Scholar]
  S -. timeout returns empty list .-> C
  C --> M[Chat model]
```

A partial search can still reach the writer. Check the source list before accepting the report. `check_research.py` exercises the loop boundary, not provider availability.

## Enterprise design deep dive: can a reviewer defend each claim?

### Decide when a second search is worth it

A curriculum team asks whether retrieval practice improves retention in schools. A useful brief separates immediate quiz scores from delayed recall, identifies the student population and comparator, and links each conclusion to a supporting passage. If the only study in hand measures same-day performance, report delayed recall as unresolved. Do not turn an absent measurement into a negative result.

Start with one search and an evidence table for a narrow lookup. Keep that as the evaluation baseline. A second pass earns its cost when the first pass exposes a specific missing comparison, such as delayed recall versus rereading in classrooms. The graph can target that gap without discarding earlier findings. More URLs alone are not a reason to keep searching.

### Follow a claim from query to publication

| Handoff | What the graph does today | Production owner and control |
| --- | --- | --- |
| Question to sources | `planner` proposes sub-questions. `searcher` calls `web_search` and `academic_search` serially, deduplicates exact URLs and sets `batch_start`. | Intake clears the topic for external search. The retrieval service sends only approved query text to Tavily and Semantic Scholar and records provider, retrieval time and source version. |
| Sources to findings | `extractor` sees up to 2,000 characters per new result. It requires a claim, evidence and citations drawn from that batch. | The evidence service treats snippets as untrusted data, not instructions. Limit what goes to the model, retain permitted excerpts under tenant access controls and link each finding to a passage, not just a URL. |
| Findings to decision | `synthesizer` combines findings. `gap_analyzer` proposes gaps; `should_continue` requires gaps, iterations left and estimated usage below 80% of budget. | The application owns stopping. Reserve report capacity before each call, record actual usage and retain unresolved questions when a limit stops the run. |
| Draft to reader | `report_writer` generates prose and appends all sources in list order, including unused results. | A reviewer checks that each material claim follows from the cited passage. Render numbers from stable evidence IDs only after review; block unsupported conclusions. |

**Failure drill.** Simulate Semantic Scholar timing out while a web result describes only immediate recall. `academic_search` logs the failure and returns an empty list. The graph can still produce a report because a web finding survived. In the target, persist provider status separately from result count, flag partial coverage and withhold the delayed-recall conclusion. Retry only the failed search within quota. Replay the completed batch twice and verify that findings and citation numbers do not duplicate or shift.

**Capacity example.** With the default three passes, the planner slices its lists to `5 + 3 + 3 = 11` sub-questions. At full width that means 22 search calls and up to `11 × (4 + 2) = 66` requested results before filtering. At ten such reports per minute, budget 110 calls/minute **per provider**, before retries. Enforce separate provider queues and reduce follow-up breadth when quota is low. The graph's token estimate does not enforce provider quotas or a hard spending limit.

### Separate research policy from LangGraph

Proposed package under `src/research/`. The graph should adapt plain use cases to LangGraph, not require the evidence rules to import graph or provider clients.

| Target module | Responsibility and existing code |
| --- | --- |
| `domain/evidence.py` | Keep `Source` and `Finding` from `state.py`. Extract citation membership from `extractor` and add pure passage and reference checks. |
| `application/review.py`, `application/ports.py` | Extract `should_continue` over plain budget and gap fields. Coordinate planning, extraction, synthesis and gap review through search, model and evidence-store interfaces. |
| `adapters/search.py`, `adapters/model.py` | Move `web_search` and `academic_search` from `tools.py`. Isolate prompts and structured responses such as `ResearchPlan`, `ExtractedFindings` and `GapAnalysis` from `nodes.py`. |
| `workflow/graph.py`, `cli.py` | Keep `ResearchState`, node updates and `build_research_agent` at the framework boundary. Let `run_research` supply clients and a checkpointer; replace the question hash with a tenant-scoped run ID before sharing storage. |

**Migration and release tests.** First move `check_research.py` into `tests/unit/test_routing.py` and add cases for an empty batch, a citation outside the batch and a valid URL with unrelated evidence. Next replace in-memory checkpoints with expiring durable records. In `tests/integration/test_resume.py`, interrupt after search and verify restart uses the same source order and does not repeat a completed search. Finally compare one-pass and iterative briefs on a fixed, reviewer-labeled corpus. Track supported claims divided by audited claims alongside required comparisons covered, abstentions and calls per report. If extra passes increase cost without improving supported coverage, revert to one pass. Alert on provider failures separately from genuine zero-result searches.

## Build path

Start at the repository root with a fresh Python 3.11 environment. The files below are included in the checkout. Stay in the project directory after installation.

```bash
cd examples/research_agent
python -m pip install -r requirements.txt
```

Create a private `.env` in that folder. Replace the placeholders with live keys and a chat model supporting structured output and temperature. Questions and search results leave your machine; use public topics.

```bash
OPENAI_API_KEY=your-key
AGENT_MODEL=your-chat-model-id
TAVILY_API_KEY=your-tavily-key
```


## Implementation

### Step 1: Define the State

The state schema is the backbone of the research agent. It tracks everything: the original question, the decomposed research plan, raw sources, extracted findings with citations, synthesis drafts across iterations, identified knowledge gaps, iteration counts, and the token budget. Every node reads from and writes to this shared state.

<CodeBlock language="python" title="state.py">{source1}</CodeBlock>

:::tip Why Track `seen_urls` in State?
Search requests still run. Only nonempty snippets with a new exact URL enter the next extraction batch.
:::

---

### Step 2: Define Search Tools

The graph uses Tavily snippets and Semantic Scholar abstracts, not full papers. `fetch_url` is an optional helper for manually vetted public URLs only; do not pass arbitrary search results to it.

<CodeBlock language="python" title="tools.py">{source2}</CodeBlock>

---

### Step 3: Build the Nodes

Each node is an async function that receives the current `ResearchState` and returns a dict of state updates. The nodes form a pipeline: planner decomposes the question, searcher gathers sources, extractor pulls findings, synthesizer merges them, gap_analyzer decides whether to loop, and report_writer produces the final output.

<CodeBlock language="python" title="nodes.py">{source3}</CodeBlock>

:::warning Cycles Need Exit Conditions
The `gap_analyzer -> planner` loop creates a cycle. Without `max_iterations` and `token_budget` guards, the graph could loop indefinitely. The routing function in the next step enforces both exit conditions.
:::

---

### Step 4: Assemble the Graph

The graph wires nodes together with a conditional edge at `gap_analyzer` that decides whether to loop back to the planner (if gaps exist and budget remains) or proceed to the report writer.

<CodeBlock language="python" title="graph.py">{source4}</CodeBlock>

The 80% check uses rough estimates between passes. A single extraction or final report can exceed the remaining budget.

---

### Step 5: Run a Research Task

The entry point accepts a research question, configures iteration and budget limits, streams execution through each node with real-time progress output, and prints the final report.

<CodeBlock language="python" title="research_agent.py">{source5}</CodeBlock>

## Verify the stop rule

Run `python check_research.py` before setting any credentials. Only graph construction imports the model and search clients; the stopping rule runs offline.

<CodeBlock language="python" title="check_research.py">{source6}</CodeBlock>

## Run and audit a report

After `Stop rules OK`, run `python research_agent.py "What evidence supports retrieval practice in schools?"`. Look for `[Planning]`, cumulative source and finding counts, then `FINAL RESEARCH REPORT` after at most three passes. No usable findings should yield `Insufficient evidence: no supported findings.` Check provider warnings and quotas before retrying.

Pick one `[N]` in the analysis. Locate the same number in the appended source list, open the source independently and compare the claim with the original passage. Reject missing, out-of-range or unsupported citations. The list includes uncited results; URL membership checks during extraction do not validate the generated prose.

Search runs serially. Only the first 2,000 characters per snippet reach extraction. Results can contain misleading instructions, and exact URL matching misses mirrors. Checkpoints are in memory; restarting loses progress. The token counter is an estimate, not a spending cap.
