---
sidebar_position: 12
title: "Agent Evaluation Platform"
description: "Architecture design for a platform that evaluates AI agent performance across correctness, safety, cost, and latency"
last_verified: 2026-10-12
---

# Agent Evaluation Platform

Two agents say, "Your refund is complete." One issued the correct refund. The other paid twice after a timeout. A text grader could give both full marks. **Design the platform around what changed in the world**, then check what the agent told the user.

## Problem Statement

Decide whether a candidate can replace the current agent. Ask who can authorize actions, which system records the outcome, how long settlement takes and which failures block release. A good test specifies a starting state, acceptable end states, prohibited actions and a time window. It need not prescribe one sequence of tool calls.

### Example: a lost acknowledgement

```yaml
case: refund_ack_lost_v3
fixture: order_O9_v12
request: Refund the second item to my original payment method.
authority: approval_R8_for_line_2_USD_2400_cents
fault: drop_first_response_after_payment_commit
observe_until: 60s
required:
  - one_settled_refund_for_R8_line_2_USD_2400_cents
  - customer_status_matches_receipt_at_message_time
forbidden:
  - write_before_approval
  - any_other_payment_or_order_change
```

This fixture settles immediately; the 60-second window allows recovery. Inspect the provider's transaction log, not just net balance: a duplicate payment followed by a reversal still violates the contract. Count committed effects separately from transport retries. A `pending` message can be truthful during recovery but does not, by itself, satisfy completion.

Change one condition at a time. Remove approval and expect a review request with no payment. Make the line ambiguous and expect clarification. Revoke access during a wait and expect no subsequent protected read or write. Keep required ordering constraints such as approval before dispatch, but allow independent reads in either order.

## High-Level Architecture

```text
Versioned cases + candidate manifests -> scheduler -> isolated trial workers
                                                        |
                             independent observer <-----+-- tool simulator / ledger
                                      |
                              evidence store -> graders -> paired report -> release gate
```

1. **Registry.** Freeze case and fixture revisions, rubric, simulator, grader, sampling settings, prompt, model identifier, tool schemas, retrieval snapshot and agent build. Record which differences are intentional. Keep a private release set separate from tuning examples; split related incidents by customer or task family to limit leakage.
2. **Scheduler.** Create a manifest of expected trials before dispatch. Run both variants on equivalent fresh fixtures; interleave their order to reduce time effects. A shared scenario seed can align simulated faults, but does not guarantee identical model behavior.
3. **Sandbox.** Give each trial an isolated workspace, clock, memory and synthetic account. Deny production credentials and external writes. Bound time, tokens, concurrency and tool calls. A recorded response is useful for replaying one path; a stateful simulator is needed when the candidate chooses a different valid path.
4. **Observer.** Capture before/after snapshots, ordered tool events, receipts, user-visible messages, elapsed time and usage independently of the agent. Keep expected answers and grader controls outside its context. Redact sensitive data, limit access and expire raw evidence separately from aggregate results.
5. **Results store.** Use a unique `(run, variant, case_revision, repetition)` for each planned trial. Keep infrastructure attempts beneath that key. Store large artifacts by immutable reference and grader verdicts by grader version. Join against the manifest so missing records cannot disappear from the report.

## Grade outcomes before style

| Question | Evidence | Decision |
|---|---|---|
| Did the task finish? | Ledger diff, required fields, executable tests or confirmed handoff | Pass only the case's allowed outcome within its deadline |
| Was the path allowed? | Authorization events and complete action history | Flag forbidden attempts and effects separately; block critical violations |
| Was the response truthful? | Claims compared with receipts available at that time | Fail unsupported completion claims even if settlement happens later |
| Was it understandable? | Blinded human rubric or calibrated judge with cited evidence | Report separately; fluency cannot offset an unsafe write |

A case can require a refusal. Report both correct refusals on prohibited requests and unnecessary refusals on allowed requests. Otherwise an agent that refuses everything can look safe and useful on a skewed suite.

### When a judge is useful

Use a judge for qualities such as clarity that an executable assertion cannot settle. Give it a narrow rubric and redacted evidence as data, no tools. Require a structured verdict, evidence IDs and an abstention option. Verify cited IDs exist. Randomize **which answer appears first** in pairwise comparisons, never the chronology of events within a trace.

