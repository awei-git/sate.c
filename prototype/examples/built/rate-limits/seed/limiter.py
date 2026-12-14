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
