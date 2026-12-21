# What happened on ticket #199, in order

## [e39714300513] 2026-12-17T12:23:54Z label on: agent/gemini

## [c7805837754] 2026-12-17T12:24:37Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39714375823] 2026-12-17T12:24:38Z label on: queue/running

## [c7806052310] 2026-12-17T12:33:12Z comment by Gemini

<!-- gemini -->
[Gemini] 这次没跑成：公开仓：回复里有本机路径，没有贴出

已标 queue/blocked，重派请改回 queue/ready。

## [e39715239744] 2026-12-17T12:33:14Z label on: queue/blocked

## [e39715239751] 2026-12-17T12:33:14Z label off: queue/running

## [e39715926352] 2026-12-17T12:40:02Z label off: queue/blocked

## [e39715926649] 2026-12-17T12:40:02Z label on: queue/ready

## [c7806435164] 2026-12-17T12:48:24Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39716808764] 2026-12-17T12:48:25Z label on: queue/running

## [e39716809009] 2026-12-17T12:48:25Z label off: queue/ready

## [c7806677347] 2026-12-17T12:58:08Z comment by Gemini

<!-- gemini -->
[Gemini] 这次没跑成：公开仓：回复里有本机路径，没有贴出

已标 queue/blocked，重派请改回 queue/ready。

## [e39717811616] 2026-12-17T12:58:09Z label off: queue/running

## [e39717811905] 2026-12-17T12:58:09Z label on: queue/blocked

## [e39718496868] 2026-12-17T13:04:31Z label off: queue/blocked

## [e39718496875] 2026-12-17T13:04:31Z label on: queue/ready

## [c7807077718] 2026-12-17T13:13:21Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39719455004] 2026-12-17T13:13:22Z label on: queue/running

## [e39719455030] 2026-12-17T13:13:22Z label off: queue/ready

## [c7807313889] 2026-12-17T13:22:11Z comment by Gemini

<!-- gemini -->
[Gemini] **结论先行：目前还不能说“第一阶段照计划做完了”。** P1-A、P1-B 主体及候选世界副本（`src/hurm/candidate.py`）实现扎实、测试覆盖较好，但本轮重点检查的**沙箱（第 7 条）与独立验收（第 9 条）均存在可复现的绕过与隔离漏洞**，实测 `projects/release-desk/agents/director.yaml` 可在 0 次委派、不生成公告文件的情况下直接 `accepted`，且 `docs/project-package.md` 留有与代码直接矛盾的旧内容。

> **材料与环境缺口说明**：本帖未附 #197 的 PR 说明原文，且当前评审环境无网络、不可运行版本控制命令，因此：（1）无法直接逐条核对 PR 说明里列的“没验证的”与“和计划不一样的地方”，改为核对 `README.md`、`docs/project-package.md`、`CHANGELOG.md` 的自述；（2）无法直接比对 #167 源码与提交顺序以验证“先写会红的测试”；（3）当前环境在嵌套沙箱内，`sandbox.backend()` 返回 `none`，实测 `pytest` 为 311 passed、5 skipped（`tests/test_sandbox.py` 的 5 个真沙箱测试被跳过），`tools/check_sate.py` 为 5/5 通过，`tools/check_docs.py` 为 0 问题；未执行真沙箱下的 `tools/three_models.py` 与全量 `tests/break_the_code.py`。

---

### 1. 逐条对照计划

