# Idempotency keys
An idempotency key is a unique value the client sends with a request that changes state.
The server stores the key with the result of the first request it processed.
A retried request with the same key returns the stored result instead of charging again.
Keys should expire after a window long enough to cover every client retry.
