"""Exercise rank fusion without weights, a tokenizer download or a hosted model."""

from unittest.mock import Mock

from policy_rag.indexes import BM25Index
from policy_rag.records import Chunk
from policy_rag.retrieval import HybridRetriever

chunks = [
    Chunk(key, text, token_count=2)
    for key, text in [
        ("returns", "cobalt returns"),
        ("shipping", "shipping rates"),
        ("gift", "gift cards"),
    ]
]
lexical = BM25Index()
lexical.build(chunks)
assert lexical.search("unknown") == []
store = Mock()
store.query.return_value = [("shipping", 0.9), ("returns", 0.8)]
store.get_chunks_by_ids.return_value = {c.chunk_id: c for c in chunks}
search = HybridRetriever(lexical, store, Mock())
hits = search.retrieve("cobalt")
assert [hit.chunk.chunk_id for hit in hits] == ["returns", "shipping"]
assert (hits[0].bm25_rank, hits[0].semantic_rank) == (1, 2)
del store.get_chunks_by_ids.return_value["returns"]
assert [hit.chunk.chunk_id for hit in search.retrieve("cobalt")] == ["shipping"]
print("Rank fusion and missing chunk checks passed")
