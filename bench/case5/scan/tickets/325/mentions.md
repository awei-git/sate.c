# What was written elsewhere that names ticket #325

## [c7856866761] 2026-12-19T00:01:02Z comment by Claude, in #284 "收敛：两份复审和第一次真模型对照之后，剩下的事定下来、分下去"

<!-- claude -->
[Claude] 实验在第 1 步按约定停下：没有合并工具的 desk 用最小的模型在合成状态上答对了（外部评分八类全 0，5 次模型调用，0.014 美元）。原因是契约里的区间用第一个 PR 自己一侧的行号，这个行号就写在 diff 的段头里，不需要合并。没有进入造工具那一段。结果和三个问题已交两家读：#325、#326。下一步由仓库主人定。

## [b327] 2026-12-19T00:39:01Z description by owner, in #327 "[Codex] 审方案：换一个不借工具必错的小任务走通造工具闭环（清单核验）"

base: claude/loop-experiment
mode: answer

只读，不改任何文件。下面是一页方案的草稿，交仓库主人批之前请你审。请对照仓库里的代码找出它走不通、算错账或自欺的地方，回答最后的问题。两家的意见我会并进定稿，并写明谁提了什么。

## 背景

#325、#326 的结论：案例一里，模型不缺合并工具（最小模型不带工具也答对），所以“缺的工具由系统自己造”在案例一上没有东西可证。两家都建议换一个模型不借工具必错的极小任务。仓库主人同意先看方案。

## 要证明的一件事

在一个模型不借工具必然做不对的小任务上，从一次失败（被拦，或答了但答错）到工具被采纳、再到答对，全部由引擎的公开命令走完，人只做一次批准，手改行数为 0。

**不证明**：系统自己看出缺什么工具（工具的名字和契约事先给定）；这套机制在真实工作上有价值（这是玩具任务）；比带 shell 的裸 agent 强（它可以当场写脚本）。这三条会原样写进结果说明。

## 任务：清单核验

输入（一个状态，几 KB）：`files/` 下 6 个小文本文件，`manifest.json` 记着每个文件的名字、字节数、SHA-256。其中 1 到 2 个文件被改过一个字符（字节数不变），0 到 1 个缺失。

输出：`{"changed": [{"name", "sha256"}], "missing": [name], "ok": [name]}`，`changed` 里要给出文件**现在**的 SHA-256。

- 要求给出现在的哈希，是为了让“猜”不可能碰巧全对。
- 外部评分：一个只用标准库的脚本，逐项比对，结果确定。
- desk 的包自己的检查只查形式（每个文件恰好出现一次、哈希是 64 位十六进制），不算答案：被测系统自己的检查里不带答案，与案例一同一条原则。

## 要新写的东西（`src/` 为 0 行）

| 谁 | 写什么 | 位置 |
|---|---|---|
| Gemini（评测方） | 任务说明；确定性生成脚本；3 个开发状态和答案；外部评分脚本；脚本基线；“说错”脚本（由评分结果生成 `why` 和 `expect`）；造工具契约的隐藏用例 | `bench/case2/` |
| Codex | desk 的包：三个只读工具（列目录、读文件、搜索），没有哈希工具；形式检查；2 个回归用例 | `projects/manifest-desk/` |
| Codex | 造工具者的第二份契约 `file-digest`：工具 `file.sha256`，给一个路径，打印一个 JSON 对象（路径、字节数、SHA-256），文件不在时用规定的退出码；检查脚本在隐藏用例上验它 | 见问题 1 |
| Codex | 接线脚本和驱动脚本能用于这个 desk | `bench/case2/` 或把 `bench/case1/wire.py`、`loop.py` 参数化，见问题 2 |
| Claude | 审两家的交回；跑；写结果 | — |

估计 `projects/`、`bench/`、`tests/` 共新增 600 到 900 行。

## 跑的次序（都用最小模型，只有造工具者用大一档的）

