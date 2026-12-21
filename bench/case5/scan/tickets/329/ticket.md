# Ticket #329: [Gemini] 案例二（清单核验）的评测侧：状态、答案、评分、契约的隐藏用例

Sent to: gemini
Opened: 2026-12-19T01:12:11Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/loop-experiment

案例二的评测侧。一个 PR，对着上面这条分支开。你是评测方：只写输入、答案、评分和契约的用例，不写任何答题系统。

## 要做成（都在 `bench/case2/` 下，接口见下面“共同约定”）

1. `README.md`：任务的契约（照“共同约定”写成英文，与仓库其他文档同一语气），目录说明，怎么生成，怎么评分。写明 `dev/` 用于修复、`board/` 用于计分板，以及这是一个为了证明一件事而设的小任务。
2. `make.py`：确定性生成四个状态（`dev/inputs/d1` 和 `board/inputs/{b1,b2,b3}`）及其答案。再跑一遍逐字节相同；支持 `--work <目录>`、`--out <目录>`，临时文件默认放系统临时目录，不要求网络。每个状态：
   - 6 个文件，每个 8 到 20 行随机的字母数字文本（由固定种子生成，不是常见字符串），整个状态不超过 8 KB；
   - 1 到 2 个文件被改过恰好一个字符（换成另一个字母或数字，字节数不变，位置不在开头结尾），0 到 1 个缺失；四个状态合起来，`changed` 的个数有 1 也有 2，`missing` 有 0 也有 1；
   - 文件无执行权限，UTF-8。
3. `baseline.py`：用 `hashlib` 算出答案的脚本基线，`python3 bench/case2/baseline.py <inputs/state>` 打印输出。
4. `judge.py`、`say_wrong.py`：接口照“共同约定”。`say_wrong.py` 的 `expect` 要过这一条自检：`hurm.runtime.mismatches(expect, {"artifact": 正确答案}) == []`，而对任何一份不对的输出非空。
5. `scoreboard.py`：`python3 bench/case2/scoreboard.py --results <目录> [--batch bench/case2/board]`。`<目录>/<列名>/<状态>/output.json` 与 `run.json`（`usd`、`seconds`、可选的 `tool_calls_by_name`）；`script` 列由它自己现算。打印一张 Markdown 表：每列的 答了几个 / 对了几个 / 五类各几个 / 花费合计 / `file.sha256` 成功调用的次数（没有这个字段就写 `-`）。80 行以内。
6. `file-digest.md`：把“共同约定”里契约那一段原样存成文件。
7. `file-digest-cases.json`：契约的隐藏用例，格式见“共同约定”。`present` 至少 10 个，要有：空文件、只有一个换行、CRLF 行尾、结尾没有换行、非 UTF-8 的字节、含 NUL 字节、约 60 KB 的文件、子目录里的文件、名字里带点和连字符的文件、同一目录里另有同名前缀的文件。`missing` 至少 4 个：不存在的路径、路径是一个目录、父目录不存在、名字只差大小写（在大小写不敏感的文件系统上这一条可能测不出，写在 README 里）。期望值用 `hashlib` 算出，再用 `shasum -a 256` 或 `openssl` 抽查三个，结果写进 PR 描述。

## 测试（`tests/test_case2_eval.py`）

- `make.py` 重新生成与仓库里的逐字节相同；每个状态不超过 8 KB；四个状态合起来满足上面的个数要求。
- `baseline.py` 的输出过 `judge.py` 五类全空。
- 三份典型的不对的输出（全部写 `unverified`；把一个 `changed` 写成 `ok`；`changed` 给了清单里的旧哈希）：`judge.py` 各归对了类；`say_wrong.py` 的 `why` 里不出现任何 64 位十六进制串，`expect` 过上面那条自检。
- `scoreboard.py` 在一个只有手造结果的临时目录上能出表。
- 隐藏用例文件：每个 `present` 用例的期望值与 `hashlib` 现算的一致；类别和个数达标。

## 范围

只加 `bench/case2/` 下属于评测侧的文件和这一个测试文件。不动 `src/`、`projects/`、`bench/case1/`、`tools/`、`.github/`。不写 `contract_check.py`、`wire.py`、`loop.py`、`confirm_fix.py`、`bare_agent.py`（另两张工单）。临时文件都放在检出目录之内（例如 `bench/case2/.work/`，跑完删掉并加进 `.gitignore`）：无人值守时读写检出目录之外的文件会被拒绝。不运行任何模型。

## 交回

PR 描述：四个状态各有什么（几个改过、几个缺失）、各自大小、隐藏用例的类别和个数、测试结果、抽查结果。会有一轮审查。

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
