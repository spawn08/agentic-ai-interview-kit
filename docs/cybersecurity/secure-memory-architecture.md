---
title: Secure memory architecture
description: Design scoped checkpoints, durable facts and derived indexes with independent read, write and deletion controls.
last_verified: 2026-12-28
---

# Secure memory architecture

A customer corrects a delivery preference. The next turn uses the correction, but a week later an older summary restores the original address. Deleting a chat message did not invalidate the checkpoint, summary or retrieval cache. **Which copy decides what is true?** For delivery, the customer profile service does. The agent should remember a reference and fetch the current value when authorized, not maintain another address book.

## Separate memory by purpose

| Store | Valid use | What cannot be inferred |
|---|---|---|
| Turn buffer | Temporary evidence for one response | A successful lookup on the previous turn is not proof for this turn. |
| Thread checkpoint | Resume a specific workflow | Possession of a thread ID does not authorize access. |
| Preference ledger | Explicitly confirmed, reversible user choices | A document or generated summary cannot grant permissions. |
| Search index and answer cache | Rebuildable derivatives | A similarity score or cache hit is not a current access decision. |

```mermaid
flowchart TD
  I[Session and purpose] --> G[Memory service]
  G -->|propose typed fact| V{Allowed field and confirmed source?}
  V -->|no| X[Discard or request confirmation]
  V -->|yes| L[Versioned fact ledger]
  L -->|change stream| D[Summary and index workers]
  D --> C[Derived candidates]
  G -->|scoped search| C
  C --> R{Current source version and access?}
  R -->|yes| P[Minimal prompt context]
  R -->|stale or unknown| F[Omit and refetch]
  L --> R
```

## Walk a correction through storage

Use synthetic preference `language=fr` at version 12. The ledger records a tenant, subject, purpose, field, source event, confirmation state, version, effective time and expiry. The authenticated service supplies the namespace. The model proposes a typed value only. Restrict length and accepted values, and prohibit authority, role and payment fields. Store sensitive values separately from operational IDs.

1. **Write.** Show the proposed change and its scope to the customer. Compare the expected version with the current version. A delayed write based on version 11 conflicts rather than overwriting 12. Deduplicate repeat confirmations by originating event ID.
2. **Derive.** A summary records its input versions and earliest expiry. If one input is restricted, treat the summary as restricted too. A worker checks source versions again before publishing; an old queue item cannot resurrect a deleted preference.
3. **Read.** Restrict the search namespace before retrieval. Authorize candidates against current ledger state before including text. Recheck at delivery for sensitive content. A missing policy response is not a match. Omit optional personalization or pause a required operation.
4. **Forget.** Record a tombstone at version 13 and deny reads immediately. Invalidate checkpoint projections, embeddings, summaries and answer caches by source ID. Keep a deletion receipt with counts, not the erased value. Reapply tombstones after backup restore before enabling traffic.

Shared indexes are cheaper, but every filter, cache key and repair job must preserve isolation. A physically separate store can simplify residency and key ownership for a restricted tenant. It still needs per-user checks. Neither design makes retrieved text trustworthy instructions.

## Prove isolation without a model

Use [support's local graph](../projects/customer-support-agent.md) to observe evidence clearing and [RAG retrieval](../projects/production-rag-engine.md) to identify the gap between candidate selection and context assembly. Add a recording prompt adapter in a test deployment. Assert on its inputs, not just the final prose.

| Test | Expected observation |
|---|---|
| Same thread label in two tenants | Two independent checkpoint keys; neither tenant sees the other's marker. |
| Correct a fact while a summary job is paused | Old worker cannot publish over the new version; cached old summary is withheld. |
| Delete after retrieval but before generation | No deleted text enters the recorded prompt. If already sent, record prior egress and stop delivery. |
| Restore a backup taken before deletion | Reads remain disabled until the deletion ledger catches up. |

**Operational decision:** Measure time from accepted deletion to denial separately from time to physical purge. Page the memory owner on any successful stale read. Escalate overdue physical removal to the data steward under the [governance policy](./data-governance.md).
