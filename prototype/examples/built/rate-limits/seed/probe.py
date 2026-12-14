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
