# revenue-report: monthly revenue per region that matches the books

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

## Notes

- The analyst is one agent run: the schema is in its prompt, and it edits report.sql in its copy.
  Only report.sql comes back.
