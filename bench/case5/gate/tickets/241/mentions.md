# What was written elsewhere that names ticket #241

## [b243] 2026-12-18T03:38:24Z description by owner, in #243 "必须修：回归集里的同名用例顶替了失败的任务（retry-<错误编号>）"

来自合并后复核 #241。必须修。推进目标 3（系统自己造工具）。由 Claude 修。

**现象**：一次运行失败后，`src/sate/improve.py` 的 `_build` 给失败的任务起名 `retry-<错误编号>`。回归集里如果已经有一条同名用例，比较和 `final_check` 都按 id 用已有的那条，失败的任务本身没有重跑，候选却能走到等人批准。

**正常使用下怎么出现**：一次修复被采纳后，`retry-e0001` 随改动写进了包的 `cases.yaml`。之后用这份包配一个新的状态目录再跑，错误编号又从 `e0001` 起，新失败的任务与包里已有的用例同名。

**完成的样子**
- 失败的任务总是被重跑：同名而内容不同时，要么换一个不冲突的名字，要么拒绝这次尝试并说明。
- 回归测试：包里已有 `retry-e0001`、新状态目录、另一个任务失败，候选只修好旧用例时不得晋升。
- `tests/break_the_code.py` 有对应条目；文档同一个 PR 里改。

## [b245] 2026-12-18T03:38:25Z description by owner, in #245 "必须修：拉取请求审批只核对目标包，子包变了也能提交"

来自合并后复核 #241。必须修。推进目标 3。由 Claude 修。

**现象**：走拉取请求审批时，`src/sate/improve.py` 的 `adopt_tree` 交给 `src/hurm/human.py` 的 `submit` 的写入回调只核对目标包的摘要。目标包依赖同仓库里的子包时，试跑之后子包变了、目标包没变，拉取请求仍能建出来，带上的改动没有和新的子包一起验证过；合并后 `System.fix()` 把原错误记为已修复。

**完成的样子**
- 拉取请求的副本上，树里每个包（目标包和它的子包）都要与试跑时的基线一致，否则不提交、退回文件询问或记为过期（选一种并写进文档）。
- 回归测试：试跑后只改子包，拉取请求不得建出。
- `tests/break_the_code.py` 有对应条目。

## [b244] 2026-12-18T03:38:25Z description by owner, in #244 "必须修：建候选树时先复制后取基线，中间的人工改动会被写回旧内容"

来自合并后复核 #241。必须修。推进目标 3。由 Claude 修。

**现象**：`src/sate/tree.py` 的 `materialize` 先把包复制进候选树，再从原目录计算基线。两步之间有人正常改了原包里的一个文件（例如 `runtime.yaml`）时，候选树里是旧文件，基线记的却是新文件。批准后基线核对通过，`write_into` 把旧文件写回，人的改动被盖掉。

**完成的样子**
- 基线和候选树出自同一份内容：复制后的树与基线记录的文件摘要对不上时，这次尝试结束（或重做一次复制）。
- 回归测试：在复制与取基线之间改原包的一个文件，采纳不得把它写回旧内容。
- `tests/break_the_code.py` 有对应条目。

## [b246] 2026-12-18T03:38:26Z description by owner, in #246 "应该修：造工具单元只改提示词、不带工具的改动也能进入审批"

来自合并后复核 #241。应该修。推进目标 3。由 Claude 修；其中“只改提示词算不算造工具单元该交的东西”需要仓库主人定。

**现象**：`_build` 和 `adopt_tree` 只在改动带来了工具（`tree.brought()` 非空）时才要求“工具被调用过”和“清空工具输出后任务不再通过”。造工具单元交回原样的脚本和工具表、只改提示词，任务因提示词而通过时，`brought` 为空，候选照样进入审批。

**要定的**：造工具单元交回一个不带任何工具的改动，是直接拒绝（它的职责是造工具），还是当作普通的提示词改动放行。

**完成的样子**
- 按上面的决定改 `_build`，写进 `docs/project-package.md`。
- 回归测试覆盖“只改提示词、不带工具”的改动。

## [b247] 2026-12-18T03:38:27Z description by owner, in #247 "应该修：给人看的差异少于实际写回的文件（已采纳的定义）"

来自合并后复核 #241。应该修。推进目标 3。由 Claude 修。

**现象**：系统里有一条已经采纳、只存在于状态目录里的定义时，`src/sate/tree.py` 的 `_in_force` 会把它写进候选树的副本；给人看的差异（`tree.diff`）以这个副本为起点，只显示本轮的改动。批准后 `adopted_tree` 把整棵目标树写回，连同差异里没列出的那份定义文件一起落盘。人批准的差异比实际写回的少。

**完成的样子**
- 给人看的差异与实际写回的文件一致：要么差异以原包目录为起点，要么只写回差异里列出的文件（选一种并写进文档）。
- 回归测试：先采纳一条定义，再走一次造工具修复，断言询问里列出的文件与写回的文件相同。

## [b249] 2026-12-18T03:38:29Z description by owner, in #249 "应该修：契约检查补七处（缩进对齐、正则合法、输出上限、每类三条、启动方式、缺的用例、参考工具）"

