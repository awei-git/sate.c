# Incident note 0412 (fictional): duplicate charges at checkout
During a network partition, checkout retried charge requests that had already succeeded.
Forty-one customers were charged twice before the retry path was disabled.
The fix sent the order id as the idempotency key on every charge request.
Further reading: https://example.org/payments/idempotency
