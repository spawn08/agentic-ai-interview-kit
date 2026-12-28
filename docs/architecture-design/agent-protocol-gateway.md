---
title: Agent Communication Protocol (ACP) to A2A
description: Migrate BeeAI runs to A2A tasks and distinguish agent delegation from editor sessions and MCP tools.
last_verified: 2026-12-28
---

import DesignFlow from '@site/src/components/DesignFlow';

# Agent Communication Protocol (ACP) to A2A

**Interview prompt:** An IDE asks a coding agent to fix a build. An existing review service speaks BeeAI ACP. A new review vendor supports A2A. How do you switch vendors without losing a review or submitting it twice?

## Which ACP?

| Boundary | Contract | What the caller owns |
|---|---|---|
| Editor to coding agent | [Agent Client Protocol (ACP)](https://agentclientprotocol.com/protocol/v1/prompt-turn) | A session and prompt turn. The editor sends `session/prompt` and displays `session/update` notifications. |
| Application to existing BeeAI agent | [Agent Communication Protocol (ACP)](https://github.com/i-am-bee/acp/blob/main/docs/spec/openapi.yaml) | A run with input messages, optional session and sync, async or stream mode. |
| Client to independently operated agent | [Agent2Agent (A2A)](https://a2a-protocol.org/latest/specification/) | A message exchange, possibly a tracked task with artifacts. The remote agent owns execution. |
| Agent host to tool or context provider | [Model Context Protocol (MCP)](../core-concepts/model-context-protocol.md) | The host chooses which capabilities to expose and how to use the results. |

The [August 2025 Linux Foundation announcement](https://lfaidata.foundation/communityblog/2025/08/29/acp-joins-forces-with-a2a-under-the-linux-foundations-lf-ai-data/) and [BeeAI ACP repository](https://github.com/i-am-bee/acp) document **Agent Communication Protocol joining A2A**. That merger did not retire Agent Client Protocol or make the two wire formats compatible. For a new remote reviewer, negotiate A2A. Keep a legacy adapter only for services still accepting BeeAI runs.

## Follow one review across boundaries

<DesignFlow title="Trace a review across two protocols" stages={[
  ['Submit', 'The editor sends session/prompt. The host requests review of patch P at revision R.', 'Local operation 42', 'The gateway records the chosen adapter before A2A SendMessage. The reviewer returns task T in context C and asks for the target runtime.'],
  ['Clarify', 'The host relays the question with session/update. The user answers in a new turn.', 'Task T · context C', 'The answer is Python 3.12. The gateway looks up operation 42 and sends this answer with T and C instead of submitting another review.'],
  ['Return', 'The reviewer completes T. The gateway checks the artifact against P and R.', 'Verified review', 'The host publishes findings via session/update. If the editor has moved to a new patch, label this review stale.'],
]} failure="The editor closes while waiting for clarification." recovery="Keep operation 42 pending. After reconnect, authenticate the user, check ownership and fetch the task state before asking again." />

The diagram omits turn completions. An editor session can contain many operations. Store a tenant-scoped mapping from local operation to **peer identity, adapter version, remote run or task ID, context ID if present, input digest and last observed state**. Keep user identity separate from these routing IDs. Reauthorize every lookup. A reviewer may return findings, never permission to merge.

## Translate behavior, not field names

| BeeAI legacy contract | A2A v1 equivalent or difference | Gateway behavior |
|---|---|---|
| `POST /runs` selects `agent_name` and supplies `input` | Select a trusted Agent Card interface and send a message | Pin peer, version and binding. Validate accepted media types. Reject unsupported parts rather than silently dropping attachments. |
| Run ID and optional session ID | `SendMessage` can return a direct `Message` or a `Task`; `contextId` groups related exchanges | A direct answer has no task to poll. Validate it against the review contract. Do not invent a remote task ID. |
| `GET /runs/{run_id}` and run events | `GetTask` and optional streaming or push | After disconnect, reconcile known tasks with the peer. A closed stream alone is not completion. |
| `awaiting` and resume | Input required and authentication required have different meanings | Ask the user for missing business input. Route authentication through the approved identity flow, not the conversation. |
| Cancel request, `cancelling`, `cancelled` | `CancelTask` can fail or race completion | Track local cancellation intent separately. Read final state before reporting the outcome. |
| Completed run output | Task artifacts or direct response parts | Preserve provenance and content type. Validate patch digest before displaying findings. A new revision needs a new review, not a message to a terminal task. |

**Hardest timeout:** The first submission times out before the peer returns an ID. A2A permits, but does not require, deduplication by `messageId`. `GetTask` cannot help without a task ID. Persist the original request identity, consult the peer's lookup or deduplication contract, and otherwise mark the submission uncertain. Do not fail over blindly to the other vendor. A local unique key cannot prevent two remote executions.

## Cut over without double execution

1. Replay sanitized fixtures through both decoders offline. Cover a direct answer, a multi-part artifact, a paused review, a duplicate update and cancellation racing completion. Assert the same user-visible meaning, not byte equality.
2. Allowlist service identities and destinations. Treat card metadata as discovery, not authorization. Send only the approved diff and scoped credentials for the selected audience. Verify callback origin and task ownership before accepting updates.
3. Route a small cohort of **new** operations to A2A. Keep each in-flight operation on its original adapter through terminal state. On rollback, stop assigning new work to A2A but continue reconciling its pending tasks.
4. Compare task completion, unmatched callbacks, unresolved submissions, duplicate reviews and time waiting for input by adapter. Retire the old path only after outstanding runs and delayed notifications are accounted for.

**Interview follow-up:** If the IDE closes, which work survives? An explicit background review belongs to the [durable run](./persistent-agents.md), not the network connection. Canceling an editor turn is distinct from canceling a remote task. Define that mapping in product policy and test reconnects against the stored operation.

See [A2A objects and bindings](../core-concepts/agent-interop-protocols.md) and [internal message patterns](./multi-agent-communication.md).
