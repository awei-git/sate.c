# Gateway rate-limit policy

Limits are per API key. A window is any 60 seconds, starting at any moment.

1. Login (`/v1/login` and every path under it): at most 10 requests from one key get through
   in any window.
2. Search (`/v1/search` and every path under it): a key that sends a steady 20 requests per
   second is never refused, and a key that sends 100 requests at once after being idle gets all
   100 through. At most 2000 requests from one key get through in any window.
3. Every other path under `/v1/`: a key that sends 30 requests at once after being idle gets all
   30 through. At most 600 requests from one key get through in any window.
4. Any path outside `/v1/` falls to the default rule: at most 120 requests from one key get
   through in any window.

How limits.json is read: the limiter takes the first rule in `routes` whose `prefix` the path
starts with, else `default`. Each rule is a token bucket per key that holds at most `burst`
tokens, starts full, and refills at `refill_per_minute` tokens per minute. A request takes one
token or is refused. So in any window a rule lets at most `burst + refill_per_minute` requests
through, and a steady rate is served for good only when the refill keeps up with it.
