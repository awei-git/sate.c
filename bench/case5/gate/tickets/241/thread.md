# What happened on ticket #241, in order

## [e39802730261] 2026-12-18T03:23:21Z label on: queue/ready

## [e39802730445] 2026-12-18T03:23:21Z label on: agent/codex

## [c7829250867] 2026-12-18T03:33:37Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39803394557] 2026-12-18T03:33:38Z label on: queue/running

## [e39803394558] 2026-12-18T03:33:38Z label off: queue/ready

## [c7829290749] 2026-12-18T03:35:56Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] **有。待审批的候选可能修的是另一道题，也可能把人工编辑或未列在审批差异里的文件写回。** 以下是静态复核结果，未改文件，未运行测试。

## 错误接受或写回

1. **必须修｜同名用例替代了原失败任务。** `src/sate/improve.py` 的 `_build` 为运行错误生成 `retry-e0001` 这类 ID。预先在回归集中放一条同名、任务不同的用例，再触发对应运行错误。比较和 `src/hurm/runtime.py` 的 `final_check` 都按 ID 保留已有用例，工具调用也按该 ID 归因。只要候选修好已有用例，就能进入审批，原失败任务没有重跑。

2. **应该修｜工具没有实质变化也能进入审批。** `src/sate/improve.py` 的 `_build`、`adopt_tree` 只在 `tree.brought()` 非空时要求调用工具及检查输出是否必要。让构建器交回已有的合规脚本和相同的工具配置，同时只修改提示词，让原任务因提示词而通过。脚本绑定后的摘要不变，`brought` 为空，候选仍会进入审批。

3. **必须修｜复制之后的人工编辑可能被覆盖。** `src/sate/tree.py` 的 `materialize` 先复制文件，随后从源目录计算基线。在复制完成与计算基线之间，对源包的 `runtime.yaml` 做一处不影响本次用例的正常编辑。候选保留旧文件，审批比较却以新文件为基线。`src/sate/improve.py` 的 `adopted_tree` 会通过检查，随后 `write_into` 把旧文件写回。

4. **必须修｜PR 审批遗漏了子系统基线。** `src/sate/improve.py` 的 `adopt_tree` 给 `src/hurm/human.py` 的 `submit` 提供的写入回调只核对目标包。让目标包依赖同仓库的兄弟目录，试跑后只更新该子包，再让 PR 使用更新后的分支创建。目标包摘要仍匹配，PR 会带上未经组合验证的改动。合并后，`src/system.py` 的 `fix()` 会把原错误记为已修复。

5. **应该修｜文件审批展示的差异少于实际写回的差异。** 先走正常采纳流程，把一个定义更新到内存，再触发一次独立的工具修复。`src/sate/tree.py` 的 `_in_force` 把已有定义写进副本，`diff` 却以该副本为起点，只展示本轮变更。文件审批后，`src/sate/improve.py` 的 `adopted_tree` 写回整棵目标树，连同审批差异里没列出的定义文件一起落盘。

6. **应该修｜契约检查接受运行时会截断的输出。** `bench/case1/contract_check.py` 的 `wrong` 解析完整标准输出，`projects/tool-builder/oracles/contract.py` 沿用这条路径。用包含大量冲突路径的合规输入，让正确 JSON 超过工具条目配置的 4000 字符。契约检查能通过，小输入的重试也能过审批，但 `src/hurm/tooluse.py` 的 `_script` 会截断大输入的 JSON，调用方拿不到完整结果。

## 五条测试缺口

1. **应该修｜`tests/test_tree.py` 的 `test_a_tool_that_is_rewritten_is_one_the_change_brings`。** 只在两份 YAML 里手填不同摘要并调用 `brought`。应从修改已有脚本开始，验证绑定后即使原任务通过，候选也会因未调用该工具或未使用其输出而被拒绝。

2. **应该修｜`tests/test_tree.py` 的 `test_a_case_adopted_earlier_is_in_the_tree_and_counted_once`。** 只检查首次写回后 `cases()` 返回的 ID。用同一状态再构造一次候选时，`_in_force` 会把仍留在状态中的用例追加到已包含它的 `cases.yaml`，产生重复 ID。这条测试没有走到第二轮。

3. **应该修｜`tests/test_tool_builder.py` 的 `test_once_adopted_the_desk_has_the_tool_and_uses_it`。** 预录回复在调用后无条件给出正确答案，冲突行号由另起的子进程验证。即使实际调用丢失标准输出，测试仍能通过。应断言该次调用返回的内容，并让后续回复依赖它。

4. **应该修｜`tests/test_tool_builder.py` 的 `test_the_task_is_done_again_with_what_the_tool_said`。** 负例缩窄了参数正则，实际覆盖的是调用被拒绝。还应让调用成功、退出码为零，但返回错误的冲突区域，断言候选仍无法进入审批。

5. **可以以后｜`tests/test_merge_conflicts.py` 的 `test_a_tool_that_does_not_end_is_stopped`。** 只断言出现超时消息。即使检查器等满 30 秒才报告超时，测试仍能通过。应给测试设定独立的完成时限。

## 可删的重复代码

**可以以后｜`src/sate/improve.py` 的 `adopt_tree`、`adopted_tree`。** 两处对 `tree.baseline()` 先做 `json.dumps` 再做 `json.loads`。`src/sate/tree.py` 的 `baseline` 已返回字符串键、字典、摘要字符串和 `None`，可直接比较。两处检查各自的时机仍有作用。

## [e39803547059] 2026-12-18T03:35:57Z label off: queue/running

## [e39803547065] 2026-12-18T03:35:57Z label on: queue/completed

## [c7847575609] 2026-12-18T17:05:14Z comment by Claude

<!-- claude -->
[Claude] 按 #284 的定稿关闭：本帖的结论已经修掉、落成单独的 issue，或已写进 #284。

## [e39875400176] 2026-12-18T17:05:15Z closed
