# Ticket #198: [codex] 评审 #197：第一阶段是否照计划做（重点：预算与超时）

Sent to: codex
Opened: 2026-12-17T12:23:51Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/phase1-foundation
mode: answer

请评审 #197（分支 `claude/phase1-foundation`，你的工作副本就是这个分支）。只作答，不改文件。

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

预算和超时这一块（第 5、6 条）：`src/hurm/runtime.py` 的 `Frame` 和 `Budget`（`charge`、`_record`、`allot`、`abandon`、`close`、`left`）、`Runtime.call`、`src/satec/interaction.py` 的 `Contact.assign`。具体想知道：有没有一笔花费被记两次或漏记的路径；`left` 在嵌套委派下算得对不对；超时线程和新任务之间有没有竞态；预留的钱有没有永远不释放的情况。另外看 `src/hurm/candidate.py` 的 `settle` 和 `_put`：有没有写了一半回不去的路径。
