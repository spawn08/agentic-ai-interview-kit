from __future__ import annotations

import json
from typing import TYPE_CHECKING

from openai import OpenAI

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

from .answer import RAGPipeline
from .chunking import AdaptiveChunker
from .config import (
    CHROMA_PERSIST_DIR,
    COLLECTION_NAME,
    CROSS_ENCODER_MODEL,
    EMBEDDING_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
)
from .evaluation import EvalSample, RAGEvaluator
from .indexes import BM25Index, VectorStore
from .ingest import IngestionPipeline


def build_pipeline() -> tuple[RAGPipeline, BM25Index, VectorStore, SentenceTransformer]:
    """Construct all pipeline components."""
    from sentence_transformers import SentenceTransformer

    embedder = SentenceTransformer(EMBEDDING_MODEL)
    bm25_index = BM25Index()
    vector_store = VectorStore(CHROMA_PERSIST_DIR, COLLECTION_NAME)
    bm25_index.build(vector_store.load_corpus())
    llm_client = OpenAI(api_key=OPENAI_API_KEY)

    pipeline = RAGPipeline(
        embedder=embedder,
        bm25_index=bm25_index,
        vector_store=vector_store,
        llm_client=llm_client,
        model=OPENAI_MODEL,
        reranker_model=CROSS_ENCODER_MODEL,
    )

    return pipeline, bm25_index, vector_store, embedder


def cmd_index(source_dir: str) -> None:
    """Index documents from a directory."""
    from sentence_transformers import SentenceTransformer

    embedder = SentenceTransformer(EMBEDDING_MODEL)
    bm25_index = BM25Index()
    vector_store = VectorStore(CHROMA_PERSIST_DIR, COLLECTION_NAME)
    chunker = AdaptiveChunker(embedder)

    ingestion = IngestionPipeline(embedder, chunker, bm25_index, vector_store)
    stats = ingestion.ingest(source_dir)

    print("\nIngestion complete:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


def cmd_query(question: str) -> None:
    """Run a single query through the RAG pipeline."""
    pipeline, bm25_index, vector_store, embedder = build_pipeline()

    print(f"\nQuestion: {question}\n")
    result = pipeline.query(question, top_k=5)

    print(f"Answer:\n{result.answer}\n")
    print(f"Grounding ratio: {result.grounding_ratio:.1%}")

    if result.hallucination_flags:
        print(f"\nPotential hallucinations ({len(result.hallucination_flags)}):")
        for flag in result.hallucination_flags:
            print(f'  - "{flag.text[:80]}..." (confidence: {flag.confidence:.2f})')

    print("\nPipeline metrics:")
    for stage, data in result.metrics.items():
        if isinstance(data, dict):
            latency = data.get("latency_seconds", "N/A")
            print(f"  {stage}: {latency}s | {data}")
        else:
            print(f"  {stage}: {data}")

    print(f"\nSources ({len(result.sources)}):")
    for i, sc in enumerate(result.sources, 1):
        source = sc.chunk.metadata.get("source_document_id", "unknown")
        print(
            f"  {i}. [{source}] rerank={sc.rerank_score:.3f} "
            f"rrf={sc.rrf_score:.4f} "
            f"({sc.chunk.token_count} tokens)"
        )


def cmd_evaluate(dataset_path: str, output_path: str) -> None:
    """Run evaluation against a JSONL dataset.

    Expected JSONL format per line:
    {"question": "...", "relevant_doc_ids": ["doc1.md", "doc2.md"], "expected_answer": "..."}
    """
    pipeline, bm25_index, vector_store, embedder = build_pipeline()
    llm_client = OpenAI(api_key=OPENAI_API_KEY)
    evaluator = RAGEvaluator(pipeline, llm_client, OPENAI_MODEL)

    # Load evaluation samples
    samples: list[EvalSample] = []
    with open(dataset_path, "r") as f:
        for line in f:
            data = json.loads(line.strip())
            samples.append(
                EvalSample(
                    question=data["question"],
                    relevant_doc_ids=data["relevant_doc_ids"],
                    expected_answer=data.get("expected_answer"),
                )
            )

    print(f"\nRunning evaluation on {len(samples)} samples...")
    eval_result = evaluator.evaluate(samples)

    print(f"\nEvaluation Results ({eval_result.num_samples} samples):")
    print(f"  Recall@5:          {eval_result.recall_at_k:.3f}")
    print(f"  MRR:               {eval_result.mrr:.3f}")
    print(f"  Faithfulness:      {eval_result.faithfulness:.3f}")
    print(f"  Answer Relevance:  {eval_result.answer_relevance:.3f}")
    print(f"  Grounding Ratio:   {eval_result.avg_grounding_ratio:.3f}")

    # Write detailed results
    with open(output_path, "w") as f:
        json.dump(
            {
                "aggregate": {
                    "recall_at_k": eval_result.recall_at_k,
                    "mrr": eval_result.mrr,
                    "faithfulness": eval_result.faithfulness,
                    "answer_relevance": eval_result.answer_relevance,
                    "avg_grounding_ratio": eval_result.avg_grounding_ratio,
                    "num_samples": eval_result.num_samples,
                },
                "per_sample": eval_result.per_sample,
            },
            f,
            indent=2,
        )

    print(f"\nDetailed results saved to: {output_path}")


def main() -> None:
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Production RAG Engine -- hybrid search, reranking, citation verification"
    )
    subparsers = parser.add_subparsers(dest="command")

    # Index subcommand
    index_parser = subparsers.add_parser("index", help="Index documents from a directory")
    index_parser.add_argument(
        "--source", required=True, help="Path to directory containing documents"
    )

    # Query subcommand
    query_parser = subparsers.add_parser("query", help="Query the RAG pipeline")
    query_parser.add_argument("question", help="The question to ask")

    # Evaluate subcommand
    eval_parser = subparsers.add_parser("evaluate", help="Run evaluation suite")
    eval_parser.add_argument("--dataset", required=True, help="Path to JSONL evaluation dataset")
    eval_parser.add_argument(
        "--output", default="eval_report.json", help="Path for evaluation report"
    )

    args = parser.parse_args()

    if args.command == "index":
        cmd_index(args.source)
    elif args.command == "query":
        cmd_query(args.question)
    elif args.command == "evaluate":
        cmd_evaluate(args.dataset, args.output)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
