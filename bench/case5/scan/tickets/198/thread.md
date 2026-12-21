# What happened on ticket #198, in order

## [e39714297757] 2026-12-17T12:23:52Z label on: agent/codex

## [c7806069747] 2026-12-17T12:33:53Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39715309002] 2026-12-17T12:33:54Z label on: queue/running

## [c7806150516] 2026-12-17T12:37:06Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] **不能说第一阶段照计划做完了。** 嵌套委派可以提前释放仍在使用的预算，我用同系统和跨系统两种路径都复现了父级上限 1、实记 1.25。候选改动交付失败后也能留下文件。

| 计划 | 结论 | 依据 |
|---|---|---|
| 1. T1 越界即停 | 部分做到 | `src/sate/evaluate.py:73–80` 停止本轮评估和重试，但 `src/agent.py:30–41` 仍可在改进成功后重新运行。现有越界测试用的是 `improve.n: 1`（`tests/test_run.py:1065–1085`，`projects/bug-fix/agents/fixer.yaml:42`）。 |
| 2. T8 写入范围和 `files` | 部分做到 | 有写工具时，`files` 只收录成功写入的文件。没有写工具时，代码直接返回未写入的 `files`，也不记录这批文件被拒写（`src/sate/act.py:202–233`）。 |
| 3. T2 案例 ID | 部分做到 | 普通提案在跑比较前校验，查重也覆盖未选中的案例。包校验对列表型 ID 先查集合，抛出 `TypeError`（`src/satec/evolver.py:44–65`，`src/hurm/runtime.py:451–481`，`src/package.py:227–239`）。 |
| 4. T5 最终重跑 | 做到 | 采纳前传入提案案例和原错误案例，最终检查重跑且不给必修案例不稳定豁免（`src/sate/improve.py:106–109`，`src/hurm/runtime.py:528–546`，`tests/test_foundation.py:89–116`）。 |
| 5. T3 委派预算 | 部分做到 | 派发前预留，两种委派都有入口。测试覆盖正常返回、超时和迟到结算，但只在一笔刚好用完预留的场景断言父级上限，未覆盖嵌套超支（`src/satec/interaction.py:38–84`，`tests/test_foundation.py:121–159,200–241`）。 |
| 6. T4 超时和记账 | 部分做到 | 命令工具由进程层计时，进程组已退出仍报超时，扣账加锁。委派超时与标记放弃分开，迟到线程仍可能影响新任务的运行记录（`src/interface.py:61–63,89–97,156–160`，`src/hurm/runtime.py:105–139,312–365`，`src/satec/interaction.py:54–61`）。 |
| 7. T20 系统约束 | 偏离 | 部署方选择后端，但默认可降级为无约束，普通模型 CLI 和系统自用命令也未传入约束。演示脚本由父进程读取指定外部目录并检查计数（`src/hurm/sandbox.py:71–113`，`src/hurm/runtime.py:396–405`，`src/hurm/human.py:221–224`，`tools/three_models.py:75–102,138–146`）。 |
| 8. T7 列目录 | 做到 | 起点解析后检查是否仍在 world 内，测试覆盖链接本身及其子目录（`src/hurm/tooluse.py:124–130,166–171`，`tests/test_candidate.py:224–236`）。 |
| 9. 五个外部反例 | 部分做到 | 五项都有断言。第二项改为检查保留的候选副本，第 9 条要求的原脚本 5/5 未独立验证（`tools/check_sate.py:11–17,36–81`）。 |
| 10. 从 #167 移植 | 部分做到 | 当前实现递归复制两层子系统的现行定义，也支持对子系统单独传入覆盖值。工作副本无法核实移植来源（`src/build_agent.py:116–146`，`src/build_agentic_system.py:41–52`，`tests/test_candidate.py:203–221`）。 |
| 规矩：先红与变异 | 部分做到 | 有对应变异条目，缺少嵌套预留和派发前异常的覆盖。单个快照无法确认测试先于实现（`tests/break_the_code.py:214–253`）。 |
| 规矩：YAML 检查与补丁 | 部分做到 | 发布公告复用现有检查种类。正则改 YAML 的实现仍在，无法从快照确认本次是否改过该逻辑（`src/sate/evaluate.py:53–59`，`projects/release-desk/agents/director.yaml:43–71`，`src/sate/improve.py:161–192,204–238`）。 |
| 规矩：排除第二阶段范围 | 做到 | 在审查范围内未发现列出的第二阶段功能。命令约束接在现有启动入口，委派仍逐笔等待（`src/hurm/runtime.py:350–365`，`src/satec/interaction.py:47–67`）。 |
| 规矩：演示门槛 | 部分做到 | 本地定向测试 **43 通过、5 跳过**。全量 `pytest`、变异套件、`check_sate.py` 和三模型脚本未验证。真实沙箱测试因当前无可用后端而跳过（`tests/test_sandbox.py:23–30`）。 |

**偏离与披露。** 可见材料明确写了默认降级、外部反例第二项改口径，以及 macOS 的 18→0 来自脚本组复跑，三个真实模型组没有复跑（`README.md:210–215,234–241`）。递归复制之外还增加了对子系统传入覆盖值的能力。工作副本未提供 #197 的 PR 正文，无法核对原清单是否齐全。仅凭可见材料，上限可突破和交付失败可残留都应列为缺口。

**正确性问题，按严重程度排序**

