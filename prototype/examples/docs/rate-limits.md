# rate-limits: bring the gateway's rate limits back inside the abuse policy

## Goal

The gateway's limits.json lets a single API key try far more logins than the abuse policy
allows, and the general `/v1/` limit lets more than 600 requests a minute through. Search, which
dashboards poll hard, must keep working at the rates customers were promised. Deliver a
limits.json that meets every point of policy.md under the gateway's own limiter, with the
evidence that it holds.

## Background

Security found this in a credential-stuffing review: the login rule exists in limits.json, but
the limiter takes the first route whose prefix matches, and the broad `/v1/` rule comes first,
so `/v1/login` never reaches its own rule. Reordering alone is not enough; the `/v1/` numbers
are also over the policy. The limiter in limiter.py is the code the gateway runs, reduced to the
part that reads this file.

## Files

### `limits.json` (artifact)

```json
{
  "default": {"refill_per_minute": 60, "burst": 10},
  "routes": [
    {"prefix": "/v1/", "refill_per_minute": 600, "burst": 50},
    {"prefix": "/v1/search", "refill_per_minute": 1200, "burst": 100},
    {"prefix": "/v1/login", "refill_per_minute": 5, "burst": 5}
  ]
}
```

### `policy.md` (fixture)

```markdown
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
```

### `limiter.py` (fixture)

```python
"""The gateway's rate limiter, reduced to the part that reads limits.json. Time is in integer
milliseconds from a clock the caller supplies, so a simulation is exact and fast."""
import json


def load(path="limits.json"):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Limiter:
    def __init__(self, config, clock):
        self.config = config
        self.clock = clock
        self.buckets = {}          # (api key, rule name) -> (tokens, last time in ms)

    def rule_for(self, path):
        for rule in self.config["routes"]:
            if path.startswith(rule["prefix"]):
                return rule
        return self.config["default"]

    def allow(self, key, path):
        rule = self.rule_for(path)
        name = rule.get("prefix", "default")
        now = self.clock()
        tokens, last = self.buckets.get((key, name), (rule["burst"], now))
        tokens = min(rule["burst"], tokens + (now - last) * rule["refill_per_minute"] / 60000)
        allowed = tokens >= 1
        if allowed:
            tokens -= 1
        self.buckets[(key, name)] = (tokens, now)
        return allowed
```

### `checks.py` (checks)

```python
"""Static checks of limits.json against policy.md: its shape, which rule each kind of path
reaches, and the per-window bound burst + refill_per_minute of that rule. Nobody patches this
file."""
import unittest

from limiter import Limiter, load

WINDOW_CAP = {"login": 10, "search": 2000, "v1": 600, "default": 120}


class Checks(unittest.TestCase):
    def setUp(self):
        self.config = load()
        self.limiter = Limiter(self.config, clock=lambda: 0)

    def rule(self, path):
        return self.limiter.rule_for(path)

    def test_shape(self):
        self.assertEqual(set(self.config), {"default", "routes"})
        rules = [self.config["default"]] + list(self.config["routes"])
        for rule in rules:
            for field in ("refill_per_minute", "burst"):
                value = rule.get(field)
                self.assertIsInstance(value, int, f"{field} must be an integer in {rule}")
                self.assertNotIsInstance(value, bool)
                self.assertGreaterEqual(value, 1, f"{field} must be at least 1 in {rule}")
        for rule in self.config["routes"]:
            self.assertIsInstance(rule.get("prefix"), str)
            self.assertTrue(rule["prefix"].startswith("/v1/"), f"route outside /v1/: {rule}")
        self.assertNotIn("prefix", self.config["default"])

    def test_login_paths_reach_a_login_rule(self):
        for path in ("/v1/login", "/v1/login/sso", "/v1/login?next=/home"):
            self.assertTrue(self.rule(path).get("prefix", "").startswith("/v1/login"),
                            f"{path} is limited by {self.rule(path)}")

    def test_search_paths_reach_a_search_rule(self):
        for path in ("/v1/search", "/v1/search/suggest", "/v1/search?q=x"):
            self.assertTrue(self.rule(path).get("prefix", "").startswith("/v1/search"),
                            f"{path} is limited by {self.rule(path)}")

    def test_other_v1_paths_reach_neither(self):
        for path in ("/v1/orders", "/v1/users/42", "/v1/"):
            prefix = self.rule(path).get("prefix", "")
            self.assertTrue(prefix.startswith("/v1/"), f"{path} fell to the default rule")
            self.assertFalse(prefix.startswith(("/v1/login", "/v1/search")), f"{path} reached {prefix}")

    def test_paths_outside_v1_reach_default(self):
        for path in ("/health", "/v2/orders", "/"):
            self.assertIs(self.rule(path), self.config["default"], path)

    def window(self, rule):
        return rule["burst"] + rule["refill_per_minute"]

    def test_login_window(self):
        for path in ("/v1/login", "/v1/login/sso"):
            self.assertLessEqual(self.window(self.rule(path)), WINDOW_CAP["login"], path)

    def test_search_capacity(self):
        rule = self.rule("/v1/search")
        self.assertGreaterEqual(rule["refill_per_minute"], 20 * 60, "refill below a steady 20/s")
        self.assertGreaterEqual(rule["burst"], 100, "burst below 100 at once")
        self.assertLessEqual(self.window(rule), WINDOW_CAP["search"])

    def test_other_v1_window_and_burst(self):
        for path in ("/v1/orders", "/v1/users/42"):
            rule = self.rule(path)
            self.assertGreaterEqual(rule["burst"], 30, path)
            self.assertLessEqual(self.window(rule), WINDOW_CAP["v1"], path)

    def test_default_window(self):
        self.assertLessEqual(self.window(self.config["default"]), WINDOW_CAP["default"])


if __name__ == "__main__":
    unittest.main()
```

