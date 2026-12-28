---
sidebar_position: 3
title: "Project: Code Assistant Agent"
description: "Build a code assistant agent with custom implementation — repo indexing, context building, multi-file editing, and test-driven iteration"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/config.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/indexer.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/context_builder.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/file_editor.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/agent.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/main.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/check_editor.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/code_assistant/fixture/test_calc.py';

# Project: Code Assistant Agent

Build a CLI that fixes a failing test in a disposable two-file Python project. You will inspect the proposed edits, run the test and check what happens when an edit cannot be applied. For IDE integration, isolation and release checks, see the [code assistant design](../architecture-design/code-assistant.md).

## Runtime architecture

```mermaid
flowchart TD
  subgraph Local[Assistant process]
    A[main.py] --> I[indexer.py]
    I --> C[context_builder.py]
    C --> P[agent.py - propose and ask]
    P -->|approved| E[file_editor.py - apply]
    E -->|ambiguous match| R[file_editor.py - rollback]
  end
  I --> V[Local Chroma index]
  P --> M[Hosted model]
  E --> W[Disposable checkout]
  W --> T[Pytest subprocess]
  T -. failed and retries exhausted .-> R
  R --> W
```

Read the diff and the test result separately. Rollback restores editor-managed files, not subprocess side effects. `check_editor.py` exercises restoration in a temporary folder.

## Enterprise design deep dive: who can change the checkout?

### Work backward from an acceptable patch

For the fixture below, `add(2, 3)` returns `-1`. A maintainer wants `5`, an unchanged `test_calc.py` and a diff against the exact revision that failed. A manual one-line change and pytest are the right baseline. Even a constant `return 5` passes this test. Add an independent case such as `add(-2, 1) == -1` before judging the repair.

Use retrieval when the ticket names a symptom rather than a file. Compare it with searching the traceback and symbol names first. `ContextBuilder` ranks files from up to 15 matching chunks and expands imports and test counterparts. That can find a caller the ticket never mentions, but the 12,000-token source budget can still omit the failing function. Measure whether the correct file actually reached the planner before tuning the model.

### Follow one repair through the trust boundaries

| Decision | What the CLI does | Production owner and rule |
| --- | --- | --- |
| What may be read? | `RepoIndexer.index` rebuilds `repo_index`; source chunks go to the embedding provider. | The repository service authorizes the requester and pins a commit. Filter files before embedding, isolate indexes by tenant, repository and revision, and expire them with access. |
| What may change? | `CodeAssistant._plan` proposes `PlannedChange` objects. `_apply_edits` asks for approval for each batch, including repairs. | The maintainer approves a diff bound to the base commit. The workspace service rejects stale approvals and changes outside approved paths, including protected tests. Source comments and model output cannot widen access. |
| What counts as success? | `_test` runs a local command. A pass clears backups and leaves edits in place. Failure output can enter a repair prompt. | CI runs a fixed suite from a trusted revision in a disposable worker without credentials or network. Redact diagnostics before model calls. Return a patch and test evidence; only the repository owner can merge. |

**Failure drill.** Approve two edits in a disposable copy. Let the first succeed and give the second a search string that occurs twice. `FileEditor.apply_edit` rejects the ambiguous match, `_apply_edits` raises and `run` calls `rollback` in `finally`. Assert the first file is byte-identical and the test runner was never called. Now consider a worker killed after the first write: in-memory backups cannot help. In production, expire its workspace lease, discard the checkout and restart from the pinned commit without publishing a partial diff.

**Capacity example.** At 20 repairs/minute and 3,000 chunks per checkout, rebuilding in batches of 100 means `20 × 30 = 600` embedding requests/minute before task embeddings. Reuse authorized, unchanged chunks by content and model version. Separately, three test attempts at the 120-second timeout consume up to 360 seconds of test time per repair. Sustaining that scenario takes `20 × 360 / 60 = 120` concurrent test slots, excluding setup. Queue excess work per tenant rather than skipping tests.

### Extract a package without changing the CLI contract

Proposed layout under `src/code_assistant/`, not extra files required by the exercise. Keep dependencies pointing inward: the use case defines the interfaces; the CLI supplies implementations.

