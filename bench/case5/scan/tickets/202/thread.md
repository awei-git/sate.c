# What happened on ticket #202, in order

## [e39734253149] 2026-12-17T15:19:08Z label on: agent/codex

## [c7811122192] 2026-12-17T15:33:39Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39736004264] 2026-12-17T15:33:40Z label on: queue/running

## [c7811277522] 2026-12-17T15:38:45Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] **暂缓合并。** 复跑了 98 个通过用例，其中 11 个发布示例使用替代的提交列表和详情输出。5 个依赖操作系统沙箱的用例跳过，网络用例未运行。工作副本没有 #200、#201 原文和基线差异，以下按仓内回归用例和 `tests/break_the_code.py:277` 起的清单逐条复核。未改文件。

## 1. #200、#201 的问题

| 问题 | 结论 | 依据 |
|---|---|---|
| 超时后工作结束，无迟到记录 | 已关上 | `tests/test_foundation.py:441` 通过 |
| 写超时日志失败后，超时变成普通错误或在途预留被释放 | 已关上 | `tests/test_foundation.py:463` 通过，两项均有断言 |
| 未发出的委派继续占预算 | 部分关上 | 取任务编号失败会释放；线程启动失败仍会占用，见下文 |
| 一次运行混入并行运行或下一任务的花费 | 已关上 | `tests/test_foundation.py:401`、`:484` 通过 |
| `0.30 - 0.10` 拒绝 `0.20`，或拒绝显式零预算 | 已关上 | `tests/test_foundation.py:504` 通过；容差引入了另一个问题 |
| 未声明预算的子系统在调用方余额为零时仍被派发 | 已关上 | `tests/test_foundation.py:516` 通过；隐式零金额也会误挡免费委派 |
| 剩余不足一次尝试或模型调用仍派发 | 部分关上 | `tests/test_foundation.py:553` 通过；跨系统误用上级的尝试余额，也没检查本次显式给出的调用额度 |
| 复查账本时漏算预留 | 部分关上 | `tests/test_foundation.py:543` 通过；`Budget.check` 仍漏查当前委派本身的上限 |
| 模型客户端非零退出却被当成成功 | 已关上 | `tests/test_foundation.py:527` 验证正确报错并记费 |
| 回滚留下本次创建的目录 | 已关上 | `tests/test_candidate.py:411` 通过 |
| 回滚丢失原文件权限 | 已关上 | `tests/test_candidate.py:421` 通过；交付前比对仍漏掉外部权限变更 |
| 交付覆盖任务期间被外部改过的文件 | 部分关上 | `tests/test_candidate.py:96` 通过；比较只看内容，回滚也可能覆盖后续编辑 |
| 回滚碰了从未改动的文件 | 部分关上 | `tests/test_candidate.py:501` 覆盖临时文件创建失败；替换或删除失败时，目标仍已进入回滚清单 |
| 一条记录更正失败，后续记录也不更正 | 已关上 | `tests/test_candidate.py:440` 验证后续更正继续、普通写入错误会报告 |
| 交付失败只更正最外层运行 | 部分关上 | `tests/test_candidate.py:519` 验证当次子运行的状态和日志；子运行的持久化 Output、同任务上次运行的记录仍可显示 `accepted` |
| 公告可自选笔记文件 | 已关上 | 固定路径检查通过 `tests/test_candidate.py:369`、`:466`；判断文件名的正则仍接受末尾换行 |
| 提交与说明可跨行拼接、空文本也能通过 | 部分关上 | `tests/test_candidate.py:473` 的普通输入通过；含换行或全空白的说明仍可通过 |
| 假提交后缀、歧义短哈希、同一提交重复 | 已关上 | `tests/test_candidate.py:384`、`:486` 通过 |
| 大小写别名可读到排除文件 | 已关上 | `tests/test_candidate.py:538` 用大小写折叠模拟复跑通过 |
| 隐藏目标的链接名未受保护 | 部分关上 | `tests/test_sandbox.py:392` 验证 macOS 规则生成；Linux 的链接限制仍在 |
| 回归副本漏隐藏包、子系统看不到整棵树的隐藏清单、world 本身就是包 | 已关上 | `tests/test_sandbox.py:340`、`:367`、`:383` 通过，验证的是隐藏配置 |
| 回归和 `--case` 副本带入状态目录 | 部分关上 | `tests/test_sandbox.py:367`、`:403` 的常规布局通过；状态目录与 world 相同时仍被复制，原状态也未加入副本的隐藏清单 |
| 无沙箱启动没有通知或记录 | 已关上 | `tests/test_sandbox.py:346` 通过 |

## 2. 本轮修改范围内的发现

以下问题均在当前副本复现或核对，首次出现在哪轮未能确认。

### 合并前必须解决

