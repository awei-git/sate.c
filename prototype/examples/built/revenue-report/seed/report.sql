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
