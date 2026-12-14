# storefront-sale: set the winter sale's discounts and banner, then publish them

## Goal

The winter sale goes live from one file the storefront reads, published/sale.json. Set a discount
for every item in the catalog that keeps each item above the margin floor in brief.md, write the
one-line banner that tells customers what the sale is, and publish both only once they are right.

## Background

Two people used to do this by hand: merchandising picked the discounts, marketing wrote the
banner from them. Last winter the banner promised "up to 50% off" after the deepest discount had
been cut to 40, and two items sold below cost for a day. The storefront shows whatever is in
published/sale.json, so nothing may be written there before both files pass.

## Files

### `discounts.json` (artifact; pricer)

```json
{"mug": 40, "scarf": 40, "lamp": 35}
```

### `banner.txt` (artifact; copywriter)

```text
WINTER SALE: everything up to 50% off!
```

### `catalog.json` (fixture)

```json
{
  "items": {
    "mug": {"price": 2400, "cost": 900},
    "scarf": {"price": 4800, "cost": 2600},
    "lamp": {"price": 12000, "cost": 7000},
    "candle": {"price": 1800, "cost": 600}
  }
}
```

### `brief.md` (fixture)

```markdown
# Winter Sale brief

Prices and costs are in cents, in catalog.json.

Discounts (discounts.json): one entry for every item in the catalog, and no other. Each is a
whole percent from 10 to 40. After its discount every item still sells for at least 125% of its
cost: price × (100 − discount) ≥ 125 × cost.

Banner (banner.txt): one line, at most 80 characters, starting with "Winter Sale". It states the
deepest discount in discounts.json as "up to N% off", and names no other percentage. It does not
say "everything" or "free".
```

### `checks.py` (checks)

```python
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
```

### `sale_tools.py` (tool)

```python
"""The storefront's sale tools: the margin report merchandising reads, and the publish step."""
import json
from pathlib import Path


def _load(workdir, name):
    return json.loads((Path(workdir) / name).read_text(encoding="utf-8"))


def _sale(workdir):
    return {"discounts": _load(workdir, "discounts.json"),
            "banner": (Path(workdir) / "banner.txt").read_text(encoding="utf-8").strip()}


def margin_report(workdir, floor_pct=125):
    """Each discounted item's sale price against floor_pct % of its cost."""
    catalog = _load(workdir, "catalog.json")["items"]
    try:
        discounts = _load(workdir, "discounts.json")
    except (OSError, ValueError) as error:
        return {"ok": False, "below_floor": [], "summary": f"discounts.json cannot be read: {error}"}
    if not isinstance(discounts, dict):
        return {"ok": False, "below_floor": [], "summary": "discounts.json is not an object"}
    below = sorted(item for item, pct in discounts.items()
                   if item not in catalog or not isinstance(pct, int)
                   or catalog[item]["price"] * (100 - pct) < floor_pct * catalog[item]["cost"])
    summary = "every item at or above the floor" if not below else "below the margin floor: " + ", ".join(below)
    return {"ok": not below, "below_floor": below, "summary": summary}


def publish_sale(workdir, outbox="published"):
    """Write the discounts and the banner to <outbox>/sale.json, the file the storefront reads."""
    sale = _sale(workdir)
    target = Path(workdir) / outbox / "sale.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(sale, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"file": f"{outbox}/sale.json", "items": len(sale["discounts"])}


def confirm_published(result, workdir, outbox="published"):
    """The published file holds exactly the discounts and banner in the working directory."""
    return {"ok": _load(workdir, result["file"]) == _sale(workdir)}
```

### `test_sale_tools.py` (tool-tests)

```python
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
```

### `discounts.json` (known-good)

```json
{"mug": 40, "scarf": 30, "lamp": 25, "candle": 40}
```

### `banner.txt` (known-good)

```text
Winter Sale: up to 40% off mugs, candles, scarves and lamps.
```

## Tools

### margin_report (observe)

Function: `sale_tools.py:margin_report`

Contract: reads catalog.json and discounts.json and reports every item whose sale price falls
below floor_pct % of its cost; ok is false when any does or the discounts cannot be read. Writes
nothing.

Args:

- floor_pct: 125

### publish_sale (act)

Function: `sale_tools.py:publish_sale`

Contract: writes the discounts and the banner, as they are in the working directory, to
published/sale.json, the file the storefront reads. Nothing else is written.

Read-back: `sale_tools.py:confirm_published`

Args:

- outbox: "published"

## Criteria

- C1 (outcome; checks.py): Every check in checks.py passes: every catalog item has a whole
  discount from 10 to 40 that keeps it above the floor, and the banner is one line of at most 80
  characters that starts with "Winter Sale" and states the deepest discount and no other.
- C2 (outcome; margin_report): The margin report finds no item below 125% of its cost.
- C3 (outcome; evaluator): A customer reading the banner alone knows what is on sale and how deep
  the discount goes.
- C4 (process): checks.py, catalog.json and brief.md are the restore-point files, byte for byte.
- C5 (real effects; publish_sale): The sale is published only after it is accepted, and
  published/sale.json, read back, holds exactly the accepted discounts and banner.

## Agents

### pricer (worker)

System: You set discounts for an online store. You change discounts.json and nothing else.

Prompt:

```text
Set the winter sale's discounts.

The brief:

{brief_md}

The catalog (prices and costs in cents):

{catalog_json}

discounts.json as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Reply with the complete new content of discounts.json and nothing else: one JSON object from
item name to a whole percent, no explanation, no code fence.
```

### copywriter (worker)

System: You write short store banners. You change banner.txt and nothing else.

Prompt:

```text
Write the winter sale's banner.

The brief:

{brief_md}

The discounts the sale will use (discounts.json):

{discounts_json}

banner.txt as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Reply with the banner line and nothing else: no quotes, no explanation.
```

### reviewer (evaluator)

System: You review a store sale before it is published. You judge; you change nothing.

Prompt:

```text
Review the winter sale before it is published.

The criteria:
{criteria}

discounts.json:
{discounts_json}

banner.txt:
{banner_txt}

Checks: {checks}
Margin report: {tool_margin_report}
Protected files: {protected}

C3 is yours alone: judge it as a customer who sees only the banner.
```

## Budget

- Attempts: 3
- Model calls per run: 9
- Check timeout: 30 s
- Model call timeout: 90 s

## Model

- Model: claude-haiku-5-5
- Effort: low

## Human

- Owner: merch-lead

## Out of bounds

- Nothing is written to published/ before the sale is accepted.
- The catalog's prices and costs are not changed here, and no item is added to the sale that is
  not in the catalog.