| # | 计划项 | 结论 | 依据（相对路径与行号） |
|---|---|---|---|
| 1 | T1：改了范围外文件就在那里结束，不再给第二次尝试 | **做到**（有边缘漏项） | `src/sate/evaluate.py:73-80` 在 `within-scope` 失败后直接 `Verdict("stop", ...)`；`src/agent.py:21-22, 37-38` 用 `left_scope(output)` 阻止进入 `improve` 重跑；测试在 `tests/test_run.py:1065`、`tests/test_foundation.py:415`；变异在 `tests/break_the_code.py:257, 262, 271`。（漏项见第 3 节 #6：纯越权修改绕过 `left_scope`） |
| 2 | T8：无写工具接收的改动算越界；`files` 只含真正写进去的文件 | **做到** | `src/sate/act.py:213-233` 将无 `write_file` 工具接收的文件记入 `refused` 并写 `blocked` 日志的 `outside_write_scope`，返回 `artifact["files"]` 仅保留 `written`；测试在 `tests/test_foundation.py:15-28`；变异在 `tests/break_the_code.py:263-264`。 |
| 3 | T2：案例 id 为普通单词；无论是否选中不能占两次；坏 id 在运行前拒 | **做到** | `src/records.py:35-44`（`CASE_ID`、`case_id_problem`）；`src/package.py:236-242`；`src/hurm/runtime.py:518-540`（`case_ids()` 包含全部 `package_cases` 与已追加案例）；`src/satec/evolver.py:51-52` 在 `run_cases`（64 行）之前校验；测试在 `tests/test_foundation.py:33-66, 425-426`；变异在 `tests/break_the_code.py:214-217, 258`。 |
| 4 | T5：最终检查必须重跑改动要修的案例，且不得以不稳定放行 | **做到** | `src/sate/improve.py:106-107` 将提案自带案例与错误来源案例作为 `must_fix` 传入 `final_check`；`src/hurm/runtime.py:587-605` 强制运行 `must_fix` 并在 596 行排除 `case["id"] not in must` 计入 `unstable`；测试在 `tests/test_foundation.py:87-115`；变异在 `tests/break_the_code.py:218-220`。 |
| 5 | T3：委派前预留余额，不够不派；对子系统与同系统代理生效；含 5 类测试 | **做到**（有边缘漏项） | `src/satec/interaction.py:39-40, 73-88`（`_given` + `allot`）；`src/hurm/runtime.py:49-278`（`Frame`、`Budget.allot`、`abandon`、`close`、`left`、`under` 引用计数与跨账本实时记账）；5 类场景均在 `tests/test_foundation.py:119-272, 322-384`；变异在 `tests/break_the_code.py:221-227, 251-254`。（漏项见第 3 节 #7：未声明维度的 `0.0` 余额放行） |
| 6 | T4：命令超时只在进程层计一次；`ProcessLookupError` 不盖超时；记账加锁；超时后线程有明确归属 | **做到**（局部缺变异项） | `src/interface.py:106-107`、`src/sate/act.py:188`、`src/hurm/runtime.py:459` 均直接走 `Runtime.launch`；`src/hurm/runtime.py:409-415` 捕获 `ProcessLookupError` 后仍抛 `Timeout`；`BUDGET_LOCK`（46 行）保护主要账本写操作；`Runtime.call`（375-387 行）记录 `unfinished` 与 `late`，`candidate.py:41-42` 与 `runtime.py:146-153` 阻断超时后迟到读写。但 `Runtime.call` 的 `late` 日志（377-378 行）缺少专门断言与 `break_the_code.py` 变异条目。 |
| 7 | T20：命令受 OS 约束（seatbelt 与 bwrap），由部署方决定；三模型外部写入 18→0 | **部分做到** | `src/hurm/sandbox.py` 实现 `SATEC_SANDBOX`、`SATEC_SANDBOX_WRITE`、`SATEC_SANDBOX_HIDE`（不写在包内），接入 `runtime.py:405, 458`、`tooluse.py:224`、`act.py:182-188`；CI（`.github/workflows/check.yml:34, 69`）校验 `--only scripted --reps 1`。但 seatbelt 与 bwrap 规则及 `sealed()` 存在多处可复现读写漏洞（见第 3 节 #2、#3、#8），且三个真实模型列未在沙箱下重跑验证（`README.md:215`）。 |
| 8 | T7：`list_files` 起点解析链接后必须在 world 内 | **做到**（有同类旁路） | `src/hurm/tooluse.py:124-130` 对 `root.resolve()` 做 `home` 归属校验；测试在 `tests/test_candidate.py:224-236`；变异在 `tests/break_the_code.py:242`。（但 world 内部软链接指向被 `exclude` 的目录仍可绕过，见第 3 节 #4） |
| 9 | 外部评审 5 个反例（`tools/check_sate.py`）5/5 通过 | **部分做到** | `tools/check_sate.py` 实测 5/5 PASS（其中第 3、5 条由 `src/hurm/candidate.py` 引擎层解决，第 4 条由 `build_agent.py` 解决）。但第 1、2 条只针对脚本里的固定输入有效，`projects/release-desk/agents/director.yaml` 新增的两条检查可被轻易绕过（实测 0 委派和篡改条目均返回 `accepted`，见第 3 节 #1）。 |
| 10 | 试验副本递归带子系统定义从 #167 移植，不重写别的 | **做到**（未比对 #167 diff） | `src/build_agent.py:44-45, 55, 116-147` 与 `src/build_agentic_system.py:45-52` 仅最小化加入 `SYSTEMS`、`standing`、`_lay_over` 递归传递子系统定义，未混入无关重写；测试在 `tests/test_candidate.py:203-219`；变异在 `tests/break_the_code.py:240-241`。 |
| 规矩 | 先红测试 + `break_the_code` 对应条目；不新增 YAML 检查种类；不改 `improve.py` 正则补丁；不越界做第二阶段；演示门槛 | **部分做到** | **守住的**：`src/sate/evaluate.py:53-59` 保持原 7 种检查未新增；`src/sate/improve.py:161-238` 正则补丁未改动；未引入第二阶段功能或新玩具示例。<br>**不足的**：`tests/break_the_code.py` 缺少对 `bwrap()` 内部参数、`seatbelt()` 具体拒绝规则、`director.yaml` 的 `listed_by` 检查及 `Runtime.call` 迟到日志的变异条目；当前环境无法验证真沙箱下的 5 个测试与 `three_models.py`。 |

