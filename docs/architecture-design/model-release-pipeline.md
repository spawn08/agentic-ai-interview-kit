---
title: Frontier model release pipeline
description: Design a reproducible post-training, evaluation and rollout pipeline for tool-using models.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Frontier model release pipeline

[Design map](./design-map.md) · Advanced · [Post-training basics](../foundations/fine-tuning-overview.md) · [Evaluation platform](./agent-evaluation-platform.md)

**Design prompt:** A candidate model solves more coding tasks but sometimes reports success without running tests. Should it replace the current model in a coding agent?

Treat the model and the **harness** (the software that supplies context, schedules tools and decides when to stop) as separately versioned components. A stronger model benchmark does not establish a safer product. This is a reference design, not a claim about any lab's private pipeline.

<DesignFlow title="Promotion path · keep training and grading independent" stages={[
  ['Training', 'Use only approved training families for demonstrations and rollouts.', 'Candidate checkpoint'],
  ['Evaluation', 'Compare with the baseline on a locked holdout. Audit selected grades.', 'Decision report'],
  ['Release', 'Shadow, canary, then promote or revert on verified outcomes.', 'Version manifest'],
]} failure="A near-duplicate of a holdout task appears in the training set." recovery="Quarantine the affected family, invalidate the comparison and retest on independent tasks before promotion. Record the dataset versions involved." />

## 1. Build a repeatable task environment

A **rollout** is one attempt from a fixed initial state. For a coding task, pin the repository revision, dependencies, tool permissions, time limit and test runner. Start each attempt in a clean workspace. Keep the grader and hidden tests outside the agent's writable environment.

- **Data owner:** record provenance, usage rights, retention and deletion requirements. Remove sensitive material before reuse. A production trace is not automatically training data.
- **Training team:** split by repository or task family before generating variants. Group near-duplicates together. Check for overlap again after synthetic expansion.
- **Evaluation team:** keep a development suite for iteration and a restricted holdout for release decisions. Repeated selection on a holdout turns it into development data; retire exposed tasks and replenish them independently.

## 2. Choose the cheapest fix that addresses the failure

| Evidence | Intervention | Check for regressions |
|---|---|---|
| Test tool is missing from context | Repair tool discovery in the harness | Does the agent find it in a long session? |
| Tool exists but arguments are consistently malformed | Improve schema and validation; consider supervised demonstrations if the pattern persists | Test unseen schemas, not just training examples |
| Many valid solutions, reliable executable outcome | Trial reward-based post-training on verified rollouts | Audit shortcuts such as skipping tests or modifying fixtures |
| Quality depends on maintainability | Collect paired expert preferences with a rubric | Measure reviewer disagreement and calibrate on held-out examples |

For a reward-based run, workers sample trajectories from an identified policy checkpoint. A grader returns outcome and constraint scores. The trainer consumes eligible samples, writes a new checkpoint and refreshes workers. Track policy version and sample age; bound or discard stale rollouts according to the learning algorithm. A fast worker fleet is wasted if graders cannot keep up.

If you use a hosted model, start with the provider's pinned model version as the candidate. You still own task design, grading and rollout.

## 3. Separate model gains from harness gains

Run the **same tasks** under four configurations. Keep tool fixtures, sampling settings and budgets comparable. These are illustrative verified success rates, not benchmark results.

| Variant | Current harness | Revised harness |
|---|---:|---:|
| Current model | 72% | 79% |
| Candidate model | 74% | 84% |

The combined gain is 12 percentage points. Only two points appear when changing the model alone on the old harness. On the revised harness the model gain is five points. The three-point difference suggests an interaction; inspect paired failures before attributing it to the model.

Repeat each task with fresh environments. Estimate uncertainty by resampling task families, keeping paired variants together. Report hard slices separately: long runs, unavailable tools and tasks where the correct response is to stop. A mean can hide a regression in any one of them.

## 4. Make the release decision

**Example gate:** a pass requires an independent clean test run and no prohibited change. Separately compare claims about running tests against the tool event log. A correct patch can still include a false report.

1. **Offline:** Hold the candidate if a critical violation is confirmed. Review a sample of passes and failures with a human. Zero observed violations is not proof of zero risk.
2. **Shadow:** Replay permitted inputs against simulated tools. Never mirror real writes. Compare tool choices, latency and total cost per verified success, including failed attempts.
3. **Canary:** Assign a small eligible cohort by run, not by turn. Predefine sample size, review window, rollback thresholds and owner. Keep the old serving capacity available.
4. **Revert:** Route new runs to the last approved bundle. Pause affected in-flight writes and reconcile receipts before resuming. Rolling back weights cannot undo an external action.

Store the model revision, harness commit, prompt and tool schemas, policy, environment image, dataset and grader versions with the release decision. Without that manifest, a future replay cannot distinguish model drift from a changed test.

**Answer to the prompt:** Hold an unrestricted release while false completion reports persist. Require test evidence in the runtime, rerun all four cells and consider shipping the harness change alone.

**Public examples:** [OpenAI's open-weight model report](https://openai.com/index/introducing-gpt-oss/) describes post-training choices. [Anthropic's agent evaluation guide](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) discusses trials, graders and human calibration. Continue with [inference capacity planning](./inference-serving.md).