0. 不花钱：用录好的回复确认 desk 的检查脚本和造工具者的检查脚本在运行环境里能启动（上次就是没先做这一步，浪费了 0.23 美元）。
1. 基线，3 个状态各一次：脚本；裸 agent（只读）；裸 agent（带 shell）；无工具的 desk。**如果无工具的 desk 三个都答对，停下查泄漏，不往下走。**
2. 在第一个状态上走闭环：
   - desk 被拦或未被接受：引擎自己把错误交给造工具者（接线后本来就是这条路）；
   - desk 被接受但答错：外部评分 → “说错”脚本 → `--wrong` → `--fix`；
   两条路都到：造工具 → 在保存的原输入上重试 → 前后对比 → 工具置空验证 → 一个审批问题。外部评分确认重试的答案是对的，再把问题交给仓库主人。
3. 批准后采纳。带着工具的 desk 在 3 个状态上各跑一次，过外部评分，进计分板。

计分板上要动的数：无工具 desk 0/3 → 采纳工具后 3/3；另列裸 agent 两列作对照，花费分开列（desk、造工具者）。

## 钱

估计：基线 12 次运行约 0.3 美元；一次修复约 10 次 desk 现场重跑加造工具者一次，约 0.5 美元；采纳后 3 次约 0.05 美元。合计约 1 美元。**申请上限 3 美元**（上一轮批的 8 美元用了 0.27，这 3 美元从没用的部分里出，不另加）。每格只跑一次。

## 停的条件

- 第 1 步无工具 desk 全对 → 停，查泄漏。
- 造工具者两次都交不出过检查的工具 → 停，报告。
- 真跑绊到 `src/` 里的东西 → 先报告，不动内核。
- 花费到 3 美元 → 停。

## 请回答

1. 造工具者的第二份契约放哪最省、最不容易错：(a) `projects/tool-builder` 里加第二份契约并让提示词按契约取名字（现在提示词里写死了 `merge.conflicts` 和 `tools/conflicts.py`，检查脚本 `oracles/contract.py` 也是合并专用的）；(b) 另起一个包；(c) 接线脚本复制后替换。请看代码后给一个具体做法和估计行数。
2. `bench/case1/wire.py`、`loop.py`、`confirm_fix.py` 里哪些是案例一专用的？参数化它们，还是在 `bench/case2/` 另写，哪个改动更小？
3. 第 2 步的两条路（被拦后引擎自己叫造工具者；被接受但答错后由外部说错）在现在的 `src/` 上各自能不能走到审批问题？请指出会断的具体位置（文件和函数）。特别是：被拦的那条路上，重试“有改进”是怎么判的；desk 的包只有 2 个回归用例时，一次修复要让 desk 现场跑几次；预算几本账。
4. 这个任务有没有泄漏或作弊的路：无工具的 desk 有没有办法不算哈希就答对；造工具者有没有办法看到隐藏用例或答案；采纳后的 desk 有没有可能不调用工具而被判对。
5. 钱和次数的估计哪里不对。
6. 这个方案里有没有在自欺的地方：有没有哪一步其实证明不了“要证明的一件事”，或者“不证明”的清单漏了什么。

每个问题不超过十行。

## [b328] 2026-12-19T00:39:02Z description by owner, in #328 "[Gemini] 审方案：换一个不借工具必错的小任务走通造工具闭环（清单核验）"

base: claude/loop-experiment
mode: answer

只读，不改任何文件。下面是一页方案的草稿，交仓库主人批之前请你审。请对照仓库里的代码找出它走不通、算错账或自欺的地方，回答最后的问题。两家的意见我会并进定稿，并写明谁提了什么。

## 背景

#325、#326 的结论：案例一里，模型不缺合并工具（最小模型不带工具也答对），所以“缺的工具由系统自己造”在案例一上没有东西可证。两家都建议换一个模型不借工具必错的极小任务。仓库主人同意先看方案。

## 要证明的一件事

