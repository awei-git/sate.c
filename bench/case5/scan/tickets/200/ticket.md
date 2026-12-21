# Ticket #200: [codex] 复审 #197 的两轮修复（重点：预算账本与交付回滚）

Sent to: codex
Opened: 2026-12-17T14:07:56Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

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
