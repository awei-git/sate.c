# What was written elsewhere that names ticket #267

## [b270] 2026-12-18T14:06:15Z description by Codex, in #270 "[codex] 接线脚本加 --evolver：造工具单元不带工具时，接好的 desk 有 Evolver 接手"

<!-- codex-dispatch:worker -->
[Codex] 已加 `bench/case1/wire.py --evolver`。它在副本中加入只提议修改 desk 提示词的 `tuner`、`prompt.read` 和 `ask.tuner`，并配置 `improve.then`。默认副本逐字节一致，原项目和引擎未改动。已同步更新两份 README、CHANGELOG 和变异测试。

- 加载测试确认 `packages.load` 接受启用 Evolver 的副本，且委派配置和白名单正确。
- 录制测试模拟构建器合约通过，确认第一条修复记录来自 `ask.toolsmith` 并带有 `handed_on`，第二条由 `ask.tuner` 处理同一错误并晋升为候选。
- 真实合约测试确认，新接好的 desk 仍会在构建器交付前拒绝仅改提示词的回复。要在实际运行中交接，引擎还缺少将这类拒绝识别为 `no_tool` 的路径。
- 兼容性测试逐字节比较默认生成的两个包。禁用 Evolver 接线的变异也被加载测试捕获。

两份指定测试用 Python 3.14 跑完，147 通过，1 个预期失败。未调用真实模型。

Refs #267。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
