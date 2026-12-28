"""Composition root and streaming console."""
import argparse
import asyncio
import os

from langchain_core.messages import HumanMessage

from .adapters import LocalLanguage, MemoryTools
from .application import Support
from .fixtures import QUESTIONS
from .graph import build_support_graph


async def run_conversation(graph, messages: list[str], thread_id: str):
    config = {"configurable": {"thread_id": thread_id}}
    for text in messages:
        print(f"\n{thread_id} Customer: {text}")
        turn = {"messages": [HumanMessage(content=text)]}
        async for step in graph.astream(turn, config, stream_mode="updates"):
            for node, data in step.items():
                if node == "intent_router":
                    print(f"  [Router] {data['intent']} {data['router_score']:.2f}")
                elif node == "respond":
                    print("Agent:", data["messages"][-1].content)
                elif node == "escalation_agent":
                    print("  [Escalation]", data["escalation_reason"], data["ticket_id"])
                elif node != "confidence_check":
                    tools = [item["tool"] for item in data["tool_results"]]
                    print(f"  [{node}] score={data['score']:.2f} tools={tools}")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Send fixtures to OpenAI")
    args = parser.parse_args()
    if args.live:
        from .live import OpenAILanguage
        language = OpenAILanguage(os.environ["AGENT_MODEL_FAST"])
    else:
        language = LocalLanguage()
    graph = build_support_graph(Support(MemoryTools(), language))
    for number, question in enumerate(QUESTIONS, 1):
        await run_conversation(graph, [question], f"session-{number:03d}")


if __name__ == "__main__":
    asyncio.run(main())
