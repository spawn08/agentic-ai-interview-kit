from __future__ import annotations

import os

import structlog
from dotenv import load_dotenv

load_dotenv()

logger = structlog.get_logger()

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "event-agent-v1")
KAFKA_TOPICS = ["infra.metrics", "infra.alerts", "infra.deploys", "infra.incidents"]
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
OPENAI_MODEL = os.environ["AGENT_MODEL"]
LLM_CONFIDENCE_THRESHOLD = 0.7
LLM_HOURLY_BUDGET_USD = float(os.getenv("LLM_HOURLY_BUDGET_USD", "50.0"))
# Token prices: USD per 1M tokens from your pricing config. Required; no defaults.
PRICING_INPUT_PER_MILLION = float(os.environ["PRICING_INPUT_PER_MILLION"])
PRICING_OUTPUT_PER_MILLION = float(os.environ["PRICING_OUTPUT_PER_MILLION"])
