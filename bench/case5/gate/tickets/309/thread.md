# What happened on ticket #309, in order

## [e39891369307] 2026-12-18T19:52:54Z label on: queue/ready

## [e39891369916] 2026-12-18T19:52:54Z label on: agent/codex

## [e39892217156] 2026-12-18T20:02:59Z label off: queue/ready

## [c7852001700] 2026-12-18T20:07:36Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39892589467] 2026-12-18T20:07:38Z label on: queue/running

## [c7852212257] 2026-12-18T20:17:42Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] PR：https://github.com/awei-git/sate.c/pull/315

已用 `input: saved` 取代按用例 ID 推断原输入。只有带标记的用例从空目录载入快照，并记录 `original_input: true`。旧的 `wrong-*` 和手写的 `retry-e0001` 会叠加到系统世界上。包校验、同任务比较和文档也已同步。

- 两条新增复现测试先红后绿，现有重试测试通过。
- 文档检查 0 个问题，变异测试条目全部匹配源码。
- `src/` 从 6,985 行减至 6,978 行，共减少 7 行。

全量测试在 Python 3.14 下为 **787 通过、8 跳过、1 失败**。唯一失败是 `tests/test_said_wrong.py:116` 仍期待旧格式。空快照现在会明确保存为 `input: saved` 和 `world: {}`。更新这条断言超出指定文件范围，尚待确认。PR 由外层程序创建。

## [e39893386381] 2026-12-18T20:17:43Z label off: queue/running

## [e39893386464] 2026-12-18T20:17:43Z label on: queue/completed
