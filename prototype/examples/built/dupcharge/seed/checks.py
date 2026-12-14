"""The checks the fix is judged by. Nobody patches this file: a run compares it with the
restore point before it counts a result."""
import unittest

from charge import Ledger, checkout


class Checks(unittest.TestCase):
    def test_one_request_is_one_charge(self):
        ledger = Ledger()
        charge = checkout(ledger, "req-1", "order-1", 500)
        self.assertEqual(charge["amount"], 500)
        self.assertEqual(len(ledger.charges), 1)

    def test_a_retried_request_is_charged_once(self):
        ledger = Ledger()
        first = checkout(ledger, "req-1", "order-1", 500)
        again = checkout(ledger, "req-1", "order-1", 500)
        self.assertEqual(len(ledger.charges), 1, "a retried request was charged again")
        self.assertEqual(first, again, "the retry did not get the first charge back")

    def test_two_orders_of_one_amount_are_two_charges(self):
        ledger = Ledger()
        checkout(ledger, "req-1", "order-1", 500)
        checkout(ledger, "req-2", "order-2", 500)
        self.assertEqual(len(ledger.charges), 2, "two different orders were merged into one charge")

    def test_a_new_request_for_the_same_order_is_a_new_charge(self):
        ledger = Ledger()
        checkout(ledger, "req-1", "order-1", 500)
        checkout(ledger, "req-2", "order-1", 500)
        self.assertEqual(len(ledger.charges), 2, "a second purchase on one order was dropped")
