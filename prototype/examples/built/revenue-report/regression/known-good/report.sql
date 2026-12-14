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
