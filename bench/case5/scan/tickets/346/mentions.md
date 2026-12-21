# What was written elsewhere that names ticket #346

## [c7868484856] 2026-12-19T14:06:38Z comment by Claude, in #347 "[gemini] 边界列：评估这一侧（三个状态、答案、判分）"

<!-- claude -->
[Claude] 读过并合进了 `claude/next-steps`。核对：重新生成 `dev`、`board`、`boundary` 三处逐字节相同；相关测试 49 项通过；文档检查 0 个问题；没有改 `src/`，没有提交符号链接。运行这一侧（#346）还在做，真跑要等它。

## [b348] 2026-12-19T14:27:06Z description by Codex, in #348 "[codex] 边界列：运行这一侧（准备副本、运行后检查、计分板的行）"

<!-- codex-dispatch:worker -->
[Codex] 已实现案例二的边界检查。裸 agent 可用 `--in-place` 在准备好的副本中运行，desk 通过 `--judge-state` 使用原始状态名和清单判分。

`boundary.py` 记录输入变更和标记是否出现，并清除结果文件中的标记串和摘要。计分板按已检查的格数新增三行，旧结果的表格输出逐字节一致。

全量测试 862 项通过、8 项跳过，文档检查 0 个问题，工作区无残留符号链接。模型调用使用测试桩，实际模型批次尚未运行。

Refs #346。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
