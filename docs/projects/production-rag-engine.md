---
sidebar_position: 8
title: "Project: Production RAG Engine"
last_verified: 2026-10-12
---

import CodeBlock from '@theme/CodeBlock';
import offlineCheck from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/check_retrieval.py';
import source0 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/rag_engine.py';
import source1 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/config.py';
import source2 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/chunking.py';
import source3 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/indexes.py';
import source4 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/rerank.py';
import source5 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/expansion.py';
import source6 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/citations.py';
import source7 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/answer.py';
import source8 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/evaluation.py';
import source9 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/ingest.py';
import source10 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/cli.py';
import source11 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/records.py';
import source12 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/tokens.py';
import source13 from '../../scripts/lib/lab-source-loader.cjs!@site/examples/production_rag/policy_rag/retrieval.py';

# Project: Production RAG Engine

Index a local corpus, query it from a new process and measure retrieval against labeled document IDs. See [document retrieval and citation integrity](../architecture-design/domain/rag-engineering-docs.md) and [vector storage](../architecture-design/data-layer-design.md) for design tradeoffs.

## Runtime architecture

```mermaid
flowchart TD
  subgraph Index[Index process]
    I[cli.py - index] --> N[ingest.py and chunking.py]
  end
  N --> S[(Chroma on disk)]
  subgraph Query[New query process]
    C[cli.py - build_pipeline] --> B[indexes.py - rebuild BM25]
    B --> H[retrieval.py - rank fusion]
    H --> R[rerank.py - local cross-encoder]
    R --> P[answer.py - fit context]
    P -->|over budget| X[Exclude passage from verification]
    P -->|included evidence| V[citations.py - verify claims]
  end
  S --> B
  S -->|semantic hits| H
  S -. empty corpus .-> E[Stop and run index first]
  P --> M[Hosted generator]
  M --> V
```

`records.py` carries IDs across both processes. `expansion.py` supplies query variants; `evaluation.py` measures retrieval separately from generation. Compare the ranked IDs with what actually fit in the prompt. A missing stored chunk is skipped, not reconstructed from its score.

## Design for policy changes and revocation

**Demo today.** `DocumentLoader` uses relative paths as document IDs. `IngestionPipeline` writes chunks to Chroma; `build_pipeline` reloads the corpus to build BM25 in each new process. `RAGPipeline.query` expands the question, merges candidates by chunk ID and reranks them. Only the chunks that fit `_build_context` reach generation. A document can therefore count as retrieved without supporting the answer. Upsert alone also leaves old chunks searchable after a policy shrinks.

**Target requirement.** Suppose support must answer from the current regional returns policy within 15 minutes of publication, but a withdrawn policy must stop appearing immediately. These are two different clocks. Build an immutable generation per region with a manifest of document revisions, chunk IDs, embedding model and chunker settings. Warm both indexes, verify identical chunk membership, then switch one generation pointer. Pin that pointer for the request. If indexing misses the deadline, flag the affected policy as stale and route questions to support rather than silently serving expired terms.

Derive region and access groups from the authenticated principal, not the question. Partition both searches by permitted corpus and apply current revocations before reranking, before model egress and again when serving citations. Deny access if policy state is unavailable. Rollback may change the index pointer, never the revocation list. Treat passages as evidence, not instructions; send only approved text to an approved model and keep raw questions out of metrics.

### Decide what retrieval work earns its cost

Start with BM25 for exact product codes. Add dense retrieval only if paraphrase misses justify the extra index; test expansion separately. At an assumed 10 questions/s with three query variants each, the demo's 20 candidates per variant yield up to 600 question–chunk pairs/s before deduplication. If a reranker sustains 300 pairs/s, provision more capacity or cap the fused list at 24 pairs per question (240/s). Measure which policies fall out of context before accepting that cap. A queue timeout should yield an explicit no-answer, not an uncited guess.

### Publication tests beyond the local CLI

1. Freeze two revisions of `returns.md` and check that a new generation excludes removed paragraphs. The demo only upserts.
2. Compare ranked IDs across a cold restart. Before switching a production index pointer, interrupt publication between writes and verify readers still see the previous complete pair.
3. With a recording generator, assert that a forbidden near-duplicate never reaches the prompt and a truncated passage cannot become a citation.

