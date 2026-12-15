# Retries are a budget, not a reflex

A client that retries every failed call doubles the load on a service at the exact moment the
service is least able to take it. We learned this the slow way: a dependency had a five-minute
brownout, and our own retry loop kept it down for forty.

## What we changed

Every caller now draws retries from a shared token bucket. When the bucket is empty, the call
fails fast and the error is surfaced instead of hidden.

## What it cost

Some requests that used to succeed on the third attempt now fail on the first. That is the trade:
a visible error today instead of an invisible outage tomorrow.