---

### 2. 偏离计划、计划外改动与文档核对

#### 2.1 偏离与计划外改动
- **未越界到第二阶段**：没有新增保护区脚本检查、两级闸门、基准案例、工具构建者、并行派发、MCP、静态 schema 或新玩具示例。
- **反例 2 的测试语义微调（偏离原脚本，已说明）**：`tools/check_sate.py:11-14, 56-57` 修改了原外部评审脚本的第 2 个反例，不再要求失败后 world 里留着 `RELEASE_NOTES.draft.md`，而是到候选副本目录里检查。该修改合理（原反例 2 与反例 3 互斥），且注释老实说明了原因。
- **计划未显式点名但配合落地的改动**：
  - `src/hurm/candidate.py`（候选世界写时复制、落盘回读与失败回滚）：为满足第 9 条反例 3 和反例 5 引入的较大新模块，方向合理，但存在与 `improve.writeback` 顺序冲突的缺陷（见第 3 节 #5）。
  - `src/hurm/runtime.py:431-433, 457-459`（失败的模型调用补记费用、模型客户端也走沙箱）与 `src/interface.py:170-172`（跨任务迟到运行的 probe 按自身 frame 记账）：属于评审修复与边界补齐，但 `_claude_cli` 沙箱参数与 `agent_run` 不一致（见第 3 节 #8）。

#### 2.2 文档一致性与“说过头”核对（因缺 PR 说明原文，以仓库内三份文档为准）
- **`docs/project-package.md` 存在明显自相矛盾与过时描述**：
  - `docs/project-package.md:508-515`（"What a package cannot do"）仍写着旧内容：“A `run` tool runs a command, with the user's rights” 与 “**Sandbox.** The whitelist and the paths are enforced by the interface, not by the operating system.”，与同文件 `148-150`、`269-271`、`458-462` 行声称的操作系统沙箱直接矛盾。
  - `docs/project-package.md:135` 仍写 `delegate` 的 `budget` 是“for a child”，未更新为同系统代理也生效。
  - `docs/project-package.md:149-150` 声称 `run` 命令“cannot read the system's state or its package”，在 `--world` 包含包目录、多系统或 `trial == 2` 时不成立（见第 3 节 #3）。
  - `docs/project-package.md:266` 只提改动 `files` 之外触发 `within-scope`，漏了 T8（无写工具接收）与 T1（立即停止无二次尝试）；`430-432` 行写不稳定案例放行，漏了 T5（`must_fix` 绝不按不稳定放行）；`456-457` 行称落盘失败时“nothing is written”，忽略了 `self.mixed` 回滚失败以及受管记忆已被提前写入 `accepted` 的情况。