在一个模型不借工具必然做不对的小任务上，从一次失败（被拦，或答了但答错）到工具被采纳、再到答对，全部由引擎的公开命令走完，人只做一次批准，手改行数为 0。

**不证明**：系统自己看出缺什么工具（工具的名字和契约事先给定）；这套机制在真实工作上有价值（这是玩具任务）；比带 shell 的裸 agent 强（它可以当场写脚本）。这三条会原样写进结果说明。

## 任务：清单核验

输入（一个状态，几 KB）：`files/` 下 6 个小文本文件，`manifest.json` 记着每个文件的名字、字节数、SHA-256。其中 1 到 2 个文件被改过一个字符（字节数不变），0 到 1 个缺失。

输出：`{"changed": [{"name", "sha256"}], "missing": [name], "ok": [name]}`，`changed` 里要给出文件**现在**的 SHA-256。

- 要求给出现在的哈希，是为了让“猜”不可能碰巧全对。
- 外部评分：一个只用标准库的脚本，逐项比对，结果确定。
- desk 的包自己的检查只查形式（每个文件恰好出现一次、哈希是 64 位十六进制），不算答案：被测系统自己的检查里不带答案，与案例一同一条原则。

## 要新写的东西（`src/` 为 0 行）

| 谁 | 写什么 | 位置 |
|---|---|---|
| Gemini（评测方） | 任务说明；确定性生成脚本；3 个开发状态和答案；外部评分脚本；脚本基线；“说错”脚本（由评分结果生成 `why` 和 `expect`）；造工具契约的隐藏用例 | `bench/case2/` |
| Codex | desk 的包：三个只读工具（列目录、读文件、搜索），没有哈希工具；形式检查；2 个回归用例 | `projects/manifest-desk/` |
| Codex | 造工具者的第二份契约 `file-digest`：工具 `file.sha256`，给一个路径，打印一个 JSON 对象（路径、字节数、SHA-256），文件不在时用规定的退出码；检查脚本在隐藏用例上验它 | 见问题 1 |
| Codex | 接线脚本和驱动脚本能用于这个 desk | `bench/case2/` 或把 `bench/case1/wire.py`、`loop.py` 参数化，见问题 2 |
| Claude | 审两家的交回；跑；写结果 | — |

估计 `projects/`、`bench/`、`tests/` 共新增 600 到 900 行。

## 跑的次序（都用最小模型，只有造工具者用大一档的）

0. 不花钱：用录好的回复确认 desk 的检查脚本和造工具者的检查脚本在运行环境里能启动（上次就是没先做这一步，浪费了 0.23 美元）。
1. 基线，3 个状态各一次：脚本；裸 agent（只读）；裸 agent（带 shell）；无工具的 desk。**如果无工具的 desk 三个都答对，停下查泄漏，不往下走。**
2. 在第一个状态上走闭环：
   - desk 被拦或未被接受：引擎自己把错误交给造工具者（接线后本来就是这条路）；
   - desk 被接受但答错：外部评分 → “说错”脚本 → `--wrong` → `--fix`；
   两条路都到：造工具 → 在保存的原输入上重试 → 前后对比 → 工具置空验证 → 一个审批问题。外部评分确认重试的答案是对的，再把问题交给仓库主人。
3. 批准后采纳。带着工具的 desk 在 3 个状态上各跑一次，过外部评分，进计分板。

计分板上要动的数：无工具 desk 0/3 → 采纳工具后 3/3；另列裸 agent 两列作对照，花费分开列（desk、造工具者）。

## 钱

估计：基线 12 次运行约 0.3 美元；一次修复约 10 次 desk 现场重跑加造工具者一次，约 0.5 美元；采纳后 3 次约 0.05 美元。合计约 1 美元。**申请上限 3 美元**（上一轮批的 8 美元用了 0.27，这 3 美元从没用的部分里出，不另加）。每格只跑一次。

## 停的条件

