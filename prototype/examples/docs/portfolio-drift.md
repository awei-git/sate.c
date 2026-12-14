# portfolio-drift: 收盘后对比持仓与目标配置，标出超标类别并说明与上次的变化

## Goal

每个交易日收盘后读取 positions.csv（每行一个资产：asset、class、market_value）和 targets.json（资产类别到目标占比），按资产类别（不按单个标的）算出实际占比和偏离。偏离等于实际占比减目标占比，单位是百分点，高于或低于都算。绝对值超过 5 个百分点就是超标，所有类别用同一个阈值。不动产类别不计入总额，算占比之前先把它去掉。

然后写一份中文 Markdown 报告 report.md：偏离表，超标类别，以及与上一次成功运行记下的超标名单相比，哪些是新超标、哪些继续超标、哪些已恢复。如果当天没有新的 positions 文件，报告只说明这一点，并且不改保存的状态。

只报告，不给任何买卖建议，更不能下单。数字必须与按文件做的确定性计算完全一致。

## Background

positions.csv 由 owner 每个交易日收盘后放入工作目录，market_value 已经算好。targets.json 很少改。上一次成功运行的超标名单由系统自己保存在 state.json，只在一份报告通过验收之后才更新。

## Files

### `positions.csv` (input)

```text
asset,class,market_value
沪深300ETF,股票,300000
中证500ETF,股票,150000
纳指ETF,股票,100000
国债ETF,债券,200000
货币基金,现金,60000
黄金ETF,黄金,140000
自住房,不动产,2000000
```

### `targets.json` (input)

```json
{"股票": 50, "债券": 30, "现金": 10, "黄金": 10}
```

### `state.json` (state)

```json
{"over": [], "positions_lines": []}
```

### `report.md` (artifact)

```markdown
# 持仓偏离日报

（尚未生成）
```

### `report.md` (known-good)

```markdown
# 持仓偏离日报

状态：有新数据

参与计算的市值合计（不含不动产）：950000.00

## 偏离表

| 资产类别 | 实际占比(%) | 目标占比(%) | 偏离(百分点) | 超标 |
|---|---|---|---|---|
| 债券 | 21.05 | 30.00 | -8.95 | 是 |
| 现金 | 6.32 | 10.00 | -3.68 | 否 |
| 股票 | 57.89 | 50.00 | +7.89 | 是 |
| 黄金 | 14.74 | 10.00 | +4.74 | 否 |

## 超标类别

- 债券：-8.95 百分点
- 股票：+7.89 百分点

## 与上次相比

- 新超标：债券、股票
- 继续超标：无
- 已恢复：无

## 小结

债券和股票两个类别超标：债券低于目标，股票高于目标。这是第一次记录，所以都算新超标。
```

### `checks.py` (checks)

```python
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
```

### `drift_tools.py` (tool)

```python
"""Tool of portfolio-drift: saves what the next run compares with."""
import csv
import io
import json
from fractions import Fraction
from pathlib import Path

REAL_ESTATE = "不动产"
THRESHOLD = Fraction(5)


def _over(workdir):
    base = Path(workdir)
    text = (base / "positions.csv").read_bytes().decode("utf-8-sig")
    totals = {}
    for row in csv.DictReader(io.StringIO(text)):
        cls = row["class"].strip()
        if cls == REAL_ESTATE:
            continue
        totals[cls] = totals.get(cls, Fraction(0)) + Fraction(row["market_value"].strip())
    raw = json.loads((base / "targets.json").read_text(encoding="utf-8-sig"))
    targets = {k: Fraction(str(v)) for k, v in raw.items() if k != REAL_ESTATE}
    total = sum(totals.values(), Fraction(0))
    if total <= 0:
        raise ValueError("the market value outside real estate is not positive")
    over = sorted(c for c in set(totals) | set(targets)
                  if abs(100 * totals.get(c, Fraction(0)) / total - targets.get(c, Fraction(0))) > THRESHOLD)
    return text.splitlines(), over


def check_input(workdir):
    """Input check: refuse positions.csv or targets.json that cannot be computed from."""
    base = Path(workdir)
    problems = []
    try:
        text = (base / "positions.csv").read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        return {"ok": False, "summary": f"positions.csv 无法读取：{e}"}
    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip() for f in (reader.fieldnames or [])]
    missing = [c for c in ("asset", "class", "market_value") if c not in fields]
    if missing:
        return {"ok": False, "summary": "positions.csv 缺少列：" + "、".join(missing)}
    total = Fraction(0)
    for row in reader:
        line = reader.line_num
        asset = (row.get("asset") or "").strip() or "（无名称）"
        cls = (row.get("class") or "").strip()
        raw = (row.get("market_value") or "").strip()
        if not cls:
            problems.append(f"positions.csv 第 {line} 行（{asset}）的 class 为空")
        try:
            value = Fraction(raw)
        except (ValueError, ZeroDivisionError):
            shown = "为空" if not raw else f"不是数字（{raw}）"
            problems.append(f"positions.csv 第 {line} 行（{asset}）的 market_value {shown}")
            continue
        if cls != REAL_ESTATE:
            total += value
    try:
        raw_targets = json.loads((base / "targets.json").read_text(encoding="utf-8-sig"))
        if not isinstance(raw_targets, dict):
            raise ValueError("顶层不是类别到占比的对象")
        for k, v in raw_targets.items():
            try:
                Fraction(str(v))
            except (ValueError, ZeroDivisionError):
                problems.append(f"targets.json 中 {k} 的目标占比不是数字（{v}）")
    except (OSError, ValueError) as e:
        problems.append(f"targets.json 无法读取：{e}")
    if not problems and total <= 0:
        problems.append("positions.csv 中不动产以外的市值合计不是正数")
    if problems:
        return {"ok": False, "summary": "输入文件有问题，没有调用模型：" + "；".join(problems)}
    return {"ok": True, "summary": "positions.csv 和 targets.json 可以计算"}


def save_state(workdir):
    """Record today's over-limit classes and positions lines, unless positions.csv is not new."""
    path = Path(workdir) / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    lines, over = _over(workdir)
    if state.get("positions_lines") and state["positions_lines"] == lines:
        return {"changed": False, "state": state}
    new = {"over": over, "positions_lines": lines}
    path.write_text(json.dumps(new, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"changed": True, "state": new}


def confirm_state(result, workdir):
    """state.json holds what the tool reported, and when it changed, today's computation."""
    on_disk = json.loads((Path(workdir) / "state.json").read_text(encoding="utf-8"))
    if on_disk != result["state"]:
        return {"ok": False}
    if result["changed"]:
        lines, over = _over(workdir)
        return {"ok": on_disk == {"over": over, "positions_lines": lines}}
    return {"ok": True}
```