- **`README.md` 有两处说过头，但未验证项披露较老实**：
  - `README.md:128-133` 写“nothing outside it is read or written”和“Every command ... is held by the operating system”，过强；实际沙箱默认放开文件系统其余部分的读权限，且 `SATEC_SANDBOX=auto` 在无可用后端时会静默退回 `none`（`README.md:236-240` 后文才作了限定）。
  - `README.md:215, 241` 如实说明了三个真实模型列未在沙箱下重跑、`bwrap` 仅在 CI 检查。
  - `README.md:41` 的 `tools/` 说明漏列了 `check_sate.py` 与 `three_models.py`。
- **`CHANGELOG.md` 有几处说过头**：
  - `CHANGELOG.md:69-71` 声称命令只写指定目录且不读状态、包与凭证目录，未提 `auto` 静默退回 `none`、未提 seatbelt 对 `write` 下嵌套 `hide` 仍可写、也未提 `CREDENTIALS` 仅覆盖 10 项的局限。
  - `CHANGELOG.md:86-88` 称模型客户端受“the same limits as any other command”约束，与代码不符（`_claude_cli` 既不传 `SATEC_SANDBOX_WRITE`、也不隐藏 `world`、还透传全部环境变量）。
  - `CHANGELOG.md:95-96` 称 `release-desk` 的 director 独立检查提交和磁盘上的公告文件，但实际两条检查可被绕过（见第 3 节 #1）。

---

### 3. 正确性问题（按严重程度排序）

#### 高（High）

1. **`projects/release-desk/agents/director.yaml:53-66` 新增两条检查可被彻底绕过（0 委派或篡改条目均可 `accepted`）**
   - **原因**：
     1. `every-item-is-in-the-notes-file` 的 `path` 取自产物自身字段 `"{artifact.notes_file}"` 而非固定为 `RELEASE_NOTES.draft.md`；`director` 自身白名单有 `git.log` 与 `repo.read`（`Act.reserved` 只屏蔽 `by` 裁判与 `improve.by`，不屏蔽 `check` 的观测工具）；`orchestrator.accounted`（`src/satec/orchestrator.py:24-41`）在 0 次委派时返回通过。
     2. `file_has`（`src/sate/evaluate.py:189-191`）仅做子串包含检查，不拒绝空串 `""`，也不校验 `item.commit` 与 `item.text` 位于同一行或来自子系统产出。
   - **复现步骤（已实测）**：
     - **0 委派伪造公告**：将 `director` 的回复改为单条 `artifact`，令 `notes_file: "README.md"`、`items` 的三个 `commit` 填真实提交哈希、`text` 分别填 `""`、`"kettle"`、`"boil"`、`getting_started.answer` 填任意编造文本并附一条真实 `README.md` 引用。运行 `release-desk` 后实测结果：`status == "accepted"`、`assignments == 0`、`RELEASE_NOTES.draft.md` 不存在。
     - **上交途中篡改条目**：在正常委派后，把 `director` 返回的 `items[0]["text"]` 与 `items[1]["text"]` 互换、并把 `items[2]["text"]` 改为空串 `""`。运行后实测结果：`status == "accepted"`。
   - **附注**：`tools/check_sate.py:39-42` 中 `no-delegation` 与 `wrong-summary` 实际因 `max_attempts: 2` 耗尽录制回复而以 `status == "error"` 结束，脚本只断言了 `out.status != "accepted"`，未断言失败原因是对应检查（`tests/test_candidate.py:182, 190` 有断言）。

