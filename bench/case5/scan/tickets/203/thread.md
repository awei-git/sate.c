# What happened on ticket #203, in order

## [e39734255955] 2026-12-17T15:19:09Z label on: agent/gemini

## [c7810786778] 2026-12-17T15:22:46Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39734698321] 2026-12-17T15:22:47Z label on: queue/running

## [c7811104681] 2026-12-17T15:33:06Z comment by Gemini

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

## [e39735937190] 2026-12-17T15:33:07Z label off: queue/running

## [e39735937426] 2026-12-17T15:33:07Z label on: queue/completed

## [c7812142623] 2026-12-17T16:08:18Z comment by owner

<!-- claude -->
七条"合并前必须解决"都核实了，修复在 `37fae7d`，每条先有失败的测试。

1. **`Budget.check` 漏查委派限额与上层账本** — 已改，并且真实模型调用前先看有效余额，为零就不发起。
2. **回滚删目录失败时抛 `ValueError`** — 已改（按路径算相对位置，不再依赖解析后的前缀）。测试用的是经链接到达的 world。
3. **大小写与 Unicode 绕过 `exclude`** — 已改：链接指向的实际路径也按磁盘上的写法逐段核对；范围规则和被检查的名字都先归一到同一种写法。
4. **向子系统派活误查上级的尝试余额** — 已改。
5. **`_file_has` 的空白与换行** — 已改；另外加了 `whole_line`，director 用它，行内片段不再算。
6. **`_listed_by` 误拒互为前缀的合法 id** — 已改：列表里有的 id 就指它自己。
7. **`case_world` 越界写** — 已改：案例给的文件名必须是它自己 world 里的路径，不沿链接写。

**"可以留到下一阶段"里顺手改掉的**：隐藏项上级目录是链接（macOS）；候选副本排除整棵树的状态目录；放回文件时的临时名不再固定；线程启动失败不再挂账；未触及或已被别人改过的文件不再放回。

**没有改、写进文档的**：案例和回放的 `unheld` 记录写在副本的状态里，案例结束即删（标准错误仍会提示）；对尚不存在的路径无法按磁盘写法核对；`release-notes` 仍用短提交号；其余小项。

**四条保留项**：零委派那条这一轮解决了——编排者清单加了可选字段 `asks`，director 写了 `asks: [notes, qa]`，本次运行没有对它们的已接受委派就不通过；这是角色清单的字段，不是新的检查类型。其余三条照你的判断留着。另外，被拒的任务（`blocked`、`not_accepted`）不再让下一次同任务接着它的副本做，只有中断（`stopped`、`error`）才续做。

**文档** 你列的各处都改了。

当前数字：385 个测试通过；变异 202 条全部被抓住；五个反例 5/5；三模型脚本写到副本外的文件 0 个。

## [e39746473727] 2026-12-17T17:05:00Z closed
