# portfolio-drift: 收盘后对比持仓与目标配置，标出超标类别并说明与上次的变化

## Background

positions.csv 由 owner 每个交易日收盘后放入工作目录，market_value 已经算好。targets.json 很少改。上一次成功运行的超标名单由系统自己保存在 state.json，只在一份报告通过验收之后才更新。

## Notes

Assumptions, decided for the owner and open to change:

- The owner's answers came through a coordinating Claude session standing in for the owner, so "Criteria approved by" is recorded as `owner` on that basis.
- The real-estate class is written exactly `不动产` in the class column of positions.csv. A `不动产` key in targets.json is ignored.
- A class that appears in positions.csv but not in targets.json gets target 0.00. A class in targets.json with no positions has an actual share of 0.00.
- Over-limit means the absolute deviation is strictly above 5 percentage points, judged on the unrounded value. Displayed figures have two decimals, rounded half away from zero.
- "No new positions file" means positions.csv is identical, line by line, to the copy kept in state.json from the last successful run. The owner must replace positions.csv each trading day.
- The first run has an empty state, so every over-limit class is listed as newly over the limit.
- positions.csv and targets.json in this doc are samples. The build puts them in the working directory only when none is there, so the owner replaces them with the real files. The market-value unit was not given, so figures carry no unit.
- A run with a failed or refused report keeps state.json unchanged, and the report is moved to `refused/`.
- The reporter is one agent run (Haiku, low effort, file tools only): positions.csv, targets.json and state.json are in its prompt, and it edits report.md in its copy. Only report.md comes back. Its spend limit is the line `money in one run` (1 USD); its turns count against `model calls in one run`.
- No evaluator and no judgment point were built, as the owner said none was needed. A run has at most 2 attempts: one write and one fix attempt. Each attempt is one agent run whose turns count as model calls, so the cap is 12 calls (it was 3, which a live run reached inside its first attempt, leaving no room for the fix attempt).
- Added after a refused live run: an input check (`check_input`, `Runs: first`) stops a run before any model call when positions.csv has a row whose market_value is empty or not a number (the refused run had an empty value for 国债ETF, which made checks.py fail on every attempt), when a column or class is missing, when the total outside real estate is not positive, or when a target in targets.json is not a number. Its summary names the file, line and asset. The criteria and checks.py are unchanged. The owner must fix the file and run again; nothing is delivered and state.json is not touched. The check does not judge whether a value is reasonable (for example, negative values are not refused), as the owner has not said so.

Not built:

- Not built: running at about 16:30 on weekdays only. `## Schedule` accepts only a fixed interval (`Every: 1 d`). Drive `queue tick` from cron at 16:30 Monday to Friday. A holiday with no new file is handled by the no-new-data rule.
- Not built: the arithmetic done by code before the model writes. The form lets only the worker write report.md and gives it no tool output, so the model writes the file. checks.py recomputes every figure with exact fractions and refuses any difference, and its feedback lists the exact expected lines. A report that still differs after the fix attempts is not accepted, not delivered, and does not change the saved state.
