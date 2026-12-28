from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ["AGENT_MODEL_FAST"]
EMBEDDING_MODEL = os.environ["AGENT_LOCAL_EMBEDDING_MODEL"]
CROSS_ENCODER_MODEL = os.environ["AGENT_RERANKER_MODEL"]
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
COLLECTION_NAME = "rag_documents"