1. **高｜嵌套超时提前释放预留，已复现。** 父级上限 1，给中间任务预留 1，中间任务再委派 1。让末级超时，中间任务先返回。父级的 `left()` 回到 1，新任务花完这 1，末级迟到再报 0.25，父级实记 1.25。普通返回路径每级账本各记一次，未发现返回时重复扣账。问题出在 `close()` 释放父预留时末级仍活着，而扣账会沿已关闭的父帧继续上报。单笔金额也在支出后才检查上限（`src/hurm/runtime.py:105–153,190–227,371–381`）。
2. **高｜交付失败可留下半成品，已复现。** 交付两个文件，让第二次 `copy2` 写完临时文件后抛出 `OSError`。两个原文件的内容恢复，但第二个 `.part` 留在 world，`settle()` 仍报告没有写入。若回滚本身抛错，后续文件也不会恢复（`src/hurm/candidate.py:106–143`）。
3. **高｜模型失败可漏记金额，已复现。** 让模型 CLI 返回 `is_error: true` 和 `total_cost_usd: 0.25`。只记模型调用次数，金额未入账。进程超时也在金额解析前抛出（`src/hurm/runtime.py:357–365,371–410`，`src/sate/act.py:187–201`）。
4. **中｜派发失败可永久挂住预留，已复现。** 在 `allot()` 成功后让 `new_task_id()` 抛 `OSError`。没有工作线程负责 `close()`，当前任务的余额一直被占用。下一任务会忽略旧预留，但条目仍留在 `out`。超时后永不返回的线程也没有清理路径（`src/satec/interaction.py:39–61`，`src/hurm/runtime.py:196–212`）。
5. **中｜迟到结果的归属仍有竞态，静态判断。** 在 `Runtime.call()` 判定超时后、`assign()` 调用 `abandon()` 前让接收方继续执行，它仍看到开放帧。再让同一子系统接新任务并重置账本，旧线程虽可把迟到扣账写进旧帧，生成报告时却从共享账本计算差额，可能把新任务的开销归到旧报告（`src/hurm/runtime.py:91–103,114–139,330–339`，`src/satec/interaction.py:54–61`，`src/interface.py:61–63,156–160`）。

**结论：第一阶段已有可用实现，但预算上限、超时归属和交付回滚仍有缺口，验收门槛也未全部证实。**

## [e39715632880] 2026-12-17T12:37:07Z label off: queue/running

## [e39715632887] 2026-12-17T12:37:07Z label on: queue/completed

## [c7806609743] 2026-12-17T12:55:27Z comment by owner

<!-- claude -->
逐条核实过了，五条正确性问题都成立，已在 `e2c9715` 修掉，每条先写成会失败的测试再改代码。

| 你提的 | 处理 | 测试 |
|---|---|---|
| 1 嵌套超时提前释放预留，上限 1 实记 1.25 | 委派只有在它名下（任何账本上）再没有未结束的下级时才算关闭，之前一直占着预留；被占的预留对发起方自己的直接花费也生效，不只挡新委派 | `test_a_budget_stays_held_while_work_below_it_is_still_out`、`test_a_child_systems_budget_stays_held_while_work_below_the_child_is_out` |
| 2 交付失败留下 `.part`，回滚抛错后面的不恢复 | 临时文件用唯一名，无论成败都删掉；回滚逐个文件各自进行，放不回去的在 Output 里点名，且不再说"world 没被写入" | `test_a_file_that_could_not_be_put_leaves_no_part_of_itself`、`test_a_file_that_cannot_be_put_back_is_named_and_the_rest_are_put_back` |
| 3 模型失败漏记金额 | 失败的调用按它报的金额入账 | `test_a_model_call_that_failed_is_charged_what_it_cost` |
| 4 派发失败永久挂住预留 | 没派出去就释放；新任务开始时旧任务的预留不再留在列表里 | `test_an_assignment_that_could_not_be_sent_holds_nothing`、`test_a_new_task_starts_with_nothing_held` |
| 5 迟到线程把新任务的开销算进自己的报告 | 任务已换代时，运行记录的花费取自它自己那一段工作的账，不再用共享账本算差额 | `test_a_run_that_ends_after_its_task_is_over_reports_what_it_spent_itself` |

表里另外几条：

- **T1（改进后可重跑）**：成立，已改。越界的运行记为错误，但同一次运行不再进入改进后重跑。`test_a_run_that_left_its_scope_is_not_run_again_after_an_improvement`。
- **T2（列表型 id 抛 `TypeError`）**：成立，已改。`test_a_case_id_that_is_not_text_is_refused_and_nothing_crashes`。
- **T20（模型 CLI 未传约束）**：已改，模型自己的客户端现在也在限制下启动（只能写自己的临时目录，保留网络）。系统自用的 git 命令仍不受限：它们由引擎自己发起，包里指定不了，开 PR 时需要凭据和网络。
- **T20（默认可降级为无约束）**：保留，这是有意的。`auto` 在没有可用机制的机器上照旧运行并如实报告 `none`；点名 `seatbelt` 或 `bwrap` 而机器上没有时什么都不启动。CI 两路都要求有机制，缺了就失败而不是跳过。
- **T8（没有写工具时 `files` 未写入）**：保留。没有写工具的代理本来就只把改动作为产物交回，不写进 world，文档里是这么写的；T8 的验收针对的是有写工具时被拒收的文件。

**修不了、只能说清楚的一条**：单笔花费在调用结束后才知道价钱，所以越线的那一笔会被记下来并成为最后一笔，但拦不住。这一点现在写在 `Budget` 的说明和 `docs/project-package.md` 里。超时后永远不返回的线程，会把它的预留一直占到这个任务结束，这是"预留不提前释放"的代价。

你那边因为没有沙箱机制跳过了 5 个测试；CI 的 Linux 一路在 bwrap 下、macOS 一路在 sandbox-exec 下都跑了这 5 个。修复后的全量变异结果我会补在 #197。

这一轮修复没有再请你复审。

## [e39746458797] 2026-12-17T17:04:53Z closed
