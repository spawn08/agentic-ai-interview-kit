---
sidebar_position: 8
title: "Enterprise AI safeguards"
description: "Decide what AI workflows can read, disclose and change. Assign owners, test controls and recover safely from incidents."
last_verified: 2026-12-28
---

# Enterprise AI safeguards

[System design map](./design-map.md) · [Enterprise action gateway](./enterprise-action-gateway.md)

**The model proposes. Services enforce permissions. The destination confirms the outcome.** A support assistant may look up an assigned order, draft a reply and propose a refund. These are separate permissions. A correct answer does not authorize sending the reply or moving money.

## Decide what can ship

Before launch, the business owner records purpose, affected people, tenants, data classes, providers, destinations, maximum loss per operation and per day, and a manual fallback. Name an on-call owner who can suspend the workflow without a model deployment. If ownership or scope is unclear, use synthetic data in a test environment only.

| Capability | Default decision | Evidence required to enable it |
|---|---|---|
| Read internal records | Only records the caller may access now | Data owner signs off on tests for revoked access and tenant isolation |
| Draft advice | Show sources and uncertainty; defer consequential decisions to qualified reviewers | Product owner provides reviewed examples, disagreement cases and an escalation queue |
| Send externally or change state | Require a named destination, bounded operation and receipt | Service owner demonstrates policy enforcement, duplicate prevention and reconciliation |
| Irreversible or high-impact decision | Keep execution manual unless explicitly approved for automation | Risk owner documents residual harm, independent review, appeal path and approval expiry |

Apply the strictest relevant row. Even a read-only assistant needs disclosure controls if it sends data to an external model. Revisit approval when the model, data source, permissions, provider terms or affected population changes.

## Lessons from public incidents

These are **first-party production reports**, not independent forensic findings. The last column proposes local checks, not claims about the providers' controls.

