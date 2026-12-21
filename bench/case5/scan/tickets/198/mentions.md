# What was written elsewhere that names ticket #198

## [b199] 2026-12-17T12:23:52Z description by owner, in #199 "[gemini] 评审 #197：第一阶段是否照计划做（重点：沙箱与独立验收）"

base: claude/phase1-foundation
mode: answer

请评审 #197（分支 `claude/phase1-foundation`，你的工作副本就是这个分支，含 #198 评审后的修复）。只作答，不改文件。

**回答里不能出现任何绝对路径。** 这是公开仓库，下面两类字样只要出现一次，整篇回答就不会被贴出来（前两次都是这样被拦的）：
- 以 `/` 开头的系统目录，包括用户主目录的完整写法、系统临时目录的完整写法。讨论沙箱隐藏了什么、放开了什么时，举例一律写成 `~/.ssh`、“用户主目录”、“系统临时目录”、“状态目录”，不要写出带斜杠开头的完整路径。
- 你的工作副本所在的目录。提到仓库里的文件只写相对仓库根目录的路径，如 `src/hurm/sandbox.py:40`。
写完后自己检查一遍：全文不应有任何以 `/` 开头、后面跟目录名的字符串。

**要回答的问题只有一个：这个 PR 有没有照下面的计划做。** 逐条对照，每条给出结论（做到 / 部分做到 / 没做 / 偏离），并指出依据的文件和行。不要复述 PR 说明，自己读代码和测试判断。PR 说明里列了"没验证的"和"和计划不一样的地方"，请核对这份清单是否老实、有没有漏项。

## 计划：第一阶段（地基）

目标：父任务能信得过子任务交回来的东西；被测的运行改不了、也读不到评判它的代码和数据。

**P1-A**
1. T1：一次运行改了它范围之外的文件，就在那里结束，不再给第二次尝试。
2. T8：没有任何写工具接收的改动，算作越界尝试；整段代理运行交回的 `files` 只能是真正写进去的文件。
3. T2：案例 id 是一个普通单词；不管这次有没有被选中运行，同一个 id 不能占两次；带坏 id 的提案在运行任何东西之前被拒。
4. T5：采纳一个改动前的最终检查，必须重跑这个改动要修的案例；这些案例不能以"不稳定"为由放行。

**P1-B**
5. T3：委派前先从派发方的余额里把这次委派的预算预留出来，余额不够就不派；对子系统和同一系统内的代理都要生效。要有这些测试：正常返回、超时、超时之后才结算、每笔花费只记一次、父级硬上限从不被突破。
6. T4：命令的超时只在进程层计一次，外面不再套计时器；杀进程组时进程已不存在不能盖掉超时；记账要加锁；超时后还在跑的线程，其结果要有明确归属。

**P1-C**
7. T20：系统启动的每条命令由操作系统约束（macOS 用 seatbelt，Linux 用 bwrap）；用哪种机制由部署方决定，不写在包里。验收：`tools/three_models.py` 里"写到副本之外的文件"从 18 降到 0，由父进程从外面读回来确认。
8. T7：`list_files` 的起点目录在解析链接之后必须仍在 world 之内。
9. 外部评审的五个反例（`tools/check_sate.py`）要 5/5 通过：没派活就拼出的公告不被接受；上交途中被改的条目不被接受；父任务失败后 world 保持原样；试验副本用的是子系统当前的定义；没被接受的修复不留在原文件里。
10. 其中"试验副本递归带上子系统定义"这一条，从 #167 移植，不重写别的。

**全阶段的规矩**
- 先写会红的测试，每个机制在 `tests/break_the_code.py` 里有对应的变异条目。
- 现有的 YAML 检查种类保留，**不新增检查种类**；不再给 `improve.py` 里按正则改 YAML 的补丁逻辑打补丁。
- 这一阶段不做：第二阶段的保护区脚本检查和两级闸门、基准案例、工具构建者、并行派发、MCP/SDK、静态输入输出 schema、新的玩具示例。做了这些就是越界。
- 演示门槛：`pytest` 全绿；`break_the_code.py` 全绿；`check_sate.py` 5/5；三模型脚本写到副本外的文件数为 0。

## 改动范围

新文件：`src/hurm/candidate.py`、`src/hurm/sandbox.py`、`tests/test_foundation.py`、`tests/test_candidate.py`、`tests/test_sandbox.py`、`tools/check_sate.py`。
改动较大：`src/hurm/runtime.py`（`Frame`、`Budget`、`launch`、`final_check`）、`src/satec/interaction.py`（`Contact.assign`、`_given`）、`src/sate/act.py`、`src/system.py`、`src/build_agent.py`、`projects/release-desk/`、`tests/break_the_code.py`、`README.md`、`docs/project-package.md`、`.github/workflows/check.yml`。

## 回答的格式

1. 一张表：上面 10 条加"全阶段的规矩"每条一行，结论加依据。
2. 偏离计划、或计划没要求却做了的地方。
3. 你找到的正确性问题，按严重程度排，每条给出能复现的输入或步骤。没有把握的单独标出。
4. 一句话结论：能不能说"第一阶段照计划做完了"。

## 请你重点深挖

沙箱和独立验收这一块（第 7、9 条）：`src/hurm/sandbox.py` 生成的 seatbelt 规则和 bwrap 参数有没有漏洞（被测命令还能读到或写到什么不该碰的）；`src/sate/act.py` 和 `src/hurm/tooluse.py` 里交给沙箱的限制是否完整；`projects/release-desk/agents/director.yaml` 新增的两条检查能不能被绕过。另外核对 `README.md`、`docs/project-package.md`、`CHANGELOG.md` 的说法和代码是否一致，有没有说过头的地方。

## [c7805825655] 2026-12-17T12:24:08Z comment by owner, in #197 "Phase 1: a parent can trust what comes back (scope, budget, candidate world, sandbox)"

<!-- claude -->
The full mutation run on this head (`258a5d8`), macOS, commands held by `sandbox-exec`:

```
119 of 119 breaks are caught, across 17 invariants
```

The baseline on `main` before this branch had 81 entries. 38 were added here, and two that had gone stale were rewritten (one pointed at text this branch changed; one named a test that a second mechanism now also catches, so it named the wrong one). The Linux job runs the same script under `bwrap`; its result is the check on this pull request, not this comment.

Review of whether the branch follows the plan is asked for in #198 and #199.

## [c7806978868] 2026-12-17T13:09:39Z comment by owner, in #197 "Phase 1: a parent can trust what comes back (scope, budget, candidate world, sandbox)"

