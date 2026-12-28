import unittest

from support.adapters import LocalLanguage, MemoryTools
from support.application import Support
from support.domain import escalation_reason, order_id


class SupportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tools = MemoryTools()
        self.service = Support(self.tools, LocalLanguage())

    def test_id_forms_and_threshold(self):
        for text in ["ord-12345", "track #12345", "12345"]:
            self.assertEqual(order_id(text), "ORD-12345")
        self.assertIsNone(order_id("3 weeks"))
        self.assertIsNone(escalation_reason(0.60))
        self.assertIsNotNone(escalation_reason(0.59))

    def test_status_projection(self):
        status = self.tools.get_order_status("ord-12345")
        self.assertEqual(status["carrier"], "UPS")
        self.assertNotIn("customer_email", status)
        self.assertIsNone(self.tools.lookup_order("ORD-99999"))

    async def test_keyword_hits_are_deduplicated(self):
        hit = await self.service.faq("return and refund, shipping")
        self.assertEqual(hit.answer.count("15-day"), 1)
        self.assertIn("5-7 business days", hit.answer)
        self.assertEqual((await self.service.faq("store hours?")).score, 0.35)

    def test_no_id_gets_policy_not_a_return(self):
        finding = self.service.request_return("I want a refund")
        self.assertIn("15-day", finding.answer)
        self.assertIn("order ID", finding.answer)
        self.assertEqual([e.tool for e in finding.evidence], ["search_knowledge_base"])

    def test_only_delivered_orders_can_start_a_return(self):
        for key in ("ORD-67890", "ORD-12345", "ORD-99999"):
            finding = self.service.request_return(key)
            self.assertEqual(finding.score, 0.45)
            self.assertEqual([e.tool for e in finding.evidence], ["lookup_order"])
            with self.assertRaises(ValueError):
                self.tools.initiate_return(key, "changed mind")
        receipt = self.tools.initiate_return("ORD-11111", "wrong size")
        self.assertTrue(receipt["return_id"].startswith("RET-"))
        self.assertIn("$129.99", receipt["instructions"])