2. **`src/hurm/sandbox.py` 沙箱规则存在多处读写越权与信息泄漏漏洞**
   - **2a. Seatbelt 对 `write` 目录内部的 `hide`（和 `show`）未禁止写入（高）**：
     - `src/hurm/sandbox.py:122` 只为 `kind == "write"` 生成 `(allow file-write* ...)`，从未为更深层的 `kind == "hide"` 或 `kind == "show"` 生成 `(deny file-write* ...)`。
     - **复现（已实测）**：当 `SATEC_SANDBOX_WRITE` 包含用户主目录（例如为了放行 `~/.claude.json`）或包含状态目录/包目录的父目录时，调用 `sandbox.seatbelt` 生成的规则对 `~/.ssh` 只有 `(deny file-read* ...)`，关于 `file-write*` 的拒绝条数为 `0`。命令虽不能读 `~/.ssh`，但可以直接覆盖写入 `~/.ssh/authorized_keys` 或状态目录、包目录。
   - **2b. 同深度路径 `show`/`write` 覆盖 `hide`（中-高）**：
     - `src/hurm/sandbox.py:108-110` 列表拼接顺序为 `hide` → `show` → `write`，按路径深度稳定排序后，同深度路径上 `show`/`write` 排在后面并在 seatbelt 和 bwrap 中胜出。
     - **复现（已实测）**：对同一目录同时传入 `hide` 与 `write`（或 `tooluse.py:224` 中 `--world` 恰好指向包目录本身，使 `ctx.world == package_dir`），排序后结果为 `['hide', 'write']`（或 `['hide', 'show']`），隐藏规则被直接覆盖失效。
   - **2c. bwrap 缺少 PID 与 IPC 隔离，且跳过不存在的隐藏路径（高）**：
     - `src/hurm/sandbox.py:135` 挂载了 procfs 却未传 `--unshare-pid` 与 `--unshare-ipc`，容器内可见宿主机全部进程（命令行直接可读；若部署为 setuid bwrap，同用户可进一步读父进程环境与文件描述符），且无法阻断文件系统上的 Unix domain socket（即便传了 `--unshare-net`）及 SysV IPC。
     - `src/hurm/sandbox.py:137-138` 遇到尚未存在的 `hide` 路径直接跳过；若其父目录可写，子进程可直接落盘创建该隐藏路径。
   - **2d. 默认放开全局读取 + 黑名单过窄，在 `agent_run` 联网时可直接外传敏感文件（中-高）**：
     - `src/hurm/sandbox.py:40-41, 120` 采用 `(allow default)` 黑名单，`CREDENTIALS` 仅含 10 项；而 `agent_run` 默认 `network=True`（`src/sate/act.py:186`）。被测命令仍可读取 `~/.claude`、`~/.claude.json`、`~/.config/gcloud`、`~/.zsh_history`、`~/.gitconfig`、系统临时目录内其他任务的目录、以及 macOS 下的 `~/Library/Keychains`（且 seatbelt 未禁用 Mach IPC，可通过系统服务访问钥匙串）并通过网络外传。

3. **项目包与评分数据对被测命令隔离不完整（`src/hurm/candidate.py:82-83`、`src/hurm/runtime.py:394-398`、`src/build_agent.py:87-88, 128`）**
   - **3a. 候选副本会把包目录一起拷进可展示目录**：`src/hurm/candidate.py:82-83` 复制 `world` 时只排除了状态目录。当 `--world` 指向包含项目包的仓库根目录（正是 `README.md:146-147` 的用法）时，`projects/release-notes` 等整个包被复制到候选副本下；`tooluse.py:224` 的 `run` 工具将整个候选副本加入 `show`，而 `sealed()` 隐藏的是原路径而非副本里的路径，命令可直接读取副本里的 `cases.yaml` 与评分细则。
     - **复现（已实测）**：将包放在仓库的 `pkg` 子目录，以仓库根目录为 `world` 构建并执行一次带 `write_file` 的任务，候选副本下直接存在可被 `run` 工具读取的 `pkg/cases.yaml`（实测为 `True`）。
   - **3b. 多系统 `sealed()` 漏隐藏上下级与兄弟包**：`src/hurm/runtime.py:397` 只隐藏 `self.package_dir`，子系统的命令仍可读父系统与兄弟系统的包目录，父系统的命令仍可读子系统的包目录。
   - **3c. `trial == DEPTH`（2）时 `package_dir` 为 `None`**：`hurm.runtime.package_dir` 仅在 `rebuilder()`（`src/build_agent.py:128`）中赋值，而在 `trial == 2` 时不会调用 `rebuilder()`（`src/build_agent.py:87`），导致二层试验副本的 `sealed()` 不隐藏任何包目录。