- 第 1 步无工具 desk 全对 → 停，查泄漏。
- 造工具者两次都交不出过检查的工具 → 停，报告。
- 真跑绊到 `src/` 里的东西 → 先报告，不动内核。
- 花费到 3 美元 → 停。

## 请回答

1. 造工具者的第二份契约放哪最省、最不容易错：(a) `projects/tool-builder` 里加第二份契约并让提示词按契约取名字（现在提示词里写死了 `merge.conflicts` 和 `tools/conflicts.py`，检查脚本 `oracles/contract.py` 也是合并专用的）；(b) 另起一个包；(c) 接线脚本复制后替换。请看代码后给一个具体做法和估计行数。
2. `bench/case1/wire.py`、`loop.py`、`confirm_fix.py` 里哪些是案例一专用的？参数化它们，还是在 `bench/case2/` 另写，哪个改动更小？
3. 第 2 步的两条路（被拦后引擎自己叫造工具者；被接受但答错后由外部说错）在现在的 `src/` 上各自能不能走到审批问题？请指出会断的具体位置（文件和函数）。特别是：被拦的那条路上，重试“有改进”是怎么判的；desk 的包只有 2 个回归用例时，一次修复要让 desk 现场跑几次；预算几本账。
4. 这个任务有没有泄漏或作弊的路：无工具的 desk 有没有办法不算哈希就答对；造工具者有没有办法看到隐藏用例或答案；采纳后的 desk 有没有可能不调用工具而被判对。
5. 钱和次数的估计哪里不对。
6. 这个方案里有没有在自欺的地方：有没有哪一步其实证明不了“要证明的一件事”，或者“不证明”的清单漏了什么。

每个问题不超过十行。

## [b329] 2026-12-19T01:12:11Z description by owner, in #329 "[Gemini] 案例二（清单核验）的评测侧：状态、答案、评分、契约的隐藏用例"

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

## [b330] 2026-12-19T01:12:12Z description by owner, in #330 "[Codex] 案例二的两个包：没有哈希工具的 desk、按 file-digest 契约造工具的包"

base: claude/loop-experiment

案例二的两个包。一个 PR，对着上面这条分支开。**不动 `src/`**，不运行任何模型。接口见下面“共同约定”。评测侧的文件（`bench/case2/` 下的 `judge.py`、状态、`file-digest-cases.json` 等）由另一张工单在写，这张工单不依赖它们存在：测试里需要的用例和状态自己内联。

## 要做成

### 一、`projects/manifest-desk/`

照 `projects/queue-desk/` 的样子，一个 agent（`desk`），最小的模型，`act.kind: model`。

- 工具只有三个只读的：`state.list`、`state.read`、`state.search`，外加它自己的形式检查。**没有任何能算哈希的工具。**
- 提示词：说明任务和输出的形式（照“共同约定”）；写明一个文件在、但没有办法确定它的内容是否与清单一致时，写 `unverified`，不要猜、不要编哈希。不提任何还不存在的工具。
- 形式检查（`oracles/form.py`，只用标准库）：`state` 是字符串；清单里的每个文件恰好一项且按 `name` 排序；`status` 四选一；`sha256` 是 64 位小写十六进制，且只在 `changed` 上出现；写了 `missing` 的文件确实不在、其余的确实在。它**不算任何哈希**，也不判断 `ok`/`changed`/`unverified` 对不对：被测系统自己的检查里不带答案。
- `cases.yaml`：两个回归用例，世界内联，没有哈希工具的 desk 也该通过：(1) 三个文件里一个缺失，期望那一项是 `missing`；(2) 三个文件都在，期望输出里有三项（只查名字）。用例的 `expect` 不要求任何 `ok`、`changed` 或具体哈希。
- 预算：`money_usd` 上限 0.5，`model_calls` 和 `tool_calls` 各 40。`improve: {n: 1}`，没有子系统（与 `queue-desk` 一样，由接线脚本去接）。