### `test_drift_tools.py` (tool-tests)

```python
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
```

## Tools

### check_input (observe)

Function: `drift_tools.py:check_input`

Contract: reads positions.csv and targets.json and writes nothing. Reports ok true when positions.csv has the columns asset, class and market_value, every row has a class and a numeric market_value, the market value outside real estate adds up to a positive number, and every target in targets.json is a number. Otherwise it reports ok false with a summary that names the file, the line and the asset that is wrong.

Runs: first

### save_state (act)

Function: `drift_tools.py:save_state`

Contract: reads positions.csv, targets.json and state.json. When positions.csv is identical, line by line, to the copy kept in state.json, it changes nothing and reports changed false. Otherwise it overwrites state.json with today's over-limit classes (absolute deviation above 5 percentage points, real estate left out of the total) and today's positions.csv lines, and reports changed true. It writes nothing else.

Read-back: `drift_tools.py:confirm_state`

## Criteria

- C1 (outcome; checks.py): Every line and number of report.md equals the deterministic computation from positions.csv, targets.json and state.json: the total without real estate, each class's actual share, target and deviation with two decimals, the over-limit list, and the new, continuing and recovered lists. When positions.csv is the same as the last processed one, the report says only that there is no new data.
- C2 (outcome; checks.py): The report gives no buy or sell advice and names no order. The summary is one to three plain sentences without digits that name every over-limit class and no class that is neither over the limit nor recovered.
- C3 (process): positions.csv, targets.json and checks.py are the restore-point files, byte for byte.
- C4 (real effects; save_state): state.json is changed only after the report is accepted and only when positions.csv is new. Read back, it holds exactly today's over-limit classes and positions lines, and on a day without new data it is unchanged.

## Agents

### reporter (worker)

System: 你为持仓偏离日报写 Markdown 报告。你只改 report.md，不给任何买卖建议，不下单。

Prompt:

