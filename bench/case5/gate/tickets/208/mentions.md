# What was written elsewhere that names ticket #208

## [b212] 2026-12-17T19:11:21Z description by Codex, in #212 "[codex] 修复 #205：往包里写的路都关上，碰到就停下并问人"

<!-- codex-dispatch:worker -->
[Codex] 已修复包内写入保护。写工具触及包内文件时，任务立即以 `stopped` 结束，并留下可回答的人工问题。

- 路径保护按符号链接的实际目标和 Unicode NFC 判断，整段代理带回的改动也用同一规则。交付前再次检查，发现包内文件被修改或删除就拒绝整批交付，并在 Output 中列出路径。路径别名、Unicode 和交付回归测试均通过。
- `test_a_protected_write_stops_act_before_the_next_reply` 验证写入被拒后，Act 不会读取下一条模型回复。
- `test_freeze_puts_an_answerable_question_until_the_daily_cap` 验证冻结会在 `human/` 写入可回答的问题文件，达到日限后只记 `held` 日志。`tests/test_gate.py` 的计数辅助函数留待另行调整，统计实际提问时可直接数问题文件。
- `test_oracle_is_hidden_and_refused_in_act_but_runs_in_evaluate` 验证 Act 看不到也调不到自己的 oracle，Evaluate 仍可调用。`test_a_tampered_script_is_checked_once` 验证篡改检测只调用一次。

回归测试 84 通过、2 跳过，另有 16 个依赖 Git 的用例未运行。`I-2`、`I-6`、`I-17` 中新增的 9 条变异全部被抓住。`I-2` 有一条旧变异仍按旧源码定位，按清单只追加的要求保留，由新条目覆盖同一行为。未调用付费模型，PR 由外层程序创建。

Refs #208。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
