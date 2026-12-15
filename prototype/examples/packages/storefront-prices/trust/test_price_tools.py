import json
import tempfile
import unittest
from pathlib import Path

import price_tools as sale_tools

CATALOG = {"items": {"mug": {"price": 2400, "cost": 900}, "lamp": {"price": 12000, "cost": 7000}}}


class SaleTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "catalog.json").write_text(json.dumps(CATALOG))

    def tearDown(self):
        self.tmp.cleanup()

    def discounts(self, value):
        (self.dir / "discounts.json").write_text(json.dumps(value))

    def test_margin_floor_is_reported(self):
        self.discounts({"mug": 40, "lamp": 27})
        self.assertTrue(sale_tools.margin_report(self.dir)["ok"])
        self.discounts({"mug": 40, "lamp": 28})
        self.assertEqual(sale_tools.margin_report(self.dir)["below_floor"], ["lamp"])

    def test_unreadable_discounts_are_not_ok(self):
        (self.dir / "discounts.json").write_text("{")
        self.assertFalse(sale_tools.margin_report(self.dir)["ok"])


if __name__ == "__main__":
    unittest.main()
