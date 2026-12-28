---
title: Incident exercise — scope a disclosure
description: Reconstruct a synthetic incident from conflicting logs, bound the impact and decide when an agent can resume work.
last_verified: 2026-12-28
---

# Incident exercise: scope a disclosure

**15-minute panel exercise.** An internal case assistant may send a case category to an approved analytics service. Notes are restricted. At 09:12 a privacy reviewer reports that a new exporter included a notes field. Six synthetic records are in the review window. The exporter also receives scheduled summaries.

Your job is to brief the incident lead. Determine what is known, what remains uncertain and what work can continue. A model-generated timeline is a draft; the evidence below is the source of truth for this exercise.

## Round 1 · Contain without losing evidence

| Time | Observation |
|---|---|
| 09:00 | Exporter v8 begins serving one cohort. The previous release remains active elsewhere. |
| 09:12 | The reviewer reports the field mismatch. |
| 09:14 | Web exports stop. Queue consumers use a separate deployment. |
| 09:18 | The integration owner disables both paths and confirms no new outbound requests from either path in a controlled check. |
| 09:20 | The processor acknowledges a request sent at 09:13. |

**Ask before reading further:** Is 09:14 a defensible containment time? Does the late acknowledgement prove a new transfer after 09:18?

<details>
<summary>Incident lead's decision</summary>

Use 09:18 as the first demonstrated stop for new dispatches, six minutes after the report. Preserve the qualification: requests already in flight can still settle. Correlate the 09:20 acknowledgement with the original dispatch ID rather than treating the receipt time as a new send. Pause queued retries and hold the affected cohort. Continue unrelated case work only if it cannot use the exporter.

The integration owner stops transfers. The evidence custodian preserves restricted originals and records who accessed them. Privacy and legal owners decide notification obligations. A support copilot may draft an update from approved facts but cannot release it.

</details>

## Round 2 · Count records, not log lines

Assume the export ledger covers every possible path in this exercise. A receipt means the processor accepted the identified payload, not that a person viewed it. A notes field here is nonempty and restricted. The last two rows refer to the same case.

| Case | Outbound evidence | Destination evidence |
|---|---|---|
| A | Notes included | Accepted |
| B | Notes included | Missing receipt |
| C | Blocked before send | None |
| D | Category only | Accepted |
| E | Field manifest missing | Accepted |
| F | Notes included | Accepted |
| F | Same payload retried | Accepted |

**Your answer:** Give a lower and upper bound for unique cases with restricted data received. Which evidence would narrow it?

<details>
<summary>Compare the impact statement</summary>

**Two confirmed, up to four within this ledger.** A and F are confirmed. B may have arrived; E arrived but its field set is unknown. C was blocked; D carried only permitted data. F counts once for affected cases but twice for transfer events. Ask the processor to reconcile B and the release owner to recover E's field manifest. If a path or time window is missing, four is no longer a defensible upper bound for the incident.

A useful update: “New exports were paused at 09:18. We confirmed restricted fields in two distinct cases and are investigating two more. Processor retention and downstream access remain unconfirmed.” Do not claim the data was read or deleted without separate evidence.

</details>

## Round 3 · Restore service

| Gate | Required evidence | Owner |
|---|---|---|
| Correct the data contract | An explicit category-only serializer; restricted fixtures never leave either path | Application team |
| Review queued work | Previously serialized jobs quarantined; eligible work rebuilt from current grants and allowed fields | Workflow owner |
| Confirm processor handling | Retention, onward transfer and deletion status recorded separately from local remediation | Privacy owner |
| Reopen gradually | Authorized synthetic export succeeds, prohibited export is denied, ledger reconciles and stop control works | Incident lead |

**Score one point each** for naming both execution paths, separating send from receipt time, counting unique cases, bounding uncertainty and requiring evidence for recovery. Repeat the exercise with a missing queue ledger. What conclusions must change?

Further reading: [NIST SP 800-61 Rev. 3](https://csrc.nist.gov/pubs/sp/800/61/r3/final), [public incident reports and their limitations](../architecture-design/security-considerations.md#lessons-from-public-incidents), and [observability design](../architecture-design/observability-and-tracing.md).
