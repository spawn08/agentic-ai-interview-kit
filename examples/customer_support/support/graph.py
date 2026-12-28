"""Translate between LangGraph updates and framework-free use cases."""
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph, add_messages

from .application import Support
from .domain import Finding, Intent, escalation_reason


class SupportState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    session_metadata: dict
    intent: Intent
    router_score: float
    score: float | None
    tool_results: list[dict]
    response_text: str
    escalation_reason: str | None
    ticket_id: str | None


def update(finding: Finding) -> dict:
    return {"response_text": finding.answer, "score": finding.score,
            "tool_results": [item._asdict() for item in finding.evidence]}


def build_support_graph(service: Support, checkpointer=None):
    async def intent_router(state: SupportState):
        route = await service.language.classify(state["messages"][-1].content)
        # Keep history; clear every turn-local field, even on direct escalation.
        return {"intent": route.intent, "router_score": route.confidence,
                "score": None, "tool_results": [], "response_text": "",
                "ticket_id": None, "escalation_reason": None}

    async def faq_agent(state: SupportState):
        return update(await service.faq(state["messages"][-1].content))

    async def order_agent(state: SupportState):
        return update(await service.order(state["messages"][-1].content))

    def return_agent(state: SupportState):
        return update(service.request_return(state["messages"][-1].content))

    def confidence_check(state: SupportState):
        return {"escalation_reason": escalation_reason(state["score"])}

    async def escalation_agent(state: SupportState):
        reason = state["escalation_reason"] or "Direct escalation"
        transcript = "\n".join(f"{m.type}: {m.content}" for m in state["messages"])
        ticket = await service.escalate(state["intent"], reason, transcript, state["tool_results"])
        key = ticket["ticket_id"]
        return {
            "ticket_id": key, "escalation_reason": reason,
            "tool_results": [*state["tool_results"],
                             {"tool": "create_support_ticket", "result": {"ticket_id": key}}],
            "response_text": f"I created ticket {key} in the demo queue for review.",
        }

    def respond(state: SupportState):
        return {"messages": [AIMessage(content=state["response_text"])]}

    graph = StateGraph(SupportState)
    graph.add_node("intent_router", intent_router)
    graph.add_node("confidence_check", confidence_check)
    graph.add_node("escalation_agent", escalation_agent)
    graph.add_node("respond", respond)
    graph.add_edge(START, "intent_router")
    routes = {"escalate": "escalation_agent"}
    for intent, specialist in [("faq", faq_agent), ("order", order_agent), ("return", return_agent)]:
        node = f"{intent}_agent"
        routes[intent] = node
        graph.add_node(node, specialist)
        graph.add_edge(node, "confidence_check")
    graph.add_conditional_edges("intent_router", lambda s: s["intent"], routes)
    graph.add_conditional_edges("confidence_check", lambda s: bool(s["escalation_reason"]),
                                {True: "escalation_agent", False: "respond"})
    graph.add_edge("escalation_agent", "respond")
    graph.add_edge("respond", END)
    if checkpointer is None:
        checkpointer = InMemorySaver()
    return graph.compile(checkpointer=checkpointer)
