import unittest
from types import SimpleNamespace
from unittest.mock import patch

import graph
import redaction
import tools


class RedactionTests(unittest.TestCase):
    def test_redacts_identifiers_names_and_addresses(self):
        text = "My name is Jamie Tan. Email jamie@example.test, IC 900101-14-5678, No 10 Jalan Test."
        result = redaction.redact(text, {"Jamie Tan"})

        self.assertNotIn("jamie@example.test", result)
        self.assertNotIn("900101-14-5678", result)
        self.assertNotIn("Jamie Tan", result)
        self.assertNotIn("No 10 Jalan Test", result)

    def test_hides_then_restores_order_and_tracking_numbers(self):
        orders = [{"order_id": "RG-1234", "tracking": "MYPOST-56789"}]
        hidden = redaction.hide_numbers("Order RG-1234; tracking MYPOST-56789", orders)

        self.assertNotIn("RG-1234", hidden)
        self.assertNotIn("MYPOST-56789", hidden)
        self.assertEqual(redaction.show_numbers(hidden, orders),
                         "Order RG-1234; tracking MYPOST-56789")

    def test_triage_prompt_hides_personal_data_but_keeps_local_order_match(self):
        order = tools.all_orders()[0]
        ticket = (f"My name is {order['customer_name']}, email {order['customer_email']}. "
                  f"Please check order {order['order_id']}.")

        class FakeLLM:
            prompt = ""

            def with_structured_output(self, schema):
                self.schema = schema
                return self

            def invoke(self, prompt):
                self.prompt = str(prompt)
                return self.schema(category="shipping", urgency="low", sentiment="neutral",
                                   order_id=None, refund_requested=False, summary="Shipping question")

        model = FakeLLM()
        with patch("graph.get_llm", return_value=model):
            result = graph.triage({"ticket": ticket})

        self.assertNotIn(order["customer_name"], model.prompt)
        self.assertNotIn(order["customer_email"], model.prompt)
        self.assertNotIn(order["order_id"], model.prompt)
        self.assertEqual(result["order_id"], order["order_id"])

    def test_draft_prompt_hides_identifiers_and_restores_them_in_reply(self):
        order = dict(tools.all_orders()[0], tracking="MYPOST-56789")
        ticket = (f"My name is {order['customer_name']}, email {order['customer_email']}. "
                  f"Where is order {order['order_id']}?")

        class FakeLLM:
            prompt = ""

            def invoke(self, prompt):
                self.prompt = str(prompt)
                return SimpleNamespace(content="Order ORDER_1 has tracking TRACKING_1.")

        model = FakeLLM()
        state = {"ticket": ticket, "order": order, "summary": "Shipping question", "policy": "Shipping policy"}
        with patch("graph.get_llm", return_value=model):
            result = graph.draft(state)

        for value in (order["customer_name"], order["customer_email"], order["order_id"], order["tracking"]):
            self.assertNotIn(value, model.prompt)
        self.assertIn(order["order_id"], result["draft"])
        self.assertIn(order["tracking"], result["draft"])


if __name__ == "__main__":
    unittest.main()