| Primary report and date | Reported scope and limits | Check locally |
|---|---|---|
| [OpenAI on the Axios compromise](https://openai.com/index/axios-developer-tool-compromise/) · 10 Apr 2026 disclosure | Following a third-party developer library compromise, OpenAI announced precautionary macOS certificate changes. It reported no evidence of user data access or altered software. | Trace each shipped agent, desktop client and connector to its build inputs. Rehearse replacing an affected release and verifying fleet adoption. |
| [Vercel security bulletin](https://vercel.com/kb/bulletin/vercel-april-2026-security-incident) · Apr 2026 incident | Vercel traced unauthorized access to a compromise of Context.ai, a third-party AI tool used by an employee. Its review expanded beyond the initially identified customers. This does not establish a model failure. | Inventory employee-connected AI tools alongside production integrations. Confirm IT can suspend each connection and identify affected accounts. |
| [OpenAI on Mixpanel](https://openai.com/index/mixpanel-incident/) · 26 Nov 2025 disclosure, clarified 19 Dec | OpenAI reported limited analytics data at its provider involving some API users and a limited group of ChatGPT users. It excluded chats and API requests from exposure. | Review analytics separately from prompt storage. Compare exported fields with the approved list and identify recipients. |
**Availability and quality incidents are different from security breaches.** They still matter when automated decisions depend on the affected component.

| Primary report and date | Reported scope and limits | Check locally |
|---|---|---|
| [GitHub availability report](https://github.blog/news-insights/company-news/github-availability-report-april-2026/) · 22 Apr 2026 incident | A configuration change disrupted database connectivity. Copilot Chat on GitHub.com and Cloud Agent were unavailable; preview memory was unavailable to agent sessions. This is an availability report, not evidence of disclosure. | Withhold writes when required approval history is unavailable. Test the manual queue. |
| [Anthropic postmortem](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues) · 17 Sep 2025 disclosure | Three infrastructure bugs intermittently degraded Claude response quality in August and early September. The report does not establish harm to any particular downstream workflow. | Run fixed business cases by serving route and version. Compare quality with a known-good baseline even when requests succeed. |
| [OpenAI on sycophancy](https://openai.com/index/sycophancy-in-gpt-4o/) · 29 Apr 2025 disclosure | OpenAI rolled back an overly agreeable ChatGPT update. This is a behavior regression, not a measured enterprise error rate. | Test whether the assistant corrects mistaken assumptions. Do not use satisfaction alone as a release gate. |

**Research, not an incident:** [AgentDojo](https://arxiv.org/abs/2406.13352) (revised 24 Nov 2024) evaluates agents in a benchmark. Models also failed ordinary tasks without interference. Measure legitimate task completion separately from policy violations; benchmark results do not estimate production incident frequency.

## Run a connector incident tabletop

**Scenario:** A vendor reports possible exposure in a service used by both employee assistants and a scheduled research job. The vendor cannot yet name every affected tenant. Your business owner wants to keep the job running.

1. **Draw the data path.** Inventory the enterprise app, individually approved connections, scheduled workers, analytics recipients and downstream indexes. Ask which workloads still run when the employee signs out. Record the last known clean release and the earliest plausible exposure time.
2. **Choose the smallest safe shutdown.** Suspend the integration centrally, including queued retries. Confirm the stop with a synthetic request. Continue unrelated local work only if it cannot forward data through the affected service. Give staff a manual intake path.
3. **Reconstruct impact.** Join the access decision, outbound transfer record and destination acknowledgement by request ID. A permitted read does not establish disclosure. A missing acknowledgement does not establish safety. Preserve an explicit unknown category for gaps in logging.
4. **Prove recovery.** Use a reviewed replacement with narrower data fields. Verify revoked users cannot retrieve old results, including cached ones. Reconnect one test cohort, monitor exports and obtain independent sign-off before resuming scheduled jobs.

**Exercise output:** an owner for every connection, a time-bounded list of potentially affected records, a stop-time measurement, a decision log and an expiry date for each temporary exception. Repeat after changing a connector's permissions or processor.

## Enforce safeguards at each boundary

### Prompt Injection (LLM01)

Direct instructions come from users. Indirect instructions can appear in retrieved documents, tool results or saved memory. Treat them as content, never as policy. Label sources, separate instructions from evidence and give a summarizer no write authority. A detector can flag material for review; a clean score cannot grant permission.

| Boundary and owner | Enforced rule | Proof to retain |
|---|---|---|
| Identity · access team | Derive actor, workload and tenant from authenticated context. Limit delegation to the intersection of user rights and workflow scope. | Decision ID, scope, expiry and policy version |
| Retrieval · data owner | Filter by tenant and record permissions before retrieval. Recheck before display; partition caches by access scope and invalidate on changes. | Source versions and a test showing a revoked record disappears from results and cache |
| Memory · application owner | Separate temporary context from durable facts. Require provenance, purpose and expiry for saved facts; never persist authority as a preference. | Write decision and deletion checks across memory, indexes and derived copies |
| Model and analytics providers · privacy lead | Route only approved fields to permitted regions and providers. Verify retention, training use, subprocessors and deletion terms before sending personal data. | Data-flow inventory, contract review and sampled export checks |
| Model and tool releases · platform owner | Pin reviewed artifacts and schemas. Reapprove permission changes; stage releases against a known-good version. | Version manifest, approval, evaluations and rollback drill |

### Least Privilege for Tools (LLM06)

Expose narrow operations such as `propose_refund`, not general administrative access. Apply the same gateway policy to background jobs and delegated agents. Check current ownership, refundable balance, tenant limits and destination. If policy is unavailable, pause writes; allow only reads that can still be authorized independently.

For a refund above the tenant limit, show a separate approver the exact order, amount, currency, destination and reason from trusted records. Bind approval to the actor, tenant, operation, arguments, record version and expiry. Recheck before committing. A changed amount requires new review. The [gateway walkthrough](./enterprise-action-gateway.md) covers destination-side deduplication and a worker crash after payment.

### Tool Sandboxing (LLM06)

| Workload | Isolation and limits | Stop condition |
|---|---|---|
| Record lookup | Read-only service with fixed queries and a result cap | Deny out-of-scope records; stop at the cap |
| File processing | Disposable worker, read-only inputs, no network by default, bounded CPU, memory and time | Terminate on limit; quarantine unreviewed output |
| Untrusted computation | Dedicated isolated VM or managed equivalent, no shared workspace or production identity, explicit outbound destinations only | Refuse scheduling if isolation cannot be established |

The runtime owner caps steps, parallel jobs, elapsed time and spend across the **whole request**, including retries and child tasks. Reserve budget before dispatch. Stop new work on exhaustion and report partial results without claiming completion.

### Input/Output Filtering (LLM05)

Validate typed fields, ranges, recipients and business rules outside the model. Render text as inert content. Before sending, check that the audience may receive each data class; remove unnecessary personal information and block uncertain transfers. For consequential claims, verify that cited records support the answer and are current. Show conflicting evidence to a reviewer instead of choosing silently.

## Contain and recover

**Page the incident commander immediately** for suspected cross-tenant disclosure, unauthorized actions or duplicate financial postings. Do not wait for a confirmed count. If scope is unknown, suspend the shared capability until isolation is demonstrated.

| Phase | Accountable owner | Action and exit evidence |
|---|---|---|
| Contain | Platform on-call | Disable the affected connector, release or write path. Pause queues, retries and scheduled jobs. Verify a test request is denied and record the last accepted operation. |
| Scope | Security lead | Preserve restricted, time-stamped decision logs, provider notices, release manifests and receipts. Separate confirmed effects, possible exposure and gaps by tenant and time window. |
| Notify | Privacy and legal lead | Assess contractual and jurisdictional duties from the applicable trigger time. Record deadlines, decisions, recipients and updates. Give support a verified fallback message. |
| Repair | Service owner | Restore a reviewed version, invalidate affected caches and rebuild derived data from approved sources. Reconcile against the destination, not model transcripts. |
| Reopen | Incident commander | Require business sign-off, passing regression checks, accounted-for pending work and a tested stop control. Restore reads first, then limited writes for one cohort. Stop again on any repeat violation. |
| Follow up | Risk owner | Document impact, remaining uncertainty and customer remediation. Assign corrective actions and deadlines; repeat the drill before closure. |

**Example: a refund times out.** Mark it `unknown`, display “pending verification” and query the ledger by the original operation ID. Attach an existing receipt rather than paying again. Retry only with current authorization and a still-valid destination deduplication guarantee. Otherwise assign manual reconciliation. Rolling back a model cannot reverse a payment; any compensating transaction needs separate authorization.

## Measure and prove the controls

These are **example thresholds**, not industry benchmarks. Agree on them before launch. Segment by tenant, workflow and release; report counts alongside rates and mark empty samples as no data.

| Signal and window | Example trigger and response | Owner and evidence |
|---|---|---|
| Confirmed unauthorized disclosures or writes, continuous | Any event: suspend affected capability and investigate | Security · access decisions and destination records |
| Completed writes with linked authorization and receipt / all destination writes, hourly | Below 100%: pause affected path and reconcile missing records | Operations · independent ledger comparison |
| Oldest unresolved operation, continuous | Over 15 minutes: page reconciliation owner; do not automatically resubmit | Payments · pending queue and disposition log |
| Correctly completed authorized cases / authorized cases tested, per release | Drop over 2 percentage points on the same reviewed set: hold rollout | Evaluation lead · paired results and reviewer notes |
| Time from alert to verified suspension, each drill | Over 10 minutes: repair stop control before expanding access | On-call lead · alert, suspension and denial timestamps |

Store a correlation ID, pseudonymous actor and tenant references, policy and release versions, decision reason, approval reference, destination receipt and timestamps in a restricted, tamper-evident audit store. Avoid raw prompts, personal records and credentials in routine logs. Set retention and deletion schedules with privacy counsel, document legal holds and audit access to evidence.

**Release drill:** With synthetic records, demonstrate that an authorized lookup succeeds, a revoked lookup fails, a changed refund waits for review and an interrupted payment produces only one posting. Disable the connector and verify queued work stays paused. Attach results, named sign-off and fallback instructions to the release record.
