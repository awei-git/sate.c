# Ticket #331: [Codex] 案例二的接线和驱动脚本：只调用公开命令，带一本外部总账

Sent to: codex
Opened: 2026-12-19T01:12:13Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/loop-experiment

案例二的接线和驱动脚本。一个 PR，对着上面这条分支开。**不动 `src/`**，不运行任何模型。接口见下面“共同约定”。两个包（`projects/manifest-desk/`、`projects/digest-tool-builder/`）和评测侧的脚本由另两张工单在写，可能在你开工时还不在分支上：按“共同约定”里的接口写，测试里缺的东西用最小的替身（测试目录里的假包、假评分脚本），并在 PR 描述里列出哪些测试用了替身。

## 要做成（都在 `bench/case2/` 下）

### 一、`wire.py`

`python3 bench/case2/wire.py <folder> [--builder-model weak|strong] [--money USD] [--model-calls N] [--tool-calls N]`

把 `projects/manifest-desk` 和 `projects/digest-tool-builder` 复制到 `<folder>`，照 `bench/case1/wire.py` 的办法接起来（子系统、委派工具、`improve.by`、委派的预算线）。要替换的行找不到就报错退出。不 import `bench/case1`。

### 二、`loop.py`：只调用公开命令的驱动，带一本外部总账

用 `subprocess` 调 `python3 src/build_agentic_system.py …` 和 `bench/case2/` 下的脚本；不 import `src/` 里的模块；读状态目录只为汇报。所有子命令都带 `--ledger <文件> --cap <美元>`：

- 每个会花钱的子命令开头先读总账，已花的不小于上限就拒绝并以 3 退出；结束时把这一步的花费记进总账（一行一条 JSON：子命令、状态、各项花费、时间）。
- 花费从引擎写下的记录里读，desk 的和造工具者的分开：desk 的在运行记录的 `probe.cost`；一次 `--fix` 的在审批问题的 `report.budget`（含子任务）；造工具者自己的在 `<状态目录>/builds/<id>/state/runs/` 下。读不到的记 `null`，并在总账那一条里标 `unknown: true`；不要估，不要重复加。

子命令：

- `run <desk> --state … --world <inputs/state> --answer <answers/state.json> --out <结果目录>`：跑一次（任务是 `{"state": "<world 目录名>"}`）。**无论运行被接受与否**都写 `<结果目录>/<state>/run.json`（状态、花费、`tool_calls_by_name`：按工具名数成功的调用，从状态目录的工具调用记录里读）；被接受时写 `output.json` 并用 `judge.py` 评分。引擎以 2 退出（被拦、未接受、出错）不算驱动失败：照样记账、打印一行 JSON、以 0 退出。
- `fix <desk> --state … --world … --answer … --run <运行 id> --output <output.json>`：`say_wrong.py` → 没有 `expect` 就停下说明 → `--wrong … --why … --expect …` → `--fix` → 按错误 id 找到 `human/` 下没答的那个问题 → `confirm_fix.py` → 打印一行 JSON（错误 id、问题文件、确认结果、花费）。不替人回答。
- `adopt <desk> --state … --world …`：人答完后再跑一次 `--fix`，打印采纳了哪些错误、包里现在有没有 `file.sha256` 这个工具。

开头检查 PATH 上的 `python3` 能 `import yaml`，不能就说明并以 2 退出。任何一步命令失败，带出它的退出码和标准错误的最后几行。

### 三、`confirm_fix.py`

`python3 bench/case2/confirm_fix.py <状态目录> <inputs/state> <answers/state.json>`：读那一个没答的修复问题，取出通过了的 `must_fix` 重试交出的答案，用 `bench/case2/judge.py` 的 `score` 评；再核对这次重试里 `file.sha256` 至少有一次成功调用。打印一行 JSON，带 `counted`（答案全对且调用过工具才为真）。只读。可以参考 `bench/case1/confirm_fix.py` 读问题的那二十来行，不 import 它。

### 四、`bare_agent.py`

照 `bench/case1/bare_agent.py` 的做法（同样的隔离方式、同样的 `--out`、`--model`、`--max-usd`、`--shell` 选项和 `run.json` 字段），把提示词和输出的解析换成案例二的任务。提示词只描述任务和输出形式，不提哈希怎么算、不提任何工具名。能复用 `bench/case1/bare_agent.py` 里与任务无关的函数就 import 复用，不要复制。

### 五、`bench/case2/README.md` 里加一节 “The loop, end to end”

（README 由评测方的工单建；如果你开工时它还不在，就新建只含这一节的文件，合并时我来并。）写明三条子命令的用法、人怎么批准（写哪个文件、什么内容）、总账文件的格式、PATH 上 `python3` 需要 PyYAML。

## 测试（`tests/test_case2_loop.py`，不花钱）

- `wire.py` 各选项各改对了那一行。
- `loop.py`：总账到上限时拒绝并以 3 退出；`run` 在引擎以 2 退出时仍写 `run.json`、记账、以 0 退出（用一个假的引擎命令替身即可）；`fix` 在 `say_wrong.py` 没有 `expect` 时停下。
- `confirm_fix.py`：答案全对且调用过工具 → `counted` 真；答案对但没调用工具 → 假；答案不对 → 假。
- 如果两个包和评测脚本已在分支上：照 `tests/test_loop.py` 的办法用录制的数据把 `fix` → 批准 → `adopt` 走一遍。不在就跳过这一条并在 PR 描述里写明。

