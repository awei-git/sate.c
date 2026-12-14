import json
import tempfile
import unittest
from pathlib import Path

import drift_tools

POSITIONS = (
    "asset,class,market_value\n"
    "沪深300ETF,股票,300000\n"
    "中证500ETF,股票,150000\n"
    "纳指ETF,股票,100000\n"
    "国债ETF,债券,200000\n"
    "货币基金,现金,60000\n"
    "黄金ETF,黄金,140000\n"
    "自住房,不动产,2000000\n"
)
TARGETS = {"股票": 50, "债券": 30, "现金": 10, "黄金": 10}


class DriftTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.write("positions.csv", POSITIONS)
        self.write("targets.json", json.dumps(TARGETS, ensure_ascii=False))
        self.write("state.json", json.dumps({"over": [], "positions_lines": []}))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")

    def state(self):
        return json.loads((self.dir / "state.json").read_text(encoding="utf-8"))

    def test_real_estate_is_left_out(self):
        self.assertEqual(drift_tools._over(self.dir)[1], ["债券", "股票"])

    def test_exactly_five_points_is_not_over(self):
        self.write("targets.json", json.dumps({"股票": 50, "债券": 50}, ensure_ascii=False))
        self.write("positions.csv", "asset,class,market_value\na,股票,55\nb,债券,45\n")
        self.assertEqual(drift_tools._over(self.dir)[1], [])
        self.write("positions.csv", "asset,class,market_value\na,股票,5501\nb,债券,4499\n")
        self.assertEqual(drift_tools._over(self.dir)[1], ["债券", "股票"])

    def test_class_without_target_counts_as_zero(self):
        self.write("targets.json", json.dumps({"股票": 100}, ensure_ascii=False))
        self.write("positions.csv", "asset,class,market_value\na,股票,90\nb,现金,10\n")
        self.assertEqual(drift_tools._over(self.dir)[1], ["债券"] if False else ["现金", "股票"])

    def test_save_then_stale_then_new(self):
        first = drift_tools.save_state(self.dir)
        self.assertTrue(first["changed"])
        self.assertEqual(drift_tools.confirm_state(first, self.dir), {"ok": True})
        self.assertEqual(self.state()["over"], ["债券", "股票"])
        before = (self.dir / "state.json").read_text(encoding="utf-8")
        second = drift_tools.save_state(self.dir)
        self.assertFalse(second["changed"])
        self.assertEqual((self.dir / "state.json").read_text(encoding="utf-8"), before)
        self.assertEqual(drift_tools.confirm_state(second, self.dir), {"ok": True})
        self.write("positions.csv", POSITIONS.replace("国债ETF,债券,200000", "国债ETF,债券,285000"))
        third = drift_tools.save_state(self.dir)
        self.assertTrue(third["changed"])
        self.assertEqual(drift_tools.confirm_state(third, self.dir), {"ok": True})

    def test_confirm_catches_a_wrong_state(self):
        result = drift_tools.save_state(self.dir)
        self.write("state.json", json.dumps({"over": [], "positions_lines": []}))
        self.assertEqual(drift_tools.confirm_state(result, self.dir), {"ok": False})

    def test_check_input_accepts_the_sample(self):
        self.assertTrue(drift_tools.check_input(self.dir)["ok"])

    def test_check_input_refuses_an_empty_market_value(self):
        self.write("positions.csv", "asset,class,market_value\n沪深300ETF,股票,280000\n国债ETF,债券,\n比特币,加密货币,50000\n")
        result = drift_tools.check_input(self.dir)
        self.assertFalse(result["ok"])
        self.assertIn("国债ETF", result["summary"])
        self.assertIn("market_value", result["summary"])

    def test_check_input_refuses_a_non_number_and_a_missing_column(self):
        self.write("positions.csv", "asset,class,market_value\na,股票,abc\n")
        self.assertFalse(drift_tools.check_input(self.dir)["ok"])
        self.write("positions.csv", "asset,class\na,股票\n")
        self.assertIn("market_value", drift_tools.check_input(self.dir)["summary"])

    def test_check_input_refuses_a_bad_target_and_a_zero_total(self):
        self.write("targets.json", json.dumps({"股票": "x"}, ensure_ascii=False))
        self.assertIn("targets.json", drift_tools.check_input(self.dir)["summary"])
        self.write("targets.json", json.dumps(TARGETS, ensure_ascii=False))
        self.write("positions.csv", "asset,class,market_value\n自住房,不动产,100\n")
        self.assertFalse(drift_tools.check_input(self.dir)["ok"])


if __name__ == "__main__":
    unittest.main()
