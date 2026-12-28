from __future__ import annotations

from openai import OpenAI

from .config import OPENAI_MODEL


class QueryExpander:
    """Expands a query into multiple search queries for better recall.

    Three expansion strategies:
    1. Original query (always included)
    2. Keyword extraction: pull out key terms and entities for BM25
    3. HyDE (Hypothetical Document Embedding): generate a hypothetical
       answer, then search for documents similar to that answer.

    Why HyDE works: the embedding of a well-formed answer paragraph is
    closer in vector space to the relevant source documents than the
    embedding of a short question. Questions and answers occupy different
    regions of embedding space; HyDE bridges that gap.

    Reference: Gao et al., "Precise Zero-Shot Dense Retrieval without
    Relevance Labels" (2022). https://arxiv.org/abs/2212.10496
    """

    def __init__(self, llm_client: OpenAI, model: str = OPENAI_MODEL) -> None:
        self.llm = llm_client
        self.model = model

    def expand(self, query: str) -> list[str]:
        """Return a list of expanded queries including the original."""
        queries = [query]

        # Strategy 1: Keyword extraction
        keywords = self._extract_keywords(query)
        if keywords and keywords != query:
            queries.append(keywords)

        # Strategy 2: HyDE -- hypothetical document
        hyde_doc = self._generate_hypothetical_document(query)
        if hyde_doc:
            queries.append(hyde_doc)

        return queries

    def _extract_keywords(self, query: str) -> str:
        """Extract key terms and entities from the query using the LLM."""
        response = self.llm.chat.completions.create(
            model=self.model,
            temperature=0.0,
            max_tokens=100,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Extract the key search terms and entities from the "
                        "user query. Output ONLY the terms separated by spaces. "
                        "No explanation, no punctuation, no formatting."
                    ),
                },
                {"role": "user", "content": query},
            ],
        )
        return response.choices[0].message.content.strip()

    def _generate_hypothetical_document(self, query: str) -> str:
        """Generate a hypothetical document that would answer the query (HyDE).

        The generated text does not need to be factually correct -- it just
        needs to be in the right region of embedding space so that the
        vector search finds genuinely relevant source documents.
        """
        response = self.llm.chat.completions.create(
            model=self.model,
            temperature=0.0,
            max_tokens=200,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Write a short, factual-sounding paragraph that "
                        "directly answers the following question. Write as "
                        "if you are quoting from an authoritative document. "
                        "Do not hedge or say 'I think'. Just state the answer "
                        "in 3-5 sentences."
                    ),
                },
                {"role": "user", "content": query},
            ],
        )
        return response.choices[0].message.content.strip()
