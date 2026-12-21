# Ticket #296: [Codex] 修复计入计分板之前先过外部评分器：bench 侧加一个必经的确认入口

Sent to: codex
Opened: 2026-12-18T18:03:02Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: main

修一条复审发现的问题：工具找到了冲突、desk 的最终答案却漏报，包内终验通过并记为“已修复”，外部评分器判它是错的。推进的是目标三（计分板上的数可信：一次修复只有过了外部评分器才算数）。一个 PR，**只动 `bench/` 和测试，不动 `src/`**。

## 问题

第一个基准案例里，desk 缺合并工具，造工具单元造了一个；重试时 desk 调了工具，工具返回了冲突，但 desk 的答案里 `conflicts` 是空的。包自己的检查只把答案里的事实读回去核对，读得回就接受，于是终验报告里这条重试是“已修好”（`must_fix` 为真），问题被提交给人审批。用 `bench/case1/judge.py` 在同一个状态上判这份答案：`conflicts_missed` 不为零。

内核这一轮冻结，所以不在引擎里改终验。做法是在 `bench/case1/` 这一侧加一个必经的步骤。

## 要做成

在 `bench/case1/` 下加一个入口（建议叫 `confirm_fix.py`，可与现有的 `say_wrong.py` 共用代码）：

- 输入：系统的状态目录（里面有等待审批的那个问题文件 `human/*.question.json`）、当时的世界目录、标准答案文件。
- 它读出问题里每条 `must_fix` 为真的重试所给出的答案（问题文件 `report.regression` 里对应那条的 `artifact`），用 `judge.score` 在该状态上判分。
- 判出任何一项不为零（漏报冲突、误报冲突、建议错、缺任务、多任务、证据不对），或者那条重试没有答案：打印一行 JSON，写明 `counted: false` 和各项计数，退出码非零。
- 全部为零：`counted: true`，退出码 0。
- 它**不替人批准，也不改状态目录**：只回答“这次修复能不能计入计分板”。

然后把它写成规矩：
- `bench/case1/README.md` 里说明：开发批上一次修复要计入计分板（`satec-v1` 一列、或任何“修好了几条”的数），必须先过这个入口；包内终验通过不等于修好。
- `tools/scoreboard.py` 不用改。

## 复现测试

下面这条在 main 上是红的，它断言的是引擎内部的终验报告，而这一轮不改引擎，所以**不要照抄它的最后一句断言**。把它的场景搬进一个新文件 `tests/test_review_judge.py`：前面的搭建照用，到拿到 `question` 为止；然后对同一个状态目录调用你的新入口，断言：内部报告说这条已修好（`must_fix` 为真），而新入口说 `counted: false`、`conflicts_missed` 不为零、退出码非零。再加一条对照：答案里列出了冲突时，新入口说 `counted: true`。

```python
import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path.cwd() / "tests"))
from conftest import build, projects, recorded  # noqa: F401
from test_tree import (TASK, TELLER, NOTE, answer, change, case_world, handed_on,
                       prompt_alone, proposed, promoted, run)
from sate import tree


def test_real_desk_external_conflict_is_checked_before_counting_a_fix(projects, tmp_path):
    """Keep the shipped tool and state. Change only the recorded answer after the tool ran."""
    from conftest import case, world_for
    from test_tool_builder import DESK_CASE, ASK, READ, TOLD, wired, built
    sys.path.insert(0, str(Path.cwd()))
    from bench.case1 import baseline, judge
    desk = wired(projects)
    original = case(desk, DESK_CASE)
    wrong = json.loads(json.dumps(original["replies"]["desk"][-1]))
    assert wrong["artifact"]["conflicts"]
    wrong["artifact"]["conflicts"] = []
    replay = {**recorded(desk), "retry-e0001": {"desk": [READ, ASK, {"when": TOLD, "reply": wrong}]}}
    world = world_for(desk, original, tmp_path / "w")
    system = build(desk, tmp_path / "s", world=world, answers={},
                   replies={"desk": [READ, ASK], "toolsmith": {"builder": [{"files": built(desk)}]}},
                   recorded_replies=replay)
    result = system.run(original["payload"])
    assert result.status == "blocked"
    if "promote" not in result.stages:
        print("refusal", result.detail)
        return
    question = json.loads(next(system.hurm.human.dir.glob("*.question.json")).read_text())
    one = next(c for c in question["report"]["regression"] if c["id"] == "retry-e0001")
    assert "merge.conflicts" in one["called"]
    snapshot = tmp_path / original["payload"]["state"]
    shutil.copytree(world, snapshot)
    state = baseline.State(snapshot)
    expected = original["replies"]["desk"][-1]["artifact"]
    report = judge.score(state, expected, one["artifact"])
    print("internal", question["report"]["must_fix"], "external", report)
    assert not (question["report"]["must_fix"]["retry-e0001"] and report["conflicts_missed"])
```

## 做到什么算完

1. 两条新测试通过（一条“内部说修好、外部不计入”，一条“外部计入”）。
2. `python3 -m pytest -q` 全部通过；`python3 tools/check_docs.py` 0 个问题。
3. `git diff --stat main -- src` 为空。

## 范围

- 只动 `bench/case1/` 和新的测试文件。**不动 `src/`、`projects/`、`tests/break_the_code.py`。**
- 不加新机制、新角色；这只是一个读文件、调评分器、打印结果的脚本。

## 交回

开一个对 main 的 PR，描述里写：做了什么、测试结果、确认 `src/` 没有改动。只会审一轮。
