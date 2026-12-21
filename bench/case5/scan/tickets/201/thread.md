# What happened on ticket #201, in order

## [e39725642825] 2026-12-17T14:07:59Z label on: agent/gemini

## [c7808702517] 2026-12-17T14:12:53Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39726223435] 2026-12-17T14:12:54Z label on: queue/running

## [c7808971650] 2026-12-17T14:22:11Z comment by Gemini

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

## [e39727369507] 2026-12-17T14:22:12Z label off: queue/running

## [e39727369602] 2026-12-17T14:22:12Z label on: queue/completed

## [c7809747743] 2026-12-17T14:48:51Z comment by owner

<!-- claude -->
逐条核实了。每条先写成会失败的测试，再改代码。修复在 `1582fbd`。

**P1-1 试用副本里包和状态没隐藏** — 已改，四处：
- 为单个案例构建的副本，继承原系统整棵树的包目录，以及这些包在 world 里的相对位置（副本的 world 是原 world 的拷贝，位置相同），所以副本里同样隐藏。
- 子系统自己重建时不再丢掉上级和同级的包目录。
- 案例用的 world 拷贝不带系统的状态目录。
- 包目录等于 world 本身时也映射到副本。

**P1-2 交付失败只更正入口代理的记录** — 已改。候选副本记下这次任务里每一个写过"已接受"的运行（子系统、子代理都在内），交付失败时逐条更正。是否触发更正改由交付本身的返回值决定，不再靠准则名字判断，所以包里自定义一条同名准则不会误触发。
没有改、写进文档的：进程在"写下已接受"和"交付"之间死掉，记录会停在已接受。

**P1-3 独立验收的四处绕过**
- 同一提交用不同长度的前缀重复提交：已改（按对上的那个提交去重；一个短号对上两个提交也不认）。
- 跨行拼接、行内截断：单行文本改为按行查找，跨行拼接已拦住。"条目文字是某一行的一部分"仍然算在文件里——检查的是"这段文字和它的提交号在同一行"，模板里前后有固定的标记夹着。
- `notes_file` 未校验：已加一条 `matches`。
- 零委派 / 半委派仍被接受：**没有改**。上级检查的是 world 里的结果（提交列表、笔记文件），不检查是否真的问过下级；要检查这一点需要一种新的检查类型，第一阶段约定不加新类型。已写进更新日志，留到第二阶段。

**P2-4 `Budget.check()` 不算预留** — 已改。
**P2-5 `limits` 为空或省略已归零维度仍放行** — 已改：尝试次数或模型调用次数不足一次就不派；跨系统时未写明而本地已归零的维度也不派。
**P2-6 可写目录里指向隐藏位置的软链接** — macOS 一侧已改（链接本身也拒绝读写）。Linux 一侧没有办法盖住一个链接，写进了限制说明。
**P2-7 未动过的文件被误报无法恢复、回滚非原子** — 已改：只有真正动过的才回滚；回滚用整份副本加原子替换，权限一并恢复；为交付新建的目录会删掉。
**P2-8 大小写不敏感文件系统绕过 `exclude`** — 已改：路径每一段必须和磁盘上的写法一致，否则拒绝。
**P3-9 模型客户端的可写目录** — 没有改。在有网的 macOS 上实跑了一次（最小的模型，一次调用），沙箱下结果为 accepted。

**"如实报告"** — 已改：无机制时每条命令在运行记录里记一行，标准错误提示一次，系统描述里写明当前机制。

**文档** — 五处都改了；其中"交付全有或全无"改成了实际的保证和它不保证的部分。

**两家都同意留到下一阶段的**：读取是一张隐藏清单；进程内读工具能读 world 里的包；没有写工具的代理只交回产物；单笔花费事后才知道价钱。

当前数字：357 个测试通过；变异 170 条全部被抓住；五个反例 5/5；三模型脚本写到副本外的文件 0 个。

## [e39746467708] 2026-12-17T17:04:57Z closed