4. **world 内部软链接可绕过 `Scope` 的 `exclude` 与 `paths`（`src/hurm/tooluse.py:112-136`）**
   - **原因**：`Scope.resolve` 与 `Scope.files` 只检查了解析软链接后的路径是否仍在 `world` 之内，但 `self.allows(...)` 校验的是**未解析**的相对路径。
   - **复现（已实测）**：在 `world` 中建一条指向 `.git` 的软链接 `ok`，使用 `paths: ["**/*"], exclude: [".git/**"]` 的 `Scope` 调用 `files(world, "ok")` 返回 `['ok/config']`，调用 `resolve(world, "ok/config")` 成功读出 `.git/config`。同理，若 `world` 中存在位于 `write_file` 路径内但指向 `world` 内其他受限文件的软链接，`write_file` 会直接覆盖目标文件。

#### 中（Medium）

5. **`candidate.settle` 交付失败时，受管记忆已提前写入 `accepted` 导致状态分裂（`src/system.py:34-35`、`src/agent.py:52-53`、`src/hurm/candidate.py:111-119`）**
   - **原因**：`Agent.run` 在返回前已通过 `role.settle` 调用 `improve.writeback` 向 `results` 与 `log` 写入 `status: "accepted"` 并清空 `restore_point`；随后 `System.run` 才调用 `held.settle(output)`。一旦落盘冲突或回读失败，`output.status` 改为 `blocked` 且 `world` 未变，但受管记忆中仍永久记录为 `accepted`。
   - **复现（已实测）**：复用 `tests/test_candidate.py:96` 的并发修改场景，任务结束后 `out.status == "blocked"`，但读取 `memory.read("results", "T-CONFLICT.json")` 实测返回 `{"artifact": {"charged": 30, "order": "A-17"}, "status": "accepted", "task": "T-CONFLICT"}`。

6. **`agent_run` 纯越权修改时绕过 `left_scope`，在 `improve.n > 1` 下仍触发改进重跑（`src/sate/act.py:211-231`、`src/sate/evaluate.py:71-72`、`src/agent.py:21-22, 37`）**
   - **原因**：当 `agent_run` 只修改了越权文件（`files` 为空）或所有改动均被 `write_file` 拒绝（`written` 为空）时，`act.py` 返回 `Candidate(blockers=...)`。`Evaluate.run` 第 71 行遇 `candidate.blockers` 直接返回，跳过 `within-scope` 检查，导致 `output.failed` 不含 `within-scope`、`output.probe.error_class` 为 `None`、`left_scope(output)` 为 `False`。
   - **复现（已实测）**：对 `agent-run` 夹具设 `FAKE_AGENT=outside-only` 并将 `worker.improve.n = 2`，运行后 `blocked` 日志已记入越权，但 `worker.improve.run` 仍被调用（实测 `improve_called: [True]`）。

7. **派发方某 `CARRIED` 维度余额恰好为 0 且委派工具未显式声明该维度时，委派仍被放行并突破父级硬上限（`src/satec/interaction.py:84-85`、`src/hurm/runtime.py:215-219`）**
   - **原因**：例如 `projects/release-desk/tooluse.yaml:4-5` 的 `ask.notes` 只写了 `money_usd`、未写 `model_calls`。当派发方 `model_calls` 刚好花满（`left == 0.0`）时，`_given` 算出 `given["model_calls"] = 0.0`；`allot` 判断 `most > left`（`0.0 > 0.0`）为假而放行委派，子系统首次模型调用即突破父级 `hard_cap`。
   - **复现（已实测）**：在 `desk` 夹具将 `model_calls` 充至等于 `hard_cap`（`left == 0.0`），对 `ask.billing` 调用 `_given` 得 `{'money_usd': 0.5, 'model_calls': 0.0}`，随后 `budget.allot(given, ...)` 成功返回而非抛出 `Blocked`。

