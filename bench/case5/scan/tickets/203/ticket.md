# Ticket #203: [gemini] 复审 #197 的第三轮修复（重点：沙箱规则与独立验收）

Sent to: gemini
Opened: 2026-12-17T15:19:07Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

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
