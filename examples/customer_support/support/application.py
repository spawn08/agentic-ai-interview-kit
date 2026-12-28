"""Use cases depend on these contracts, not on LangGraph or OpenAI."""
from dataclasses import dataclass
from typing import Protocol

from .domain import Classification, Evidence, Finding, order_id, return_allowed


class Tools(Protocol):
    def search_knowledge_base(self, query: str) -> str: ...
    def lookup_order(self, key: str) -> dict | None: ...
    def get_order_status(self, key: str) -> dict | None: ...
    def initiate_return(self, key: str, reason: str) -> dict: ...
    def create_support_ticket(self, subject: str, description: str, priority: str) -> dict: ...


class Language(Protocol):
    async def classify(self, text: str) -> Classification: ...
    async def answer(self, question: str, facts: str) -> str: ...
    async def summarize(self, transcript: str) -> str: ...


@dataclass
class Support:
    tools: Tools
    language: Language

    async def faq(self, question: str) -> Finding:
        articles = self.tools.search_knowledge_base(question)
        evidence = [Evidence("search_knowledge_base", {"articles": articles})]
        if not articles:
            return Finding("No matching article.", 0.35, evidence)
        return Finding(await self.language.answer(question, articles), 0.85, evidence)

    async def order(self, question: str) -> Finding:
        key = order_id(question)
        if not key:
            return Finding("No order ID supplied.", 0.40, [])
        order = self.tools.lookup_order(key)
        status = self.tools.get_order_status(key)
        evidence = [Evidence("lookup_order", {"found": bool(order)}),
                    Evidence("get_order_status", status or {"error": "Not found"})]
        if not order or not status:
            return Finding("Order unavailable.", 0.40, evidence)
        facts = f"{key}: {status['status']}. Estimated delivery: {status['estimated_delivery']}."
        if status["tracking_number"]:
            facts += f" {status['carrier']} tracking: {status['tracking_number']}."
        items = ', '.join(f"{i['qty']} x {i['name']}" for i in order['items'])
        facts += f" Items: {items}. Total: ${order['total']:.2f}."
        return Finding(await self.language.answer(question, facts), 0.90, evidence)

    def request_return(self, question: str) -> Finding:
        key = order_id(question)
        if not key:
            policy = self.tools.search_knowledge_base("return refund policy")
            evidence = [Evidence("search_knowledge_base", {"articles": policy})]
            return Finding(f"{policy} Please provide your order ID.", 0.88 if policy else 0.35, evidence)

        order = self.tools.lookup_order(key)
        evidence = [Evidence("lookup_order", {"order_id": key, "found": bool(order)})]
        if not order:
            return Finding("Order unavailable.", 0.45, evidence)
        if not return_allowed(order["status"]):
            reason = f"Only delivered orders qualify. Status: {order['status']}."
            evidence[0].result["denial"] = reason
            return Finding(reason, 0.45, evidence)

        receipt = self.tools.initiate_return(key, "Customer-requested return")
        evidence.append(Evidence("initiate_return", receipt))
        # Render receipts directly: a model must not invent transaction IDs.
        return Finding(f"{receipt['return_id']}: {receipt['instructions']}", 0.88, evidence)

    async def escalate(self, intent: str, reason: str, transcript: str, tools: list[dict]) -> dict:
        summary = await self.language.summarize(transcript)
        description = f"Summary: {summary}\nEscalation reason: {reason}\nTool results: {tools}"
        priority = "high" if intent in ("return", "order") else "normal"
        return self.tools.create_support_ticket(f"Escalation: {intent} inquiry", description, priority)
