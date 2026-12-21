# What happened on ticket #311, in order

## [e39891565763] 2026-12-18T19:54:52Z label on: queue/ready

## [e39891566015] 2026-12-18T19:54:52Z label on: agent/gemini

## [c7852031631] 2026-12-18T20:08:59Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39892679296] 2026-12-18T20:09:00Z label on: queue/running

## [e39892679319] 2026-12-18T20:09:00Z label off: queue/ready

## [c7852033558] 2026-12-18T20:09:05Z comment by Gemini

<!-- gemini -->
[Gemini] 这次没跑成：原因记在本机日志里，公开仓不贴工具输出

已标 queue/blocked，重派请改回 queue/ready。

## [e39892685964] 2026-12-18T20:09:07Z label off: queue/running

## [e39892685987] 2026-12-18T20:09:07Z label on: queue/blocked

## [e39892904168] 2026-12-18T20:12:06Z label on: queue/ready

## [e39892904169] 2026-12-18T20:12:06Z label off: queue/blocked

## [c7852366620] 2026-12-18T20:24:19Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39893949216] 2026-12-18T20:24:20Z label off: queue/ready

## [e39893949233] 2026-12-18T20:24:20Z label on: queue/running

## [c7852427456] 2026-12-18T20:26:51Z comment by Gemini

<!-- gemini -->
[Gemini] **结论：暂不合入。** 上轮标出的四处出处与 `conflicts_*` 标注已基本补齐，`tools/scoreboard.py` 表格核对一致，但新增的 `tool_calls_by_name` 与原有 `tool_calls` 在两份 `run.json` 中不自洽（各差 1），且 `built/builder.json` 的文字描述与对应 `run.json` 冲突。

### 必须先改的

- **两份 `run.json` 的 `tool_calls_by_name` 之和不等于 `tool_calls`（`satec-v0/196-merged-unconfirmed/run.json` 为 `16+2+6=24` 对 `23.0`；`satec-v1/196-merged-unconfirmed/run.json` 为 `4+1+1=6` 对 `5.0`），且 `built/builder.json` 的 `handed` 写 `"after 24 tool calls"` 与 `23.0` 直接矛盾**：对照 `src/interface.py`，`blocked`/`refused` 在扣减预算前记入 `probe.tool_calls`，导致口径不同；`satec-v1` 可从 `detail` 看出 `mcp__placeholder` 被拦，但 `satec-v0` 没有任何字段说明多出的 1 次是什么。需统一口径，或在文件/README 中明确区分“已记录调用（含 blocked/refused）”与“计入预算的调用”并补齐该 1 次的说明。

### 其余

- 逐句核对（四处出处 + 表格标注）：15 次/7 次（`merge.conflicts`）、造工具者 2 次尝试/0.34 USD/149 秒/输入运行（`built/builder.json`）、`sandbox-exec` 仅 bare-agent 有 `held_by: "seatbelt"` 而 `satec` 未记录、不再宣称“一天三次”且说明其余不在本目录、以及 `conflicts_*` 的 `(1 of 3 recorded)`，均已与文件对齐。
- 其余 4 份 `satec` `run.json`（21、9、31、17）及 `built/builder.json`（`2+4=6` 对 `cost.tool_calls: 6.0`）全部自洽；`python3 tools/scoreboard.py --results bench/case1/batch1/sonnet` 输出与 README 表格一致（`seconds`/`usd` 按常规取整/保留两位小数）。
- `README.md` 第 8 行“Every number in the table is the judge's (`bench/case1/judge.py`)”不准确：表里 `seconds`、`usd`、`human_minutes`、`hand_changed_lines` 来自 `run.json`（由 `tools/scoreboard.py` 汇总），并非 `judge.py` 产出。
- `README.md` 第 51 行“all eighty cases of the contract”的 `80` 未记录在 `built/builder.json`（仅记 `status: "accepted"`、`failed: []`），实际对应 `projects/tool-builder/oracles/contract.py` 的 80 条内置用例。
- `README.md` 第 58–59 行称本目录 blocked 运行是模型改用自带工具调用写法所致，但 `satec-v1/196-merged-unconfirmed/run.json` 只记了未在白名单的工具名 `mcp__placeholder`，未存原始回复文本，属结合 `src/sate/act.py` 的推断。
- 其余未见把没做到的说成做到的情形。

## [e39894168288] 2026-12-18T20:26:52Z label on: queue/completed

## [e39894168299] 2026-12-18T20:26:52Z label off: queue/running