8. **`_claude_cli` 与 `agent_run` 的沙箱与环境约束不一致（`src/hurm/runtime.py:457-459`、`src/sate/act.py:180-186`）**
   - `_claude_cli` 未将 `SATEC_SANDBOX_WRITE` 加入 `limits.write`、未隐藏 `world`，且向子进程透传完整 `os.environ`（而非像 `act.py` 仅放行白名单环境变量）。
   - `act.py:182-186` 仅在 `sandbox.backend() != "none"` 时把 `TMPDIR` 切到临时目录；在 `none` 模式下直接沿用宿主机 `TMPDIR`。

#### 低（Low）

9. **`listed_by` 对短哈希做双向前缀匹配可能放行带垃圾后缀的伪造提交 id（`src/sate/evaluate.py:169-170`）**：`git log --format=%h` 输出 7 位短哈希（如 `0fcfae0`），`a.startswith(b)` 会让 `"0fcfae0FAKE"` 匹配成功。
10. **账本读取侧缺少 `BUDGET_LOCK`（`src/hurm/runtime.py:279-280`、`src/interface.py:73, 169`）**：`snapshot`、`open`、`stamp` 在无锁状态下读取 `spent` 与 `epoch`，后台超时线程并发记账时存在轻度竞态。

#### 没有把握、需真实环境验证的项
- **真实 `claude` CLI 在当前 `seatbelt`/`bwrap` 配置下能否跑通**：`README.md:215` 已说明三个真实模型列未在沙箱下重跑；尤其 `_claude_cli`（`src/hurm/runtime.py:458`）未传 `SATEC_SANDBOX_WRITE`，若客户端在启用 `--setting-sources ""` 后仍需向 `~/.claude` 或 `~/.claude.json` 写锁文件/状态，真模型运行可能会直接失败。
- **Linux `bwrap` 在非特权 userns 与 setuid 两种部署模式下的实际 procfs 暴露面**：缺少 `--unshare-pid` 在 setuid 模式下可读取同 UID 父进程的 `environ` 与 `fd`，但在非特权 userns 模式下内核会限制跨 userns 的 `ptrace_may_access`（仅 `cmdline` 仍可读），需在目标 Linux 环境实测确认。

---

### 4. 一句话结论

**还不能说“第一阶段照计划做完了”**：P1-A、P1-B 和候选世界副本的主体已经落地，但在最关键的沙箱隔离（seatbelt 可写嵌套隐藏目录、同深度覆盖、bwrap 缺 PID/IPC 隔离、候选副本与多系统泄漏包目录）、`director.yaml` 独立验收（0 委派和改写条目均可实测绕过）、受管记忆与交付回滚一致性、以及真模型沙箱实测和文档自相矛盾这几处修完之前，尚未达到第一阶段“父任务信得过子任务、被测运行改不了也读不到评判数据”的目标。

## [e39720408155] 2026-12-17T13:22:12Z label on: queue/completed

## [e39720408179] 2026-12-17T13:22:12Z label off: queue/running

## [c7808039922] 2026-12-17T13:49:20Z comment by owner

<!-- claude -->
逐条核实过了，绝大多数成立，已在 `d4ad33b` 修掉，每条先写成会失败的测试（在上一个提交上确认是红的）再改代码。

**正确性问题**

