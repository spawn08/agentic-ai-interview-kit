---
sidebar_position: 4
title: "Project: Data Pipeline Agent"
description: "Build a data analysis agent with LangChain — natural language to SQL, sandboxed Python execution, and automated visualization"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import source0 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/config.py';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/queries.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/sandbox.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/visualization.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/application.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/fixtures.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/cli.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/check_data.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/sales_analysis/schema.py';
import source9 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/data_pipeline/data_pipeline_agent.py';

# Project: Data Pipeline Agent

Answer a question over a synthetic SQLite sales database, inspect the generated SQL and compare the answer with a known count. Then try a grouped query that requests Python analysis and a Plotly chart. This implements the ad hoc analysis variant of the [data pipeline design](../architecture-design/data-pipeline-agent.md), not a scheduler or partition publisher.

## Runtime architecture

```mermaid
flowchart TD
  subgraph Local[Analysis CLI]
    A[data_pipeline_agent.py] --> B[application.py - ask]
    B --> C[schema.py - discover]
    C --> Q[queries.py - propose and validate]
    Q -->|rejected| X[Return validation error]
    Q -->|accepted| D[(SQLite fixture)]
    D -->|breakdown| V[visualization.py]
    V --> S[sandbox.py]
  end
  Q --> M[Chat model]
  S --> W[Docker worker]
  W -. unavailable .-> F[Text table instead of chart]
```

The SQLite fixture and model run on different trust boundaries. `check_data.py` reconciles all four groups without sending a row to the model. Review [data governance](../cybersecurity/data-governance.md) before exposing a real schema.

## Enterprise design deep dive: can finance reconcile the answer?

### Define the number before choosing a tool

An analyst asks for all orders by status, including cancellations. For the fixture, accept four groups whose counts sum to 1,000 and match an independent `GROUP BY status` query. The ungrouped count has **one result row** containing 1,000; `PipelineAnswer.row_count` is not the order count. In production, fix the authorized account scope and snapshot for both queries so an intervening order cannot look like a calculation error.

For this recurring question, a reviewed SQL template and a bar chart are cheaper and easier to verify than generated code. Use language-to-SQL for unfamiliar combinations of approved dimensions. Keep counting in the database: the demo caps results at 1,000 rows and `_synthesize` sees only the first 15 data lines of the CSV plus supporting analysis and chart description. A fluent summary of a preview cannot establish a population total. Reserve Python for calculations the approved SQL layer cannot express.

### Trace the question and assign responsibility

| Stage | Tutorial implementation | Production owner and boundary |
| --- | --- | --- |
| Discover and propose | `SchemaDiscovery` samples values; `build_sql_chain` sends schema context and the question to the model. | Data stewards publish permitted views, dimensions and metric definitions. Resolve access before discovery, omit raw samples and key metadata caches by access scope and schema version. |
| Validate and execute | `DataPipelineAgent.ask` checks `SQLValidator`, wraps the query in an outer limit and calls `execute_sql` with database-specific read-only and timeout controls. | The query service validates a parsed statement against permitted views and functions. The database enforces row access and a least-privilege role. Neither keywords nor `LIMIT` bounds the underlying scan. |
| Analyze and deliver | With rows present, `breakdown` triggers `_run_analysis` and `VizGenerator.generate`. Both use `PythonSandbox`; synthesis can still run after analysis fails. | A worker receives only approved aggregates, never database credentials. The answer service checks totals, labels incomplete results and serves validated chart data through a trusted renderer instead of opening generated HTML in the application origin. |

**Failure drill.** Run a successful breakdown, then simulate Docker being unavailable. `PythonSandbox.execute` returns exit code 125. Expect an analysis error and a text table, not a new chart. An older `output/chart.html` can still exist. In the target, publish a per-run manifest with no chart reference, return the verified SQL groups with an explicit warning and never run the script on the host. If the groups fail reconciliation, withhold the total too.

**Capacity example.** At 120 questions/minute, suppose 25% need both analysis and visualization. That is `120 × 0.25 × 2 = 60` container starts/minute. At six seconds per invocation including startup, average demand is six concurrent slots. Twelve slots give twice that capacity and at `512m` per container require a 6 GiB memory allowance before host overhead. Bound the worker queue separately from database connections; fall back to SQL-only results when workers saturate.

### Further isolate the application from its adapters

The current `sales_analysis/` modules separate schema, SQL, workers, visualization and orchestration. The following is a proposed next step for a hosted service. Keep the CLI as the composition root so the application can run against fakes without importing Docker or constructing `ChatOpenAI`.

| Target module | Responsibility and existing code |
| --- | --- |
| `domain/results.py` | Extract count reconciliation and completeness rules. Keep `row_count` distinct from metric values; move HTML bytes out of the business result. |
| `application/ask.py`, `application/ports.py` | Move `DataPipelineAgent.ask` and `_needs_analysis` here. Return a `PipelineAnswer` response and depend on catalog, query planner, reader, analysis and presentation interfaces. |
| `adapters/database.py`, `adapters/model.py` | Put `SchemaDiscovery`, dialect checks, `SQLValidator` and `execute_sql` behind the database boundary. Adapt `build_sql_chain` and `_synthesize` separately so a template can replace the model. |
| `adapters/worker.py`, `cli.py` | Wrap `sql_results_to_csv`, `PythonSandbox`, `SandboxResult` and `VizGenerator` behind worker interfaces. Wire them in `main`; confine `create_sample_db` to fixture setup. |

