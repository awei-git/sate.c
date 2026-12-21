# What happened on ticket #342, in order

## [e39948153023] 2026-12-19T12:41:27Z label on: queue/ready

## [e39948153193] 2026-12-19T12:41:27Z label on: agent/codex

## [c7867285855] 2026-12-19T12:46:34Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39948440871] 2026-12-19T12:46:35Z label off: queue/ready

## [e39948440932] 2026-12-19T12:46:35Z label on: queue/running

## [c7867298094] 2026-12-19T12:47:30Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 1. **案例二的一次真实运行表明**，在外部判错、预先给定工具规格、人工批准的条件下，系统能生成并采纳工具，把同源留出样本从 0/3 提到 3/3；自主识别缺什么工具、扩展到更复杂的系统、重做旧应用都还没有运行证据。

2. **C > B > D > A > E > F，G 不另提。** 在 `bench/case2/results/README.md` 新增「审批生效」一列，从暂无记录变为 0/1 或 1/1。用新副本跑一次案例二修复，对同一提案先暂缓、再批准，两个阶段各跑一次 `b1`。`src/` 无需改，只给 `bench/case2/scoreboard.py` 加判分。按历史费用估约 0.15 美元。一轮即停，提前生效或批准后仍未生效都记 0/1。

3. **F。** 现在给 `src/` 瘦身只会改变行数。没有一项预先指定的运行指标随之改变，就无法判断删减是否带来了收益。

4. **审批生效通过数。** `bench/case2/scoreboard.py` 读取实验驱动留下的 `approval-check.json`。暂缓时必须实际再执行一次 `--fix`，在用包的文件摘要须与修复前一致，`b1` 的 `run.json` 须记录零次成功的新工具调用。批准同一提案后，须有对应的 `runtime/adoptions.jsonl` 记录，在用文件须与获批版本逐一匹配，且重跑 `b1` 时实际调用新工具并通过 `judge.py`。全部满足才计 1。现有 shell 裸 agent 记录只支持核对答题结果，这一列暂无数据。

5. **最存疑的是「小模型从 diff 块头读出行号并答对」。** 我核对了样本的 diff，块头确实提供定位线索，但 `bench/case1/dev-synthetic/README.md` 没有记录那次模型运行或外部判分。仅凭仓库现有记录，答对与答对的原因都无法核实。

6. **只批第 2 条。** 一次修复、一次人工批准，用同一提案观察批准前后是否真的改变在用系统。总上限 5 美元须由执行环境硬限额兜住，`loop.py --cap` 只在每步启动前检查已记账金额。

## [e39948491415] 2026-12-19T12:47:31Z label on: queue/completed

## [e39948491459] 2026-12-19T12:47:31Z label off: queue/running
