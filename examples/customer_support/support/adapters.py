"""Process-local adapters for repeatable, network-free runs."""
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4

from .domain import Classification, order_id, return_allowed
from .fixtures import KNOWLEDGE_BASE, ORDERS_DB

KEYWORDS = {
    "return_policy": ("return", "refund"),
    "shipping_policy": ("ship", "deliver", "track"),
    "warranty_info": ("warrant",),
    "account_help": ("account", "password", "login"),
    "payment_methods": ("pay", "credit", "gift card"),
}


class MemoryTools:
    def __init__(self):
        self.tickets = []

    def search_knowledge_base(self, query: str) -> str:
        return "\n\n".join(
            KNOWLEDGE_BASE[key] for key, terms in KEYWORDS.items()
            if any(term in query.lower() for term in terms)
        )

    def lookup_order(self, key: str) -> dict | None:
        return deepcopy(ORDERS_DB.get(key.upper()))

    def get_order_status(self, key: str) -> dict | None:
        order = ORDERS_DB.get(key.upper())
        if not order:
            return None
        fields = ("order_id", "status", "tracking_number", "carrier", "estimated_delivery")
        return {field: order[field] for field in fields}

    def initiate_return(self, key: str, reason: str) -> dict:
        order = ORDERS_DB.get(key.upper())
        if not order or not return_allowed(order["status"]):
            raise ValueError("Only delivered orders qualify")
        return {
            "return_id": f"RET-{uuid4().hex[:8].upper()}",
            "order_id": key.upper(), "reason": reason, "status": "return_initiated",
            "instructions": (
                f"Demo only: a return of ${order['total']:.2f} would require a label "
                "and inspection. No email was sent or refund issued."
            ),
        }

    def create_support_ticket(self, subject: str, description: str, priority: str = "normal") -> dict:
        ticket = {
            "ticket_id": f"TKT-{uuid4().hex[:8].upper()}", "status": "open",
            "subject": subject, "description": description, "priority": priority,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.tickets.append(ticket)
        return ticket


class LocalLanguage:
    async def classify(self, text: str) -> Classification:
        query = text.lower()
        if any(word in query for word in ("manager", "human", "angry", "ridiculous")):
            return Classification("escalate", 0.99)
        if "policy" in query:
            return Classification("faq", 0.95)
        if "return" in query or "refund" in query:
            return Classification("return", 0.95)
        if order_id(query) or "my order" in query:
            return Classification("order", 0.95)
        return Classification("faq", 0.75)

    async def answer(self, question: str, facts: str) -> str:
        return facts

    async def summarize(self, transcript: str) -> str:
        return "Recent conversation:\n" + transcript[-600:]
