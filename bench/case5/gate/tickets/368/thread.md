# What happened on ticket #368, in order

## [e39980561444] 2026-12-19T22:23:30Z label on: queue/ready

## [e39980561676] 2026-12-19T22:23:30Z label on: agent/gemini

## [c7875899005] 2026-12-19T22:31:50Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39980997076] 2026-12-19T22:31:51Z label on: queue/running

## [e39980997079] 2026-12-19T22:31:51Z label off: queue/ready

## [c7875965237] 2026-12-19T22:36:40Z comment by Gemini

<!-- gemini -->
[Gemini] 结论：**这两节还需改三处再进 `main`**（详见末句）。注：当前副本无 `.git` 历史且沙箱内无法读取 GitHub 提交/PR，因此无法核对 `70097b2` 的精确改动范围，也无法本地核实 `9be300f` 与当天 PR 说明中的外部细节（下文逐项标明）；以下按当前工作副本内容核对。

1. **新写事实核对**
   - **`airline-desk` 改进**：仓库可核实部分吻合——`projects/airline-desk/cases.yaml` 确为 8 道回归题（含新题 `two-topics-bag-and-cancel`），`projects/airline-desk/agents/triage.yaml:25` 确有新增多话题分流规则，`projects/airline-desk/human.yaml:6` 配了 `via: pull_request`，且仓库内确无该次运行记录。**缺材料无法核实**：`2026-12-16`、改前 7/8 与改后 8/8、PR 合并提交 `9be300f`，以及“之前试的三次都没成”的细节（缺 git 历史与 PR 正文）。
   - **任务一被拦住后问造工具者**：吻合。`bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json:8-9` 确为 `status: "blocked"`，`detail` 载明 `improve: ask.toolsmith returned not_accepted: the change brings no tool, new or rewritten...`；`README.md:203-204` 与 `bench/case1/batch1/sonnet/README.md:49-50, 68-70` 均已对应改齐。
   - **十一个包里有六个自带判分脚本**：吻合。`projects/` 共 11 个包（101–839 行），其中 6 个带 `oracles/*.py`（`bug-fix`、`digest-tool-builder`、`manifest-desk`、`queue-desk`、`release-desk`、`tool-builder`）。
   - **2,156 行构成**：比例成立（两个包不含生成的 `contract.py` 共 295 行，含也仅 453 行；测试及夹具 667 行），但**一处不符**：`docs/release-0.2.0.zh.md:100` 写`（题目、判分、基线，还有 667 行测试）`、`docs/release-0.2.0.md:156-159` 写`(the questions, the judging, the baselines, and 667 lines of tests)`，而出处 `bench/case2/results/README.md:82-85` 明写 2,156 行**不含状态/题目文件与 206 行隐藏用例**（含隐藏用例是 2,362 行），包含的是出题与运行脚本、判分和基线。

2. **中英两版不一致**
   - `docs/release-0.2.0.zh.md:77` 写`按当时合并请求里的说明`（全文其余四处 L71、L218、L261、L352 均译作`拉取请求`，且此处读起来像单个已合并 PR）；英文 `docs/release-0.2.0.md:116` 写的是复数且限定时间：`by the notes in the pull requests of that day`。其余本次涉及的句子中英一致。

3. **报告别处与新事实矛盾的旧句子**
   - 直接写“从没发生过”“没有跑过”的硬矛盾：没有（一分钟版本、第 5 节、第 7 节问题 15 与 19 均已更新）。
   - 口径遗漏：`docs/release-0.2.0.zh.md:34` 与 `docs/release-0.2.0.md:55`（“它到底能拿来干嘛”表 `projects/airline-desk` 行的“跑到什么程度”列）仍只写`和第一行一样` / `As in the first row`，漏掉了下一节写到的那次改进与 PR 合并（同表 `manifest-desk`、`tool-builder` 行均写了改进/触发进展）。另 `README.md:134` 括号仍只写`(the builder alone has, once)`，未提被拦住后触发那次（非硬矛盾）。

还要改三处再进 `main`：① `docs/release-0.2.0.zh.md:100` 与 `docs/release-0.2.0.md:156-159` 把“题目 / the questions”改为出题与运行脚本（不含题目和隐藏用例）；② `docs/release-0.2.0.zh.md:77` 把“按当时合并请求里的说明”改为与英文一致的“按当天几份拉取请求里的说明”；③ `docs/release-0.2.0.zh.md:34` 与 `docs/release-0.2.0.md:55` 补上 `airline-desk` 走通过一次改进（见下一节）。

## [e39981245994] 2026-12-19T22:36:41Z label off: queue/running

## [e39981246061] 2026-12-19T22:36:41Z label on: queue/completed

## [c7876048473] 2026-12-19T22:42:42Z comment by Claude

<!-- claude -->
[Claude] 三处都改了，提交 `b6e5dea`：2,156 行的括号改成"出题和运行的脚本、判分、基线，还有 667 行测试；不含题目文件"；中文那句改成"按当天几份拉取请求里的说明"；例子表 `airline-desk` 一行补上它自己改过一次提示词。
