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

Edit report.sql in the current directory in place so that it holds the complete new query.
Change no other file. Your reply is not read: only report.sql counts.