| Target module | Move or split from the demo |
| --- | --- |
| `domain/patch.py` | Keep `PlannedChange` and `EditOperation` as values. Extract the unique, nonempty replacement rule from `FileEditor` into a pure function. |
| `application/repair.py`, `application/ports.py` | Move the bounded loop from `CodeAssistant._run` here. Inject context, planner, approval, workspace and test-runner interfaces instead of constructing clients or prompting. |
| `adapters/retrieval.py`, `adapters/model.py` | Wrap `RepoIndexer` and `ContextBuilder`; isolate `_call_llm_json`, `_plan` and `_analyze_error` behind the planner interface. |
| `adapters/workspace.py`, `adapters/runner.py`, `cli.py` | Start with `FileEditor` and `_test` as local adapters. Move `input` and wiring to `main`; load settings there rather than in domain imports. |

**Migration and release tests.** First port `check_editor.py` to `tests/unit/test_patch.py` and use fake approvals and test results to cover rejection, an empty plan and the three-attempt limit. Next run the isolated worker against throwaway repositories in `tests/integration/test_workspace.py`; kill a worker and verify the original checkout never changes. Finally run in suggestion-only mode on historical failures. Compare protected-suite passes per ticket and reviewer acceptance with traceback search, tracking queue time and attempts by revision. Disable patch publication on any protected-file change; retain only run IDs, diff digests and verdicts in operational logs.

## Build path

Start at the repository root with a fresh Python 3.11 environment. The files below are included in the checkout. Stay in the project directory after installation.

Use a disposable, isolated development environment with Python 3.11 or 3.12. Keep the assistant, its virtual environment and `.env` **outside** the target directory. Only index synthetic files: source chunks, the task and test errors go to OpenAI. Pytest executes local code with your process privileges. The review prompt is not a sandbox.

```bash
cd examples/code_assistant
python -m pip install -r requirements.txt
```

Create `.env` next to `config.py`. Choose a chat model supporting JSON object mode and temperature, plus an embedding model.

```bash
OPENAI_API_KEY=your-key
AGENT_MODEL=your-chat-model-id
AGENT_EMBEDDING_MODEL=your-embedding-model-id
```


## Implementation

### Step 1: Configuration and Utilities

<CodeBlock language="python" title="config.py">{source1}</CodeBlock>

---

### Step 2: Repo Indexer

<CodeBlock language="python" title="indexer.py">{source2}</CodeBlock>

---

### Step 3: Context Builder

<CodeBlock language="python" title="context_builder.py">{source3}</CodeBlock>

---

### Step 4: File Editor

<CodeBlock language="python" title="file_editor.py">{source4}</CodeBlock>

---

### Step 5: Agent Loop (Planner + Editor + Tester + Error Analyzer)

<CodeBlock language="python" title="agent.py">{source5}</CodeBlock>

---

### Step 6: Run the Assistant

<CodeBlock language="python" title="main.py">{source6}</CodeBlock>

## Verify edits without a model

Run `python check_editor.py`; expect `Rollback OK` and no lasting files.

<CodeBlock language="python" title="check_editor.py">{source7}</CodeBlock>

## Run a failing test through the CLI

Use a disposable copy of the bundled fixture. Its `calc.py` subtracts instead of adding. This test should initially fail:

<CodeBlock language="python" title="fixture/test_calc.py">{source8}</CodeBlock>

```bash
python -m pytest -q fixture
python main.py --repo fixture --task "Fix add in calc.py without changing tests" --test-command "python -m pytest -q"
python -m pytest -q fixture
```

Expect **one failure** first (`-1` rather than `5`). The CLI should index two files. Approve only a change from subtraction to addition in `calc.py`. Reject any change to the assertion. A successful run lists `calc.py`, exits zero and leaves **one passing test** when you rerun pytest. Inspect both files; a passing suite alone does not establish that the requested change was made.

## Limits and failure checks

- Decline a proposed fix or supply a missing search string: the run should abort, not report passing tests. The limit is three test runs total, including the first attempt. An empty plan is unverified and exits nonzero.
- Only editor-managed files are restored on normal failure or exceptions. Snapshots cannot undo test side effects, new directories or a process crash. Use a fresh copy with no links, credentials or concurrent writers.
- Each run rebuilds `repo_index`; reserve a dedicated `--index-path` and never share it between runs. Regex import matching misses aliases and the context builder may show only the first 60 lines. The token estimate covers selected source, not the full request or repair prompts.
