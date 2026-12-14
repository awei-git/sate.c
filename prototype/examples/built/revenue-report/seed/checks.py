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
