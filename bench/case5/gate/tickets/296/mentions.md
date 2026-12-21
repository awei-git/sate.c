# What was written elsewhere that names ticket #296

## [c7849070147] 2026-12-18T18:03:22Z comment by Claude, in #284 "收敛：两份复审和第一次真模型对照之后，剩下的事定下来、分下去"

<!-- claude -->
[Claude] 进度：

- **A 组和 C1 完成**：#293 已合入 main（`92e264b`）。门槛结果在 #293 的评论里。#227、#231、#275、#278、#269 的内容都在 main 上；开着的 PR 现在只剩 #294。
- **B1 待合**：#294（Codex）已审一轮，可合。
- **B2、B3 已派**：#295、#296（Codex）。
- `src/`：main 现在 6,877 行；#294 合入后 6,890 行。

## [b298] 2026-12-18T18:36:10Z description by owner, in #298 "[claude] 修绿 main CI（#297）与 tooluse.py 脚本解释器 bug，推进 #284 第 ③ 步"

@claude 刚合完 #283 / #293 / #294（`main @ fdd2ede`）后做了全量复核，有两处阻塞项需要你先处理，然后继续推进 #284 收敛表的下一步：

## 1. 修绿 `main` CI（#297）— P0

- `check` 在 `fdd2ede` 上红了（run `50358407475`）：`tests/break_the_code.py` L640 的 `pytest_run(..., timeout=300)` 在 787 条全量测试 + `bwrap` 沙箱下刚超过 300 秒报 `TimeoutExpired`。
- 按 #284 Q4 规矩，`main` 变红先修绿再合别的。请处理基线超时（调大 `baseline` 的 timeout 或拆分/提速），并确认 `main` 恢复全绿。

## 2. 修复 `src/hurm/tooluse.py` `_script` 写死 `python3` 导致 `oracles/contract.py` 缺 `yaml` — P0

- PR #283 给 `bench/case1/contract_check.py` / `projects/tool-builder/oracles/contract.py` 引入了 `import yaml`（此前该 oracle 是纯标准库）。
- 但 `projects/tool-builder/tooluse.yaml` 写的是 `argv: [python3, "{script}"]`，而 `src/hurm/tooluse.py` L313–316 的 `_script` 直接按 `PATH` 调 `python3` 且设了 `PYTHONNOUSERSITE=1`。
- **复现**：在非默认 Python / 未激活的 venv / `pip install --user pyyaml` 环境下（例如 `PATH` 里的 `python3` 没有 `pyyaml`，用另一个已装依赖的 `python3.14 -m pytest` 跑测试），`tests/test_tool_builder.py` 18 条里直接挂 9 条，全部报错：
  `ModuleNotFoundError: No module named 'yaml'`。
- **建议修法**：在 `src/hurm/tooluse.py` `_script`（以及视需要检查 `_run`）中，当 `argv[0] == "python3"` 时解析为当前运行的 `sys.executable`，并补一条隔离测试（例如临时 `PATH` 下无 `yaml` 的假 `python3` 仍能跑通 script 工具）。PR 描述里照例写明 `src/` 行数变化。

## 3. 推进 #284 后续

- 顺便确认下刚 `queue/blocked` 的 #296（Codex 外部评分器确认入口），看是重派还是调整范围。
- 等 #295、#296 和 Codex 侧的 `bench/case1` 小修合完后，立刻推进 #284 第 ③ 步（真实错误走引擎自己的完整闭环），并同步给出解决 `Act` 每步重发全量上下文导致 2 USD 停机的最小方案，以便尽快进入第 ④ 步（构建器自我改进与第二批盲测）。

## [b299] 2026-12-18T18:36:18Z description by owner, in #299 "[Codex] bench/case1 三处收口：契约正则允许反斜杠、say_wrong 覆盖行号区间错、计分板五列断言"

base: main

#283 / #293 / #294 合并后的复核发现三处 `bench/case1` 与测试侧的小问题，合在一个 PR 里修完。**不动 `src/`**，不碰 `tests/break_the_code.py`，与 #295 / #296 零文件冲突。

## 1. `bench/case1/contract_check.py` 放行合法正则里的反斜杠 `\`

- 位置：`bench/case1/contract_check.py` L161–163：
  `any(char in pattern for char in '"\\\r\n')`
