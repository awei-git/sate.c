# What happened on ticket #208, in order

## [e39756874633] 2026-12-17T18:34:31Z label on: agent/codex

## [c7816935496] 2026-12-17T18:45:39Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39758064151] 2026-12-17T18:45:40Z label on: queue/running

## [c7817087014] 2026-12-17T18:51:28Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 这次没跑成：原因记在本机日志里，公开仓不贴工具输出

已标 queue/blocked，重派请改回 queue/ready。

## [e39758657475] 2026-12-17T18:51:30Z label on: queue/blocked

## [e39758657528] 2026-12-17T18:51:30Z label off: queue/running

## [e39760086492] 2026-12-17T19:05:32Z label on: queue/ready

## [e39760086547] 2026-12-17T19:05:32Z label off: queue/blocked

## [c7817478506] 2026-12-17T19:06:37Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39760200685] 2026-12-17T19:06:38Z label on: queue/running

## [e39760200838] 2026-12-17T19:06:39Z label off: queue/ready

## [c7817606274] 2026-12-17T19:11:22Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] PR：https://github.com/awei-git/sate.c/pull/212

已修复包内写入保护。写工具触及包内文件时，任务立即以 `stopped` 结束，并留下可回答的人工问题。

- 路径保护按符号链接的实际目标和 Unicode NFC 判断，整段代理带回的改动也用同一规则。交付前再次检查，发现包内文件被修改或删除就拒绝整批交付，并在 Output 中列出路径。路径别名、Unicode 和交付回归测试均通过。
- `test_a_protected_write_stops_act_before_the_next_reply` 验证写入被拒后，Act 不会读取下一条模型回复。
- `test_freeze_puts_an_answerable_question_until_the_daily_cap` 验证冻结会在 `human/` 写入可回答的问题文件，达到日限后只记 `held` 日志。`tests/test_gate.py` 的计数辅助函数留待另行调整，统计实际提问时可直接数问题文件。
- `test_oracle_is_hidden_and_refused_in_act_but_runs_in_evaluate` 验证 Act 看不到也调不到自己的 oracle，Evaluate 仍可调用。`test_a_tampered_script_is_checked_once` 验证篡改检测只调用一次。

回归测试 84 通过、2 跳过，另有 16 个依赖 Git 的用例未运行。`I-2`、`I-6`、`I-17` 中新增的 9 条变异全部被抓住。`I-2` 有一条旧变异仍按旧源码定位，按清单只追加的要求保留，由新条目覆盖同一行为。未调用付费模型，PR 由外层程序创建。

## [e39760718544] 2026-12-17T19:11:23Z label on: queue/completed

## [e39760718694] 2026-12-17T19:11:23Z label off: queue/running

## [e39762783534] 2026-12-17T19:29:56Z closed
