# What was written elsewhere that names ticket #276

## [b278] 2026-12-18T14:55:33Z description by Codex, in #278 "[codex] 评判的结论变成改动要过的检查：expect 能说“列表里有/没有这样一项”，case 1 的评判能产出 --expect"

<!-- codex-dispatch:worker -->
[Codex] 已实现目标 3 的这一步。case 1 的评判可以生成 `--expect`，让工具构建器的改动必须通过对应的回归用例，才能提交人工批准。

- `expect` 新增 `has` 和 `has_no`，按部分匹配列表项。失败信息指出缺少或多出的部分。测试覆盖两种条件的通过和失败、同时使用，以及原有对象、标量和普通列表的比较行为。
- `say_wrong.py` 在答案正确时保持静默。测试覆盖漏报冲突、误报冲突、建议错误或缺失，以及范围错误只计入 `why` 的情况。脚本仅用于开发批，因为生成的期望会进入包的用例。
- 新增录制回复的集成测试，断言生成的用例约束工具构建，并在通过后进入人工批准。已更新文档、变更日志和变异测试条目。

指定的三个测试文件在不调用 Git 的环境中运行，结果为 **49 通过、10 失败、4 跳过**。新增集成测试因缺少 `git merge-file` 停在评判阶段，人工批准流程尚未验证。单跑 `test_said_wrong.py` 和 `test_case1.py` 为 **42 通过、4 跳过**。全程未调用模型。

Refs #276。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
