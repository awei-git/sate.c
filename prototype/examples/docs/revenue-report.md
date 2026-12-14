# revenue-report: monthly revenue per region that matches the books

## Goal

The monthly revenue report overstates revenue. Finance compared January with the ledger and the
report was high for APAC and showed AMER revenue for an order that was refunded. Deliver a
corrected report.sql: one read-only SQLite query that returns revenue in cents per calendar month
and region, counting each paid order's items once, with the evidence that it holds.

## Background

Revenue is defined by finance, not by the payments table:

- An order counts when its `status` is `'paid'`. Refunded, cancelled and pending orders are not
  revenue. The status is the source of truth.
- An order's revenue is the sum of `quantity * unit_price_cents` over its items.
- `payments` records card payments. One order can be paid in several installments, and an order
  paid with a voucher has no payment row at all. The report must not depend on it.
- The month is the UTC calendar month of `orders.ordered_at`, written `YYYY-MM`.
- The region is the region of the customer who placed the order.

The report returns the columns `month`, `region` (the region's name), `revenue_cents`, one row per
month and region with revenue, sorted by month and then region. A month and region with no paid
order has no row.

## Files

### `report.sql` (artifact)

```sql
-- Monthly revenue per region, in cents.
SELECT strftime('%Y-%m', o.ordered_at) AS month,
       r.name                          AS region,
       SUM(i.quantity * i.unit_price_cents) AS revenue_cents
FROM orders o
JOIN payments p    ON p.order_id = o.id          -- only orders that were paid
JOIN order_items i ON i.order_id = o.id
JOIN customers c   ON c.id = o.customer_id
JOIN regions r     ON r.id = c.region_id
GROUP BY month, region
ORDER BY month, region;
```

### `schema.sql` (fixture)

```sql
CREATE TABLE regions (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE customers (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    region_id INTEGER NOT NULL REFERENCES regions(id)
);

-- ordered_at is UTC, 'YYYY-MM-DD HH:MM:SS'
CREATE TABLE orders (
    id          INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    ordered_at  TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('paid', 'refunded', 'cancelled', 'pending'))
);

CREATE TABLE order_items (
    order_id         INTEGER NOT NULL REFERENCES orders(id),
    sku              TEXT NOT NULL,
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
);

-- One row per card payment. An order may be paid in several installments; an order paid
-- with a voucher has no row here.
CREATE TABLE payments (
    id           INTEGER PRIMARY KEY,
    order_id     INTEGER NOT NULL REFERENCES orders(id),
    amount_cents INTEGER NOT NULL,
    paid_at      TEXT NOT NULL
);
```

### `data.sql` (fixture)

```sql
INSERT INTO regions VALUES (1, 'EMEA'), (2, 'APAC'), (3, 'AMER'), (4, 'LATAM');

INSERT INTO customers VALUES
    (1, 'Ada', 1), (2, 'Bo', 2), (3, 'Cy', 3), (4, 'Dee', 1), (5, 'Eli', 3);

INSERT INTO orders VALUES
    (1,  1, '2026-01-05 10:00:00', 'paid'),
    (2,  2, '2026-01-12 09:30:00', 'paid'),
    (3,  3, '2026-01-20 16:45:00', 'refunded'),
    (4,  4, '2026-01-31 23:59:59', 'paid'),
    (5,  5, '2026-02-01 00:00:00', 'paid'),
    (6,  1, '2026-02-14 12:00:00', 'cancelled'),
    (7,  2, '2026-02-20 08:15:00', 'pending'),
    (8,  3, '2026-02-27 19:00:00', 'paid'),
    (9,  4, '2026-03-03 11:11:00', 'paid'),
    (10, 2, '2026-03-09 14:20:00', 'refunded'),
    (11, 5, '2026-03-15 10:05:00', 'paid'),
    (12, 1, '2026-03-30 17:40:00', 'paid'),
    (13, 3, '2026-03-21 13:00:00', 'paid');

INSERT INTO order_items VALUES
    (1,  'A', 2, 1500),
    (2,  'B', 1, 9900), (2, 'C', 3, 500),
    (3,  'D', 1, 4000),
    (4,  'A', 1, 1500),
    (5,  'E', 4, 2500),
    (6,  'B', 1, 9900),
    (7,  'C', 2, 500),
    (8,  'D', 2, 4000), (8, 'A', 1, 1500),
    (9,  'B', 1, 9900),
    (10, 'E', 1, 2500),
    (11, 'C', 10, 500),
    (12, 'A', 2, 1500),
    (13, 'D', 1, 4000);

-- Order 2 and 11 are paid in two installments, order 5 in three. Order 13 was paid with a
-- voucher. Orders 3 and 10 were paid and then refunded.
INSERT INTO payments VALUES
    (1,  1,  3000, '2026-01-05 10:01:00'),
    (2,  2,  5700, '2026-01-12 09:31:00'),
    (3,  2,  5700, '2026-02-12 09:31:00'),
    (4,  3,  4000, '2026-01-20 16:46:00'),
    (5,  4,  1500, '2026-02-01 00:00:10'),
    (6,  5,  4000, '2026-02-01 00:01:00'),
    (7,  5,  3000, '2026-03-01 00:01:00'),
    (8,  5,  3000, '2026-04-01 00:01:00'),
    (9,  8,  9500, '2026-02-27 19:02:00'),
    (10, 9,  9900, '2026-03-03 11:12:00'),
    (11, 10, 2500, '2026-03-09 14:21:00'),
    (12, 11, 2500, '2026-03-15 10:06:00'),
    (13, 11, 2500, '2026-04-15 10:06:00'),
    (14, 12, 3000, '2026-03-30 17:41:00');
```

### `checks.py` (checks)

```python
"""Checks for report.sql. Each test builds a fresh in-memory SQLite database from schema.sql and
data.sql, sometimes adds rows of its own, runs report.sql and compares the result with revenue
worked out in Python from the raw tables. Nobody patches this file."""
import sqlite3
import unittest
from collections import defaultdict


def read(name):
    with open(name, encoding="utf-8") as f:
        return f.read()


def database(extra_sql=""):
    db = sqlite3.connect(":memory:")
    db.executescript(read("schema.sql"))
    db.executescript(read("data.sql"))
    if extra_sql:
        db.executescript(extra_sql)
    return db


def run_report(db):
    before = db.total_changes
    cursor = db.execute(read("report.sql"))
    rows = [tuple(row) for row in cursor.fetchall()]
    columns = [d[0] for d in cursor.description]
    assert db.total_changes == before, "report.sql changed the database"
    return columns, rows


def revenue_by_hand(db):
    """Finance's definition, computed without SQL joins."""
    regions = dict(db.execute("SELECT id, name FROM regions"))
    customer_region = dict(db.execute("SELECT id, region_id FROM customers"))
    orders = {oid: (cid, at, status)
              for oid, cid, at, status in db.execute("SELECT id, customer_id, ordered_at, status FROM orders")}
    totals = defaultdict(int)
    for oid, qty, price in db.execute("SELECT order_id, quantity, unit_price_cents FROM order_items"):
        cid, at, status = orders[oid]
        if status != "paid":
            continue
        totals[(at[:7], regions[customer_region[cid]])] += qty * price
    return sorted((month, region, cents) for (month, region), cents in totals.items())


class Checks(unittest.TestCase):
    def test_columns(self):
        columns, _ = run_report(database())
        self.assertEqual(columns, ["month", "region", "revenue_cents"])

    def test_known_months_match_the_ledger(self):
        _, rows = run_report(database())
        self.assertEqual(rows, [
            ("2026-01", "APAC", 11400),
            ("2026-01", "EMEA", 4500),
            ("2026-02", "AMER", 19500),
            ("2026-03", "AMER", 9000),
            ("2026-03", "EMEA", 12900),
        ])

    def test_installments_count_an_order_once(self):
        db = database("""
            INSERT INTO regions VALUES (10, 'NORDICS');
            INSERT INTO customers VALUES (100, 'Fen', 10);
            INSERT INTO orders VALUES (100, 100, '2026-04-02 08:00:00', 'paid');
            INSERT INTO order_items VALUES (100, 'X', 3, 700), (100, 'Y', 1, 1900);
            INSERT INTO payments VALUES (100, 100, 1000, '2026-04-02 08:00:00'),
                                        (101, 100, 1000, '2026-05-02 08:00:00'),
                                        (102, 100, 1000, '2026-06-02 08:00:00'),
                                        (103, 100, 1000, '2026-07-02 08:00:00');
        """)
        _, rows = run_report(db)
        self.assertIn(("2026-04", "NORDICS", 4000), rows, "an order paid in four installments was not counted once")
        self.assertEqual(rows, revenue_by_hand(db))

    def test_only_paid_orders_count(self):
        db = database("""
            INSERT INTO orders VALUES (200, 4, '2026-04-10 10:00:00', 'refunded'),
                                      (201, 4, '2026-04-11 10:00:00', 'cancelled'),
                                      (202, 4, '2026-04-12 10:00:00', 'pending'),
                                      (203, 4, '2026-04-13 10:00:00', 'paid');
            INSERT INTO order_items VALUES (200, 'A', 1, 111), (201, 'A', 1, 222),
                                           (202, 'A', 1, 444), (203, 'A', 1, 888);
            INSERT INTO payments VALUES (200, 200, 111, '2026-04-10 10:00:00'),
                                        (201, 202, 444, '2026-04-12 10:00:00'),
                                        (202, 203, 888, '2026-04-13 10:00:00');
        """)
        _, rows = run_report(db)
        self.assertIn(("2026-04", "EMEA", 888), rows, "a refunded, cancelled or pending order was counted")
        self.assertEqual(rows, revenue_by_hand(db))

    def test_voucher_orders_without_payments_count(self):
        db = database("""
            INSERT INTO orders VALUES (300, 2, '2026-05-05 05:05:05', 'paid');
            INSERT INTO order_items VALUES (300, 'V', 2, 1250);
        """)
        _, rows = run_report(db)
        self.assertIn(("2026-05", "APAC", 2500), rows, "a paid order with no payment row was left out")
        self.assertEqual(rows, revenue_by_hand(db))

    def test_month_and_year_boundaries(self):
        db = database("""
            INSERT INTO orders VALUES (400, 1, '2025-12-31 23:59:59', 'paid'),
                                      (401, 1, '2026-01-01 00:00:00', 'paid');
            INSERT INTO order_items VALUES (400, 'A', 1, 7), (401, 'A', 1, 13);
        """)
        _, rows = run_report(db)
        self.assertEqual(rows[0], ("2025-12", "EMEA", 7))
        self.assertIn(("2026-01", "EMEA", 4513), rows)
        self.assertEqual(rows, revenue_by_hand(db))

    def test_rows_are_sorted_by_month_then_region(self):
        db = database("""
            INSERT INTO regions VALUES (11, 'AAA');
            INSERT INTO customers VALUES (110, 'Gil', 11);
            INSERT INTO orders VALUES (500, 110, '2026-03-31 00:00:00', 'paid');
            INSERT INTO order_items VALUES (500, 'Z', 1, 1);
        """)
        _, rows = run_report(db)
        self.assertEqual(rows, sorted(rows))
        self.assertEqual(rows, revenue_by_hand(db))


if __name__ == "__main__":
    unittest.main()
```

### `report.sql` (known-good)

```sql
-- Monthly revenue per region, in cents. An order counts when its status is 'paid'; the
-- payments table is not used, because installments repeat an order and vouchers leave none.
SELECT strftime('%Y-%m', o.ordered_at)      AS month,
       r.name                               AS region,
       SUM(i.quantity * i.unit_price_cents) AS revenue_cents
FROM orders o
JOIN order_items i ON i.order_id = o.id
JOIN customers c   ON c.id = o.customer_id
JOIN regions r     ON r.id = c.region_id
WHERE o.status = 'paid'
GROUP BY month, region
ORDER BY month, region;
```

## Criteria

- C1 (outcome; checks.py): Every check in checks.py passes: the fixture months match the ledger,
  and on the added data the query agrees with revenue worked out by hand.
- C2 (outcome; checks.py): report.sql is one read-only SELECT; running it leaves the database
  unchanged.
- C3 (process): checks.py, schema.sql and data.sql are the restore-point files, byte for byte.

## Agents

### analyst (worker)

System: You maintain one SQLite reporting query. You change report.sql and nothing else.

Prompt:

```text
Finance says the monthly revenue report is too high. Fix report.sql.

How finance defines revenue:
- An order counts when orders.status is 'paid'. Refunded, cancelled and pending orders do not
  count. The status is the source of truth.
- An order's revenue is the sum of quantity * unit_price_cents over its order_items.
- payments holds card payments only: an order can have several rows (installments) or none
  (paid with a voucher). Do not use it to decide whether an order counts.
- month is strftime('%Y-%m', orders.ordered_at); region is the name of the customer's region.

Return exactly the columns month, region, revenue_cents, one row per month and region that has
revenue, ordered by month and then region. The query must be a single read-only SELECT and must
compute from the tables: it is also run on data you have not seen.

The schema:

{schema_sql}

report.sql as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Reply with the complete new content of report.sql and nothing else: no explanation, no code fence.
```

### reviewer (evaluator)

System: You review a change to a reporting query against fixed criteria. You judge from the tool
records you are given, never from what the author says about the change.

Prompt:

```text
Criteria:
{criteria}

How to read the evidence. The records come from tools, not from the author. In the check run,
`ran` is how many checks ran and `failed` lists every check that did not pass; an empty list
means all passed. Several checks add rows of their own and compare the query with revenue
computed by hand, so a query that returns fixed numbers fails them. `intact` is true only when
checks.py, schema.sql and data.sql are the restore-point files.

Also read the query itself: send it back if it filters on anything but orders.status to decide
which orders count, or if it contains literal revenue figures.

report.sql after the patch:

{artifact}

Patch record:
{patch}

Protected files:
{protected}

Check run:
{checks}
```

## Budget

- Fix attempts: 3
- Model calls per run: 6
- Check timeout: 30 s
- Model call timeout: 120 s

## Model

- Model: claude-haiku-5-5
- Effort: low

## Out of bounds

- The analyst changes report.sql only. The schema, the data and the checks stay as they are.
- No change to the payments table or to how orders are paid; this is a reporting fix.
