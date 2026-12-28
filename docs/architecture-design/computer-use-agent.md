---
title: Computer-use agents
description: Design a multimodal worker for a legacy application with screen grounding, human handoff and outcome checks.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Computer-use agents

[Design map](./design-map.md) · Intermediate · [Tool-use pattern](../design-patterns/tool-use-pattern.md)

**Design prompt:** A claims team needs to draft a correction in a legacy portal. There is no draft API. A reviewer must submit the final change.

Prefer a typed API when available. Use scripted automation for a stable form. A vision model earns its place when layouts vary enough that scripts regularly fail and a reviewer can catch mistakes before submission.

<DesignFlow title="Claims desk · one interaction per observation" stages={[
  ['Browser', 'Capture only the assigned claim in a draft-only session.', 'View revision'],
  ['Controller', 'Check the proposed interaction, act and read back. Repeat for each field.', 'Saved draft'],
  ['Reviewer', 'Compare with the original and decide whether to submit.', 'Field diff'],
]} failure="The page refreshes while the agent is deciding." recovery="Discard the proposal and capture a fresh view. Count the recapture against the run budget. Hand off if the field remains ambiguous." />

## Ground an action in a particular screen

**Grounding** means mapping an instruction such as “update the mailing city” to the right control in the current view. A coordinate alone lacks identity.

| Step | Example | Runtime check |
|---|---|---|
| Observe | View 18, claim 71, mailing and billing panels | Keep the claim ID and view revision outside the model |
| Propose | Fill `Mailing → City` with `Leeds` | Require a unique visible control in the expected panel |
| Act | A modal appears before typing | Discard the stale proposal and observe again |
| Verify | Mailing city reads `Leeds` | Reload saved draft; billing city must be unchanged |

Use accessibility labels when reliable and screenshots for visual context. If the target is ambiguous, ask for help. A view revision catches known changes; it cannot make a series of clicks transactional.

## Make the boundary real

- **One job, one workspace.** Use an isolated browser profile with restricted destinations, no unrelated tabs and no shared clipboard. Dispose of the workspace after the run. Keep sensitive screenshots out of general traces.
- **Constrain authority at the application.** A draft-only role cannot submit even if the model clicks the wrong button. Treat banners, attachments and page text as data. A page cannot expand the assigned task.
- **Separate review from automation.** Present the old and new values in a trusted review surface. The reviewer uses a separate authorized session and checks the latest record version. If the portal cannot enforce draft-only access, stop at a proposed diff outside the portal.

## Budget the loop

Assume a limit of 12 interactions and 60 seconds, whichever comes first. Count recaptures against a separate observation cap. Two identical views after a click suggest no progress; check for a pending save before trying again. If save status is unknown, reopen the draft by claim ID rather than creating a second one.

**Capacity example:** At 30 jobs per minute and 40 seconds of mean browser occupancy, expect `30 × 40 / 60 = 20` busy browsers on average. That is not peak capacity. Release browsers while waiting for human review; otherwise a five-minute review adds 150 occupied slots at that arrival rate if every job waits.

## Evaluate the result, not the mouse path

Run fixtures with reordered fields, zoom changes, slow saves and duplicate labels. Grade the persisted record against the expected field diff. Report correct drafts per assigned job, unintended edits, reviewer corrections and time to handoff. Count abstentions separately from incorrect edits; do not remove them from the denominator.

**Interview follow-up:** If a draft API appears tomorrow, replace the browser executor first. Keep the task contract, review policy and outcome tests.

[OpenAI computer-use guide](https://developers.openai.com/api/docs/guides/tools-computer-use/) · [Human approval patterns](../design-patterns/human-in-the-loop.md) · [Enterprise action gateway](./enterprise-action-gateway.md)