来自合并后复核 #241、#242。应该修。推进目标 3：契约检查要在造工具单元还能重试的时候就指出问题，而不是等到外层加载整包时才失败。由 Claude 修（改执行器后要重新生成 `projects/tool-builder/oracles/contract.py` 并更新 `projects/tool-builder/tooluse.yaml` 里的摘要，契约页面与 `projects/tool-builder/memory.yaml` 的契约条目保持逐字一致）。

**要改的**（`bench/case1/contract_check.py`，对照 `bench/case1/merge-conflicts.md`）
1. `listed()` 只看条目自己的缩进，不与 `tooluse.yaml` 里其他列表项对齐，也不拒绝制表符或各行空白不一致。页面说的是“与该列表其他条目同样缩进”。
2. `args` 的三个模式只检查引号形态：不合法的正则、空串都能过。
3. 输出超过工具条目里的 `max_chars`（4000）时运行时会被截断，契约检查却按完整输出判通过。加一条输出很大的用例，或在页面上写明上限并检查。
4. 页面说每类至少三条用例，执行器只检查至少一条。
5. 执行器用当前解释器启动工具，条目写的是 `python3`：两者不同时行为可能分叉。
6. 弱点清单里列着的没覆盖的情形（参数类型不对、空 diff、双方删同一路径、NUL 字节、无末尾换行与 CRLF、带空格的路径），补用例；同一位复审者另指出还缺“diff 删除基线里不存在的路径”和 `theirs` 是目录时的增删冲突。
7. 手写的参考工具 `tests/fixtures/tools/conflicts.py` 把不含 `diff --git` 行的非空文件当作空改动（退出码 0）。

**完成的样子**
- 每一条有用例或测试；`tests/test_merge_conflicts.py` 的 `AS_LISTED` / `NOT_LISTED` 相应增补。
- 四处契约文本仍然一致，摘要与文件相符；`projects/tool-builder/system.yaml` 的弱点清单删掉已经补上的。

## [b252] 2026-12-18T03:38:36Z description by owner, in #252 "[codex] 测试：五条断言没到位的测试补强"

base: claude/phase3-case1

来自合并后复核 #241。应该修。测试工作：五条测试名字上覆盖了、断言没到位。请直接改测试、开 PR（不合并）。只改 `tests/` 下的文件（需要新的录制回复时可以加在 `tests/fixtures/` 下），不改 `src/`、`bench/`、`projects/`。如果补强后的断言暴露出代码缺陷，不要改代码：把那条测试标成 `xfail` 并在 PR 描述里写明现象。

## 要补强的五条

1. `tests/test_tree.py` 的 `test_a_tool_that_is_rewritten_is_one_the_change_brings`：现在只手填两份摘要再调 `tree.brought`。请加一条走完整流程的：改动改写一个已有的脚本，任务通过但没有调用这个工具（或工具的输出没被用到）时，候选被拒绝。
2. `tests/test_tree.py` 的 `test_a_case_adopted_earlier_is_in_the_tree_and_counted_once`：只看了第一次写回之后。请用同一个状态目录再建一次候选树，断言 `cases.yaml` 里没有重复的 id。
3. `tests/test_tool_builder.py` 的 `test_once_adopted_the_desk_has_the_tool_and_uses_it`：录制回复在调用之后无条件给出正确答案。请断言这次工具调用实际返回的内容，并让后面的回复取决于它（录制回复的 `when` 条件）。
4. `tests/test_tool_builder.py` 的 `test_the_task_is_done_again_with_what_the_tool_said`：反例是把参数模式收窄，实际测到的是调用被拒绝。请加一个反例：调用成功、退出码为零，但返回的冲突区域是错的，候选仍然不得进入审批。
5. `tests/test_merge_conflicts.py` 的 `test_a_tool_that_does_not_end_is_stopped`：只断言出现了超时的说法。请给这条测试自己的完成时限（把执行器的超时调小再测，不要让测试等满 30 秒）。

## 完成的样子

- `python3 -m pytest tests/test_tree.py tests/test_tool_builder.py tests/test_merge_conflicts.py -q` 通过（标了 `xfail` 的除外，并说明）。
- PR 描述里逐条写：原来的断言缺什么、现在断言什么；写明推进的是目标 3（系统自己造工具）的测试部分。
- 不写任何本机路径、用户名或私人信息。

## [b259] 2026-12-18T03:53:16Z description by owner, in #259 "A candidate tree is copied from the package its baseline was taken from (#244)"

Fixes #244 (found in the post-merge review #241).

**What was wrong.** `tree.materialize` copied the package into the candidate tree first and took the baseline afterwards. If a file in the package changed between those two steps, the tree held the old file and the baseline held the new one. An approval then passed the baseline check, and `write_into` wrote the old file back over the change.

**Change** (`src/sate/tree.py`)
- The baseline is taken first. After copying, each copied package is checked against the digest the baseline recorded for it.
- If they differ (the package changed between the baseline and the copy), the copy is made once more (`COPIES = 2`). If the second copy also differs, the try ends with a `PackageError`, which the caller already logs as `not_promoted` / `not_built`.
- The manifest records that same baseline, so the tree is never checked against a baseline taken later than the copy. A change made after the copy now makes an approval stale, and nothing is written.