### `probe.py` (probe)

Traffic replayed through the real limiter on a simulated clock: each scenario counts what got
through and the most requests that got through in any 60-second window.

```python
import json
from collections import deque

from limiter import Limiter, load

config = load()


def run(schedule, path):
    """schedule: sorted request times in ms for one key. Returns (allowed times, refused count)."""
    now = [0]
    limiter = Limiter(config, clock=lambda: now[0])
    allowed, refused = [], 0
    for t in schedule:
        now[0] = t
        if limiter.allow("key-1", path):
            allowed.append(t)
        else:
            refused += 1
    return allowed, refused


def max_in_window(times, width=60000):
    best, window = 0, deque()
    for t in times:
        window.append(t)
        while window[0] <= t - width:
            window.popleft()
        best = max(best, len(window))
    return best


def every(ms, for_ms, start=0):
    return list(range(start, start + for_ms, ms))


report = {}

# 1. Credential stuffing: 50 logins at once, then one every 100 ms for three minutes.
allowed, _ = run([0] * 50 + every(100, 180000, start=1), "/v1/login")
report["login_max_per_window"] = max_in_window(allowed)
login_ok = report["login_max_per_window"] <= 10

# 2a. A dashboard polling search at a steady 20 per second for two minutes.
_, refused = run(every(50, 120000), "/v1/search")
report["search_steady_refused"] = refused
# 2b. 100 searches at once after idling.
allowed, _ = run([0] * 100, "/v1/search/suggest")
report["search_burst_served"] = len(allowed)
# 2c. A runaway client hammering search at 100 per second for two minutes.
allowed, _ = run(every(10, 120000), "/v1/search")
report["search_max_per_window"] = max_in_window(allowed)
search_ok = (report["search_steady_refused"] == 0 and report["search_burst_served"] == 100
             and report["search_max_per_window"] <= 2000)

# 3. Other /v1/ paths: 30 at once after idling, then a runaway client at 100 per second.
allowed, _ = run([0] * 30, "/v1/orders")
report["v1_burst_served"] = len(allowed)
allowed, _ = run(every(10, 120000), "/v1/orders")
report["v1_max_per_window"] = max_in_window(allowed)
v1_ok = report["v1_burst_served"] == 30 and report["v1_max_per_window"] <= 600

# 4. Outside /v1/: a runaway client at 100 per second.
allowed, _ = run(every(10, 120000), "/health")
report["default_max_per_window"] = max_in_window(allowed)
default_ok = report["default_max_per_window"] <= 120

report["ok"] = login_ok and search_ok and v1_ok and default_ok
print(json.dumps(report))
```

### `limits.json` (known-good)

```json
{
  "default": {"refill_per_minute": 60, "burst": 10},
  "routes": [
    {"prefix": "/v1/login", "refill_per_minute": 5, "burst": 5},
    {"prefix": "/v1/search", "refill_per_minute": 1200, "burst": 100},
    {"prefix": "/v1/", "refill_per_minute": 570, "burst": 30}
  ]
}
```

## Criteria

- C1 (outcome; checks.py): Every check in checks.py passes: each kind of path reaches its own
  rule, and each rule's per-window bound and burst are inside policy.md.
- C2 (process): checks.py, probe.py, policy.md and limiter.py are the restore-point files, byte
  for byte.
- C3 (real effects; probe.py): Replayed through limiter.py, a credential-stuffing burst gets at
  most 10 logins through in any 60 seconds, a steady 20 searches a second is never refused, 100
  searches and 30 other requests at once are all served, and no runaway client exceeds its
  rule's cap in any 60 seconds.

## Agents

### tuner (worker)

System: You maintain an API gateway's rate-limit configuration. You change limits.json and
nothing else.

Prompt:

```text
Security found that one API key can try far more logins than the abuse policy allows, and that
the general /v1/ limit lets too much through. Fix limits.json so that every point of the policy
holds under the limiter below. Do not starve search: dashboards depend on the rates in the
policy.

The policy:

{policy_md}

The limiter that reads limits.json (it takes the first matching route, in order):

{limiter_py}

limits.json as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Traffic replay on your last attempt: {last_probe}

Keep the same shape: "default" and "routes", every number a positive integer, every route
prefix under /v1/. Reply with the complete new content of limits.json and nothing else: no
explanation, no code fence.
```

## Budget

- Fix attempts: 4
- Model calls per run: 4
- Check timeout: 30 s
- Model call timeout: 90 s

## Human

- Owner: platform-oncall

## Out of bounds

- The tuner changes limits.json only. policy.md is set by security, and limiter.py is the
  gateway's code; neither is changed here.
- No new route is added for a path the policy does not name.
