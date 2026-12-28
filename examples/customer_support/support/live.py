"""Optional network adapter, imported only with --live."""
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from .domain import Classification, Intent


class Route(BaseModel):
    intent: Intent
    confidence: float = Field(ge=0, le=1)


class OpenAILanguage:
    def __init__(self, model: str):
        self.chat = ChatOpenAI(model=model, temperature=0, timeout=20, max_retries=1)
        self.router = self.chat.with_structured_output(Route)

    async def classify(self, text: str) -> Classification:
        route = await self.router.ainvoke([
            ("system", "Classify: faq for general policy, accounts or payments; order for "
             "specific order tracking; return for return or refund requests. Use escalate "
             "for a human request, complex complaint or frustration, overriding other intents."),
            ("human", text),
        ])
        return Classification(route.intent, route.confidence)

    async def answer(self, question: str, facts: str) -> str:
        reply = await self.chat.ainvoke([
            ("system", "Answer only from these facts. Say if insufficient.\n" + facts),
            ("human", question),
        ])
        return reply.text

    async def summarize(self, transcript: str) -> str:
        reply = await self.chat.ainvoke([
            ("system", "Summarize the issue and prior attempts for support in 2-3 sentences."),
            ("human", transcript),
        ])
        return reply.text
