# What was written elsewhere that names ticket #282

## [b283] 2026-12-18T15:45:04Z description by Codex, in #283 "[codex] 契约检查按含义核对工具条目；根目录直接跑 pytest 能收集"

<!-- codex-dispatch:worker -->
[Codex] `merge.conflicts` 现在按解析后的 YAML 值核对契约。块式写法、单引号和不同键序均可通过。字段值错误、缺少或多出字段、重复键、别名及无效正则仍会被拒绝。

已重新生成工具构建器的检查脚本并核对 SHA-256，同步更新了变异测试。根目录下 `pytest` 和 `python3.14 -m pytest` 均收集到 738 项测试，定向测试 49 项通过。

未运行依赖 Git 的端到端测试或全量测试，未调用模型。PR 由外层程序创建。

Refs #282。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
