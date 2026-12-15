import json
import tempfile
import unittest
from pathlib import Path

import sale_tools

CATALOG = {"items": {"mug": {"price": 2400, "cost": 900}, "lamp": {"price": 12000, "cost": 7000}}}


class SaleTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "catalog.json").write_text(json.dumps(CATALOG))
        (self.dir / "banner.txt").write_text("Winter Sale: up to 40% off\n")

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

    def test_publish_is_read_back(self):
        self.discounts({"mug": 40, "lamp": 25})
        result = sale_tools.publish_sale(self.dir)
        self.assertEqual(result, {"file": "published/sale.json", "items": 2})
        self.assertEqual(sale_tools.confirm_published(result, self.dir), {"ok": True})
        (self.dir / "banner.txt").write_text("Winter Sale: up to 25% off\n")
        self.assertEqual(sale_tools.confirm_published(result, self.dir), {"ok": False})


if __name__ == "__main__":
    unittest.main()