**Migration and release tests.** Start with `check_data.py` as `tests/integration/test_sqlite.py`. Add unit cases for empty results, missing cancellations and a truncated list of groups. Next run `tests/integration/test_access.py` against two restricted database roles and verify both metadata and results stay separate. Replay approved questions in shadow mode against reviewed SQL on the same snapshot. Compare exact group values, not SQL spelling. Enable charts last, after testing worker timeout and stale-artifact isolation. Monitor reconciliation failures, query latency and fallback rate by schema version. On a count mismatch, route that metric back to its template and have the data owner inspect the query ID, not raw rows in logs.

## Build path

From the repository root, activate a clean Python 3.11 environment. Stay in the example directory after installation. The listings below come from the checked-in files.

<CodeBlock language="python" title="data_pipeline_agent.py">{source9}</CodeBlock>

```bash
cd examples/data_pipeline
python -m pip install -r requirements.txt
```

Start with `--setup` and the local checks at the end. Neither needs credentials. For live questions, create a private `.env` with a chat model that supports temperature. Keep the sample URL: schema samples, result previews and generated analysis go to OpenAI.

```bash
OPENAI_API_KEY=your-key
AGENT_MODEL_FAST=your-chat-model-id
DATABASE_URL=sqlite:///./sample_data.db
```

For Python and charts, use a local Docker daemon running Linux containers. Copy the included `Dockerfile` in a separate empty directory, then run `docker build -t analysis-demo:local .` there. Install dependencies **at build time** because the worker has no network. Return to the project folder before running the CLI.

```dockerfile
FROM python:3.11-slim
RUN python -m pip install --no-cache-dir pandas numpy plotly
ENV OPENBLAS_NUM_THREADS=1 HOME=/tmp
```

## Implementation

### Step 1: Database Schema Discovery

The schema discovery module connects to the database, introspects every table, samples representative values, and formats the schema into a compact string the LLM can reason over. Caching avoids redundant introspection calls on repeated questions against the same database.

<CodeBlock language="python" title="sales_analysis/config.py">{source0}</CodeBlock>

<CodeBlock language="python" title="sales_analysis/schema.py">{source8}</CodeBlock>

:::info Why Sample Values?
Sample values help distinguish `completed` from `shipped`, but three examples may omit valid statuses. Use only synthetic data.
:::

---

### Step 2: SQL Generation and Validation Chain

The prompt includes the SQL dialect. Reject obvious non-query output, then cap the outer result even when the generated query has its own limit. This bounds rows returned, not work performed.

<CodeBlock language="python" title="sales_analysis/queries.py">{source1}</CodeBlock>

:::warning SQL Injection via LLM
The validator blocks mutation keywords, but the real defense is the database connection itself. Always connect with a **read-only database user** in production. The validator is a second layer, not the only layer.
:::

---

### Step 3: Python Execution Sandbox

Generated scripts run only in Docker. If the daemon is unavailable the worker returns an error instead of executing on the host. Only the output directory is mounted writable.

<CodeBlock language="python" title="sales_analysis/sandbox.py">{source2}</CodeBlock>

The 30-second timeout triggers a forced container removal attempt. This is a local demo, not a hostile-code service: output volume and captured logs are not quota-controlled. Treat generated HTML as untrusted active content.

---

### Step 4: Visualization Generator

Ask for `output/chart.html`. If execution fails or no usable file appears, format the SQL result as a text table instead.

<CodeBlock language="python" title="sales_analysis/visualization.py">{source3}</CodeBlock>

---

### Step 5: Pipeline Orchestrator

The orchestrator ties every component together. It accepts a natural language question, runs the full pipeline (schema discovery, SQL generation, validation, execution, optional analysis, optional visualization), and synthesizes a human-readable answer.

<CodeBlock language="python" title="sales_analysis/application.py">{source4}</CodeBlock>

---

### Step 6: Sample Database Setup

The sample database includes three tables -- `customers`, `products`, and `orders` -- with realistic data spanning six months. This lets you test the agent immediately without configuring an external database.

<CodeBlock language="python" title="sales_analysis/fixtures.py">{source5}</CodeBlock>

---

### Step 7: CLI Entry Point

`--setup` creates a new local fixture and refuses to overwrite it. `--question` reads `DATABASE_URL` and prints the recorded steps, SQL, row count and answer once the run finishes.

<CodeBlock language="python" title="sales_analysis/cli.py">{source6}</CodeBlock>

## Verify the fixture without a model

Run `python data_pipeline_agent.py --setup` once. Expect 50 customers, 12 products and 1,000 orders in `sample_data.db`. If that file already exists, use a fresh folder. Run `python check_data.py`:

<CodeBlock language="python" title="check_data.py">{source7}</CodeBlock>

## Compare live answers with SQL

```bash
python data_pipeline_agent.py -q "How many orders are there across all statuses?"
python data_pipeline_agent.py -q "Show the breakdown of order counts by status for all orders"
```

1. Expect three tables, **one result row** and an answer of **1,000 orders** for the count. If you get 1,000 result rows, inspect whether the model omitted `COUNT(*)`.
2. `breakdown` triggers analysis. Compare all four groups against `check_data.py`, including cancelled orders. With a working image and valid generated code, expect `output/chart.html`. If Docker is unavailable, expect an analysis error and a text table. A chart from an earlier run may still be on disk; check the current run's log.

## Limits

The answer model sees only the first 15 data lines plus any analysis and chart description. Aggregate in SQL before drawing conclusions. SQLite progress checks apply to generated queries, not schema sampling or lock waits. The optional PostgreSQL path needs a matching driver and a restricted read-only account; it is not part of this fixture. Neither keyword filtering nor the row cap makes arbitrary SQL safe for production data.