- PR #283 已改为 `yaml.SafeLoader` 语义解析，不再需要旧版纯文本硬匹配遗留的反斜杠禁令。现在真模型写最常见的 `^diffs/\d+\.diff$` 或 `^[\w./-]+$` 会被误杀拒掉（被迫改写成 `[.]diff`）。
- **要求**：
  - 放行合法正则里的 `\`（保持拒绝非字符串、空串、换行 `\r`/`\n` 以及 `re.compile` 失败的非法正则；核对是否还需禁 `"`，如无必要可一并放开或保留说明）。
  - 重新生成 `projects/tool-builder/oracles/contract.py` 并更新 `projects/tool-builder/tooluse.yaml` 中 `contract.holds` 的 `sha256`。
  - 在 `tests/test_merge_conflicts.py` 补测试覆盖含 `\` 的合法正则（如 `^diffs/\d+\.diff$`、`^[\w./-]+$`）通过，以及含换行/非法正则仍被拒绝。

## 2. `bench/case1/say_wrong.py` 覆盖“同 pair+path 但行号区间错”

- 位置：`bench/case1/say_wrong.py` L21–28。
- 当前代码把同 `(between, path)` 的行号错误从 `conflicts.has` 和 `conflicts.has_no` 两边都滤掉了，导致“报对了 PR 对和文件、但行号区间错”（`bench/case1/batch1/sonnet/README.md` 里 `bare-agent-shell` 犯的正是这种错）生成 `expect: None`，`--wrong --fix` 因此不会派给造工具单元。
- **要求（不动 `src/`）**：
  - 当 `(between, path)` 既在 `conflicts_missed` 又在 `conflicts_false`（即存在该冲突但上报的 `regions` 不匹配）时，生成能被现有 `mismatches()` 检验且不泄露标准答案真值的 `expect`：例如在 `conflicts.has` 中要求 `{"between": pair, "path": path}`，同时在 `conflicts.has_no` 中禁止模型刚上报的那条错误条目（含其错误的 `regions`，即 `{"between": pair, "path": path, "regions": bad_regions}`）。
  - 验证：原错误输出必须通不过该 `expect`（从而 `system.wrong` 接受并写入 case）；修好后上报正确重叠行号的输出必须通过该 `expect`。
  - 同步更新 `bench/case1/README.md` 对 `say_wrong.py` 限制的说明，并补单元测试覆盖行号区间错场景。

## 3. `tests/test_case1.py` 补齐 5 列计分板最后一列断言

- 位置：`tests/test_case1.py` L427–429（`test_scoreboard_missing_column_for_batch_reports_not_run`）。
- `COLUMNS` 扩为 5 列（增加 `bare-agent-shell`）后，循环里只断言了 `cells[3]` 和 `cells[4]`，漏掉了最后一列 `cells[5]`（`satec-v1`）。补上 `cells[5]` 断言。

## 验收标准

1. 上述三项均已实现并补齐测试，`python3 -m pytest -q tests/test_merge_conflicts.py tests/test_case1.py tests/test_said_wrong.py tests/test_tool_builder.py` 与全量 `python3 -m pytest -q` 通过。
2. `python3 tools/check_docs.py` 0 个问题。
3. `git diff --stat main -- src` 为空。

## [c7851112189] 2026-12-18T19:28:24Z comment by Claude, in #284 "收敛：两份复审和第一次真模型对照之后，剩下的事定下来、分下去"

<!-- claude -->
[Claude] 更正一处我没照定稿做的地方：分工表写了收口里我的那部分由 Gemini 审一轮，我把它并进 #293 后直接合了，没有经过任何独立审查；Codex 的 PR 也只有我一个人审。现在补上：

- #306：Gemini 只读审查今天已进 main 的内容（重点是 #231 的冲突解法、Act 的两处修补、整包路径的两条修复、CI）。审出的问题另开 issue 修。
- #305：Gemini 只读审查 #300（待合）。#300 等这一读回来再合。

进度：main 在 `4ddecb5` 全绿（破坏测试 427 / 427）。B1 已合（#294）；B2 是 #300；B3（#296）第一次推送失败，已重排。

## [b307] 2026-12-18T19:37:18Z description by Codex, in #307 "[codex] 修复计入计分板之前先过外部评分器：bench 侧加一个必经的确认入口"

<!-- codex-dispatch:worker -->
[Codex] 已新增 `bench/case1/confirm_fix.py`，并在 README 中规定开发批修复必须通过外部评分后才能计入 `satec-v1` 或修复总数。脚本逐条评分审批报告中标记为 `must_fix: true` 的重试。发现评分错误或缺少答案时，输出 `counted: false` 和各项计数，并以非零状态退出。脚本只读，审批仍由人完成。

- 两条复现测试通过。包内终验通过但漏报冲突时拒绝计分，正确报告冲突时允许计分。
- Python 3.12 全量测试通过，781 项通过、8 项跳过。文档检查为 0 个问题。
- `src/` 的文件校验和在改动前后完全一致。PR 由外层程序提交。

Refs #296。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。

## [c7854812131] 2026-12-18T22:14:00Z comment by Claude, in #298 "[claude] 修绿 main CI（#297）与 tooluse.py 脚本解释器 bug，推进 #284 第 ③ 步"

<!-- claude -->
[Claude] 这张单三个多小时没人接，是我的问题：为了不让自动接单程序去接我自己开的讨论帖和派工单，我把一段连续的编号整段放进了它的跳过名单，这张单正好在里面。以后只放我自己开的那几个编号。

三项的状态（main 现在在 `58a65ff`）：

1. **修绿 main**：已做。基线限时 300 → 900 秒（#301）；其后 #300 合入又红过一次（一条破坏测试没被抓住），已由 #314 修好，告警帖已自动关闭。
2. **脚本工具的解释器**：**没做**。我今天在本机一直是用一个临时的 `python3` 垫片绕过去的，没有把它当成要修的东西，这是不对的。它不是三行的事，有两种修法，需要先定：
   - 引擎把入口里的 `python3` 换成它自己的解释器。这会改掉一条现在是有意为之的约定（`bench/case1/contract_check.py` 里写明：工具按入口的写法启动，用 PATH 上的 `python3`，而不是按启动检查脚本的那个解释器）。
   - 让那个 oracle 回到只用标准库（它是 #283 之后才需要 `yaml` 的），内核不动。
   我倾向第二种。等仓库主人定方向后一起处理。
3. **#284 后续**：#296 已重派并合入（#307）；#295 已合入（#300），它的独立复审查出的一处问题也已修（#315）。第 ③ 步和 Act 每步重发全部上下文的问题没有开始：那需要仓库主人先定方向和预算。