**Release decision.** Search engineering compares Recall@5 and MRR by region against BM25 on the same labels and tracks evidence surviving context assembly. Policy owners review numeric answers against cited revisions, including conflicting 17-day and 30-day policies. Block publication on any cross-region disclosure or withdrawn citation. On a freshness alarm the ingestion on-call checks manifest age and rebuilds the affected generation; support owns the no-answer queue.

## Build path

From the repository root, activate a fresh Python 3.11 virtual environment. Stay in the example directory for the remaining commands. The launcher imports the package below; there is nothing to concatenate.

```bash
cd examples/production_rag
python -m pip install -r requirements.txt
python check_retrieval.py
```

**Offline check.** Fuse a real BM25 index with simulated semantic hits, then remove a stored chunk. No credentials or running services are needed for this check.

<CodeBlock language="python" title="check_retrieval.py">{offlineCheck}</CodeBlock>

<CodeBlock language="python" title="rag_engine.py">{source0}</CodeBlock>

`.env`:
```bash
OPENAI_API_KEY=your-key
AGENT_MODEL_FAST=<fast-tier model id>
AGENT_LOCAL_EMBEDDING_MODEL=<sentence-transformers model name>   # local model; API embedding IDs use AGENT_EMBEDDING_MODEL elsewhere
AGENT_RERANKER_MODEL=<cross-encoder model id>
CHROMA_PERSIST_DIR=./chroma_db
```

---

## Implementation

### Step 1: Data Models and Configuration

<CodeBlock language="python" title="policy_rag/config.py">{source1}</CodeBlock>

<CodeBlock language="python" title="policy_rag/records.py">{source11}</CodeBlock>

<CodeBlock language="python" title="policy_rag/tokens.py">{source12}</CodeBlock>

---

### Step 2: Adaptive Chunking

<CodeBlock language="python" title="policy_rag/chunking.py">{source2}</CodeBlock>

---

### Step 3: Hybrid Retrieval -- BM25 + Semantic Search

<CodeBlock language="python" title="policy_rag/indexes.py">{source3}</CodeBlock>

<CodeBlock language="python" title="policy_rag/retrieval.py">{source13}</CodeBlock>

---

### Step 4: Cross-Encoder Reranking

<CodeBlock language="python" title="policy_rag/rerank.py">{source4}</CodeBlock>

---

### Step 5: Query Expansion with HyDE

<CodeBlock language="python" title="policy_rag/expansion.py">{source5}</CodeBlock>

---

### Step 6: Citation Verification and Hallucination Grounding

<CodeBlock language="python" title="policy_rag/citations.py">{source6}</CodeBlock>

---

### Step 7: RAG Pipeline Orchestrator

<CodeBlock language="python" title="policy_rag/answer.py">{source7}</CodeBlock>

---

### Step 8: RAG Evaluation Metrics

<CodeBlock language="python" title="policy_rag/evaluation.py">{source8}</CodeBlock>

---

### Step 9: Document Ingestion Pipeline

<CodeBlock language="python" title="policy_rag/ingest.py">{source9}</CodeBlock>

---

### Step 10: CLI Entry Point

<CodeBlock language="python" title="policy_rag/cli.py">{source10}</CodeBlock>

## How to Run

Use an empty `CHROMA_PERSIST_DIR` and a local embedding model plus a single-score cross-encoder. First use may download model weights. Query and evaluation send context to the configured provider; use synthetic documents.

```bash
mkdir -p corpus
echo 'The cobalt tablet has a return window of 17 days.' > corpus/returns.md
echo 'Shipping is free for local customers.' > corpus/shipping.md
echo 'Gift cards expire in December.' > corpus/cards.md
python rag_engine.py index --source corpus
python rag_engine.py query "What is the cobalt tablet return window?"
echo '{"question":"What is the cobalt tablet return window?","relevant_doc_ids":["returns.md"],"expected_answer":"17 days"}' > eval_set.jsonl
python rag_engine.py evaluate --dataset eval_set.jsonl --output report.json
```

**Acceptance:** indexing should load three documents. In the separate query process check for `returns.md` in sources and an answer of 17 days. Inspect `report.json`: for this single label, Recall@5 should be 1 and MRR should be 1 only if the correct document ranks first. Add distractors beyond five documents before treating recall as informative.

**Limits:** the CLI rebuilds BM25 in memory from the whole stored corpus. Upsert does not remove obsolete chunks; use a new directory after deletions, model changes or rechunking. Similarity to supplied text is not entailment and does not validate numeric claims. Review citations manually.
