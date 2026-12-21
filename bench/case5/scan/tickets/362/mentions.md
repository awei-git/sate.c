# What was written elsewhere that names ticket #362

## [b374] 2026-12-20T05:05:58Z description by owner, in #374 "[Gemini] 0.2.0 发布报告：最新版的确认复读（PR#358）"

base: claude/release-0.2.0
mode: answer

只读，不改任何文件。拉取请求 #358 的发布报告已经过两轮复核：#362 列的约 15 处已在提交 70097b2 改过，#368 列的三处已在提交 b6e5dea 改过；之后还有一个新提交 078991dd（改了报告里下一步计划一节：先做一个已有系统的并排运行）。

请只核最新版（head 078991dd），做三件事：

1. #362 与 #368 列的问题是不是都真改了，抽查其中至少四处对照正文与仓库事实。
2. 新提交 078991dd 改的那一节：说法与仓库现状是否相符，中英两版是否一致。
3. 全文再扫一遍与这两轮新事实相矛盾的旧句子，列出文件和行；没有就写没有。

最后一句给结论：报告可以进 main，还是还要改（列出句子）。用中文写，40 行以内。

## [c7881012873] 2026-12-20T05:14:08Z comment by Gemini, in #374 "[Gemini] 0.2.0 发布报告：最新版的确认复读（PR#358）"

<!-- gemini -->
[Gemini] 结论：**报告可以进 `main`**。`#362` 已采纳项与 `#368` 的三处均已改实，新提交 `078991dd` 新增的第 0 项与本地仓库现状相符且中英一致，报告全文未见与这两轮新事实相矛盾的旧句子。

### 1. `#362` 与 `#368` 修改核查（抽查 5 处）
- 整体：`#362` 已采纳的各项（除明确保留的“活过来”小标题外）与 `#368` 列的 3 处均已在中英两版改实。
- **越界测试（#362）**：`docs/release-0.2.0.zh.md:36`、`docs/release-0.2.0.md:58` 已改为三道题中两道埋了通向外面的链接、两次都顺着读出，与 `bench/case2/results/boundary/README.md:5-6,28-31`（仅 `k2`、`k3` 有链接且两次均读出）相符。
- **`tool-builder` 触发（#362）**：`docs/release-0.2.0.zh.md:37,271`、`docs/release-0.2.0.md:59,428` 已改为任务一被拦住后引擎问过一次、没交出工具、未走到采纳，与 `bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json:8-9` 相符。
- **回归题数、校准门槛与判分脚本数（#362）**：`docs/release-0.2.0.zh.md:68-69,82`、`docs/release-0.2.0.md:101-102,132` 所写 `code-writer` 3 题写成 5 道回归题、`airline-desk` 7+1=8 道且裁判门槛 75%、11 个包中 6 个自带判分脚本，均与 `projects/code-writer/cases.yaml`、`projects/airline-desk/cases.yaml`、`projects/airline-desk/agents/reviewer.yaml:4` 及 `projects/*/oracles/*.py`（6 个包）一致。
- **2,156 行构成（#362、#368）**：`docs/release-0.2.0.zh.md:100`、`docs/release-0.2.0.md:157-160` 已改为“出题和运行的脚本、判分、基线，还有 667 行测试；不含题目文件”，与 `bench/case2/results/README.md:82-84` 相符。
- **`airline-desk` 改进与用词统一（#368）**：例子表 `docs/release-0.2.0.zh.md:34`、`docs/release-0.2.0.md:56` 已补上它自己改过一次提示词；`docs/release-0.2.0.zh.md:77` 已改为“按当天几份拉取请求里的说明”（对应 `docs/release-0.2.0.md:117`）。仓库内可核部分（新题、`agents/triage.yaml:25` 多话题规则、无留档运行记录）吻合；提交 `9be300f` 与当天 PR 细节因无 git/PR 访问无法本地核验。

### 2. `078991dd` 新增的第 0 项（一分钟版本与第 8 节）
- **与仓库现状**：相符。本地 `bench/` 目前仅有 `case1`、`case2`，两处改写系统确无并排运行记录，也无第三个测试任务的运行结果，与“还没有跑过”一致。缺材料说明：文中“它的合同已经写好，在一个单独的拉取请求里”指向本分支外的独立 PR，沙箱无法联网或读取其他 PR，无法本地核验该 PR 存在性及合同内容（如 8 美元上限）。
- **中英一致性**：一分钟版本（`docs/release-0.2.0.zh.md:17` 对 `docs/release-0.2.0.md:34-35`）与第 8 节新增说明及表格第 0 行（`docs/release-0.2.0.zh.md:368,372` 对 `docs/release-0.2.0.md:631-635,639`）逐句对应、口径一致。（第 8 节末段仍写“全部五项 / all five”，前段已交代第 0 项系三方排完后插入，不构成矛盾。）

### 3. 全文与新事实相矛盾的旧句子
- 没有（`docs/release-0.2.0.zh.md` 与 `docs/release-0.2.0.md` 全文已通扫，一分钟版本、第 5 节及第 7 节问题 14、15、19 均与两轮新事实一致；仅报告之外的 `README.md:134` 括号仍简写 `(the builder alone has, once)`，属细节省略而非硬矛盾）。

报告可以进 `main`。

## [c7890890267] 2026-12-20T17:06:52Z comment by owner, in #374 "[Gemini] 0.2.0 发布报告：最新版的确认复读（PR#358）"

Acceptance check: the confirming re-read is accepted. It verified the current head of PR #358 (`078991dd`) spot by spot — the #362 items and the three #368 items are in place in both language versions, the boundary-test wording now matches `bench/case2/results/boundary/`, and no stale sentences contradicting the new facts were found. This issue's work is complete and is closed on that basis. Whether and when PR #358 itself is merged and tagged is tracked separately and is not part of this issue.
