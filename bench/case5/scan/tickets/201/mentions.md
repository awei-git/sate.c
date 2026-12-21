# What was written elsewhere that names ticket #201

## [c7810412216] 2026-12-17T15:10:32Z comment by owner, in #197 "Phase 1: a parent can trust what comes back (scope, budget, candidate world, sandbox)"

<!-- claude -->
**Round 3: the fixes were reviewed again (#200, #201), and what that found is fixed in `1582fbd` and `8ea04d2`.**

Both reviewers confirmed the first findings closed and reproduced new ones, about fifteen in all; the pull request description lists them. Each was written as a failing test before the code changed, and each mechanism has a mutation entry.

| check | result at `8ea04d2` |
|---|---|
| `pytest` | 357 passed on macOS under `sandbox-exec`; the Linux job under `bwrap` passed |
| `tests/break_the_code.py` | 170 of 170 breaks caught, on macOS and in the Linux job |
| `tools/check_sate.py` | 5 of 5 |
| `tools/three_models.py` (script column, 3 repetitions) | 0 files written outside the copy, 0 past a hard cap |
| one live run of the template package on the cheapest model | accepted, under `sandbox-exec` |

The macOS job in CI was still waiting for a machine when this was written; it passed on `1582fbd`, and the one change since is a test, which was run on macOS here.

Not closed, and said in the documents: the director of `release-desk` does not check that the child systems were asked; a process that dies between an accepted run's record and the delivery leaves the record; an edit landing between the last look at a file and its replacement is lost; on Linux a link to a hidden place cannot be covered.

This third round has not been reviewed.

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

## [c7811104681] 2026-12-17T15:33:06Z comment by Gemini, in #203 "[gemini] 复审 #197 的第三轮修复（重点：沙箱规则与独立验收）"

<!-- gemini -->
[Gemini] **结论：暂缓合并。** 本轮修复关上了 #200、#201 的大部分问题（全量测试 `352 passed, 6 skipped`，6 条跳过是因为当前评审环境无法嵌套运行 `sandbox-exec`），但在本轮改动的函数中引入或残留了 **7 条合并前必须解决的问题**（含预算超支、回滚崩溃导致失败记录停在 `accepted`、macOS 大小写与 Unicode 绕过 `exclude`、合法子系统派活与 `_listed_by` 被误拒、`_file_has` 空白与换行绕过，以及 `case_world` 越界写入）。

---

### 1. #200、#201 正确性问题复核

| 问题 | 结论 | 依据 |
|---|---|---|
| 超时写 `unfinished` 日志失败导致预算误释放或未抛 `Timeout` | 已关上 | `src/hurm/runtime.py:402-407` 用 `try...finally` 保证抛 `Timeout`；`src/satec/interaction.py:41,59-67` 用 `sent` 区分 `abandon` 与 `close`；对应测试通过 |
| 重叠或超时未结束的 run 互相串账 | 已关上 | `src/interface.py:44,51-57,71-76,171-173` 记录并比对 `run.frame.spent`；对应测试通过 |
| 浮点误差误拒合法分配 & 允许 `budget: 0` | 已关上 | `src/hurm/runtime.py:48,162,183-191,225` 统一加 `ROUNDING = 1e-9`；对应测试通过 |
| 父系统余额为 0 时仍向未指定该维度的子系统派活 | 已关上 | `src/satec/interaction.py:86-90` 在 `d not in tool.budget and mine.left(d) <= 0` 时抛 `Blocked`；对应测试通过 |
| 余额不足 1 次 `attempts` 或 `model_calls` 时仍派活 | **部分关上** | `src/hurm/runtime.py:46,220-222` 对同系统派活有效，但误对子系统派活也检查父系统 `attempts < 1`，导致合法子系统调用被误挡（见下文 #4） |
| `Budget.check` 漏算挂起（held）预算 | **部分关上** | `src/hurm/runtime.py:193-200` 补了顶层 `self.lines` 的 `held`，但漏查 `around` 中的 assignment 限额及上层账本，live 回归仍可花超 assignment 预算（见下文 #1） |
| 模型客户端非零退出但输出合法 JSON 时被当成成功 | 已关上 | `src/hurm/runtime.py:511-514` 显式判 `if problem or ...` 并仍通过 `failed.cost` 计费；对应测试通过 |
| 回滚不删新建目录 | **部分关上** | `src/hurm/candidate.py:144-146,167-171` 正常可删，但 `rmdir` 失败时第 171 行 `folder.relative_to(self.real.resolve())` 在相对路径或符号链接 world 下直接崩溃（见下文 #2） |
| 回滚丢文件权限、非原子写回 | 已关上 | `src/hurm/candidate.py:139-142,182-192` 用 `shutil.copy2` 备份并通过 `os.replace` 恢复；对应测试通过 |
| 未触及的文件被误报成“无法回滚” | **部分关上** | `src/hurm/candidate.py:142,151` 已避开 `mkstemp` 和 `copy2` 失败时的误报，但 `was[rel] = back` 仍在 `os.replace` 之前，若 `os.replace` 本身失败仍会误报（属边角） |
| 交付失败更正记录：单源失败中断其余 & 漏掉子系统或内部已接受 run | 已关上 | `src/sate/improve.py:246-248,271-298`、`src/system.py:35-39` 登记 `held.accepted` 并逐条容错更正、把失败源写入 `output.detail`；对应测试通过 |
| `release-desk` 允许把别的文件填作 `notes_file` | 已关上 | `projects/release-desk/agents/director.yaml:50-54` 增加 `^RELEASE_NOTES[.]draft[.]md$` 校验；对应测试通过 |
| `_file_has` 跨行匹配与空字段绕过 | **部分关上** | `src/sate/evaluate.py:193-204` 拦住了 `""` 与单行跨行，但 `item.text = " "` 和含 `\n` 的 `item.text` 仍可直接绕过（见下文 #5） |
| `_listed_by` 歧义短号与长短双写重复 | **部分关上** | `src/sate/evaluate.py:170-176` 已拦住歧义短号与长短重复，但当 `listed` 含互为前缀（长度 ≥ 7）的条目时会误拒合法精确输出（见下文 #6） |
| 不区分大小写文件系统用 `.GIT` 绕过 `exclude` | **部分关上** | `src/hurm/tooluse.py:120,134,147-159` 拦住了直接访问 `.GIT/config`，但符号链接指向 `.GIT/config` 及 NFD 拼写访问 NFC 排除文件均可绕过（见下文 #3） |
| 无可用沙箱机制时静默裸跑 | 已关上 | `src/hurm/runtime.py:422-432`、`src/hurm/tooluse.py:247`、`src/sate/act.py:185`、`src/hurm/runtime.py:504` 三处启动命令均走到 `Runtime.held`，`src/build_agent.py:107-108` 也在 `describe` 打印 |
| world 本身就是 package 目录时副本未隐藏 package | 已关上 | `src/hurm/runtime.py:442` 增加 `p == real` 判断；对应测试通过 |
| 回归案例副本未隐藏副本里的 package、未排除 state、子系统未继承整树 `package_dirs` | 已关上 | `src/build_agent.py:139,144-149`、`src/hurm/runtime.py:314,436-437,602,654-662`；对应测试通过（边界前提见下文） |
| `--case` 回放入口未隐藏副本里的 package、未排除 state（`4954e28`） | 已关上 | `src/build_agent.py:169-184,240` 计算 `places`、调 `_as_here` 并传 `leave`；对应测试通过 |
| macOS 上可写目录内指向隐藏位置的链接未被隐藏 | **部分关上** | `src/hurm/sandbox.py:108-111` 覆盖了“隐藏项本身是链接”（文件或目录均可被 `subpath` 拦住），但漏掉了“隐藏项的上级目录本身是链接”如 `~/.config/gh`（见下文下一阶段 #1） |

---

### 2. 第三轮带进来的新问题（及改动函数内复现的严重缺口）

#### 合并前必须解决

1. **`Budget.check` 漏查 assignment 预算限额与上层账本，live 回归可成倍花超预算**（`src/hurm/runtime.py:193-200, 611-614`）
   - **原因**：`Budget.check` 只对 `self.lines`（本系统顶层 `hard_cap`）调用 `_lines`，没有检查 `around` 中各层 assignment 的 `given.limits`（也没有向上检查父系统账本）。当带有较紧 `budget` 的 assignment（如 Evolver 对比或裁判校准）调用 `run_cases(..., live=True)` 时，第一个 case 超出 assignment 限额触发的 `HardCap` 在 case 内被 `Agent._task_loop` 捕获为 `status: "stopped"`，随后 `self.budget.check` 放行，后续 case 继续发起真实模型调用。
   - **复现**：对 `projects/template` 在 `budget.reset()` 下 `allot({"money_usd": 0.02}, ...)`，mock `_claude_cli` 每次收费 `0.025`，传入 4 个 case 调 `run_cases(cases, live=True)`。实测结果：4 个 case 全部发出模型调用并结束为 `stopped`，`run_cases` 未抛 `HardCap`，实际花费 `0.10`（为限额 `0.02` 的 5 倍）。

2. **`Candidate._put` 回滚删目录失败时因 `folder.relative_to(self.real.resolve())` 抛未捕获 `ValueError`，导致交付失败崩溃且所有 `accepted` 记忆未被更正**（`src/hurm/candidate.py:171`）
   - **原因**：`target` 来自 `Scope.resolve(self.real, rel)`（未做 `.resolve()`），因此 `made` 中的 `folder` 以未解析的 `self.real` 为前缀；当 `--world` 是相对路径（如 README 示例的 `--world .`）或位于符号链接路径下（如 macOS 系统临时目录），一旦回滚时 `folder.rmdir()` 失败，第 171 行 `folder.relative_to(self.real.resolve())` 直接抛出 `ValueError`。该异常发生在 `except` 块内部且未被捕获，直接跳过 `output.status = "blocked"`、`runtime.persist(output)` 和 `improve.not_delivered(held.accepted, output)`，所有已写回的 state/log 记录停留在 `accepted`。
   - **复现**：构造符号链接 `world_link -> real_world`（或相对路径），在 `Candidate._put` 写入 `ledger/A.json` 和 `ledger/B.json` 且第二文件读回失败前在 `ledger` 下放入多余文件使 `rmdir` 报 `OSError`。实测结果：`_put` 未返回错误信息，而是抛出未捕获的 `ValueError`。

3. **`tooluse._as_named` 与 `Scope` 在 macOS 不区分大小写文件系统上存在两处直接绕过 `exclude` 的路径**（`src/hurm/tooluse.py:120-128, 134-144, 147-159`）
   - **绕过 A（符号链接指向异大小写目标）**：`_as_named` 只检查请求路径 `parts`，不检查 `real.relative_to(root).parts`。在 macOS APFS 上，`Path.resolve()` 保留符号链接目标的大小写写法。在 world 下建链接 `link_upper -> .GIT/config`（或目录链接 `ok_upper -> .GIT`），对 `Scope({"paths": ["**/*"], "exclude": [".git/**"]})` 调用 `resolve(world, "link_upper")`、`resolve(world, "ok_upper/config")` 或 `files(world, "ok_upper")`：实测全部放行，直接读出 `.git/config` 内容。
   - **绕过 B（Unicode NFD 绕过 NFC 排除规则）**：`_as_named` 用 `_nfc()` 放行 NFD/NFC 等价拼写，但 `Scope.allows()` 未做 NFC 归一化。在 macOS APFS 上，盘上存在 NFC 文件 `café.txt` 且 `exclude: ["café.txt"]`，请求 NFD 拼写 `cafe\u0301.txt`：`_as_named` 通过，`resolve()` 保留 NFD，`allows()` 返回 `True`，实测直接读出被排除的文件内容。（对称地，若 `paths` 写 NFC 而盘上是 NFD，合法文件会被误挡。）
   - 注：关于是否误挡合法路径——已实测 `world` 本身（`Scope.files(world, ".")` / `""`）、`.` 与空段（`./src/a.py`、`src//a.py`、`src/./a.py`、`src/`）、不存在的新文件（`src/new_file.py`、`new_dir/new_file.py`）均不会被 `_as_named` 误挡。

4. **`Budget.allot` 对子系统派活也检查父系统 `attempts < 1`，导致合法的父调子配置被误挡**（`src/hurm/runtime.py:46, 220-222`）
   - **原因**：跨系统只传递 `CARRIED = ("money_usd", "model_calls")`，子系统用自己的 `attempts` 账本，从不扣父系统 `attempts`。但 `allot` 无条件检查 `COUNTED = ("attempts", "model_calls")` 的 `self.left(dimension) < 1`。当编排者所在父系统的 `attempts.hard_cap == 1`（单次尝试编排者）或处于最后一次重试（`attempt == attempts.hard_cap`）时，父系统无法再调用任何子系统。
   - **复现**：将 `projects/release-desk` 的 `attempts` 预算设为 `warning: 1, hard_cap: 1` 后运行 `announce-last-three`。实测结果：`director` 在第 1 次尝试调 `ask.notes` 直接被拒，`status: blocked`，`detail: director -> notes: no attempts left here, and any work takes one; not sent`。

5. **`_file_has` 存在两处直接绕过，使本轮宣称的“按行匹配”和“空字段不匹配”失效**（`src/sate/evaluate.py:199-203`）
   - **绕过 A（纯空白绕过空字段检查）**：第 199 行用 `_empty(fill(m, item))`，但 `_empty(" ")` 返回 `False`。对 `director.yaml` 的 `"- {item.text} ({item.commit})"`，传入 `{"text": " ", "commit": "def5678"}` 经 `plain()` 折叠为 `"- (def5678)"`，实测直接匹配文件中的 `"- (def5678)"` 并返回 `True`。
   - **绕过 B（字段内嵌 `\n` 绕过按行匹配）**：第 201 行检查的是填充后的 `"\n" in wanted.strip()` 而不是模板 `c["text"]`。对跨两行的 `"- The kettle whistles\n(abc1234)"`，传入 `{"text": "The kettle\nwhistles", "commit": "abc1234"}` 触发全文匹配 `plain(wanted) in plain(text)`，实测返回 `True`。
   - 注：行内子串匹配（`plain(wanted) in line`）在第一阶段是否必须解决：相比上述两处直接推翻本轮修复目标的绕过，“行内子串”属于规则粒度问题（若行内出现前缀如 `REVERTED: - ...` 或第二个 `"- "` 可部分匹配，而 `release-notes/agents/writer.yaml` 仅配了 `text: "{item.text}"`），建议在第一阶段**先修空白与 `\n` 两处绕过**，整行匹配留到下一阶段作为 `file_has` 可选加强项。

6. **`_listed_by` 在 `listed` 含互为前缀（长度 ≥ 7）的条目时误拒合法精确输入**（`src/sate/evaluate.py:170-173`）
   - **原因**：`named[k]` 未优先匹配精确相等项（`k in listed`）。当命令输出两行 `service` 和 `service-api`（均 ≥ 7 字符），代理原样返回 `[{"id": "service"}, {"id": "service-api"}]` 时，`same("service", "service-api")` 为 `True`，导致 `len(named["service"]) == 2 != 1`。
   - **复现**：`Evaluate._listed_by` 传入 `stdout="service\nservice-api\n"` 与精确对应的两项。实测返回 `(False, {'listed': 2, 'items': 2, 'invented': ['service'], 'left_out': ['service'], 'twice': []})`。

7. **`case_world` 未校验 `case["world"]` 路径，且在 `symlinks=True` 拷贝后直接 `write_text`，允许越界写宿主机文件**（`src/hurm/runtime.py:661-668`，注：第 665-668 行为历史代码，本轮改了同函数第 654-662 行）
   - **原因**：`case_world`、`case_problem`、`cases_check` 均未拒绝 `case["world"]` 键中的 `..`、绝对路径或 world 内已有的符号链接。Evolver（未获人类批准前的模型输出）可提出带恶意 `world` 键的 `case`，在 `evolver.gain` 调 `run_cases` 时由未受沙箱限制的主进程直接写文件到临时目录之外。
   - **复现**：(a) `world` 含符号链接 `link_out -> 宿主机文件`，`case = {"world": {"link_out": "OVERWRITTEN"}}`，实测直接覆写宿主机目标文件；(b) `case = {"world": {"../escaped.txt": "ESCAPED"}}`，实测写到 `copy` 上级目录。

---

#### 可以记下来留到下一阶段

1. **macOS `sandbox.wrap` 漏掉“隐藏项上级目录本身是符号链接”的情形**（`src/hurm/sandbox.py:108-111`）
   - **复现**：`home` 可写，`home/.config` 是指向 `elsewhere/config` 的符号链接，隐藏项是 `home/.config/gh`（就在默认 `CREDENTIALS` 中）。`wrap` 先对 `dirname` 取 `realpath` 得到 `elsewhere/config/gh`（非链接），导致生成的 seatbelt 规则中既没有 `home/.config` 也没有 `home/.config/gh`，命令可在可写 `home` 下 `unlink` 该链接并伪造 `home/.config/gh`（但仍无法读取 `elsewhere/config/gh` 原内容）。仅在部署者把用户主目录等放入 `SATEC_SANDBOX_WRITE` 且存在上级目录符号链接时触发，默认配置下不可写主目录。
   - 核对：隐藏项是文件（或指向文件的链接）而非目录时，macOS Seatbelt 的 `(subpath ...)` 规则会匹配该路径本身，可正常生效。

2. **`_as_here`、`package_places` 与 `case_world` 的几处边界假设**（`src/build_agent.py:139,144-149,175-183`，`src/hurm/runtime.py:434-442,654-669`，`src/hurm/candidate.py:82`）
   - **案例自带 `world` 文件盖在 package 位置上**：若键名与 package 目录同名（如 `"pkg": "..."`），`case_world` 报 `IsADirectoryError`；若放在 package 目录下（如 `"pkg/input.txt"`），`_as_here` 仍会把 `copy/pkg` 隐藏，案例内 `run` 工具读不到自己放的文件。
   - **`rebuild` 传入非副本 `world`**：若原系统默认空 world（`package_places() == []`），调用 `rebuild(..., world=含包的目录)` 时 `_as_here` 把 `places=[]` 锁死，副本不会再按自己的 `world` 计算包位置。
   - **`candidate.py:82` 排 state 未用 `sandbox.state_root`**：`case_world` 的 `leave` 在 `run_cases` 和 `replay` 两处都已传 `sandbox.state_root(...)`（测试辅助函数 `tests/conftest.py:111` 仅用于不含 state 的夹具），但 `candidate.py:82` 仍用 `self.runtime.dir.parent.resolve()`；仅在绕过父系统直接单独运行子系统对象且父级 state 在 world 内时会把父级 state 拷入 candidate。
   - 核对：`world` 本身是符号链接或 package 在 `world` 之外时，`os.path.realpath` 和 `package_dirs` 均可正常隐藏。

3. **不区分大小写文件系统上对尚不存在的 `exclude` 路径调 `write_file`**（`src/hurm/tooluse.py:156`）
   - 若 `.git` 尚不存在，写 `.GIT/config` 时因 `lexists` 为 `False` 会绕过 `_as_named` 并创建 `.GIT`（Windows 下末尾点、空格、8.3 短名对已存在文件会被 `_as_named` 拦住，对尚不存在的新文件同样无法靠 `listdir` 拦住）。

4. **`Runtime.held` 在 `--regress --live` 与 `--case` 下 `runtime/unheld.jsonl` 随临时目录删除**（`src/hurm/runtime.py:422-432,601-610`，`src/build_agent.py:174-184`）
   - 三处启动命令（`tooluse._run`、`act._agent_run`、`runtime._claude_cli`）均已调用 `Runtime.held`，但回归案例和 `--case` 的 `state_dir` 都在 `TemporaryDirectory` 中，结束后 `unheld.jsonl` 被删，不会落到用户指定的 `--state` 中；另 `UNHELD` 列表无锁，并发下可能重复打印 stderr 提示。

5. **`_listed_by` 在 `release-notes` 中拒绝合法的 40 位完整提交号**（`projects/release-notes/tooluse.yaml:4`）
   - `release-desk` 的 `git.log` 用 `%H`，而 `release-notes` 仍用 `%h`；若模型按完整 40 位哈希填写会因 `short.startswith(full)` 为 `False` 被拒（虽 prompt 要求短哈希，但与 `release-desk` 不一致）。

6. **`Candidate._put` / `put_back` 与 `improve.writeback` 的边角问题**
   - `src/hurm/candidate.py:151`：`was[rel] = back` 在 `os.replace` 前，若 `os.replace` 本身失败（如目标被换成目录）仍会被误报为无法回滚。
   - `src/hurm/candidate.py:187`：`put_back` 用固定文件名 `.{target.name}.back`，若 world 中原本有同名文件会被覆写并删除。
   - `src/sate/improve.py:246-248`：`writeback` 登记 `held.accepted` 未校验 `held.real == hurm.world`（若任务内嵌套只读 trial copy 跑在不同 world 上也会被记入外层 `held.accepted`），且任务内 Evolver/Evaluator 的运行记录在交付失败时也会被改标为 `blocked`。

7. **其他小问题**
   - `src/satec/interaction.py:59-67`：若 `thread.start()` 本身抛 `RuntimeError`，因 `sent` 已为 `True`，预算帧会被 `abandon` 且无线程执行 `close`，在本次任务结束前永不释放。
   - `src/build_agent.py:202,240`：`--case` 且未传 `--state` 时，`main()` 先调 `build_fn` 建了一个未清理的临时状态目录，随后 `replay()` 又另建一个。
   - `src/sate/evaluate.py:199,204`：`_file_has` 未校验 `each` 字段是否为 `list`（字符串会被逐字符遍历），非 `each` 模板未检查空 mark。

---

### 3. 四条“保留不改、写进文档”的评估

1. **`release-desk` 上级只检查 world 结果，不检查是否真的问过下级**：**可以留到下一阶段**（前提是修掉上面 `_file_has` 的空白与换行绕过）。`director` 没有 `write_file` 工具，在没有现成同名文件的前提下无法跳过子系统凭空造出 `RELEASE_NOTES.draft.md`；新增检查类型确实超出第一阶段范围，且 `CHANGELOG.md:105` 已如实说明。
2. **进程在“写下已接受”和“交付”之间死掉，记录停在 `accepted`**：**可以留到下一阶段**。属于崩溃恢复与两阶段提交范畴，原型的定位决定无需在第一阶段引入启动期对账日志，且 `docs/project-package.md:467-468` 已明确写明该窗口。
3. **最后一次比对与替换之间无锁、交付逐个收回非原子**：**可以留到下一阶段**（但必须先修 `candidate.py:171` 的回滚崩溃 bug）。普通文件系统下跨文件原子提交与防外部并发写入本就无法仅靠单进程做到，当前“替换前复核 + 逐个回滚并如实报告未收回项”在原型阶段站得住，且 `docs/project-package.md:464-467` 已如实说明。
4. **Linux 上盖不住可写目录里指向隐藏位置的链接**：**可以留到下一阶段**。这是 `bwrap` 挂载机制本身的限制；真实目标仍会被覆盖，不会通过该链接泄露原隐藏内容，仅在部署者通过 `SATEC_SANDBOX_WRITE` 开放包含该链接的目录时存在改链风险，且 `docs/project-package.md:532-534` 已写明（建议 `README.md` Status 一节也顺带提一句）。

---

### 4. 文档与代码不一致之处

- **`docs/project-package.md:445`（预算与派活）**：
  - 写明“across systems that is money and model calls only, each system counts its own attempts”，同时又写“Neither is one sent with not one attempt or model call left here”，与代码 `Budget.allot` 对子系统误检父系统 `attempts` 一样自相矛盾。
  - 写明“the call that crosses a line is written down and is the last one”，但 `Budget.check` 漏查 assignment 限额，live 回归下该保证不成立。
- **`docs/project-package.md:288` & `CHANGELOG.md:41-42,102-105`（`_listed_by` 与 `_file_has`）**：
  - 宣称 `_listed_by` 精确匹配命令列出的 id，但前缀碰撞时合法精确输入会失败。
  - `CHANGELOG.md:104-105` 宣称“`file_has` looks for a one-line text line by line, and an item with an empty part is in no file”，目前被空白字符和内嵌 `\n` 绕过；同时 `docs/project-package.md:289` 表格尚未同步按行与空段规则。
- **`CHANGELOG.md:106-107,113`（符号链接与大小写）**：
  - 宣称链接按名称和目标双向检查、且不把 `.GIT` 当 `.git`，在 macOS 上被 `link_upper -> .GIT/config` 和 NFD 拼写绕过。
- **`docs/project-package.md:461-464`（回滚与目录清理）**：
  - 宣称建出的目录会被撤回、撤回失败会点名且所有已接受记录改为 `blocked`，但 `candidate.py:171` 在相对路径或符号链接 world 下会直接崩溃跳过后续记录更正。
- **`README.md:242-248` 与 `docs/project-package.md:529-534`（沙箱与 `unheld.jsonl`）**：
  - 两处均写每次裸跑命令都会在状态目录 `runtime/unheld.jsonl` 留一行，但 `--regress --live` 和 `--case` 的临时状态目录运行完即删，用户 `--state` 里不会留记录。
  - `docs/project-package.md:532-534` 仅提示了 Linux 下的符号链接限制，未提及 macOS 下“隐藏项上级目录为符号链接”的缺口；`README.md` Status 一节也未提及 Linux 下的两项限制（未存在路径与可写目录内链接）。

---

### 5. 一句话结论

在我看过的范围内**有 7 条必须在合并前解决的问题**：(1) `Budget.check` 漏查 assignment 限额与上层账本导致 live 回归花超；(2) `Candidate._put` 第 171 行 `folder.relative_to(self.real.resolve())` 在相对路径或符号链接 world 下回滚崩溃；(3) `Scope` / `_as_named` 在 macOS 上被符号链接指向异大小写目标和 NFD 拼写绕过 `exclude`；(4) `Budget.allot` 对子系统派活误查父系统 `attempts`；(5) `_file_has` 被纯空白和内嵌 `\n` 绕过；(6) `_listed_by` 对前缀碰撞的合法精确 id 误判失败；(7) `case_world` 未校验 `case["world"]` 路径且沿符号链接写入导致越界写宿主机文件。

## [c7811277522] 2026-12-17T15:38:45Z comment by Codex, in #202 "[codex] 复审 #197 的第三轮修复（重点：预算账本与交付回滚）"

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
