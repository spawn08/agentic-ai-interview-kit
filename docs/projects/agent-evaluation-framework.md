---
sidebar_position: 6
title: "Project: Agent Evaluation & Testing Framework"
description: "Build a production evaluation and regression testing platform for agentic AI systems — LLM-as-judge, statistical significance testing, CI/CD gating, and automated regression detection"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/dataset.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/judge.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/metrics.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/statistics.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/runner.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/gate.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/report.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/eval_framework/__main__.py';
import source9 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/agent_evaluation/fixture_agent.py';

# Project: Agent Evaluation & Testing Framework

Run a fixture agent against versioned JSONL, save a report, then gate a candidate against a saved baseline. [Evaluation platform](../architecture-design/agent-evaluation-platform.md) covers outcome selection and release policy.

## Runtime architecture

```mermaid
flowchart TD
  D[(Echo JSONL)] --> A
  subgraph Local[Evaluation CLI]
    A[dataset.py - load cases] --> R[runner.py - run fixtures]
    R --> M[metrics.py - score]
    R -->|agent exception| X[Count case error]
    X --> S[__main__.py - save summary]
    M --> S
    S --> P[report.py - Markdown]
    G[gate.py - evaluate policy] -->|regression| B[Exit 1 - block]
  end
  R -. optional .-> J[judge.py] --> L[Hosted judge]
  S --> F[(Run JSON)]
  F --> C{__main__.py - comparable runs?}
  C -->|no or case errors| E[Exit 2 - invalid evidence]
  C -->|yes| G
```

The echo fixture checks serialization without a judge. A failed agent is not a low-scoring answer. Inspect the error count before comparing scores in `statistics.py`.

## Design a release gate that can explain a regression

**Demo today.** `EvaluationRunner._evaluate_case` holds a semaphore across the agent call, deterministic metrics and optional judge. `cmd_gate` checks dataset hash and dimension names, then compares saved score distributions. `_data_to_eval_run` restores counts and aggregates with an empty `case_results` list. The summaries can support a distribution comparison, but cannot show whether both agents failed the same case. Matching dimension names also says nothing about a changed rubric.

**Target decision.** Suppose a support team is replacing its tool planner. A refund without authorization must block release even if mean answer quality rises. Start with deterministic fixtures and a recording tool simulator for allow/deny cases; check arguments and effect count, not just a plausible answer. Reserve judge calls for qualities such as clarity of a refusal. Calibrate those scores against blinded human labels and freeze the rubric before comparing candidates. A judge should not overrule a recorded forbidden effect.

### Work backward from the evidence needed

Take 1,000 matched cases including 50 denied refunds. If every denied case times out, the remaining 950 could score perfectly while the entire critical slice is missing. Require one terminal record per expected case and variant, distinguish agent failures from evaluation outages, and check coverage per slice and dimension before computing averages. Missing evidence means no promotion, not a zero silently dropped from the sample.

For each run, pin dataset hash, agent revision, tool fixture, judge model, rubric digest and scoring code. Join baseline and candidate by case ID and repeat number, never by completion order. For a proposed two-point non-inferiority margin on a 0–100 quality scale, bootstrap matched case differences and require the lower 95% confidence bound to be at least −2. Resample whole conversations if turns share context. An inconclusive interval calls for more evidence, not a claim of equivalence. This is a proposed paired gate, not the demo's `StatisticalAnalyzer` behavior.

**CI capacity.** At one judge request per case per variant and 120 requests/minute, two fresh runs require at least 2,000 / 120 ≈ 16.7 minutes before retries. More semaphore slots cannot meet a ten-minute merge deadline under that quota. Run deterministic checks on each change and queue the full comparison before promotion. Reuse a baseline only if its evaluation inputs and scoring versions still match.

### Evolve the existing package, not a second runner

