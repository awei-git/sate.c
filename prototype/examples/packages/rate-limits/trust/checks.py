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