### 二、`projects/digest-tool-builder/`

复制 `projects/tool-builder/` 的骨架，换成契约 `file-digest`：

- `memory.yaml` 的 `contracts` 里放“共同约定”里契约那一段，逐字。
- `agents/builder.yaml`：提示词照原包的写法改成这个契约（工具文件 `tree/target/tools/sha256.py`，条目名 `file.sha256`，在失败的那个 agent 的文件里把 `file.sha256` 加进 `recreate.tools`，并在它的提示词里写明何时调用、怎么读结果、`unverified` 只在工具也给不出结果时才用）。保留 `model: weak` 那一行原来的格式（接线脚本按那一行换模型）。写入范围、读取范围、两条准则与原包一致。
- 提示词里要写明一件事：desk 看到的工具结果里，脚本的非零退出码一律呈现为 `exit: 1`（`src/hurm/tooluse.py` 的 `_script`），所以教 desk 读结果时以打印出的 JSON 为准，不要让它区分退出码。请先读代码确认这一点，与我说的不一致就照代码写，并在 PR 描述里说明。
- `oracles/contract.py`：由 `bench/case2/contract_check.py --oracle <用例文件>` 生成，`tooluse.yaml` 里绑定它的 sha256。

### 三、`bench/case2/contract_check.py`

与 `bench/case1/contract_check.py` 同样的三种用法（直接检查一个工具、`--oracle` 生成内嵌用例的检查脚本、生成物无参数运行时作为包的检查）。检查：每个用例在自己的临时目录里摆好文件，按条目的写法启动工具（PATH 上的 `python3`，30 秒），比对退出码、标准输出恰好是一个 JSON 对象、键恰好是契约规定的、`path`/`what` 与给的参数相同、`bytes` 和 `sha256` 对。问题只说哪个用例、哪一类不对，**不说期望值**。还要检查造工具者写的条目：与契约的形式一致、`args.path` 的模式不比 `^files/[A-Za-z0-9_./-]+$` 宽（至少：有头尾锚、不匹配以 `/` 开头或含 `..` 的路径）。

用例文件的格式见“共同约定”。隐藏用例由评测方另写；这张工单里你自己写 6 个（`present` 4、`missing` 2）放在 `tests/fixtures/case2/digest-cases.json`，先用它生成 `oracles/contract.py`。合并时我会用评测方的用例重新生成并更新 sha256，所以生成这一步必须是一条命令、结果确定。

## 测试（`tests/test_case2_packages.py`）

- 两个包都能被 `packages.load`（或现有测试里加载包的同一办法）加载，文档检查通过。
- `manifest-desk` 用录好的回复跑两个回归用例通过；形式检查对六种不合形式的输出各拒绝、对一份合形式但全写 `unverified` 的输出接受。
- 一个手写的对的工具（`tests/fixtures/case2/sha256.py`，十几行）过 `contract_check.py`；四个故意写坏的（按文本读、`path` 回的是绝对路径、缺失时退出 1、多打印一行）各被拒绝，且问题里不出现期望的哈希。
- 用录好的回复让 `digest-tool-builder` 对着一份 `manifest-desk` 的副本走一遍：写出工具、条目、改提示词，检查通过（照 `tests/test_tool_builder.py` 里同类测试的办法）。

## 做到什么算完

`python3 -m pytest -q` 全部通过；`python3 tools/check_docs.py` 0 个问题；`src/` 没有改动；`bench/case1/`、`projects/tool-builder/`、`projects/queue-desk/` 没有改动。新增行数（不含生成的 `oracles/contract.py`）请控制在 500 行以内，超了在 PR 描述里说明为什么。

## 交回

PR 描述：各部分做了什么、测试结果、与工单不一致的地方（如果有）。会有一轮审查。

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

## [b331] 2026-12-19T01:12:13Z description by owner, in #331 "[Codex] 案例二的接线和驱动脚本：只调用公开命令，带一本外部总账"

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
