# Retries and timeouts
A client that times out cannot tell whether the server processed the request.
Retrying a payment request after a timeout can charge the card twice when the server has no record of the first attempt.
Exponential backoff spaces retries out but does not prevent duplicate charges.