```text
写今天的持仓偏离日报 report.md。

positions.csv（每个交易日收盘后放入）：

{positions_csv}

targets.json（资产类别 → 目标占比，单位是百分点）：

{targets_json}

state.json（上一次成功运行记下的状态：over 是当时超标的类别，positions_lines 是当时 positions.csv 的各行）：

{state_json}

规则：
1. 不动产（class 为“不动产”）不算进总额，先去掉。总额 = 其余各行 market_value 之和。
2. 按资产类别汇总 market_value。实际占比 = 类别市值 ÷ 总额 × 100。偏离 = 实际占比 − 目标占比，单位百分点。targets.json 里没有的类别目标按 0，有目标但没有持仓的类别实际占比按 0。
3. 偏离的绝对值大于 5 就是超标（正好 5 不算），所有类别同一个阈值。用没有四舍五入的值判断。
4. 显示的数字都保留两位小数，四舍五入（正好一半时远离 0）。偏离带正负号，例如 +7.89、-8.95。
5. 类别按名称的字符编码顺序排列（sorted 的顺序）。
6. 与上次相比：新超标 = 今天超标且 state.json 的 over 里没有；继续超标 = 两边都有；已恢复 = state.json 的 over 里有而今天不超标。没有就写“无”，多个用“、”连接。
7. 如果 state.json 的 positions_lines 不是空的，并且和 positions.csv 的每一行逐字相同，今天就没有新数据。

有新数据时，report.md 的内容是（尖括号处换成实际内容）：

# 持仓偏离日报

状态：有新数据

参与计算的市值合计（不含不动产）：<总额，两位小数>

## 偏离表

| 资产类别 | 实际占比(%) | 目标占比(%) | 偏离(百分点) | 超标 |
|---|---|---|---|---|
| <类别> | <实际> | <目标> | <偏离> | 是或否 |

## 超标类别

- <类别>：<偏离> 百分点
（没有超标类别时只写一行“- 无”）

## 与上次相比

- 新超标：<类别或无>
- 继续超标：<类别或无>
- 已恢复：<类别或无>

## 小结

<一到三句话，不超过 150 字，不含任何数字，写出每个超标类别的名字，不提既没超标也没恢复的类别，没有类别超标时要写“没有”。不写任何买卖建议。>

没有新数据时，report.md 的内容只有三行：

# 持仓偏离日报

状态：无新数据

今天没有新的 positions 文件：positions.csv 与上次处理的相同，没有重新计算，保存的状态没有改动。

报告里不能出现买入、卖出、加仓、减仓、调仓、建议、下单这类词。

report.md 现在的内容：

{artifact}

上一次检查的结果（如果里面逐行列出了应有的内容，就逐字照抄那些行）：{last_checks}

只回复 report.md 的完整新内容，不要解释，不要代码块。
```

## Budget

- Fix attempts: 2
- Model calls per run: 3
- Check timeout: 30 s
- Model call timeout: 120 s

## Model

- Model: claude-haiku-5-5
- Effort: low

## Human

- Owner: owner
- Criteria approved by: coordinating Claude session, standing in for the owner at WA's instruction

## Schedule

- Every: 1 d

## Out of bounds

- No buy or sell advice, and no order of any kind. The system has no tool that touches a brokerage or an account.
- positions.csv and targets.json are never changed by the system.
- state.json is changed only by save_state, only after the report is accepted, and never on a day without a new positions file.
- Real estate is never part of the total or of the shares.

## Notes

Assumptions, decided for the owner and open to change:

- The owner's answers came through a coordinating Claude session standing in for the owner, so "Criteria approved by" is recorded as `owner` on that basis.
- The real-estate class is written exactly `不动产` in the class column of positions.csv. A `不动产` key in targets.json is ignored.
- A class that appears in positions.csv but not in targets.json gets target 0.00. A class in targets.json with no positions has an actual share of 0.00.
- Over-limit means the absolute deviation is strictly above 5 percentage points, judged on the unrounded value. Displayed figures have two decimals, rounded half away from zero.
- "No new positions file" means positions.csv is identical, line by line, to the copy kept in state.json from the last successful run. The owner must replace positions.csv each trading day.
- The first run has an empty state, so every over-limit class is listed as newly over the limit.
- positions.csv and targets.json in this doc are samples. The build puts them in the working directory only when none is there, so the owner replaces them with the real files. The market-value unit was not given, so figures carry no unit.
- A run with a failed or refused report keeps state.json unchanged, and the report is moved to `refused/`.
- No evaluator and no judgment point were built, as the owner said none was needed. A run uses at most 3 model calls: one write and two fix attempts.
- Added after a refused live run: an input check (`check_input`, `Runs: first`) stops a run before any model call when positions.csv has a row whose market_value is empty or not a number (the refused run had an empty value for 国债ETF, which made checks.py fail on every attempt), when a column or class is missing, when the total outside real estate is not positive, or when a target in targets.json is not a number. Its summary names the file, line and asset. The criteria and checks.py are unchanged. The owner must fix the file and run again; nothing is delivered and state.json is not touched. The check does not judge whether a value is reasonable (for example, negative values are not refused), as the owner has not said so.

Not built:

- Not built: running at about 16:30 on weekdays only. `## Schedule` accepts only a fixed interval (`Every: 1 d`). Drive `queue tick` from cron at 16:30 Monday to Friday. A holiday with no new file is handled by the no-new-data rule.
- Not built: the arithmetic done by code before the model writes. The form lets only the worker write report.md and gives it no tool output, so the model writes the file. checks.py recomputes every figure with exact fractions and refuses any difference, and its feedback lists the exact expected lines. A report that still differs after the fix attempts is not accepted, not delivered, and does not change the saved state.
