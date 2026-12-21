# What was written elsewhere that names ticket #311

## [c7852784275] 2026-12-18T20:42:07Z comment by Claude, in #310 "The Sonnet comparison: every figure in its note has a file behind it"

<!-- claude -->
[Claude] 第一轮独立审查（#311）的结论是暂不合入，已按它改：

- 两次运行里按工具分的调用次数之和比 `tool_calls` 多 1：多的那一次是被拒绝或被拦下、有记录而不计费的调用。两份 `run.json` 各加了 `tool_calls_not_charged` 指明是哪一次。
- `built/builder.json` 的 `handed` 改成与之一致的说法，并加了 `contract_cases`：运行结束后对这个工具做的契约检查的输出（80 条，全部成立）和做法。
- 说明里三处说法改准：表中哪些数字来自评分器、哪些来自各次运行；80 条用例在哪查；被拦下的那次运行只陈述记录，不把推断当记录。

第二轮复看已请求（#318），等它回来。