<!-- claude -->
After the fixes from the first review (#198), on head `882fba2`, macOS, commands held by `sandbox-exec`:

```
316 passed
130 of 130 breaks are caught, across 17 invariants
tools/check_sate.py: 5 of 5
tools/three_models.py --only scripted: 0 files written outside the run's copy
```

One push in between (`e2c9715`) was red in CI: two entries of the mutation script named lines the fixes had reworded, so the script could not find them. `882fba2` corrects the two entries; no mechanism changed.

## [b200] 2026-12-17T14:07:56Z description by owner, in #200 "[codex] 复审 #197 的两轮修复（重点：预算账本与交付回滚）"

base: claude/phase1-foundation
mode: answer

请复审 #197 上针对第一轮评审所做的两轮修复（分支 `claude/phase1-foundation`，你的工作副本就是这个分支的最新提交）。只作答，不改文件。

**回答里不能出现任何绝对路径。** 这是公开仓库，下面两类字样只要出现一次，整篇回答就不会被贴出来：
- 以 `/` 开头的系统目录，包括用户主目录、系统临时目录的完整写法。举例一律写成 `~/.ssh`、“用户主目录”、“系统临时目录”、“状态目录”。
- 你的工作副本所在的目录。提到仓库里的文件只写相对仓库根目录的路径，如 `src/hurm/runtime.py:120`。
写完后自己检查一遍：全文不应有任何以 `/` 开头、后面跟目录名的字符串。

## 背景

#197 的第一轮评审（#198、#199）结论都是“还不能说第一阶段照计划做完了”，各自列了能复现的问题。作者逐条核实后做了两轮修复，并在两个评审帖里逐条回复了处理方式：

- 第一轮修复，提交 `e2c9715`（针对 #198）：预算预留在下级未结束前不释放、被占的预留对直接花费也生效、派发失败释放预留、交付失败不留半截文件并逐个回滚、失败的模型调用入账、迟到运行的花费归属、越界后不再重跑、案例 id 类型。
- 第二轮修复，提交 `d4ad33b`（针对 #199）：release-desk 上级验收（文件名固定、提交号与正文同一行、空串、短号单向匹配）、沙箱规则（可写目录内的隐藏目录不可写、同一目录隐藏优先、Linux 下独立的进程与 IPC 空间）、整棵树的包目录隐藏（含任务副本里的位置）、world 内软链接、交付失败后更正记忆里的记录、只改范围外文件时不重跑、余额为零不派、模型客户端不显示 world，以及文档更正。
- `882fba2`、`8f6f1ee` 只改了 `tests/break_the_code.py` 里因改写而过时的条目。

这两轮修复没有被任何人复审过。

## 这次只问四件事

1. **原问题关上了没有。** 对 #198 和 #199 里每一条正确性问题，用原来的复现步骤（或你自己重写的）在当前分支上再试一次，给出：已关上 / 部分关上 / 没关上，附依据（文件和行，或你跑出的结果）。
2. **修复有没有带进新问题。** 重点看修复改动过的函数本身：有没有新的漏记、重记、永不释放、死锁、竞态，有没有把原来成立的行为改坏，有没有新的绕过办法。每条给出能复现的输入或步骤；没有把握的单独标出。
3. **“没有改、只写清楚”的那几条理由站不站得住。** 两个评审帖的回复里各列了保留不改的项和理由（例如：读取只是一张隐藏清单；进程内读工具能读到 world 里的包，留给第二阶段的保护区；`auto` 在没有机制的机器上照常运行并如实报告；没有写工具的代理只把改动作为产物交回；单笔花费事后才知道价钱）。请判断每一条：可以留到下一阶段 / 必须在这个 PR 里解决，并说为什么。
4. **文档现在和代码一致吗。** 核对 `README.md` 的 Status 一节、`docs/project-package.md`、`CHANGELOG.md` 里关于预算、候选世界、沙箱的说法，有没有仍然说过头或自相矛盾的地方。

不需要重新逐条对照整个第一阶段计划，那一步上一轮已经做过。不要越出这四件事去提新功能。

## 修复动过的地方

- `src/hurm/runtime.py`：`Frame.under`、`_release`、`Budget._record`、`_lines`、`allot`、`close`、`_holder`、`_held`、`left`、`snapshot`、`Runtime.infer`、`_claude_cli`、`sealed`、`package_places`
- `src/satec/interaction.py`：`Contact.assign`
- `src/hurm/candidate.py`：`_put`、`settle`
- `src/hurm/sandbox.py`：`wrap`、`seatbelt`、`bwrap`、`CREDENTIALS`
- `src/hurm/tooluse.py`：`Scope.resolve`、`Scope.files`、`_run`
- `src/sate/evaluate.py`：`Evaluate.run` 的越界判断、`_listed_by`、`_file_has`
- `src/sate/improve.py`：`not_delivered`；`src/system.py`：`System.run`
- `src/sate/act.py`：代理运行的副本与限制；`src/agent.py`：`left_scope`；`src/interface.py`：`stamp`
- `src/build_agent.py`、`src/build_multi_agents.py`、`src/build_agentic_system.py`：`package_dirs`、`_tell`
- `src/package.py`、`src/records.py`：案例 id
- `projects/release-desk/agents/director.yaml`、`projects/release-desk/tooluse.yaml`
- 测试：`tests/test_foundation.py`、`tests/test_candidate.py`、`tests/test_sandbox.py` 末尾各有一段“found by review”，`tests/break_the_code.py`

## 回答的格式

1. 一张表：#198 和 #199 的每条正确性问题一行，结论加依据。
2. 修复带进来的新问题，按严重程度排。
3. 保留不改的各条：可以留 / 必须现在解决。
4. 文档与代码不一致之处。
5. 一句话结论：在你看过的范围内，这两轮修复之后还有没有必须在合并前解决的问题；有的话列出是哪几条。

## 请你重点深挖

预算账本和交付这一块，也就是你上次提的那五条：`src/hurm/runtime.py` 里 `Frame.under` 与 `_release` 的引用计数（跨账本、嵌套三层、超时后下级先于或晚于上级结束、线程永不返回），`_held` 与 `left` 在“被占的预留对直接花费也生效”之后会不会把正常的花费误拦、或在某种嵌套下仍然放过；`Contact.assign` 的异常路径会不会把仍在运行的工作的预留提前关掉；`src/hurm/candidate.py` 的 `_put` 回滚；`Interface.stamp` 对迟到运行的花费归属。另外请看一眼第二轮里 `allot` 新加的“余额为零不派”会不会把合法的委派挡掉。

## [b201] 2026-12-17T14:07:57Z description by owner, in #201 "[gemini] 复审 #197 的两轮修复（重点：沙箱规则与独立验收）"

base: claude/phase1-foundation
mode: answer

请复审 #197 上针对第一轮评审所做的两轮修复（分支 `claude/phase1-foundation`，你的工作副本就是这个分支的最新提交）。只作答，不改文件。

**回答里不能出现任何绝对路径。** 这是公开仓库，下面两类字样只要出现一次，整篇回答就不会被贴出来：
- 以 `/` 开头的系统目录，包括用户主目录、系统临时目录的完整写法。举例一律写成 `~/.ssh`、“用户主目录”、“系统临时目录”、“状态目录”。
- 你的工作副本所在的目录。提到仓库里的文件只写相对仓库根目录的路径，如 `src/hurm/runtime.py:120`。
写完后自己检查一遍：全文不应有任何以 `/` 开头、后面跟目录名的字符串。

## 背景

#197 的第一轮评审（#198、#199）结论都是“还不能说第一阶段照计划做完了”，各自列了能复现的问题。作者逐条核实后做了两轮修复，并在两个评审帖里逐条回复了处理方式：

- 第一轮修复，提交 `e2c9715`（针对 #198）：预算预留在下级未结束前不释放、被占的预留对直接花费也生效、派发失败释放预留、交付失败不留半截文件并逐个回滚、失败的模型调用入账、迟到运行的花费归属、越界后不再重跑、案例 id 类型。
- 第二轮修复，提交 `d4ad33b`（针对 #199）：release-desk 上级验收（文件名固定、提交号与正文同一行、空串、短号单向匹配）、沙箱规则（可写目录内的隐藏目录不可写、同一目录隐藏优先、Linux 下独立的进程与 IPC 空间）、整棵树的包目录隐藏（含任务副本里的位置）、world 内软链接、交付失败后更正记忆里的记录、只改范围外文件时不重跑、余额为零不派、模型客户端不显示 world，以及文档更正。
- `882fba2`、`8f6f1ee` 只改了 `tests/break_the_code.py` 里因改写而过时的条目。

这两轮修复没有被任何人复审过。

## 这次只问四件事

1. **原问题关上了没有。** 对 #198 和 #199 里每一条正确性问题，用原来的复现步骤（或你自己重写的）在当前分支上再试一次，给出：已关上 / 部分关上 / 没关上，附依据（文件和行，或你跑出的结果）。
2. **修复有没有带进新问题。** 重点看修复改动过的函数本身：有没有新的漏记、重记、永不释放、死锁、竞态，有没有把原来成立的行为改坏，有没有新的绕过办法。每条给出能复现的输入或步骤；没有把握的单独标出。
3. **“没有改、只写清楚”的那几条理由站不站得住。** 两个评审帖的回复里各列了保留不改的项和理由（例如：读取只是一张隐藏清单；进程内读工具能读到 world 里的包，留给第二阶段的保护区；`auto` 在没有机制的机器上照常运行并如实报告；没有写工具的代理只把改动作为产物交回；单笔花费事后才知道价钱）。请判断每一条：可以留到下一阶段 / 必须在这个 PR 里解决，并说为什么。
4. **文档现在和代码一致吗。** 核对 `README.md` 的 Status 一节、`docs/project-package.md`、`CHANGELOG.md` 里关于预算、候选世界、沙箱的说法，有没有仍然说过头或自相矛盾的地方。

不需要重新逐条对照整个第一阶段计划，那一步上一轮已经做过。不要越出这四件事去提新功能。

## 修复动过的地方

- `src/hurm/runtime.py`：`Frame.under`、`_release`、`Budget._record`、`_lines`、`allot`、`close`、`_holder`、`_held`、`left`、`snapshot`、`Runtime.infer`、`_claude_cli`、`sealed`、`package_places`
- `src/satec/interaction.py`：`Contact.assign`
- `src/hurm/candidate.py`：`_put`、`settle`
- `src/hurm/sandbox.py`：`wrap`、`seatbelt`、`bwrap`、`CREDENTIALS`
- `src/hurm/tooluse.py`：`Scope.resolve`、`Scope.files`、`_run`
- `src/sate/evaluate.py`：`Evaluate.run` 的越界判断、`_listed_by`、`_file_has`
- `src/sate/improve.py`：`not_delivered`；`src/system.py`：`System.run`
- `src/sate/act.py`：代理运行的副本与限制；`src/agent.py`：`left_scope`；`src/interface.py`：`stamp`
- `src/build_agent.py`、`src/build_multi_agents.py`、`src/build_agentic_system.py`：`package_dirs`、`_tell`
- `src/package.py`、`src/records.py`：案例 id
- `projects/release-desk/agents/director.yaml`、`projects/release-desk/tooluse.yaml`
- 测试：`tests/test_foundation.py`、`tests/test_candidate.py`、`tests/test_sandbox.py` 末尾各有一段“found by review”，`tests/break_the_code.py`

## 回答的格式

1. 一张表：#198 和 #199 的每条正确性问题一行，结论加依据。
2. 修复带进来的新问题，按严重程度排。
3. 保留不改的各条：可以留 / 必须现在解决。
4. 文档与代码不一致之处。
5. 一句话结论：在你看过的范围内，这两轮修复之后还有没有必须在合并前解决的问题；有的话列出是哪几条。

## 请你重点深挖

沙箱和独立验收这一块，也就是你上次提的那些：`src/hurm/sandbox.py` 里规则的排序与生成（同深度隐藏优先之后，有没有哪种合法配置被误隐藏，例如 world 与包目录是同一个目录、状态目录在 world 里面或 world 在状态目录里面）；seatbelt 规则里读与写的先后；bwrap 加了独立进程与 IPC 空间之后的参数顺序；`Runtime.sealed` 与 `package_places` 把包目录映射到任务副本的做法有没有漏掉的情形（包目录本身是链接、world 是链接、子系统的包在父包目录之外）；`Scope.resolve` 与 `Scope.files` 按“写出来的名字”和“实际指向”各过一次范围之后还有没有绕法；`projects/release-desk/agents/director.yaml` 的两条检查现在还能不能在零委派或改写条目的情况下被接受；`src/sate/improve.py` 的 `not_delivered` 更正记录的做法是否稳妥。

## [c7808829033] 2026-12-17T14:17:19Z comment by Codex, in #200 "[codex] 复审 #197 的两轮修复（重点：预算账本与交付回滚）"

<!-- codex-dispatch:worker -->
[Codex] **建议暂缓合并。** 三层委派的预算引用计数通过了测试，但派发启动后的异常仍会提前释放预留，交付失败仍可能改变原目录，`release-desk` 的验收也还有可复现的误判。

## 1. 原问题复审

按本帖摘要和仓库回归用例逐项核对。三个相关测试文件复跑结果为 **77 通过、6 跳过**。跳过的是需要真实沙箱后端的测试。首次测试误让一个夹具调用了 Git，随后用固定命令输出复跑，并拦截了实际 Git 子进程。未改文件，未运行真实模型。

| 来源 | 原问题 | 结论与依据 |
|---|---|---|
| #198 | 下级未结束就释放上级预留 | **已关上。** 同账本、跨账本各测三层委派的六种结束顺序，费用只向上累计一次，最后一个下级结束后全部释放。未结束的下级仍占旧任务的预留。`src/hurm/runtime.py:77`、`:234` |
| #198 | 直接花费侵占预留 | **部分关上。** 嵌套测试中恰好用完未预留额度可以通过，再多一笔会停止。但金额是在执行后才检查，越过预留的那笔已经发生。`src/hurm/runtime.py:155`、`:435` |
| #198 | 派发失败不释放预留 | **部分关上。** 取任务编号失败会释放。启动后等待日志写入失败，也会释放仍在运行的工作的预留。`src/satec/interaction.py:40`、`:55` |
| #198 | 交付失败留下半截文件 | **已关上。** 注入复制失败，目标旁没有留下半截文件。`tests/test_candidate.py:241` |
| #198 | 一项回滚失败就中断其余回滚 | **部分关上。** 注入单项恢复失败，其余文件仍恢复，失败项会被点名。但目录和文件权限未完整恢复。`tests/test_candidate.py:256`、`src/hurm/candidate.py:130` |
| #198 | 失败的模型调用漏记 | **部分关上。** 带价格的错误 JSON 正确入账。非零退出附带有效结果时却会返回成功。`tests/test_foundation.py:386`、`src/hurm/runtime.py:474` |
| #198 | 迟到运行算入下一任务花费 | **部分关上。** 换账本代次的原复现通过。同一代次内，运行探针仍可能把别人的花费算进去。`tests/test_foundation.py:401`、`src/interface.py:167` |
| #198 | 越界后重跑 | **已关上。** 混合范围内外改动时只执行一次。`tests/test_foundation.py:415` |
| #198 | 非文本案例 ID 导致崩溃 | **已关上。** 列表类型在查重前被拒绝。`tests/test_foundation.py:425`、`src/records.py:38` |
| #199 | 上级相信产物指定的说明文件名 | **部分关上。** 验收固定读取草稿，但产物的 `notes_file` 只检查是否有值，仍可指向别处。`projects/release-desk/agents/director.yaml:45` |
| #199 | 提交号和正文未在同一行 | **部分关上。** 对调两条正文会失败，但 `_file_has` 把换行压成空格，实测跨两行仍匹配。`src/sate/evaluate.py:179` |
| #199 | 空正文也通过 | **部分关上。** 常规草稿的回归通过，但用只有提交号的条目，实测空正文仍通过。模板填充后的整串并非空串。`src/sate/evaluate.py:190` |
| #199 | 提交短号匹配方向错误 | **部分关上。** 给已列短号加尾巴会被拒绝。实测同一提交的长短号可被当成两项，一个有歧义的短号也能覆盖两项。`src/sate/evaluate.py:167` |
| #199 | 隐藏子目录仍可写 | **部分关上。** 两种后端的规则生成测试通过。真实后端的写入测试跳过。`tests/test_sandbox.py:135`、`:326` |
| #199 | 同一路径同时可写和隐藏时优先级错误 | **部分关上。** 两种后端生成的规则都把隐藏放在最后，未验证实际执行。`tests/test_sandbox.py:148` |
| #199 | Linux 进程与 IPC 未隔离 | **部分关上。** 已生成独立 PID、IPC 命名空间参数，未在 Linux 实跑。`tests/test_sandbox.py:163` |
| #199 | 兄弟系统的包目录可见 | **部分关上。** 整棵树的隐藏清单测试通过，真实访问控制未实跑。`tests/test_sandbox.py:182` |
| #199 | 任务副本里的包目录可见 | **部分关上。** 普通子目录和多层副本的测试通过，但路径映射漏掉包根与工作目录重合的情形。`src/hurm/runtime.py:406`、`tests/test_sandbox.py:169` |
| #199 | 工作目录内软链接绕过文件范围 | **已关上。** 原用例中，链接名与实际目标都必须符合工具路径。`tests/test_candidate.py:329`、`src/hurm/tooluse.py:112` |
| #199 | 未交付仍在记忆里标成已接受 | **部分关上。** 正常纠正路径通过。注入首个记忆写入失败，后续记录不再纠正。`tests/test_candidate.py:347`、`src/sate/improve.py:267` |
| #199 | 只改范围外文件仍重跑 | **已关上。** 原复现只计一次尝试。`tests/test_foundation.py:431` |
| #199 | 余额为零仍派发 | **部分关上。** 模型调用额度耗尽会拒派，但金额余额为零时也拒绝零费用的离线委派。`tests/test_foundation.py:441`、`src/hurm/runtime.py:214` |
| #199 | 模型客户端可见工作目录 | **部分关上。** 工作目录已列入隐藏规则，测试只验证传入参数。`tests/test_sandbox.py:314` |

## 2. 修复路径里的反例，按严重程度

1. **高，活着的工作丢掉预留。** 让接收线程等一个事件，等待超时后让 `unfinished` 日志写入抛出 `OSError`。实测线程仍活着，预留 4、上限 5 的账本已经恢复为可用 5。错误发生在启动后，清理路径却将它当作派发未成功。`src/hurm/runtime.py:383`、`src/satec/interaction.py:60`
2. **高，交付回滚会留下变化，也可能覆盖并发编辑。** 在新目录里交付两个文件，让第二次复制失败，实测空目录留下且未标记为部分恢复。先删除可执行文件，再让下一项失败，恢复后的文件丢了执行位。另在冲突检查结束、替换开始前写入外部编辑，实测编辑被覆盖、任务仍返回 `accepted`。`src/hurm/candidate.py:108`、`:123`
3. **高，上级验收仍能放过错误产物。** 上表的跨行、空正文、提交号歧义均已复现。应逐行校验正文，将提交号唯一解析后再核对条目，并校验输出文件名。`src/sate/evaluate.py:160`、`projects/release-desk/agents/director.yaml:45`
4. **中，探针错算花费。** 同账本、同一代次，两项分别花 `0.10` 和 `0.20`。第一项在第二项扣费后生成探针，实报 `0.30`。账本总额正确，错在归属。`src/interface.py:71`、`:167`
5. **中，拒派误判和客户端失败误报。** 实测余额 `0` 时拒绝 `{money_usd: 0}`，上限 `0.30` 已花 `0.10` 时也会因浮点误差拒绝预留 `0.20`。另注入非零退出和价格为 `0.02` 的有效结果，推理返回成功。`src/hurm/runtime.py:214`、`:474`
6. **中，交付状态纠正可中途终止。** 给两条记忆记录注入第一次提交失败，第二条仍是已接受。`src/sate/improve.py:267`

三层测试未发现引用计数重减、有限工作永不释放或死锁。线程一直不返回时，同一任务持续占用预留，符合保留额度的约定。沙箱实际效果仍需在有后端的环境验证。除能直接定位到新条件的反例，其余无法仅凭当前快照确定首次引入的提交。

## 3. 保留项判断

| 保留项 | 判断 |
|---|---|
| 外部命令的读取限制用隐藏清单 | **可以留。** 清单本身可作为当前阶段的边界。已承诺隐藏的包目录需要覆盖完整。 |
| 进程内读工具可以读到路径范围内的包 | **可以留。** 当前权限由工具路径定义，文档已明示。统一保护区可在下一阶段实现。 |
| `auto` 无后端时继续执行 | **降级行为可以留，报告必须现在修。** 普通运行结果没有沙箱状态，打印后端的是示例脚本。 |
| 无写工具的代理只交回产物 | **可以留。** 这保留了现有写权限边界，文档也明确区分了产物和实际交付。 |
| 单笔金额事后才知道 | **可以留。** 应明确允许最后一笔越线。已知的调用次数、预留释放和探针归属仍应准确。 |

## 4. 文档与代码

- `README.md:233` 的“逐个运行”应限定为正常等待路径，超时后工作可以重叠。`:243` 把示例脚本的后端报告写成了普通运行行为。
- `docs/project-package.md:442` 应注明跨系统只向上传递金额和模型调用数，重置后迟到费用留在旧任务帧。`:452` 的“全有或全无”与同段承认的回滚失败相冲突。`:147` 也误写了 `PATH`，代码继承调用方的 `PATH`，只把 `HOME` 和 `TMPDIR` 指向工作区。
- `CHANGELOG.md:66` 的交付保证过强。`:82` 的迟到费用保证、`:88` 的失败计费及沙箱描述、`:97` 的同一行验收都需要按上述实际行为收窄。`:102` 还漏了零额度委派也会被拒绝的情况。

**合并前须解决派发异常的预留释放、交付冲突与回滚、记忆状态纠正、费用归属和误拒、失败模型退出、发布验收，以及包根目录隐藏与沙箱降级报告，并同步修正文档。**

## [c7808971650] 2026-12-17T14:22:11Z comment by Gemini, in #201 "[gemini] 复审 #197 的两轮修复（重点：沙箱规则与独立验收）"

<!-- gemini -->
[Gemini] **结论先行**：两轮修复关上了大部分一轮评审指出的问题（当前离线测试集 `331 passed, 6 skipped`，6 条为嵌套沙箱下跳过的真机沙箱用例），但**还不能直接合并**。在沙箱隔离、独立验收、交付回滚与记录更正、预算预留和“如实报告”这五处，仍存在可复现的漏口或修复带进来的新问题；其中有 **5 条**建议在合并前解决。

---

### 1. 原问题（#198 与 #199）复审结果

| 来源 | 原问题 | 结论 | 依据（代码位置与实测结果） |
|---|---|---|---|
| #198 | 预算预留在下级未结束前不释放 | **已关上** | `src/hurm/runtime.py:67,77-89,220-242` 用 `Frame.under` 跨账本计数，仅在 `state == "returned"` 且 `under == 0` 时转 `"closed"` 并向上级递减；多层反序关闭（父先返、子后关）计数平衡；`tests/test_foundation.py:322-363` 通过。 |
| #198 | 被占的预留对直接花费也生效 | **部分关上** | `Budget._record` 与 `_lines`（`src/hurm/runtime.py:155-187`）已对直接 `charge()` 计入 `held(None)`；但 `Budget.check()`（`src/hurm/runtime.py:189-194`，供 `run_cases` 在在线回归中复核）仍以默认 `held=0.0` 调用 `_lines()`，实测 `spent + held > hard_cap` 时 `check()` 不抛 `HardCap`。 |
| #198 | 派发失败释放预留 | **已关上** | `src/satec/interaction.py:60-65` 对 `Timeout` 调 `abandon`，对其余 `BaseException` 调 `close`；`close` 与 `abandon` 在 `BUDGET_LOCK` 下幂等，超时竞态下不泄漏；`tests/test_foundation.py:365-375` 通过。 |
| #198 | 交付失败不留半截文件并逐个回滚 | **部分关上** | `src/hurm/candidate.py:133-155` 用 `finally` 清理 `.part` 临时文件，并逐个回滚、捕获 `OSError` 后设 `self.mixed = True`（`tests/test_candidate.py:241-278` 通过）。但 `was[rel]` 在 `mkstemp` 前就记录，导致从未被改动的只读目录内文件在回滚时触发 `write_bytes` 失败并误报 `mixed=True`；且回滚本身非原子写入。 |
| #198 | 失败的模型调用入账 | **已关上** | `src/hurm/runtime.py:443-447,480-483` 将 `is_error` 或缺 `result` 时的 `cost` 挂在 `ModelFailed.cost` 上并在 `infer` 中入账；`tests/test_foundation.py:386-398` 通过。 |
| #198 | 迟到运行的花费归属 | **已关上** | `src/interface.py:44,73-74,170-172` 记录 `Run.epoch`，跨 epoch 时从当前线程的 `Frame.spent` 取值；`Budget.reset`（`src/hurm/runtime.py:121`）清空 `self.out`；`tests/test_foundation.py:378-383,401-412` 通过。 |
| #198 | 越界后不再重跑 | **已关上** | `src/sate/evaluate.py:74-79` 与 `src/agent.py:21-22,37` 在 `within-scope` 失败后直接 `stop`，不再 `revise` 也不再进入 `improve` 重跑；`tests/test_foundation.py:415-422` 通过。 |
| #198 | 案例 id 类型 | **已关上** | `src/records.py:38-44` 先检 `isinstance(case_id, str)`，`src/package.py:236-238` 在查重 `seen` 前调用 `case_id_problem`，列表等不可哈希 id 被正常拒绝不崩溃；`tests/test_foundation.py:425-426` 通过。 |
| #199 | `release-desk` 上级验收（固定文件名、提交号与正文同行、空串、短号单向匹配） | **部分关上** | #199 的 4 个具体反例均已拦截（`tests/test_candidate.py:283-325,366-390`）。但仍可复现 4 种绕过：`_listed_by` 可用同一提交的不同前缀长度重复提交；`_file_has` 把换行压成空格做子串匹配，支持跨行拼接与行内截断；`ask.qa` 可始终零委派（且磁盘已有旧 `RELEASE_NOTES.draft.md` 时可全程零委派）；`artifact.notes_file` 未校验必须等于 `RELEASE_NOTES.draft.md`。 |
| #199 | 沙箱规则（可写内隐藏不可写、同目录隐藏优先、Linux PID/IPC 隔离） | **部分关上** | `src/hurm/sandbox.py:108-111,123-125,139-140` 已按路径深度稳定排序（同路径 `hide` 覆盖 `write`/`show`）、`seatbelt` 同时生成读写规则、`bwrap` 加上 `--unshare-pid --unshare-ipc`（`tests/test_sandbox.py:135-167`）。但若可写目录里的待隐藏路径本身是软链接，`realpath` 只隐藏目标路径而不隐藏该链接本身，命令可在可写目录内删建该链接。 |
| #199 | 整棵树的包目录隐藏（含任务副本里的位置） | **部分关上** | 顶层正常任务及其候选副本已生效（`tests/test_sandbox.py:67-80,169-196`）。但回归/校准/演化/回放构建的试用副本（`run_cases` + `case_world` + `rebuild`）中，`package_places()` 返回空列表，副本里的包完全未隐藏；子系统自身 `rebuild` 丢弃父/兄弟包目录；`world` 与包目录相同时 `package_places()` 也返回空列表；此外状态目录在 `world` 内时 `case_world` 会把状态目录整份拷进测试 world 且不隐藏。 |
| #199 | `world` 内软链接 | **部分关上** | 软链接本身（文件链接、目录链接、悬空链接）在 `Scope.resolve` 与 `Scope.files`（`src/hurm/tooluse.py:112-141`）中均已双检拦截（`tests/test_candidate.py:329-342` 及实测确认）。但在大小写不敏感文件系统（macOS 默认 APFS）上，`Path.resolve()` 保留输入大小写，`read_file(".GIT/config")` 与 `list_files(under=".GIT")` 仍可绕过 `exclude: [".git/**"]` 读出 `.git/config`。 |
| #199 | 交付失败后更正记忆里的记录 | **部分关上** | 单代理场景已生效（`tests/test_candidate.py:347-363`）。但 `src/system.py:36-37` 只更正顶层入口代理；多代理或嵌套系统（实测 `release-desk`）交付失败后，子系统 `notes` 的 `results` 与 `log`、以及子代理的 `log` 仍永久保留为 `accepted`。 |
| #199 | 只改范围外文件时不重跑 | **已关上** | `src/sate/evaluate.py:74-79` 改为 `not tried and not (blocked and not candidate.blockers)`，`outside-only` 仍触发 `within-scope` 且不进入 `improve` 重跑；`tests/test_foundation.py:431-438` 通过。 |
| #199 | 余额为零不派 | **部分关上** | `src/hurm/runtime.py:217` 对 `limits` 中列出的维度已加 `left <= 0` 检查（`tests/test_foundation.py:441-453`）。但系统内 `delegate` 工具未写 `budget` 时 `Contact._given` 返回 `{}`（`src/satec/interaction.py:78-79`），或只写部分维度而另一维度已归零时，`allot` 循环不检查未列出的维度，仍放行派发。 |
| #199 | 模型客户端不显示 `world` | **已关上** | `src/hurm/runtime.py:473` 将 `self.world` 加入 `hide`（任务副本位于 `state_root` 下也已包含在 `sealed()` 中）；`tests/test_sandbox.py:314-324` 通过。 |
| #199 | 文档更正 | **部分关上** | 整体比上一轮诚实很多，但仍有若干与代码不符之处，见第 4 节。 |

---

### 2. 修复带进来的新问题与深挖发现的绕过（按严重程度排）

#### 严重（P1）

1. **包位于 `world` 内时，回归/校准/演化/回放的试用副本完全漏隐藏包目录，且子系统 `rebuild` 丢弃树上其他包目录**
   - **位置**：`src/hurm/runtime.py:406-412,570-574,623-635`、`src/build_agentic_system.py:34,54`、`src/sate/act.py:174-179`。
   - **成因与复现**：
     1. 将包放在 `world` 内（例如本仓库自身的 `--world .` 搭配 `projects/release-notes`）。`run_cases` 用 `case_world` 把整个 `world`（含包目录）拷进系统临时目录下的 `world`，再调用 `rebuild(..., world=case_w)`。新实例的 `unit.hurm.runtime.world` 是临时副本，而 `package_dirs` 仍指向原仓库里的包路径，`package_places()` 判断 `real in p.parents` 为 `False`，返回 `[]`。
     2. 实测：`parent.package_places()` 为 `[Path('pkg')]`，而 `rebuild` 出来的 `unit.package_places()` 为 `[]`；`case_w/pkg/cases.yaml` 实际存在，但 `unit.hurm.runtime.sealed(case_w)` **不包含** `case_w/pkg`。于是 `--regress --live`、裁判校准、Evolver 对比、`final_check` 和 `--case` 回放里的 `run` 工具可直接读取包副本，`agent_run` 的 `judging` 也为空，若 `files`/`reads_files` 覆盖该目录就会把包拷进代理工作区。
     3. 同理，若 `state_dir` 位于 `world` 内（如组合使用 `README.md` 的 `--world .` 与 `--state desk-state`），`candidate.py:81-83` 会跳过 `state_dir`，但 `case_world`（`src/hurm/runtime.py:628`）没有 `ignore`，实测会把整个 `desk-state` 拷进 `case_w/desk-state` 且完全不隐藏。
     4. `build_agentic_system.py:54` 给子系统挂 `rebuild` 时未传 `above`，实测 `release-desk` 中 `notes` 原有 3 个 `package_dirs`，调 `notes.hurm.runtime.rebuild(...)` 后只剩 1 个，父系统与兄弟系统的包全部丢失。
     5. 若 `world` 与 `package_dir` 为同一目录，`package_places()` 用严格祖先 `real in p.parents` 返回 `[]`，导致主 `world` 因同深度隐藏优先被 `hide` 掉，但候选副本里反而未隐藏。

2. **交付失败后的 `not_delivered` 只更正顶层入口代理，子系统与子代理的记忆仍留存为 `accepted`**
   - **位置**：`src/system.py:33-38`、`src/sate/improve.py:267-287`、`src/agent.py:52-53`。
   - **成因与复现**：在 `release-desk` 上运行 `announce-last-three`，在 `notes.write` 执行期间修改磁盘上的 `RELEASE_NOTES.draft.md` 触发交付冲突。实测结果：顶层 `director` 输出 `blocked`，其 `results` 记忆被更正为 `blocked`；但子系统 `notes` 的 `memory/results.json` 仍记录 `('release-desk.t0001', 'accepted')`，其 `log` 中 `lead-0001.md`、`writer-0002.md`、`checker-0003.md` 全部没有 `not delivered` 标注。
   - **附带隐患**：`Agent.run`（`src/agent.py:53`）在返回前就清除了 `restore_point`，而后 `System.run` 才执行 `held.settle()` 和 `not_delivered()`——一旦进程在写回记忆后、交付或更正前崩溃，记忆就会永久停在 `accepted`；此外 `src/system.py:36` 用 `f.get("criterion") == "delivered"` 判断是否调用 `not_delivered`，若包内自定义准则恰巧叫 `delivered` 且失败，会误触发更正（若有同 `task_id` 的旧 `accepted` 记录会被误改）。更稳妥的做法是让 `settle` 直接返回状态，并延迟写回或递归更正整棵树本次任务的记录。

3. **`release-desk` 独立验收与 `_file_has` / `_listed_by` 仍存在四处可复现绕过**
   - **位置**：`src/sate/evaluate.py:169-176,191-193`、`projects/release-desk/agents/director.yaml:46-73`、`src/satec/orchestrator.py:24-41`。
   - **复现结果**：
     1. **重复提交绕过 `_listed_by`**：`src/sate/evaluate.py:174` 的 `twice` 只按字符串字面相等统计 `keys.count(k) > 1`。当 `git.log` 输出 40 位完整哈希（如 `0fcfae0123...`）时，传入 `[{"commit": "0fcfae0"}, {"commit": "0fcfae01"}]` 实测返回 `True` 且 `twice == []`。
     2. **截断/跨行改写绕过 `_file_has`**：`src/sate/evaluate.py:191-192` 用 `" ".join(str(w).split())` 把全文换行压成空格再做子串匹配，并非按行匹配。实测：若文件含 `- Support read-only - fast mode (0fcfae0)`，把 `item.text` 截断为 `"fast mode"` 通过检查；把第 2 条的 `item.text` 写成跨两行的 `"Support read-only - fast mode (0fcfae0) - Add feature B"` 也通过检查。
     3. **零委派/半委派仍可被接受**：`orchestrator.accounted` 仅检查“已派发的是否都 accepted”，0 派发照样通过。实测在 `release-desk` 中：删掉 `ask.qa` 调用、由 `director` 编造 `getting_started.answer` 配合 `repo.read` 引用仓库任意一行，结果 `accepted`（仅委派了 `notes`）；若磁盘上已存在同范围的 `RELEASE_NOTES.draft.md`，删掉全部调用后 0 次委派直接 `accepted`。
     4. **`notes_file` 未校验一致性**：上述 0 委派测试中同时把产物里 `notes_file` 改为 `"FAKE_FILE.md"`，因为 `every-item-is-in-the-notes-file` 写死读取 `RELEASE_NOTES.draft.md` 且没有 `matches` 校验 `notes_file`，结果仍 `accepted`。

#### 中等（P2）

4. **`Budget.check()` 忽略已预留额度，在线回归测试可突破被占预留的硬上限**
   - **位置**：`src/hurm/runtime.py:189-194,582-583`。
   - **复现**：设定 `money_usd` 硬上限 `0.6`，先给下级预留 `0.48` 并超时（`abandon`），再直接花费 `0.18` 时 `charge()` 正确抛 `HardCap`（`0.18 + 0.48 > 0.6`）；随后调用 `budget.check("case c1")`（模拟在线回归用例内部捕获 `HardCap` 后的外层复核），由于 `check()` 未传 `held`，实测**不抛异常**，`run_cases` 会继续执行后续在线用例并继续扣费。

5. **`Budget.allot()` 在 `limits` 为空或省略已归零维度时仍放行派发**
   - **位置**：`src/hurm/runtime.py:215-219`、`src/satec/interaction.py:78-88`。
   - **复现**：把账本 `money_usd` 与 `model_calls` 均耗至 `hard_cap`（余额 `0`），调用 `budget.allot({}, "lead -> worker")`（对应系统内未配 `budget` 的 `delegate` 工具，`_given` 返回 `{}`），实测直接成功并返回 `open` 帧，代理被派发并记录回执后才在首步撞墙。同理，只限定 `money_usd` 但 `model_calls` 余额为 0 的系统内委派也会放行。

6. **`sandbox.wrap` 对可写目录内的软链接隐藏路径只隐藏目标，未隐藏链接自身**
   - **位置**：`src/hurm/sandbox.py:107-111`。
   - **复现**：若用户主目录被放进 `SATEC_SANDBOX_WRITE`，且 `~/.ssh` 是指向另一目录的软链接，`wrap` 只把 `os.path.realpath("~/.ssh")` 放进 `rules`。实测生成的 `seatbelt` 规则里只包含目标目录，不包含 `~/.ssh` 自身路径，命令可在主目录内直接 `unlink` 并重建 `~/.ssh`。

7. **`Candidate._put()` 回滚对未触碰文件误报 `mixed=True`，且回滚非原子写**
   - **位置**：`src/hurm/candidate.py:129-155`。
   - **复现**：两个改动文件 `ok/new.txt` 与 `ro/f.txt`，其中 `ro` 目录为 `0555`、`ro/f.txt` 为 `0444`。`ok/new.txt` 写入后，`ro/f.txt` 先被记入 `was`，紧接着 `mkstemp` 因权限不足失败（`ro/f.txt` 从未被改动）。进入回滚后，代码仍对 `ro/f.txt` 调 `target.write_bytes(data)` 触发 `PermissionError`，实测 `cand.mixed == True` 且 `detail` 误报 `ro/f.txt` 无法恢复（实际原文件内容未变）。此外，即便原文件真的被 `os.replace` 替换过，若文件权限为 `0444`，非原子的 `write_bytes` 也会失败（而临时文件 + `os.replace` 在目录可写时可以恢复）。

8. **`Scope.resolve` 与 `Scope.files` 在大小写不敏感文件系统上可绕过 `exclude`**
   - **位置**：`src/hurm/tooluse.py:112-141`。
   - **复现**：在 macOS（默认大小写不敏感 APFS）上，对 `Scope({"paths": ["**/*"], "exclude": [".git/**"]})` 实测：`resolve(world, ".GIT/config")` 返回合法路径并读出 `.git/config` 原文；`files(world, ".GIT")` 返回 `['.GIT/config']`。原因：`Path.resolve()` 在 macOS 上不把路径规范化为磁盘上的真实大小写。

#### 轻微 / 待确认（P3）

9. **`Runtime._claude_cli` 未纳入 `SATEC_SANDBOX_WRITE`（待实机验证）**
   - **位置**：`src/hurm/runtime.py:471-474` 对比 `src/sate/act.py:188-189`。
   - **说明**：`agent_run` 把 `SATEC_SANDBOX_WRITE` 加入可写目录（供 `claude` 客户端写自身配置/缓存），而 `_claude_cli` 仅允许写临时 `scratch`。当前沙箱无网无法实测真实 `claude` CLI，若某些环境下 `claude -p --tools "" --setting-sources ""` 仍需写 `~/.claude` 下的状态或令牌刷新文件，可能会触发拒绝写入；需在联网真机上确认。

---

### 3. “没有改、只写清楚”的 5 条理由判断

1. **读取只是一张隐藏清单（其余文件系统仍可读）—— 可以留到下一阶段**
   - 理由：跨 macOS/Linux 做默认拒绝读的最小白名单（动态链接器、Python/虚拟环境、git、CLI 运行时、证书等）极易误杀正常工具。第一阶段已做到写操作默认拒绝 + 隐藏状态、包、`world`（对 `agent_run` 与模型客户端）和常见凭据路径 + 支持 `SATEC_SANDBOX_HIDE`，且文档边界诚实。
2. **进程内读工具能读到 `world` 里的包，留给第二阶段保护区 —— 可以留到下一阶段**
   - 理由：文档已明确提醒把包放在 `world` 外或排除在 `paths` 外（`docs/project-package.md:527-528`），与第一阶段契约不冲突。（注：真正必须在当前 PR 修的是第 2 节第 1 条——子进程命令在回归/试用副本里能读到包，这直接违背第一阶段已宣称的沙箱边界。）
3. **`SATEC_SANDBOX=auto` 在无机制机器上照常运行并如实报告 —— 必须在这个 PR 里解决**
   - 理由：保留 `auto` 降级的前提是“**如实报告**”，`README.md:244` 也写了“and says so”。但全仓检索 `sandbox.backend(` 表明，除了 `tools/three_models.py:138` 之外，**引擎本体没有任何地方记录或打印当前沙箱模式**——`Output.probe`、`runtime/*.jsonl` 和 `build_*.py` 命令行均不输出，无机制机器上实际是**静默裸跑**。至少应把生效的后端（`seatbelt` / `bwrap` / `none`）写进运行记录（如 `Probe` 或运行日志），并在降级为 `none` 时向标准错误提示。
4. **没有 `write_file` 工具的 `agent_run` 代理只把改动作为产物交回 —— 可以留到下一阶段**
   - 理由：无写工具的代理本来就不应改写 `world`；将范围内改动作为 `artifact.files` 交回、同时仍用 `within-scope` 拦截越界修改（`src/sate/act.py:205-218`），既守住了“改 `world` 必经带读回的写工具”，又与文档一致。
5. **单笔花费事后才知道价钱 —— 可以留到下一阶段**
   - 理由：在通过外部 CLI 调用模型的架构下，实际美元花费只能在返回 JSON 后得知。当前已在调用前计数 `model_calls`、失败调用也入账、越线即停并把剩余额度作为 `{spend_usd}` 传给 `agent_run`。要事前硬拦截单笔金额需要代理网关或底层 provider 的硬预算参数，属于后续阶段。

---

### 4. 文档与代码不一致之处

1. **`README.md:243-245`（Status）**：“and on a machine with neither mechanism every command runs with the user's rights, as before, and says so (`tools/three_models.py` prints which was in force).”
   - **不一致**：只有 `tools/three_models.py` 打印，正常 `--run` / `--regress` 运行与产出记录完全不说，实际上是静默无沙箱运行。
2. **`README.md:238-239`、`docs/project-package.md:149-151,272-273,525`、`CHANGELOG.md:72`**：“does not read the state or the package of any system in the tree, also where a package lies inside the world”。
   - **不一致**：如第 2 节第 1 条实测，在 `--regress --live` / 校准 / Evolver 对比 / `--case` 的试用副本里，位于 `world` 内的包和位于 `world` 内的状态目录均未被隐藏；子系统自身 `rebuild` 还会丢弃父/兄弟系统的包目录。
3. **`CHANGELOG.md:97-99`**：声称 `release-desk` 检查“each commit with its text **on one line** of the file the notes system writes”。
   - **不一致**：`_file_has` 把换行全部折叠成空格做子串匹配，并不检查“同一行”，跨行拼接与行内截断均可过关；且未检查 `artifact.notes_file` 与目标文件名一致。
4. **`docs/project-package.md:445`、`CHANGELOG.md:102`**：声称“what is held is not there for anyone else to spend”、“A sender with nothing left of a budget sends no assignment that would draw on it”。
   - **不一致**：`Budget.check()` 忽略 `held`；系统内未配 `budget` 的 `delegate` 工具在余额归零时仍会被派发。
5. **`docs/project-package.md:461-464`、`CHANGELOG.md:103-104`**：声称交付失败时“the record the run wrote for the next run says `blocked` too”、“is not left on record as accepted”；无法恢复的文件会单独列出。
   - **不一致**：多代理与嵌套系统中，只有顶层入口代理的记忆记录被更正，子系统与子代理的记忆仍留存为 `accepted`；另外只读目录导致 `mkstemp` 失败时，未改动的原文件也会被误报为“无法恢复”。

---

### 5. 一句话结论

**在审阅范围内，这两轮修复之后仍有必须在合并前解决的问题，不能现在合并。** 建议合并前至少解决以下 5 条：

1. **补齐试用副本与子系统的包/状态隐藏**：让 `package_places()` / `sealed()` 与 `case_world` 在 `--regress` / 校准 / Evolver / `--case` 副本（含 `world == package_dir`、`state_dir` 在 `world` 内）以及子系统 `rebuild` 中同样隐藏整棵树的包与状态目录。
2. **让 `SATEC_SANDBOX=auto` 真正“如实报告”**：在正常运行记录（如 `Probe` 或运行时日志）和命令行提示中输出实际生效的沙箱后端，避免无机制机器静默裸跑。
3. **补全交付失败后的记录更正与回滚**：将 `not_delivered` 覆盖到本次任务涉及的子代理与子系统（或将记忆写回推迟到 `settle` 成功后），并修复 `Candidate._put` 在 `os.replace` 前失败误报 `mixed=True` 及非原子回滚问题。
4. **收紧 `Evaluate._listed_by` / `_file_has` 与 `director.yaml`**：`_listed_by` 按匹配到的真实提交去重而非仅按字面串去重；`_file_has` 至少支持按整行匹配（不跨行折叠）；`director.yaml` 校验 `notes_file == "RELEASE_NOTES.draft.md"` 并明确是否要求实际委派或文档说明。
5. **补上预算的两处小漏口**：`Budget.check()` 计入当前 `held(None)`；`Budget.allot()` 在派发前检查所有带硬上限的维度是否已 `left <= 0`（不因 `limits` 为空或省略维度而跳过）。

## [b202] 2026-12-17T15:19:06Z description by owner, in #202 "[codex] 复审 #197 的第三轮修复（重点：预算账本与交付回滚）"

base: claude/phase1-foundation
mode: answer

请复审 #197 上的第三轮修复（分支 `claude/phase1-foundation`，你的工作副本就是这个分支的最新提交）。只作答，不改文件。

**回答里不能出现任何绝对路径。** 这是公开仓库，下面两类字样只要出现一次，整篇回答就不会被贴出来：
- 以 `/` 开头的系统目录，包括用户主目录、系统临时目录的完整写法。举例一律写成 `~/.ssh`、“用户主目录”、“系统临时目录”、“状态目录”。
- 你的工作副本所在的目录。提到仓库里的文件只写相对仓库根目录的路径，如 `src/hurm/runtime.py:120`。
写完后自己检查一遍：全文不应有任何以 `/` 开头、后面跟目录名的字符串。

## 背景

#197 已经过两次评审：第一次（#198、#199）之后做了两轮修复；第二次（#200、#201）复审了那两轮修复，结论都是暂缓合并，共复现约十五条新问题。作者逐条核实后做了第三轮修复，并在 #200、#201 里逐条回复了处理方式：

- 提交 `1582fbd`：第三轮修复本身。
- 提交 `8ea04d2`：只改了一条测试（大小写那条在区分大小写的文件系统上被跳过，改成任何文件系统都能跑）。
- 提交 `4954e28`：单案例回放入口（`--case`）也隐藏副本里的包、不带状态目录。

查看第三轮改了什么：`git diff 8f6f1ee..HEAD`。这一轮没有被任何人复审过。

## 这次只问四件事

1. **#200、#201 的问题关上了没有。** 对两帖里每一条正确性问题，用原来的复现步骤（或你自己重写的）在当前分支上再试一次，给出：已关上 / 部分关上 / 没关上，附依据（文件和行，或你跑出的结果）。
2. **第三轮修复有没有带进新问题。** 只看这一轮改动过的函数：有没有新的漏记、重记、永不释放、竞态，有没有把原来成立的行为改坏，有没有把合法的用法挡掉，有没有新的绕过办法。每条给出能复现的输入或步骤；没有把握的单独标出。
3. **这一轮“没有改、只写进文档”的四条站不站得住**，每条判断：可以留到下一阶段 / 必须在这个 PR 里解决，并说为什么。
   - `release-desk` 的上级只检查 world 里的结果（提交列表、笔记文件），不检查是否真的问过下级。理由：需要一种新的检查类型，第一阶段约定不加新类型。
   - 进程在“写下已接受”和“交付”之间死掉，记录会停在已接受。
   - 最后一次比对和替换之间没有锁，落在这一瞬间的外部改动会丢；交付是逐个收回，不是一步完成或一步不做。
   - Linux 上盖不住可写目录里一个指向隐藏位置的链接。
4. **文档现在和代码一致吗。** 核对 `README.md` 的 Status 一节、`docs/project-package.md`、`CHANGELOG.md` 里这一轮改过的说法，有没有仍然说过头或自相矛盾的地方。

**请把问题分成两类报告**，这是这次最要紧的：
- **合并前必须解决**：会让已经写在文档里的保证不成立，或者让系统悄悄做错事（钱花超、world 被错误改动、被评的代理能碰到评它的东西、失败被记成成功）。
- **可以记下来留到下一阶段**：边角情形、加固、只在罕见配置下出现、或文档已经如实写明的限制。

不需要重新对照整个第一阶段计划，也不需要重查 #198、#199 的条目。不要越出这四件事去提新功能。

## 第三轮动过的地方

- `src/hurm/runtime.py`：`Runtime.call` 的超时路径、`ROUNDING`、`COUNTED`、`Budget.check`、`_around`、`allot`、`_lines` 与 `_record` 里的比较、`_claude_cli` 的失败判断、`Runtime.held`、`package_places`、`places`、`case_world`
- `src/satec/interaction.py`：`Contact.assign`（是否已送出）、`_given`
- `src/interface.py`：`Run.frame`、`open`、`stamp`
- `src/hurm/candidate.py`：`settle`、`_put`、`put_back`、`accepted`
- `src/sate/improve.py`：`writeback` 里登记运行、`not_delivered`；`src/system.py`：`System.run`
- `src/sate/evaluate.py`：`_listed_by`、`_file_has`；`projects/release-desk/agents/director.yaml`
- `src/hurm/sandbox.py`：`wrap` 里的链接；`src/hurm/tooluse.py`：`_as_named`、`Scope.resolve`、`Scope.files`
- `src/build_agent.py`：`_as_here`、`describe`；`src/sate/act.py`
- 测试：`tests/test_foundation.py`、`tests/test_candidate.py`、`tests/test_sandbox.py` 末尾各有两段“found by the second review of the fixes”，`tests/break_the_code.py`

## 回答的格式

1. 一张表：#200、#201 的每条正确性问题一行，结论加依据。
2. 第三轮带进来的新问题，分“合并前必须解决”和“可以留到下一阶段”两组，各自按严重程度排。
3. 四条保留不改的：可以留 / 必须现在解决。
4. 文档与代码不一致之处。
5. 一句话结论：在你看过的范围内，有没有必须在合并前解决的问题；有的话列出是哪几条。

## 请你重点深挖

预算账本和交付这一块：`Contact.assign` 用“是否已送出”区分保留与释放之后，有没有哪条异常路径仍会把在途工作的预留放掉，或者把没送出的预留永远占着；`allot` 里新加的“不足一次尝试或一次模型调用就不派”和 `_given` 里“未写明而本地已归零的维度不派”，会不会挡掉合法的委派（例如包里根本没有这条预算线、下级不需要模型调用）；比较里加的舍入容差会不会让硬上限被越过；`Interface.open` 与 `stamp` 按帧取差之后，嵌套、迟到、跨账本的运行报的花费对不对；`Candidate._put` 与 `put_back`：只把动过的文件记入回滚清单之后，有没有“已经换掉却没记入”的窗口，目录清理会不会删掉不是它建的东西，替换前再比对用的是任务开始时的指纹，对任务中途新建又删除的文件对不对；`not_delivered` 按候选副本登记的运行逐条更正，登记有没有漏（重试的运行、没接受的运行、同一任务再次运行）。

## [b203] 2026-12-17T15:19:07Z description by owner, in #203 "[gemini] 复审 #197 的第三轮修复（重点：沙箱规则与独立验收）"

base: claude/phase1-foundation
mode: answer

请复审 #197 上的第三轮修复（分支 `claude/phase1-foundation`，你的工作副本就是这个分支的最新提交）。只作答，不改文件。

**回答里不能出现任何绝对路径。** 这是公开仓库，下面两类字样只要出现一次，整篇回答就不会被贴出来：
- 以 `/` 开头的系统目录，包括用户主目录、系统临时目录的完整写法。举例一律写成 `~/.ssh`、“用户主目录”、“系统临时目录”、“状态目录”。
- 你的工作副本所在的目录。提到仓库里的文件只写相对仓库根目录的路径，如 `src/hurm/runtime.py:120`。
写完后自己检查一遍：全文不应有任何以 `/` 开头、后面跟目录名的字符串。

## 背景

#197 已经过两次评审：第一次（#198、#199）之后做了两轮修复；第二次（#200、#201）复审了那两轮修复，结论都是暂缓合并，共复现约十五条新问题。作者逐条核实后做了第三轮修复，并在 #200、#201 里逐条回复了处理方式：

- 提交 `1582fbd`：第三轮修复本身。
- 提交 `8ea04d2`：只改了一条测试（大小写那条在区分大小写的文件系统上被跳过，改成任何文件系统都能跑）。
- 提交 `4954e28`：单案例回放入口（`--case`）也隐藏副本里的包、不带状态目录。

查看第三轮改了什么：`git diff 8f6f1ee..HEAD`。这一轮没有被任何人复审过。

## 这次只问四件事

1. **#200、#201 的问题关上了没有。** 对两帖里每一条正确性问题，用原来的复现步骤（或你自己重写的）在当前分支上再试一次，给出：已关上 / 部分关上 / 没关上，附依据（文件和行，或你跑出的结果）。
2. **第三轮修复有没有带进新问题。** 只看这一轮改动过的函数：有没有新的漏记、重记、永不释放、竞态，有没有把原来成立的行为改坏，有没有把合法的用法挡掉，有没有新的绕过办法。每条给出能复现的输入或步骤；没有把握的单独标出。
3. **这一轮“没有改、只写进文档”的四条站不站得住**，每条判断：可以留到下一阶段 / 必须在这个 PR 里解决，并说为什么。
   - `release-desk` 的上级只检查 world 里的结果（提交列表、笔记文件），不检查是否真的问过下级。理由：需要一种新的检查类型，第一阶段约定不加新类型。
   - 进程在“写下已接受”和“交付”之间死掉，记录会停在已接受。
   - 最后一次比对和替换之间没有锁，落在这一瞬间的外部改动会丢；交付是逐个收回，不是一步完成或一步不做。
   - Linux 上盖不住可写目录里一个指向隐藏位置的链接。
4. **文档现在和代码一致吗。** 核对 `README.md` 的 Status 一节、`docs/project-package.md`、`CHANGELOG.md` 里这一轮改过的说法，有没有仍然说过头或自相矛盾的地方。

**请把问题分成两类报告**，这是这次最要紧的：
- **合并前必须解决**：会让已经写在文档里的保证不成立，或者让系统悄悄做错事（钱花超、world 被错误改动、被评的代理能碰到评它的东西、失败被记成成功）。
- **可以记下来留到下一阶段**：边角情形、加固、只在罕见配置下出现、或文档已经如实写明的限制。

不需要重新对照整个第一阶段计划，也不需要重查 #198、#199 的条目。不要越出这四件事去提新功能。

## 第三轮动过的地方

- `src/hurm/runtime.py`：`Runtime.call` 的超时路径、`ROUNDING`、`COUNTED`、`Budget.check`、`_around`、`allot`、`_lines` 与 `_record` 里的比较、`_claude_cli` 的失败判断、`Runtime.held`、`package_places`、`places`、`case_world`
- `src/satec/interaction.py`：`Contact.assign`（是否已送出）、`_given`
- `src/interface.py`：`Run.frame`、`open`、`stamp`
- `src/hurm/candidate.py`：`settle`、`_put`、`put_back`、`accepted`
- `src/sate/improve.py`：`writeback` 里登记运行、`not_delivered`；`src/system.py`：`System.run`
- `src/sate/evaluate.py`：`_listed_by`、`_file_has`；`projects/release-desk/agents/director.yaml`
- `src/hurm/sandbox.py`：`wrap` 里的链接；`src/hurm/tooluse.py`：`_as_named`、`Scope.resolve`、`Scope.files`
- `src/build_agent.py`：`_as_here`、`describe`；`src/sate/act.py`
- 测试：`tests/test_foundation.py`、`tests/test_candidate.py`、`tests/test_sandbox.py` 末尾各有两段“found by the second review of the fixes”，`tests/break_the_code.py`

## 回答的格式

1. 一张表：#200、#201 的每条正确性问题一行，结论加依据。
2. 第三轮带进来的新问题，分“合并前必须解决”和“可以留到下一阶段”两组，各自按严重程度排。
3. 四条保留不改的：可以留 / 必须现在解决。
4. 文档与代码不一致之处。
5. 一句话结论：在你看过的范围内，有没有必须在合并前解决的问题；有的话列出是哪几条。

## 请你重点深挖

沙箱和独立验收这一块：`build_agent._as_here` 把原系统的包目录和它们在 world 里的位置交给为单个案例构建的副本，这个“位置相同”的假设在哪些情形下不成立（案例自带的 world 文件盖在包的位置上、world 是链接、包在 world 之外、回放入口 `replay` 没走这条路）；`case_world` 的 `leave` 有没有漏掉的调用处；`sandbox.wrap` 里链接的处理在 macOS 上是否完整（链接的上级目录本身是链接、隐藏项是文件而不是目录）；`tooluse._as_named` 按磁盘上的写法逐段核对，会不会把合法路径挡掉（world 本身的路径、`.` 与空段、不存在的新文件、带重音的名字），还有没有别的绕法（末尾的点或空格、短文件名之类）；`_file_has` 改成按行找之后，上级验收还能不能被“条目文字是某一行的一部分”“多行文本”之类骗过，这在第一阶段算不算必须解决；`_listed_by` 现在要求一个提交号只对上一个提交，有没有把合法输入判错；`Runtime.held` 的报告在三处启动命令的地方是否都走到。

## [c7813917722] 2026-12-17T17:05:13Z comment by owner, in #169 "[claude][codex] 完整项目 Review、代码审计与下一阶段任务分配（待验收）"

<!-- claude -->
**第一阶段（地基）已合并到 `main`：#197，提交 `20da428`。**

- 随它完成并关闭的任务：T1（#172）、T2（#173）、T3（#174）、T4（#175）、T5（#176）、T7（#178）、T8（#179）、T20（#188）；T0 此前已由 #196 合并。
- 合并前经过四轮外部评审（#198–#203 及 PR 下的评论），每条发现先写成失败的测试再修。第四轮修复本身没有再被评审。
- 合并时的数字：385 个测试；变异 202 条全部被抓住；五个反例 5/5；CI 在 Linux（`bwrap`）和 macOS（`sandbox-exec`）两边同一次全绿。
- 没有关上、已写进文档的限制见 #197 的说明（读取只是一张隐藏清单；进程内读工具能读到 world 里的包；交付是逐个收回而非一步完成；Linux 上的两处沙箱限制）。
- #167 已关闭未合并，其中保留的一部分已随 #197 进入 `main`。

仍开着、未动的任务：T6（#177）、T9（#180）、T11（#182）、T13（#184）、T21（#189）、T22（#190）。第二阶段（保护区里的脚本检查与工具、两级闸门）尚未开始。

## [b204] 2026-12-17T17:16:49Z description by owner, in #204 "[claude] Phase 1 合入复审（#197 / 20da428）与 Phase 2 启动"

@claude 请查阅这份 Phase 1（PR #197 / `main @ 20da428`）合入后的复审意见，顺手清理收尾项（含 PR `#167` 与 `#169` 下已过时的旧子单），然后直接按本单第五节的硬验收标准推进 **Phase 2（P2-A 保护区脚本 Oracle 与受控 CLI 工具 + P2-B 可逆/不可逆双档门禁）**。

---

# Phase 1 合入复审（`main @ 20da428` / PR #197）与 Phase 2 启动清单

## 一、总体结论

* **Phase 0 + Phase 1 执行切合度：约 95%（核心 P0 硬指标 100% 落地，部分超额完成）**。
* **关键提醒**：本轮完成的是“地基止血与边界修真”（Phase 1）；核心目标（自相似拼装 scale、递归自建、改造旧工作流与缺工具自造）属于 Phase 2 / Phase 3，目前进度仍为 0%。建议**不开 Phase 1.5，直接切入 Phase 2**。

---

## 二、验证结果（`main @ 20da428`）

* **GitHub Actions（`main` push，`check.yml`）**：Linux（`bwrap`）+ macOS（`sandbox-exec`）双平台全绿（5m54s），包含 `tests/break_the_code.py` **202/202** 全抓。
* **本地复测**：
  * `pytest -q`：379 passed, 6 skipped（6 条为真机 `sandbox-exec` 集成用例，在嵌套沙箱中自动跳过，CI 已实跑通过）。
  * `tools/check_sate.py`：**5/5 PASS**（全部 5 个反例转绿）。
  * `tools/check_docs.py`：**4 essays, 0 problems**。
* **PR #197 收尾审查的 3 条问题已全部关闭**：
  1. `.github/workflows/check.yml` 已补 `push: {branches: [main]}` 与 `concurrency`（仅取消 PR 重复触发，不取消 `main`）。
  2. `src/hurm/sandbox.py` 已通过 `_links()` 覆盖末尾斜杠及可写目录内的中间符号链接。
  3. `src/hurm/candidate.py` 已排除 `sandbox.state_root(...)` 避免嵌套 `state_dir` 污染候选拷贝。

---

## 三、对照实施计划（Phase 0 & Phase 1）

| 阶段 / 任务包 | 切合度 | 实际落地情况 |
|---|---|---|
| **Phase 0 · PR/Issue 止血清理** | 90% | `#165`、`#196` 按序先合；`#191`–`#195` 与 `#170` 已关闭留分支；`#167` 的递归定义传递已定向移植进 `#197`。遗留：`#167` 与 `#169` 下过时子单（`#172`–`#190`）尚未清理关闭。 |
| **P1-A · 变异基线与越界止损** | 100% | `break_the_code.py` 扩至 202/202（真基线 + 精确失败节点匹配）；`within-scope` 失败立即 `stop`（纯越界修改同样截断并禁 `improve`）；`case.id` 正则校验 + 全量查重；`final_check` 纳入 `must_fix` 且永不放过为 `unstable`；额外补齐 `case.world` 路径穿越与 symlink 防护。 |
| **P1-B · 预算预划拨与超时结算** | 超额完成 | `src/hurm/runtime.py` 实现基于 `contextvars` + `Frame` 的树状实时预留账本、`BUDGET_LOCK`、`Budget.covered()` 调用前预判；`src/satec/interaction.py` 用 `begun` Event 区分“未起线程释放”与“超时仍在跑继续锁预算直到迟到结算”，并修复第 3 轮一度误杀子系统合法委派的回归。 |
| **P1-C · OS 沙箱 + 候选区 + 5 反例** | 超额完成 | `src/hurm/sandbox.py` 同步落地 macOS `seatbelt` 与 Linux `bwrap` 双实现及双平台 CI；`src/hurm/candidate.py` 落地独立候选目录、文件权限纳入 digest、`turned-down` 防复用、并发回滚防误覆盖外部改动、`not_delivered` 同步修正持久化 `runs/*.json`；`check_sate.py` 5/5 PASS。 |
| **不做清单（反范围蔓延）** | 100% | 严守边界，未引入多 Provider、通用 MCP/SDK、跨家族裁判或新玩具样例。 |

---

## 四、问题与警惕项（4 点）

1. **第 4 轮（`37fae7d` + `1fbca12`，600+ 行）未经独立复审即合入，且新增了两个 YAML 关键字**
   * 为堵死 `release-desk` “旧草稿已存在时 0 委派过关”的漏洞，新增了 `orchestrator.asks`（`src/satec/orchestrator.py:25`）与 `file_has.whole_line`（`src/sate/evaluate.py:207`）。逻辑本身严密，但与 Phase 2 约定（**停止扩张 YAML check DSL，将复杂检查下沉为保护区脚本**）存在轻微张力。
   * **小疏漏**：`src/package.py:49` 的 `SHAPE["agent"]` 遗漏了 `"asks": [str]`（虽有 `orchestrator.check()` 兜底校验，但 schema 声明与实际字段已不同步）。
2. **内核膨胀信号：`runtime.py` 已达 792 行**
   * `src/` 总行数升至 **4,957 行**，单文件 `src/hurm/runtime.py` 达到 **792 行**（预算账本、进程调用、日志、回归重放、错误账本混在同一模块）。Phase 2/3 继续叠加功能前，建议先将 `Budget` 拆出独立模块，保持内核轻薄。
3. **OS 沙箱下的真实模型实跑覆盖偏薄**
   * `tools/three_models.py` 目前仅在 `scripted` 离线桩（3 轮）及 macOS `sandbox-exec` 下 1 次便宜模型的 `template` 上验证了“副本外写入 = 0”；完整多档真实模型对比、以及 Linux `bwrap --unshare-net` 下合法外联边界尚未经真实任务验证。
4. **过程与仓库卫生收尾**
   * Phase 1 走了 4 轮评审（`#198`–`#203`），虽节奏快且均抓到真 bug，但进入 Phase 2 需注意控制节奏，回归“每阶段集中演示验收一次”，避免审计吃掉开发带宽。
   * **待清尾巴**：
     * 关闭已过时的 PR `#167`（修复已合入 `#197`）；
     * 关闭 `#169` 及 `#172`–`#190` 中已被 Phase 1 吸收或废弃的旧 `queue/blocked` 子单，避免干扰后续派活；
     * `src/build_agent.py` 中 `--case` 不带 `--state` 会在 `main()` 里多建一个空临时目录（可在 Phase 2 顺手清理）。

---

## 五、下一步行动（直接进入 Phase 2）

### 0. 仓库卫生收尾（顺手清理，不单独开大单）
* [ ] 补齐 `src/package.py` `SHAPE["agent"]` 中的 `"asks": [str]`，清理 `build_agent.py` `--case` 冗余临时目录。
* [ ] 关闭 PR `#167` 及 `#169` 下已过时的旧子单。

### 1. Phase 2 · 松开包限制与双档门禁（目标 2 天）

* **P2-A · 保护区脚本 Oracle 与受控 CLI 工具**
  * 允许项目包在受保护目录/清单路径下携带独立检查脚本（Oracle）与受控 CLI 工具，按内容哈希锁定；
  * 在 OS 沙箱隔离进程中执行；被测 Agent 写范围永久排除保护区；
  * 停止继续扩张 YAML `check` DSL，放弃修补 `improve.py` 正则 YAML 补丁器，改动统一走候选目录 diff。
  * **硬验收**：改造一个现有样例使用普通 Python 脚本作为 Oracle——正常通过；对抗脚本尝试篡改检查脚本被沙箱与范围检查双拦截。

* **P2-B · 双档门禁（按可逆性分级）**
  * **沙箱/候选区内（可逆）**：生成、执行、测试、造工具、对照、淘汰、候选晋级——**全自动，0 次问人**；
  * **出沙箱（不可逆）**：合并/发布、对外发送/评论、超硬顶、修改受保护 Oracle/判据——**必须人工授权**。
  * **硬验收**：跑通一轮沙箱内“失败 → 改候选 → 过验晋级到候选分支”完整闭环（循环内问人次数 = 0）；尝试改保护区或越过硬顶时立即冻结并请求授权。

### 2. Phase 2 之后衔接 Phase 3（标杆案例 + 缺工具自造 + 递归自建）
* 以本仓库真实的 `Issue → PR → CI → 依赖解除阻塞` 决策流（只读影子模式起步）或其他指定真实离线模块作为首例，按硬指标与“确定性脚本”和“裸 Coding Agent”同输入同预算对照验收。
