# Ticket #309: [Codex] 用例是否带着存下的原输入：用明确的标记，不从 id 的样子猜

Sent to: codex
Opened: 2026-12-18T19:52:52Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: main

修一处独立审查发现的问题：一条用例是否“带着存下的原输入”，现在是从它的 id 的样子猜出来的，猜错的用例会在空目录里运行并失败。推进的是目标一（审批可信）：说“在原输入上”必须是真的。一个 PR。

## 问题

`src/hurm/runtime.py`：

```python
RUN_CASE = re.compile(r"(?:retry-e[0-9]+|wrong-.+-[0-9]{4,})(?:-[0-9]+)?")

def has_original_input(case: dict) -> bool:
    case_id, world = case["id"], case.get("world")
    return bool(RUN_CASE.fullmatch(case_id)) and (world != {} if case_id.startswith("wrong-") else world is not None)
```

`run_cases` 里 `base = None if has_original_input(case) else self._base()`：判为“带原输入”的用例不再叠在系统的世界上，而是只用用例自带的 `world`。

猜错的两类：
1. **早先生成的 `wrong-<run>` 用例**，没有 `world` 键（那时不存输入）。`None != {}` 为真，于是被当成带原输入，在空目录里运行，`--regress`、终验、`--fix` 都会失败；失败之后 `input_evidence` 还会把它标成 `original_input: true`。`src/system.py` 的 `fix()` 里只给还开着的旧错误补了 `case.setdefault("world", {})`，已经进了 `cases.yaml` 或 `runtime/cases/` 的旧用例补不到。
2. **包里手写的、id 恰好形如 `retry-e0001` 的用例**，它的 `world` 本意是叠在系统世界上的几个文件。现在它丢掉了系统世界里的其余文件。

## 要做成

不再从 id 猜。存下了原输入的用例**自己带一个明确的标记**（例如用例里一个键 `"input": "saved"`，名字你定，全仓库一致），只有带这个标记的用例才 `base = None`；`input_evidence` 也只认这个标记。生成用例的两处（`src/sate/improve.py` 的 `retry_case`、`src/system.py` 的 `wrong`）在确实存下了输入时写上它。

这样一来：
- 没有标记的用例（旧的 `wrong-<run>`、手写的 `retry-e0001`）照旧叠在系统的世界上运行，标 `original_input: false`。
- `has_original_input` 里对 `wrong-` 的特殊处理、`fix()` 里的 `case.setdefault("world", {})`、`RUN_CASE` 这个正则，能删就删。
- 包的用例校验如果不认识新键，加上它（看 `src/package.py` 里用例允许的键）。
- `same_task` 比较两条用例是否同一任务时，这个标记算不算，按现有对 `world` 的处理保持一致。

## 复现测试

放进一个新文件 `tests/test_review_input_flag.py`，两条，现在都是红的（思路如下，搭建方式参考 `tests/test_said_wrong.py` 和 `tests/test_review_retry.py`）：

```python
# 系统的世界里有一个任务要读的文件（例如 kettle/settings.py）。

# 一：早先生成的 wrong 用例，没有 world 键，放进状态目录的 runtime/cases/ 里。
old_wrong = {"id": "wrong-answerer-0001", "payload": {...}, "to": "answerer", "expect": {"status": "accepted"}}
# runtime.run_cases([old_wrong]) 应当在系统的世界上运行并通过；
# 现在它在空目录里运行，因为读不到那个文件而失败。

# 二：手写的、id 形如 retry-e0001 的用例，world 里只多给一个文件。
hand_retry = {**old_wrong, "id": "retry-e0001", "world": {"extra.txt": "1"}}
# 应当在“系统的世界 + extra.txt”上运行并通过；现在系统世界里的文件没了。
```

再加一条断言：这两条用例对应的修复记录或 `input_evidence` 的结果是 `original_input: False`。
现有的 `tests/test_review_retry.py` 保持绿。

## 文档

`docs/project-package.md` 里有一处无条件地说生成的 `retry-<error>` / `wrong-<run>` 用例的副本从空开始（在讲 `cases.yaml` 的那一节，搜 “from empty” 或 “starts empty” 一类的说法）：改成“只有存下了原输入的才从空开始，否则叠在系统的世界上”。同一文档里讲 `--fix` 把相同的错误合并处理的那一句，补上现在还看用例和存下的输入。

## 做到什么算完

1. 新测试先红后绿；`python3 -m pytest -q` 全部通过；`python3 tools/check_docs.py` 0 个问题。
2. `tests/break_the_code.py` 里对不上源码的条目改成现在的那一行（只改对不上的，不新增），核对办法：

```python
import sys; sys.path.insert(0, "tests")
from pathlib import Path
import break_the_code as b
print([(i, w) for i, w, f, find, put, t in b.BREAKS if Path(f).read_text().count(find) != 1])
```

## 范围

- 只动 `src/hurm/runtime.py`、`src/sate/improve.py`、`src/system.py`、`src/package.py`（仅当校验需要）、新的测试文件、上面说的文档和条目。
- `src/` 的行数**不增加**是目标（这是把猜测换成标记，应当能删掉一些）。PR 描述里写明行数变化（改前 6,985 行）。

## 交回

开一个对 main 的 PR：根因、修法、测试结果、`src/` 行数变化。会有一轮审查。