1. Keep `DatasetManager` in `eval_framework/dataset.py`, `DeterministicMetrics` in `metrics.py` and `LLMJudge` in `judge.py`. Add a versioned manifest in `manifest.py`. Test that a changed rubric with unchanged dimension names invalidates comparison and duplicate case IDs fail ingestion.
2. Keep `EvaluationRunner` in `runner.py`; extract `CaseResult` and `EvalRun` to `records.py` with compatibility imports. Move `_save_run` and `_load_run` responsibilities into `artifacts.py`. Dual-write the old summary and new case records; recompute counts from records and compare with the saved summary. Interrupt a write and prove an incomplete run cannot become the baseline.
3. Add paired analysis beside `StatisticalAnalyzer` in `statistics.py`. Keep policy in `gate.py` (`CIGate`) and exit mapping in `__main__.py` (`cmd_gate`). Shuffle record order, omit a critical slice and inject a forbidden refund. Expect identical paired results after shuffling, infrastructure error (2) for corrupt evidence and policy block (1) for the refund. Shadow the new gate before enforcing it.

**Trust and ownership.** The CLI loads agent code: run untrusted candidates in isolated workers without baseline write access, production tools or judge credentials. Keep hidden labels in the evaluator, treat candidate output as untrusted judge input and send only approved, redacted examples externally. Restrict raw traces; publish case IDs and reason codes in CI. Evaluation engineering owns quota failures and calibration drift. The support policy owner reviews critical failures and approves a new immutable baseline only after a passing gate (0); retain the prior baseline for rollback.

## Build path

Start at the repository root with a fresh Python 3.11 environment. The files below are included in the checkout. Stay in the project directory after installation.

For live runs, use Bash and replace the `.env` placeholders. Keep credentials out of source control.

```bash
cd examples/agent_evaluation
python -m pip install -r requirements.txt
```

Only judged runs need `.env`:
```bash
OPENAI_API_KEY=your-key
AGENT_MODEL=<judge model id; use a different tier or provider than the agent under test>
```

---

## Implementation

### Step 1: Evaluation Dataset Manager

<CodeBlock language="python" title="eval_framework/dataset.py">{source1}</CodeBlock>

---

### Step 2: LLM-as-Judge Evaluator

<CodeBlock language="python" title="eval_framework/judge.py">{source2}</CodeBlock>

---

### Step 3: Deterministic Metrics

<CodeBlock language="python" title="eval_framework/metrics.py">{source3}</CodeBlock>

---

### Step 4: Statistical Significance Testing

<CodeBlock language="python" title="eval_framework/statistics.py">{source4}</CodeBlock>

---

### Step 5: Evaluation Runner

<CodeBlock language="python" title="eval_framework/runner.py">{source5}</CodeBlock>

---

### Step 6: Regression Detection and CI/CD Gate

<CodeBlock language="python" title="eval_framework/gate.py">{source6}</CodeBlock>

---

### Step 7: Report Generator

<CodeBlock language="python" title="eval_framework/report.py">{source7}</CodeBlock>

---

### Step 8: CLI Interface

<CodeBlock language="python" title="eval_framework/__main__.py">{source8}</CodeBlock>

## How to Run

The offline fixture lives beside the package:

<CodeBlock language="python" title="fixture_agent.py">{source9}</CodeBlock>

```bash
python -m eval_framework run --agent fixture_agent --dataset echo --version 1 --skip-judge --output report.md
```

**Acceptance:** without API credentials expect one case, zero errors, `report.md` and `eval_results/<run-id>.json`. Set `BASE` and `CANDIDATE` to the printed ID as a serialization check. Then make the fixture raise `RuntimeError`, rerun and use the new ID only for the candidate. Expect exit 2 (infrastructure failure), not a quality pass.

```bash
python -m eval_framework gate --baseline "$BASE" --candidate "$CANDIDATE"
python -m eval_framework compare --baseline "$BASE" --candidate "$CANDIDATE"
```

**Limits:** this fixture tests plumbing, not significance. For a release, run both versions on the same representative cases without `--skip-judge`, inspect dimension coverage and judge calibration, and use `gate` for the exit status (0 pass, 1 blocked, 2 infrastructure error). Agent code must supply real usage and latency. Saved summaries cannot reconstruct individual traces or support paired analysis by ID.
