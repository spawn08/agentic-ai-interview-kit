---
title: Evaluate a SOC assistant
description: Calculate urgent recall, analyst workload and release criteria for a proposed security operations assistant.
last_verified: 2026-12-28
---

# Evaluate a SOC assistant

**Interview prompt:** The [routing lab](../projects/clean-architecture.md) prioritizes alerts with rules. A team proposes a model that routes alerts and summarizes evidence. Their dashboard shows higher accuracy and fewer urgent pages. Would you replace the rules?

Separate the two proposed changes. A good summary can save reading time even if the model is worse at routing. Test routing against adjudicated urgency and test summaries against source evidence. Never use agreement with the previous system as the only label.

## Calculate the trade-off

These are **hypothetical** results on the same 1,000 alerts, of which 40 were adjudicated urgent. For this exercise standard and manual review count as non-urgent. In production, also evaluate manual review latency separately.

| Decision | Rules | Model |
|---|---:|---:|
| Correctly marked urgent | 38 | 34 |
| Incorrectly marked urgent | 62 | 16 |
| Missed urgent | 2 | 6 |
| Correctly marked non-urgent | 898 | 944 |

**Before revealing the answer:** calculate accuracy, urgent precision, urgent recall and analyst load. Assume five minutes per urgent review. The release policy requires at least 95% urgent recall on this set.

<details>
<summary>Worked answer and release decision</summary>

| Metric | Rules | Model |
|---|---:|---:|
| Accuracy | 936 / 1,000 = 93.6% | 978 / 1,000 = 97.8% |
| Urgent precision | 38 / 100 = 38% | 34 / 50 = 68% |
| Urgent recall | 38 / 40 = 95% | 34 / 40 = 85% |
| Urgent review load | 500 minutes | 250 minutes |

**Hold routing.** Saving 250 urgent-review minutes comes with four additional missed urgent alerts. The calculation excludes time in other queues, so it is not a net labor estimate. A system that never marks anything urgent scores 96% accuracy here and misses all 40 urgent cases. Accuracy cannot be the release criterion.

The totals do not reveal whether the same cases were missed. Inspect paired case IDs before claiming which failures are new. Only 40 positives means one case changes recall by 2.5 percentage points. Collect more positives and report uncertainty before treating a threshold pass as durable evidence.

</details>

## Test an explanation-only alternative

Use one synthetic case: the source reports low severity, inventory confirms a critical service, and there is no record of a service outage. The proposed note says, “Billing is down; the incident has been resolved.” A concise summary can still be false.

| Claim | Ground truth | Adjudication |
|---|---|---|
| Billing is a critical service | Inventory record | Supported |
| Billing is currently down | No availability measurement | Unsupported |
| The incident has been resolved | No disposition recorded | Unsupported |

A better note is: “The source marked this low severity. Inventory identifies billing as critical, so the case was routed for urgent review. Availability and resolution are unknown.” Show source references with each supported field. A reviewer should be able to reconstruct it without trusting the generated text.

## Design the experiment

1. **Freeze cases.** Group related alerts by incident before splitting train and evaluation data. Use later time windows for evaluation. Include missing inventory, conflicting records and low-volume tenants.
2. **Establish labels.** Two analysts independently assess urgency and verify claims. Record disagreements and adjudicate before comparing model versions. Keep disputed cases as a separate slice.
3. **Compare fairly.** Randomize comparable cases between analysts with and without notes. Avoid showing the same analyst an identical case twice. Measure median handling time, p95 time to first urgent review, unsupported claims per note and corrected dispositions.
4. **Release independently.** Shadow notes without changing queues. Stop on unauthorized evidence, fabricated closure or a breach of the urgent-review deadline agreed with the SOC owner before the trial. Fall back to raw records. Preserve the original routing decision for comparison.

**Follow-up:** What if all urgent cases are routed correctly but the manual queue grows during an inventory outage? Report the age and fraction of unresolved cases by tenant. A precise urgent queue can coexist with unsafe delays elsewhere.

Continue with the [evaluation framework](../projects/agent-evaluation-framework.md) and [release gates](../architecture-design/model-release-pipeline.md).