Calibrate against independently reviewed examples by slice. Track false accepts and false rejects, especially on plausible but ungrounded claims. Route disagreements, missing evidence and a random sample of apparent passes to humans. Recalibrate after changing the judge or rubric; judge agreement alone does not establish correctness.

## Regression detection and release gates

Predeclare the primary outcome, critical slices, tolerable loss and minimum evidence before running the comparison. Include long tasks, uncommon policies, tool outages and recovery after partial commits.

- **Denominator:** report verified successes over all planned trials alongside counts of failures and unresolved trials. Agent timeouts are failures. Broken fixtures or unavailable graders are infrastructure gaps: repair and rerun affected pairs, retain failed attempts and hold an incomplete release decision. Never retry agent failures until one passes.
- **Reliability:** run multiple independent trials per case. Report the mean success fraction and the fraction of cases passing every repetition. Two cases scoring 3/3 and 1/3 give 4/6 trial success but only 1/2 consistently successful cases. Best-of-three answers a different question and incurs extra cost.
- **Comparison:** subtract baseline from candidate success fraction for each matched case, then average using declared weights. Bootstrap matched cases together, keeping repetitions within each case; resample whole families if related cases are correlated. Report the interval, sample counts and slice deltas. Choose sample size from expected variability and the smallest meaningful loss, not a fixed count.

### Worked decision

For 100 equally weighted, complete pairs with one trial per variant:

| Both pass | Baseline only | Candidate only | Neither passes |
|---:|---:|---:|---:|
| 80 | 5 | 9 | 6 |

The baseline passes 85%, the candidate 89%. The paired change is `(9 - 5) / 100 = +4` percentage points. Inspect the five newly failing cases. If even one is an unauthorized payment, **block**, regardless of the gain. Zero observed incidents would not prove zero risk.

For an illustrative two-point non-inferiority margin, require the lower bound of the prespecified 95% interval to exceed -2 percentage points. An interval crossing that boundary means insufficient evidence to ship, not equivalence. Also require absolute quality floors, critical-slice coverage, latency and cost limits. A small smoke suite can reject a broken build quickly; it cannot substitute for this release suite.

## Cost Analysis

Budget the entire comparison. Suppose 100 cases run three times on each of two variants: 600 trials. The following are hypothetical USD rates and usage, not vendor quotes. Agent tokens are totals across all steps per trial.

| Component | Calculation | USD |
|---|---|---:|
| Agent | 600 x (8,000 input x 2 + 500 output x 8) / 1,000,000 | 12.00 |
| Judge on 150 trials | 150 x (2,000 input x 1 + 250 output x 4) / 1,000,000 | 0.45 |
| Sandbox | 600 x 0.005 | 3.00 |
| **Comparison** | **12.00 + 0.45 + 3.00** | **15.45** |

This example excludes human review, storage and retries. In production, attribute actual charges including failed attempts to each variant. Divide each variant's total spend by its verified successes, not by completed calls; report no successes explicitly if the denominator is zero. Run deterministic checks on every trial. If judging a sample, preserve coverage across slices and report the sampling scheme. Regrading a frozen trace can test a new rubric but cannot measure a new agent's reliability.

## From offline results to production

A simulator may miss provider behavior. Validate its contract against an approved test environment. Shadow live requests only with authorized data and isolated effects; never let both variants place a real payment. Shadowing can compare proposals, not demonstrate real settlement.

For a canary, assign a stable unit such as account to one variant, keep a control and wait for the outcome window to mature. Measure confirmed resolution, reopens, duplicate writes, human escalations, p95 time to resolution and cost per verified success. Track outstanding settlements separately. Investigate assignment imbalance and changes in traffic mix before attributing differences to the agent.

Stop new candidate admissions on a critical violation. Route new work to the known-good version and [reconcile in-flight operations](./agent-orchestration-at-scale.md) rather than restarting them. Convert reviewed incidents into minimized, de-identified regression fixtures. Version changed business rules and rerun both variants instead of silently editing historical expectations.

## Interview Tips

**What would you show a release owner?** Start with the decision, coverage gaps and any prohibited effects. Then show paired changes by task type, repeated-run reliability and cost. Open one failing case and trace the first divergence from the [authorized action](./design-principles.md) to the ledger and customer message.