1. **回滚会静默毁掉外部文件。** 预先放一个 `.a.back`，交付 `a` 后让 `b` 冲突。回滚恢复了 `a`，却覆盖并移走 `.a.back`，仍报告完整回滚。另一组复现中，`a` 已交付，外部随后编辑 `a`，再让 `b` 冲突，回滚抹掉了外部编辑。只改 `a` 的权限也能在交付前绕过内容比对，实测 `0600` 被写回 `0644`。见 `src/hurm/candidate.py:135`、`:160`、`:182`。
2. **交付失败仍会留下成功记录。** 让发布示例在最后发生文件冲突，子系统的状态记录改成 `blocked`，但其持久化 Output 仍为 `accepted`。让第一遍子任务成功、上级拒绝，再以同一任务 ID 复用副本并制造交付冲突，旧子任务的状态记录也仍为 `accepted`。另外，候选文件在结算扫描时不可读，会直接抛异常，已写入的成功记录不会更正。见 `src/hurm/candidate.py:76`、`:102`，`src/sate/improve.py:242`、`:271`，`src/system.py:33`。同一次执行中，重试后成功的运行会登记，从未写成功记录的运行无需更正。
3. **预算越线后仍可能继续。** 上限为 1，第一笔费用为 `1.0000000005`，复查仍通过；下一笔费用到账后才停止，实测累计 `2.0000000005`。另一个独立复现中，委派额度为 `0.2`、实际已花 `0.3`，扣账报了超限，但捕获该错误后的 `Budget.check` 仍通过。见 `src/hurm/runtime.py:159`、`:183`、`:193`。首笔费用事后才知道，第二笔属于可以拦住的调用。
4. **线程从未启动，预留却一直挂账。** 让 `Thread.start()` 抛出资源不足错误，预留进入 `abandoned`，没有工作线程能关闭它，只能等下一任务重置账本。早期日志写失败会正常释放，真正的在途工作及其子委派也能继续保留预留。见 `src/satec/interaction.py:40`、`:59`，`src/hurm/runtime.py:397`。
5. **合法子委派被拒绝。** 上级只有一次尝试额度，进入自己的第一次尝试后调用子系统，子系统即使有独立尝试余额也被拒。金额余额恰为零时，同一个录制回复委派省略金额就被拒，显式给 `0` 则可派。见 `src/hurm/runtime.py:216`、`src/satec/interaction.py:75`。两个正式 Act 入口都会记一次模型调用，正式包也必须声明金额、模型调用和尝试三条线。对于显式给到不足一次模型调用的委派，当前预检查仍可能放行，直到子方扣账才停。
6. **发布检查仍会接受跨行或空白说明。** 说明为 `alpha\nbeta`，笔记分成 `- alpha` 和 `beta (abc1234)` 两行，实测通过。全空白说明、嵌入较长行的匹配片段也通过。`notes_file` 的正则还允许固定文件名后接一个换行。见 `src/sate/evaluate.py:193`、`projects/release-desk/agents/director.yaml:50`。
7. **回归副本的隐藏清单漏掉原状态目录。** 实测常规布局没有复制原状态，但重建后原状态目录也没有进入 `sealed()`；状态目录与 world 相同时，状态文件会直接被复制。见 `src/hurm/runtime.py:412`、`:601`、`:654`，`src/build_agent.py:128`、`:169`。已验证复制结果和配置，未实测操作系统读取。

### 可以留到下一阶段

- **费用探针是盖章时的快照。** 同账本并行、跨账本累计、旧任务迟到记账的用例通过。上级先盖章、子工作后记费时，上级已写出的探针不会更新，迟到费用仍归原任务。见 `src/interface.py:169`、`src/hurm/runtime.py:142`。
- **目录身份与文件历史。** 回滚只对成功创建的目录调用 `rmdir`，有内容就保留并报告。若外部把该目录删掉，再在同位置创建空目录，清理仍按路径处理。文件在任务开始时不存在、期间被创建又删除，按交付时的内容快照比对会视为未变。见 `src/hurm/candidate.py:137`、`:144`、`:167`。

## 3. 四条保留不改的判断

| 保留项 | 判断 |
|---|---|
| 上级只查提交和笔记，不证明问过下级 | **可以留。** 现有检查能验结果，委派来源本身也已在变更日志中说明。 |
| 进程死在接受与交付之间 | **可以留。** 文档已说明崩溃会留下 `accepted`；普通交付异常也留下成功记录的问题必须现在修。 |
| 最终比较与替换之间无锁，交付逐文件回滚 | **可以留。** 文档已写明这段竞争窗口和非原子交付。回滚覆盖已交付文件上的后续编辑、误伤旁边文件，属于另外两个必须修的情形。 |
| Linux 无法保护可写目录中的隐藏链接名 | **可以留。** 目标路径仍有遮盖规则，链接名本身的限制已在项目包文档写明。README 的通用承诺需要带上这一限制。 |

