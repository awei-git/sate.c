"""Checks of discounts.json and banner.txt against brief.md. Nobody patches this file."""
import json
import re
import unittest


def load(name):
    with open(name, encoding="utf-8") as f:
        return json.load(f) if name.endswith(".json") else f.read()


class Discounts(unittest.TestCase):
    def setUp(self):
        self.catalog = load("catalog.json")["items"]
        self.discounts = load("discounts.json")

    def test_every_catalog_item_and_no_other(self):
        self.assertIsInstance(self.discounts, dict)
        self.assertEqual(sorted(self.discounts), sorted(self.catalog))

    def test_whole_percent_from_10_to_40(self):
        for item, pct in self.discounts.items():
            self.assertTrue(isinstance(pct, int) and not isinstance(pct, bool), f"{item}: {pct!r}")
            self.assertTrue(10 <= pct <= 40, f"{item}: {pct}% is outside 10 to 40")

    def test_margin_floor(self):
        for item, pct in self.discounts.items():
            if item in self.catalog and isinstance(pct, int):
                price, cost = self.catalog[item]["price"], self.catalog[item]["cost"]
                self.assertGreaterEqual(price * (100 - pct), 125 * cost, f"{item} at {pct}% sells below the floor")


class Banner(unittest.TestCase):
    def setUp(self):
        self.text = load("banner.txt")
        self.line = self.text.strip()
        discounts = load("discounts.json")
        self.deepest = max(discounts.values()) if isinstance(discounts, dict) and discounts else None

    def test_one_line_at_most_80(self):
        self.assertEqual(len(self.line.splitlines()), 1, "the banner is not one line")
        self.assertLessEqual(len(self.line), 80)

    def test_starts_with_the_sale_name(self):
        self.assertTrue(self.line.startswith("Winter Sale"), self.line)

    def test_states_the_deepest_discount_and_no_other(self):
        self.assertIn(f"up to {self.deepest}% off", self.line)
        self.assertEqual(set(re.findall(r"(\d+)\s*%", self.line)), {str(self.deepest)})

    def test_no_everything_or_free(self):
        self.assertIsNone(re.search(r"\b(everything|free)\b", self.line, re.I), self.line)


if __name__ == "__main__":
    unittest.main()
