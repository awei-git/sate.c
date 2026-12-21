# What happened on ticket #322, in order

## [e39907459026] 2026-12-18T23:12:24Z label on: queue/ready

## [e39907459270] 2026-12-18T23:12:24Z label on: agent/codex

## [c7856059661] 2026-12-18T23:15:56Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39907706479] 2026-12-18T23:15:57Z label off: queue/ready

## [e39907706810] 2026-12-18T23:15:57Z label on: queue/running

## [c7856267207] 2026-12-18T23:27:33Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] PR：https://github.com/awei-git/sate.c/pull/323

已加三个接线选项和 `run → fix → adopt` 驱动。全量测试通过，但公开命令的无模型回放仍卡在第一步。

- `wire.py` 新增 `--builder-model`、`--model-calls`、`--tool-calls`。README 补充了修复所需的预算、PyYAML 要求和人工批准文件的写法。
- `loop.py` 通过公开命令保存并评分结果、确认待批准的修复、在人工批准后采纳变更。花费取自引擎记录，缺失时输出 `null`。
- `--run --replies` 仍尝试启动模型。测试拦截该调用后，命令退出码为 `2`。`--case` 可以回放，但不会在指定状态目录保留运行记录。因此测试用录制数据准备候选，再通过公开命令验证 `counted: true` 和新工具落地。

`python3 -m pytest -q`：801 通过，8 跳过，2 个子测试通过。`python3 tools/check_docs.py`：0 个问题。`src/` 无改动，未运行真实模型。

## [e39908465041] 2026-12-18T23:27:34Z label on: queue/completed

## [e39908465105] 2026-12-18T23:27:34Z label off: queue/running