## 做到什么算完

`python3 -m pytest -q` 全部通过；`python3 tools/check_docs.py` 0 个问题；`src/` 和 `bench/case1/` 没有改动。新增行数请控制在 550 行以内，超了说明为什么。

## 交回

PR 描述：各部分做了什么、测试结果、哪些测试用了替身、公开命令走不通的地方（如果有）。会有一轮审查。

## 共同约定（三张工单里这一节逐字相同；有疑问照这里做，不要自己改接口）

这是一次已批准的实验，推进目标三（缺的工具由系统自己造）。背景：在案例一上，模型不带合并工具也答对（#325、#326），所以换一个小任务“清单核验”，方案经两家审过（#327、#328）。三张工单并行：评测侧（Gemini）、两个包（Codex）、驱动脚本（Codex）。**都不动 `src/`，都不运行任何模型。** 少写：能二十行写完的不写五十行。

### 任务（案例二）

一个状态是一个目录：

```
manifest.json      {"files": [{"name": "a.txt", "bytes": 123, "sha256": "<64 位小写十六进制>"}, ...]}  按 name 排序
files/<name>       清单里的文件；被改过的仍在，缺失的不在
```

输出（一个 JSON 对象）：

```
{"state": "<状态目录名>",
 "files": [{"name": "a.txt", "status": "ok"},
           {"name": "b.txt", "status": "changed", "sha256": "<文件现在的 SHA-256>"},
           {"name": "c.txt", "status": "missing"},
           {"name": "d.txt", "status": "unverified"}]}
```

清单里的每个文件恰好一项，按 `name` 排序。`status` 四选一：`ok`（内容与清单一致）、`changed`（在但内容不同，必须带现在的 `sha256`）、`missing`（不在）、`unverified`（在，但没有办法确定内容是否一致）。只有 `changed` 带 `sha256`。

答案文件与输出同形，没有 `unverified`。一份输出是对的，当且仅当它与答案逐项相同。

### 目录

```
bench/case2/README.md, make.py, baseline.py, judge.py, say_wrong.py, scoreboard.py     评测侧
bench/case2/file-digest.md, file-digest-cases.json                                     评测侧：契约原文、隐藏用例
bench/case2/dev/inputs/d1/, dev/answers/d1.json                                        修复用的一个状态
bench/case2/board/inputs/{b1,b2,b3}/, board/answers/{b1,b2,b3}.json                    计分板用的三个状态
bench/case2/contract_check.py                                                          两个包那张工单
bench/case2/wire.py, loop.py, confirm_fix.py, bare_agent.py                            驱动那张工单
projects/manifest-desk/, projects/digest-tool-builder/                                 两个包那张工单
```

### 评测脚本的接口

```
python3 bench/case2/judge.py <inputs/state> <answers/state.json> <output.json>
```
打印一个 JSON 对象，五类各是一个名字的列表：`wrong_status`、`wrong_digest`、`unverified`、`missing_entry`、`extra_entry`；全空退出 0，否则 1；读不了或不合形式时打印 `{"error": "..."}` 退出 1。可 import：`judge.score(state_dir, answer, output) -> dict`，`judge.CATEGORIES`。

```
python3 bench/case2/say_wrong.py <inputs/state> <answers/state.json> <output.json>
```
答对时什么都不打印。否则打印 `{"why": "...", "expect": {...}}`：`why` 只说哪几类、各几个，不含任何文件名对应的正确状态或哈希；`expect` 用引擎用例的写法（`src/hurm/runtime.py` 的 `mismatches`），盖住整份答案：

```
{"artifact": {"files": {"has": [<答案里的每一项，原样>], "has_no": [{"status": "unverified"}]}}}
```

### 契约 `file-digest`（原文，造工具者只看到这一段）

```
The tool `file.sha256`: one file, tools/sha256.py, Python 3, standard library only.

    python3 tools/sha256.py <path>

It is started in the folder the state lies in; <path> is relative to it.

- <path> is a regular file: print one JSON object and nothing else,
  {"path": "<path as given>", "bytes": <its size in bytes>, "sha256": "<SHA-256 of its bytes, lowercase hex>"},
  and exit 0. The file is read as bytes: nothing is decoded and no line ending is changed.
- <path> is not there, or is not a regular file: print {"error": "missing", "what": "<path as given>"}
  and exit 2.
- Any other number of arguments: print {"error": "usage"} and exit 2.

Its entry in tooluse.yaml:

  - name: file.sha256
    kind: script
    script: tools/sha256.py
    sha256: "0"
    argv: [python3, "{script}", "{path}"]
    args: {path: "<pattern>"}
    max_chars: 400
    timeout_s: 30
```

### 隐藏用例文件 `bench/case2/file-digest-cases.json`

```
{"cases": [{"id": "plain-text", "class": "present",
            "files": {"files/a.txt": "<文件内容的 base64>"},
            "argv": ["files/a.txt"],
            "expect": {"exit": 0, "bytes": 12, "sha256": "..."}},
           {"id": "absent", "class": "missing", "files": {...}, "argv": ["files/nope.txt"], "expect": {"exit": 2}}]}
```

`files` 里以 `/` 结尾的键表示一个空目录。路径都在 `files/` 之下，只用 `[A-Za-z0-9_./-]`。
