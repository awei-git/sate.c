"""Checks of report.md against positions.csv, targets.json and state.json. Nobody patches this file."""
import csv
import io
import json
import re
import unittest
from fractions import Fraction

REAL_ESTATE = "不动产"
THRESHOLD = Fraction(5)
TITLE = "# 持仓偏离日报"
STALE_LINE = "今天没有新的 positions 文件：positions.csv 与上次处理的相同，没有重新计算，保存的状态没有改动。"
HEADER = "| 资产类别 | 实际占比(%) | 目标占比(%) | 偏离(百分点) | 超标 |"
SEPARATOR = "|---|---|---|---|---|"
SUMMARY_HEADING = "## 小结"
FORBIDDEN = ["买入", "卖出", "买进", "卖掉", "加仓", "减仓", "补仓", "调仓", "增持", "减持",
             "建议", "下单", "再平衡", "应该", "应当"]


def read(name):
    with open(name, encoding="utf-8-sig") as f:
        return f.read()


def round2(x):
    """Fraction -> integer hundredths, half away from zero."""
    scaled = x * 100
    n, d = scaled.numerator, scaled.denominator
    q = (abs(n) * 2 + d) // (2 * d)
    return -q if n < 0 else q


def fmt(hundredths, signed=False):
    sign = "-" if hundredths < 0 else ("+" if signed else "")
    v = abs(hundredths)
    return f"{sign}{v // 100}.{v % 100:02d}"


def facts():
    text = read("positions.csv")
    totals = {}
    for row in csv.DictReader(io.StringIO(text)):
        cls = row["class"].strip()
        if cls == REAL_ESTATE:
            continue
        totals[cls] = totals.get(cls, Fraction(0)) + Fraction(row["market_value"].strip())
    targets = {k: Fraction(str(v)) for k, v in json.loads(read("targets.json")).items() if k != REAL_ESTATE}
    total = sum(totals.values(), Fraction(0))
    rows = []
    for cls in sorted(set(totals) | set(targets)):
        share = 100 * totals.get(cls, Fraction(0)) / total
        target = targets.get(cls, Fraction(0))
        dev = share - target
        rows.append({"cls": cls, "share": share, "target": target, "dev": dev, "over": abs(dev) > THRESHOLD})
    state = json.loads(read("state.json"))
    prev = set(state["over"])
    over = [r["cls"] for r in rows if r["over"]]
    return {
        "rows": rows,
        "total": total,
        "over": over,
        "new": sorted(set(over) - prev),
        "continuing": sorted(set(over) & prev),
        "recovered": sorted(prev - set(over)),
        "classes": [r["cls"] for r in rows],
        "stale": bool(state["positions_lines"]) and state["positions_lines"] == text.splitlines(),
    }


def names(items):
    return "、".join(items) if items else "无"


def expected_lines(f):
    if f["stale"]:
        return [TITLE, "状态：无新数据", STALE_LINE]
    lines = [TITLE, "状态：有新数据", f"参与计算的市值合计（不含不动产）：{fmt(round2(f['total']))}",
             "## 偏离表", HEADER, SEPARATOR]
    for r in f["rows"]:
        lines.append(f"| {r['cls']} | {fmt(round2(r['share']))} | {fmt(round2(r['target']))} | "
                     f"{fmt(round2(r['dev']), True)} | {'是' if r['over'] else '否'} |")
    lines.append("## 超标类别")
    over_rows = [r for r in f["rows"] if r["over"]]
    if over_rows:
        lines += [f"- {r['cls']}：{fmt(round2(r['dev']), True)} 百分点" for r in over_rows]
    else:
        lines.append("- 无")
    lines += ["## 与上次相比",
              f"- 新超标：{names(f['new'])}",
              f"- 继续超标：{names(f['continuing'])}",
              f"- 已恢复：{names(f['recovered'])}",
              SUMMARY_HEADING]
    return lines


class Report(unittest.TestCase):
    def setUp(self):
        self.f = facts()
        self.expected = expected_lines(self.f)
        self.raw = read("report.md")
        self.lines = [re.sub(r"\s+", " ", ln.strip()) for ln in self.raw.splitlines() if ln.strip()]

    def head(self):
        if self.f["stale"]:
            return self.lines
        self.assertIn(SUMMARY_HEADING, self.lines,
                      "report.md must end with the heading '## 小结' followed by one to three lines of prose")
        return self.lines[: self.lines.index(SUMMARY_HEADING) + 1]

    def test_every_line_and_number_matches_the_computation(self):
        what = ("report.md must contain exactly these non-blank lines, in this order, character for "
                "character (the lines after '## 小结' are free prose, see the summary rule):\n"
                + "\n".join(self.expected))
        self.assertEqual(self.head(), self.expected, what)

    def test_summary_is_prose_without_numbers_or_advice(self):
        if self.f["stale"]:
            self.skipTest("no new data: the report has no summary")
        summary = self.lines[self.lines.index(SUMMARY_HEADING) + 1:] if SUMMARY_HEADING in self.lines else []
        text = "".join(summary)
        self.assertTrue(1 <= len(summary) <= 3, "the lines after '## 小结' must be one to three lines of prose")
        self.assertFalse(any(ln.startswith(("#", "|", "- ")) for ln in summary),
                         "the summary is plain sentences: no heading, table row or bullet")
        self.assertLessEqual(len(text), 150, "the summary must be at most 150 characters")
        self.assertFalse(any(ch.isdigit() for ch in text),
                         "the summary must contain no digits: the numbers are only in the table")
        if self.f["over"]:
            for cls in self.f["over"]:
                self.assertIn(cls, text, f"the summary must name every over-limit class, including {cls}")
        else:
            self.assertIn("没有", text, "no class is over the limit: the summary must say '没有' class is over")
        allowed = set(self.f["over"]) | set(self.f["recovered"])
        for cls in self.f["classes"]:
            if cls not in allowed:
                self.assertNotIn(cls, text, f"the summary may only name over-limit or recovered classes, not {cls}")

    def test_no_trading_advice_or_orders(self):
        for word in FORBIDDEN:
            self.assertNotIn(word, self.raw, f"report.md only reports: it must not contain '{word}' or any advice to trade")


if __name__ == "__main__":
    unittest.main()
