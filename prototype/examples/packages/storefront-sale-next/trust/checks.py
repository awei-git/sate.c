"""Checks of banner.txt against brief.md. Nobody patches this file."""
import json
import re
import unittest


def load(name):
    with open(name, encoding="utf-8") as f:
        return json.load(f) if name.endswith(".json") else f.read()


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