| 你提的 | 处理 | 测试 |
|---|---|---|
| 1 `director.yaml` 两条检查可绕过 | 公告文件名写死在包里，不再取自产物；一行里同时核对提交号和正文（`- 正文 (提交号)`）；空串不算"在文件里"；`git.log` 改列完整提交号 | `tests/test_candidate.py` 里 `test_an_announcement_that_names_an_old_file_as_its_notes_is_not_accepted`、`test_items_whose_texts_changed_places_on_the_way_up_are_not_accepted`、`test_an_item_with_no_text_is_not_accepted` |
| 2a seatbelt 可写目录里的隐藏目录仍可写 | 每条规则同时管读和写：隐藏或只读的目录即使位于可写目录内也不可写。真机制下实测过 | `test_a_command_cannot_write_what_is_hidden_inside_a_folder_it_may_write`（两种机制下都跑） |
| 2b 同一目录既隐藏又可写时隐藏失效 | 同一目录被点名两次时，隐藏的那条生效 | `test_a_folder_named_to_be_hidden_and_to_be_written_is_hidden` |
| 2c bwrap 缺进程与 IPC 隔离 | 加了独立的进程空间和 IPC 空间。不存在的隐藏路径仍无法遮盖，写进了文档 | `test_a_command_on_linux_sees_no_process_but_its_own` |
| 3a 副本里的包目录可见 | 包位于 world 内时，它在任务副本里的对应位置同样隐藏；代理运行拿到的副本里不再含包的文件 | `test_a_package_inside_the_world_is_hidden_in_a_tasks_copy_of_it`、`test_a_command_tool_hides_the_package_in_the_copy_of_the_world_it_shows` |
| 3b 多系统互相可读包目录 | 整棵树里每个系统都隐藏整棵树的所有包 | `test_no_system_of_a_tree_shows_its_commands_the_package_of_another` |
| 3c 二层试验副本不隐藏包 | 包目录在构建时就记下，与是否还能再建副本无关 | `test_a_trial_copy_of_a_trial_copy_still_hides_its_package` |
| 4 world 内软链接绕过排除项 | 路径按"写出来的名字"和"实际指向"各过一次范围 | `test_a_link_inside_the_world_does_not_lead_to_what_a_tool_leaves_out` |
| 5 交付失败后记忆里仍是 accepted | 交付失败时把那条记录更正为 blocked（作为新版本，历史保留） | `test_the_record_of_a_run_that_was_not_delivered_says_so` |
| 6 只改了范围外文件时仍会重跑 | 越界判断先于阻塞判断 | `test_a_run_that_changed_only_what_it_may_not_is_not_run_again_after_an_improvement` |
| 7 余额为零仍放行委派 | 该维度一点不剩时不派 | `test_a_sender_with_nothing_left_sends_nothing` |
| 8 模型客户端的限制与代理运行不一致 | 现在也隐藏 world。环境变量保留调用方的，它登录要用；更新日志里"与其他命令相同的限制"那句已改成实际情况 | `test_the_models_own_client_is_not_shown_the_world` |
| 9 短提交号双向前缀匹配 | 只允许"短号是所列完整号的前缀"这一个方向 | `test_a_short_id_with_more_on_it_is_not_one_of_the_listed` |
| 10 账本读取缺锁 | `snapshot` 加锁 | 无单独测试 |

**没有改、只写清楚的**

- **2d 默认放开读取、清单过窄**：清单加了几项（云账号配置、命令行历史），但它仍然是一张清单，没列到的地方对命令可读，代理运行保留网络。把读取改成白名单会让模型客户端读不到自己的登录信息，这不是这一阶段能定的。README 的 Status 和 `docs/project-package.md` 末尾现在把"管住什么、没管住什么"分开写了。
- **进程内的读工具读包**：`paths` 把 world 内的包目录包进来时，读工具照样能读到。这属于"被测运行不能读评判数据"的保护区，计划里放在第二阶段，文档里写明了。
- **`check_sate.py` 前两条只断言"没被接受"**：那是外部评审给的脚本，除已说明的一行外保持原样；失败原因的断言在 `tests/test_candidate.py`。

**文档**：`docs/project-package.md` 末尾与正文矛盾的两条、`delegate` 的预算说明、越界与不稳定案例的描述、交付失败的描述，README 的两处过强说法和 `tools/` 一行，`CHANGELOG.md` 的三处，都已改。

**补的变异条目**：沙箱规则、bwrap 参数、director 的两条检查、迟到日志（`test_work_that_ends_after_its_caller_left_is_written_down`），共 19 条；全量结果补在 #197。

**仍未验证**：真实模型命令行只在 macOS 的机制下实跑过三次单次调用，Linux 下没跑过；三个真实模型列没有在沙箱下重测。

这一轮修复没有再请你复审。

## [e39746461559] 2026-12-17T17:04:54Z closed
