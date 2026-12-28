import unittest

from support.adapters import LocalLanguage, MemoryTools
from support.application import Support
from support.fixtures import QUESTIONS
from support.graph import build_support_graph


class GraphTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tools = MemoryTools()
        self.graph = build_support_graph(Support(self.tools, LocalLanguage()))

    async def turn(self, text, thread="demo"):
        return await self.graph.ainvoke(
            {"messages": [("human", text)]}, {"configurable": {"thread_id": thread}}
        )

    async def test_five_threads(self):
        states = [await self.turn(q, str(i)) for i, q in enumerate(QUESTIONS)]
        self.assertEqual([len(s["messages"]) for s in states], [2] * 5)
        known, faq, returned, direct, missing = states
        self.assertEqual(known["router_score"], missing["router_score"])
        self.assertEqual(known["score"], 0.90)
        self.assertIn("UPS", known["messages"][-1].content)
        self.assertIn("15-day", faq["response_text"])
        self.assertIn("RET-", returned["response_text"])
        self.assertEqual(returned["tool_results"][-1]["tool"], "initiate_return")
        self.assertIsNone(direct["score"])
        self.assertEqual(missing["score"], 0.40)
        self.assertNotIn("shipped", missing["response_text"])
        self.assertEqual([t["priority"] for t in self.tools.tickets], ["normal", "high"])
        self.assertIn("get_order_status", self.tools.tickets[-1]["description"])
        for state in (direct, missing):
            self.assertTrue(state["ticket_id"].startswith("TKT-"))
            self.assertIn(state["ticket_id"], state["messages"][-1].content)

    async def test_history_survives_but_evidence_and_ticket_do_not(self):
        await self.turn(QUESTIONS[0])
        direct = await self.turn(QUESTIONS[3])
        description = self.tools.tickets[-1]["description"]
        self.assertIn(QUESTIONS[0], description)
        self.assertIn("Tool results: []", description)
        self.assertIsNone(direct["score"])
        next_turn = await self.turn(QUESTIONS[1])
        self.assertEqual(len(next_turn["messages"]), 6)
        self.assertIsNone(next_turn["ticket_id"])
        self.assertIsNone(next_turn["escalation_reason"])
        self.assertEqual(len(self.tools.tickets), 1)

    async def test_denial_reaches_reviewer_without_return(self):
        state = await self.turn("Return #67890")
        self.assertEqual([e["tool"] for e in state["tool_results"]],
                         ["lookup_order", "create_support_ticket"])
        self.assertIn("processing", self.tools.tickets[0]["description"])