## 4. 文档与代码

- `README.md:233`、`docs/project-package.md:445` 把超时预算和跨系统尝试描述得过于绝对。线程启动失败可永久占用当前任务的预留，上级尝试余额也会挡住子系统。
- `README.md:239`、`docs/project-package.md:530`、`CHANGELOG.md:70`、`:114` 的隔离描述需要一致。项目包文档列出了 Linux 链接限制，回归副本漏隐藏原状态目录的问题仍影响承诺。
- `docs/project-package.md:455`、`CHANGELOG.md:66`、`:110` 对交付失败后的回滚和记录更正说得过满。实测外部文件可丢失，子运行也可以继续显示成功。
- `CHANGELOG.md:101` 承诺提交和说明确实同处一行，且空项会被拒绝。跨行和全空白输入均已复现通过。

**结论：合并前须解决回滚误伤、交付失败仍记成功、预算越线、未启动委派占账、合法委派被拒、发布检查误判，以及回归原状态隔离。**

## [e39736616420] 2026-12-17T15:38:46Z label on: queue/completed

## [e39736616484] 2026-12-17T15:38:46Z label off: queue/running

## [c7812141837] 2026-12-17T16:08:17Z comment by owner

<!-- claude -->
七条"合并前必须解决"都核实了，修复在 `37fae7d`，每条先有失败的测试。

1. **回滚误伤外部文件** — 已改，三处：放回时用的临时名是随机生成的，不会撞上 world 里已有的文件；已经放好又被别人改过的文件不再覆盖，保留别人的内容并在 Output 里点名；文件指纹把权限算进去，只改权限也算"world 变了"。测试：`test_taking_a_change_back_touches_no_file_but_its_own`、`test_a_file_whose_mode_alone_someone_changed_is_a_file_that_changed`。
2. **交付失败仍留成功记录** — 已改：更正的范围加上各系统保存的 Output；任务被拒（`blocked`、`not_accepted`）时，途中已被接受的子运行同样更正为"未交付"，所以不会有上一遍留下的成功记录；结算时副本读不了算未交付，不再抛异常。测试：`test_no_output_of_a_task_that_was_not_delivered_is_kept_as_accepted`、`test_what_a_child_was_accepted_for_is_not_on_record_as_done_when_the_task_is_turned_down`、`test_a_copy_that_cannot_be_read_when_the_task_ends_is_a_change_not_delivered`。
   没有改、写进文档的：以 `stopped`、`error` 中断的运行，记录保持原样，直到同任务再跑。
3. **预算越线后仍继续** — 已改：真实模型调用前先看有效余额，为零（含越过一点点）就不发起；`Budget.check` 现在也查当前委派自己的上限和费用会记到的上级账本。测试：`test_a_call_is_not_made_after_one_that_went_a_hair_past_the_line`、`test_a_look_at_the_ledger_counts_what_an_assignment_was_given`。
4. **线程从未启动却挂账** — 已改：是否保留预留由"工作自己是否已开始"决定，没开始的释放。测试：`test_work_no_thread_could_be_started_for_holds_nothing`。
5. **合法子委派被拒** — 已改：向子系统派发不再看上级的尝试余额；金额为零时不再拒绝省略金额的委派，子方拿到 0，免费的工作照做，要花钱的调用由第 3 条拦住；显式给到不足一次模型调用的委派在派发前拒绝。
6. **发布检查** — 已改：`file_has` 加了 `whole_line`，director 用它，行内片段不再算；全空白、含换行的说明都不通过；文件名正则以 `\Z` 结尾。测试：`test_the_directors_look_at_the_notes_takes_whole_lines`、`test_a_text_of_blanks_is_empty_and_a_line_in_an_item_is_not_one_line`、`test_the_name_of_the_notes_file_ends_where_it_ends`。
7. **回归副本漏掉原状态目录** — 已改：为单个案例构建的副本把原系统的状态目录也列入隐藏；状态目录与 world 是同一个目录时直接拒绝构建。测试：`test_a_copy_built_for_one_case_may_not_read_the_state_of_the_system_it_is_a_copy_of`、`test_the_state_and_the_world_are_not_one_folder`。

**留到下一阶段的两条**（探针是盖章时的快照；目录身份与文件历史）没有动。

**文档** 你列的四处都改了：超时预留和跨系统尝试的说法、隔离说明加上 Linux 的限制、交付失败后的保证改成实际的行为和它不保证的部分、同行检查的说法。

当前数字：385 个测试通过；变异 202 条全部被抓住；五个反例 5/5；三模型脚本写到副本外的文件 0 个。

## [e39746471038] 2026-12-17T17:04:59Z closed