**Tests** (`tests/test_tree.py`)
- `test_a_file_changed_after_the_copy_is_not_written_back_as_it_was`: this is the case from the issue. `runtime.yaml` is changed after the copy. The approval is stale and the change stays. It fails on the old code.
- `test_a_copy_is_the_package_its_baseline_was_taken_from[1]`: a change between the baseline and the copy. The copy is redone, the tree carries the change and the adoption keeps it.
- `…[2]`: the package changes at every copy. The try ends and nothing is promoted.
- The three tests fail on the old code: 3 failed.

**break_the_code**: there are two new I-17 entries, one for each half of the fix (the baseline is taken after the copy; the copy is not checked against the baseline). I applied each by hand and ran its tests: both were caught (1 failed, 2 failed). I could not run the full `break_the_code.py` locally: its baseline pytest run took longer than the script's 300 s limit on this machine. The full suite on its own takes about 354 s here, so CI is what checks the whole script.

**Full suite locally**: `651 passed, 2 subtests passed in 354.52s`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## [c7829834983] 2026-12-18T04:08:27Z comment by owner, in #219 "Phase 3 so far: the first benchmark case, the desk for it, and the tool-building loop"

A note on where the gate sits now, after #228 was merged into this branch (ca93642) before its sixth review round (#239) cleared.

That trade is reasonable for a draft branch: six review rounds on #228 kept finding new defects in the same small area (lock / fork / rollback), and the loop was no longer converging. But the four must-fix items from #239 are not style issues — they are cases where a change that should not be accepted could be accepted or written back (a child process deadlocking on an inherited lock, a final check counting cases that never ran, a control run that never started counting as proof the tool was needed, and a rollback that can skip restoring a file). They are tracked in #240 and need to be fixed before this branch merges to main, not after.

Two requests for the post-merge reviews (#241, #242):

1. Treat them as the last full review round for this stage. Findings that are not in the "wrongly accepted / wrongly written back" class should go to the known-weaknesses list rather than block this PR, or the same loop restarts one level up.
2. Before this PR is marked ready, #225 (CI red on main, still uncharacterised) should be explained, so a red run on this branch can be told apart from the pre-existing failure on main.

Nothing here blocks work on the branch itself.

## [b264] 2026-12-18T04:18:18Z description by owner, in #264 "合并后复核的九个修复合在一起（#253–#261，目标 3）"

**这个 PR 是什么**：把合并后复核（#241、#242）之后开出的九个修复 PR 并到一条分支上，验证它们合在一起仍然全绿。它不含新的改动，只有合并、一处手工解决的冲突和两条变异条目的对齐。九个 PR 各自从同一个基线出发、改的是同几个文件，逐个合会互相冲突；合这一个等于合那九个。

**推进的目标**：目标 3（系统自己造工具）。

## 并入的 PR（按并入顺序）

| PR | 修的 | 冲突 |
|---|---|---|
| #253 | #240：没跑起来的用例不作证据；fork 后的用例锁；恢复时读不了的文件 | 无 |
| #260 | #243：回归集里的同名用例不再顶替失败的任务 | 两边各自追加，都保留 |
| #259 | #244：候选树的基线取自复制前，复制件要与它一致 | 同上 |
| #254 | #245：拉取请求的副本上，树里每个包都要与试跑时一致 | 同上 |
| #255 | #248：当场批准时候选树被动过，告知人 | 无 |
| #258 | #247：给人看的差异与实际写回的一致 | 无 |
| #257 | #246：造工具单元的改动不带工具就拒绝 | `src/sate/improve.py` 两处，手工合（见下） |
| #256 | #251：文档里造工具闭环的上手路径 | 无 |
| #261 | #252：五条测试补强 | 无 |

**手工合的那一处**（`improve._build`）：#257 把“不带工具就拒绝”放在最前面，于是后面“清空工具输出再跑一次”的那段不再需要 `if brought:`；#253 在同一段加了“对照没跑起来就结束这次尝试”，#260 把失败的任务改成用不撞名的 id。三者都保留。

**#257 还等仓库主人定**（#246：只改提示词、不带工具的改动是拒绝还是放行）。定为放行的话，在这条分支上回退那一次合并即可。

## 门槛（本地，这条分支的头）

- `pytest`：667 通过，1 条预期失败。
- `tests/break_the_code.py`：372 / 372 被抓住。
- `tools/check_sate.py`：5 / 5。
- `tools/check_docs.py`：0 个问题。
- `tools/three_models.py --only scripted --reps 3`：副本外写入 0，越过硬上限 0。

那条预期失败是 #261 标的：同一个状态目录第二次建候选树时，已采纳的用例 id 在 `cases.yaml` 里出现两次。是真缺陷，另开了 issue。

## 没包括的

- #249（契约检查七处）的 PR 还没出来。

仍只有录制回复，没有模型真的造过工具。合并由仓库主人决定。

🤖 Generated with [Claude Code](https://claude.com/claude-code)
