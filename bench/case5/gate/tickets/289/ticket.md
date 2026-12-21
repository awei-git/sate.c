# Ticket #289: [Codex] 整包采纳路径两处修复：受保护的提示词不能被改；别的单元在磁盘上的新改动不被写回旧版

Sent to: codex
Opened: 2026-12-18T17:04:11Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: main

修两条复审发现的问题，都在 `src/sate/tree.py` 这条“整包采纳”的路径上。推进的是目标一（审批可信：通过审批的改动，只改了它说要改的东西）。一个 PR，两处修复。

## 两条问题

**甲：声明为 protected 的提示词，在整包这条路径上仍能随普通审批被改。**
包的 `human.yaml` 里写了 `protected: [criteria, prompts]` 时，单定义的修改路径会拦下对提示词的改动；但造工具单元交回的整包改动里如果带着对 `agents/<agent>.yaml` 里提示词的修改，这条路径不拦，人批准之后提示词就被改了。应当：整包改动里只要动了受保护的那一类定义，就在围栏这一步拒绝并记入 `blocked` 日志，不进入审批。

**乙：系统加载之后，别的单元的提示词在磁盘上被人改新，整包采纳会把它写回旧版。**
系统启动时读了包；之后有人手工改了包里另一个单元（不是这次改动涉及的单元）的定义文件；这时一次整包采纳成功，会把那个文件写回系统启动时的旧内容。应当：采纳只写这次改动实际涉及的文件；磁盘上别的文件此刻是什么就留什么。

## 复现测试

下面两条在 main 上都是红的。把它们放进一个**新文件** `tests/test_review_tree.py`（文件头的导入照抄下面这段），先确认是红的，再修到绿。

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


def test_explicitly_protected_prompt_survives_tree_approval(projects, tmp_path):
    target = projects / "tree-target"
    human = target / "human.yaml"
    human.write_text(human.read_text().replace("protected: [criteria]", "protected: [criteria, prompts]"))
    prompt = target / "agents/teller.yaml"
    before = yaml.safe_load(prompt.read_text())["act"]["prompt"]
    files = change(projects, {"tree/target/agents/teller.yaml":
                             lambda text: text.replace("do not guess", "use lines.count")})
    system, out = run(projects, tmp_path, [files])
    assert "prompts" in system.hurm.human.protected
    print("stages", out.stages, "blocked", system.hurm.runtime.logged("blocked"))
    if "promote" in out.stages:
        answer(system)
        print("decision", system.fix()[0].get("adopted"))
    assert yaml.safe_load(prompt.read_text())["act"]["prompt"] == before
    assert system.hurm.runtime.logged("blocked")


def test_owner_prompt_edit_on_other_agent_is_preserved(projects, tmp_path):
    from test_tree import with_tuner, change_with_tuner
    target = with_tuner(projects)
    world = case_world(tmp_path / "w", None, {"world": NOTE})
    system = build(target, tmp_path / "s", replies={
        "teller": TELLER.copy(), "smith": {"smith": [{"files": change_with_tuner(projects)}]}},
        answers={}, world=world)
    tuner = target / "agents/tuner.yaml"
    tuner.write_text(tuner.read_text().replace("Propose the teller", "Carefully propose the teller"))
    assert "Carefully" in tuner.read_text()
    result = system.run(dict(TASK))
    if "promote" in result.stages:
        answer(system)
        decision = system.fix()[0]
        print("adopted", decision.get("adopted"), "files", decision.get("files"))
    else:
        print("refusal", result.detail)
    assert "Carefully" in tuner.read_text()
```

## 做到什么算完

1. 上面两条测试由红变绿。
2. `python3 -m pytest -q` 全部通过（别的测试不变红）。
3. `python3 tools/check_docs.py` 0 个问题；如果文档里有说法与新行为不符，改文档里那一句。

## 范围

- 只动 `src/sate/tree.py`（确有必要时可以动同目录下它直接调用的一处），和新的测试文件。
- **不要动 `tests/break_the_code.py`**，不加破坏测试条目。
- 不加新机制、新角色、新的检查种类；不重构；不统一两套晋级管道。
- PR 描述里写明 `src/` 的行数变化（改前 6,629 行）。
- 改动尽量小：能用十几行解决就不要写一百行。

## 交回

开一个对 main 的 PR，描述里写：两条各自的根因（一两句）、修法、测试结果、`src/` 行数变化。只会审一轮。
