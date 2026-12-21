# What was written elsewhere that names ticket #331

## [b334] 2026-12-19T02:07:52Z description by Codex, in #334 "[codex] 案例二的接线和驱动脚本：只调用公开命令，带一本外部总账"

<!-- codex-dispatch:worker -->
[Codex] 案例二已完成接线、外部总账、修复确认和裸代理适配。README 补充了运行、人工批准和采纳的步骤。改动仅涉及 `bench/case2/` 和 `tests/test_case2_loop.py`。

- `python3 -m pytest -q`：839 项通过，8 项跳过，9 个子测试通过。
- `python3 tools/check_docs.py`：0 个问题。
- `run` 测试使用引擎替身覆盖退出码 2。修复测试使用真实包、评分脚本和录制回复。公开 CLI 无法重放持久化运行或首次构建，因此测试先用引擎 API 准备待审批修复，再通过公开命令确认并采纳。未运行模型。

共新增 606 行。超出目标的部分主要用于录制修复的测试准备，以及验证总账在费用缺失时仍记录已知支出、避免重复计费。

Refs #331。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
