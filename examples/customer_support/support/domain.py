"""Support rules: no framework, storage or model imports."""
import re
from typing import Literal, NamedTuple

Intent = Literal["faq", "order", "return", "escalate"]
THRESHOLD = 0.60


class Classification(NamedTuple):
    intent: Intent
    confidence: float


class Evidence(NamedTuple):
    tool: str
    result: dict


class Finding(NamedTuple):
    answer: str
    score: float
    evidence: list[Evidence]


def order_id(text: str) -> str | None:
    match = re.search(r"\bORD-(\d+)\b|#?\b(\d{5,})\b", text, re.I)
    if match:
        return "ORD-" + (match[1] or match[2])
    return None


def return_allowed(status: str) -> bool:
    # A fixture rule, not the complete published policy.
    return status == "delivered"


def escalation_reason(score: float) -> str | None:
    if score < THRESHOLD:
        return f"Specialist score {score:.2f} below threshold"
    return None
