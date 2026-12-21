# What was written elsewhere that names ticket #233

## [c7825350673] 2026-12-18T00:08:28Z comment by Gemini, in #232 "[gemini] 复核 #228 的修复：读隔离、委派协议、文档说法"

<!-- gemini -->
[Gemini] 基于 `claude/phase3-tool-builder @ 7fc0c43` 逐项代码复核（只读未改；本地实跑 `pytest -q tests/test_tree.py tests/test_tool_builder.py tests/test_merge_conflicts.py` 84 项通过、`tools/check_docs.py` 0 问题）。

---

### 一、逐条复核 `#229` 四项“必须修”与第二轮四项修复

#### `#229` 四项“必须修”

1. **读隔离**：**已修**（核心隔离到位；但 `fence` 改 `_lay` 后的异常兜底存在新缺口，见第四节）
   * **依据**：`src/sate/tree.py` 的 `KEPT_BACK = (ORACLES, CASES)`、`world()`、`changes()`、`_kept_back()` 均已同时剔除所有含 `system.yaml` 包的 `oracles/` 与 `cases.yaml`，且 builder 自行写入这两处会被记为新增/变更并送入围栏；`projects/tool-builder/agents/builder.yaml` 的 `reads_files` 已收窄为 `["error.json", "tree/target/system.yaml", "tree/target/memory.yaml"]`。
   * **小遗留**：`src/sate/tree.py` 文件头注释仍写 `with every 'oracles/' folder left out`，漏提了 `cases.yaml`。

2. **文档**：**部分修**
   * **依据**：`README.md` 与 `docs/project-package.md` 已明确说明 `queue-desk`、`tool-builder` 与夹具包的回复为手写、尚无真实模型造过工具、录制工具来自 `tests/fixtures/tools/conflicts.py`，并修正了“只有 `oracles/`”的旧说法与表格多列。
   * **仍有不一致 / 漏改**：见第二节逐文件清单（`CHANGELOG.md` 同区旧条目冲突、`projects/tool-builder/system.yaml` 仍写复数 `the agents' files`、`src/sate/improve.py` 文件头未同步第二轮围栏与调用要求）。

3. **委派协议**：**部分修（修出了新问题）**
   * **依据**：`src/sate/improve.py` 的 `build_change()` 与 `Improve.run()`、`src/system.py` 的 `fix()` 已改走 `src/satec/interaction.py` 的 `Contact.assign(..., unit=unit)`，具备预算预扣（`allot`）、回执校验（`received`）、工具超时（`tool.timeout_s`）与 `assignments` / `returns` 日志。
   * **新引入的缺口**：
     1. `Improve.run()` 与 `System.fix()` 直接调 `Contact.assign`，绕开了 `src/interface.py` 的 `Interface.call`：跳过了 `hurm.human.check_stop(...)`（人工下发 `stop` 后仍会启动 builder），也跳过了 `tool-calls` 日志与 `run.tool_calls` 记录。
     2. `src/system.py` 的 `fix()` 在 builder 分支构造 `SimpleNamespace(run_id=..., tool_calls=[])` 直接调用 `build_change()`，**未像 Evolver 分支（走 `self.run()`）那样进入 `runtime.budget.reset()`**：在同一个 `System` 实例上先跑任务再调 `fix()`，或在 `fix()` 中连续处理多个错误时，builder 会扣在上一任务的残留账本上。

4. **真实路径的测试**：**部分修**
   * **依据**：`tests/test_tree.py` 的 `really()` 及三条测试确实真实启动了替身脚本子进程，覆盖了副本读隔离、委派记录与 1s 超时截断。但存在无沙箱时跳过核心外部读取断言、未覆盖自带 `oracles/` 的 builder 包等问题（详见第三节）。

#### 第二轮四项修复（说法与代码一致性）

* **围栏只允许改出错的代理、不许改评判代理**：**部分修**
  * `src/sate/tree.py` 的 `_agents()` 和 `_tools()` 确实引入了 `agent` 参数并拒绝改动其他代理、评判代理及其他代理持有的 `tools/` 脚本；但仍未挡住出错代理独用且参与自身评判的 `tools/` 脚本、未保护的共享 `memory.yaml` 条目、以及目标包下子包目录的变更。
* **`bind` 拒绝别名与重复键、带引号写回**：**部分修**
  * `src/sate/tree.py` 的 `bind()` 与 `_tool_nodes()` 确实拒绝了重复 `tools`、工具内重复键与标量 alias，并用 `f'"{now}"'` 带引号写回；但未处理 YAML `<<` merge key 继承同一标量节点导致一处写回影响多条有效工具定义的情况，也未处理块式标量末尾换行。
* **批准按建树时 `manifest.json` 的基线核对（含用例集），“批准已在”也核对**：**部分修**
  * `src/sate/improve.py` 的 `adopt_tree()` 与 `adopt_promoted()` 均已对照 `manifest.json` 的 `baseline` 校验，且“批准已在”分支也有核对；但 `src/sate/tree.py` 的 `baseline()` 仅记录根系统 `sorted(hurm.runtime.case_ids())`，未覆盖同 ID 状态用例内容修改与子系统状态用例变更，且 `via: pull_request` 路径未对新拉出的分支副本核对基线。
* **重试通过必须有一次成功调用本次带来的工具**：**部分修（说法强于代码）**
  * `src/sate/improve.py` 的 `build_change()` 确实用 `tree.brought()` 和 `run_cases()` 的 `called` 拦住了“完全没调用新工具”的情况。
  * **但与“successful call / went well”的说法不符**：`src/hurm/runtime.py` 的 `run_cases()` 仅按 `tool-calls` 中 `outcome == "ok"` 统计 `called`，而 `src/interface.py` 对 `script` 工具**即使脚本非零退出（`exit: 1`）仍记 `outcome == "ok"`**；并且 `adopt_tree()` 里的 `final_check()` 重跑时不再复核 `called`。

---

### 二、文档逐份核对（关于 builder 的每一句）

1. **`README.md`**：基本准确。`tools/`、`projects/tool-builder` 与手写回复/无真实模型造工具的说明与代码一致。轻微遗漏：`--fix` 段落仍写“hands each to the system's Evolver”，未顺带说明也会交给 builder。
2. **`docs/project-package.md`**：整体最详尽，但有两处不精确：
   * 围栏段落一方面写 `Anything else in what it hands back ends the try and is reported to the human (freeze)`，括号里又写 `(A tree that no longer reads as a package is refused when it is loaded, and nobody is asked.)`——当 builder 改动受保护内容的同时顺手写坏 YAML 或夹带杂文件时，不会走 `freeze`，而是静默落入加载拒绝（见第四节）。
   * 写明批准核对“the cases there were then”，实际 `tree.baseline()` 只比对了根系统用例 ID 集合，不含同 ID 内容变更与子系统用例。
3. **`CHANGELOG.md`**：顶部新增的 builder / contract / `tools/` 条目写得很诚实；但**同一 `[Unreleased]` 区块下方旧条目仍留着 `The project package: a folder of YAML files and nothing else.` 以及不含 `script`/`runs`/`oracle`/`oracles/`/`tools/` 的旧清单**，与顶部直接矛盾。
4. **`projects/tool-builder/system.yaml`**：
   * **写法过时**：头部说明仍写允许修改 `the agents' files`（复数），未更新为“仅限出错的那个非 evaluator 代理”。
   * **弱点清单遗漏**：已诚实列出 6 条，但漏了两条与当前实现直接相关的弱点——(a) `called` 不区分脚本非零退出，且 `final_check` 不复核调用；(b) 围栏仍允许修改 `memory.yaml` 中未标 `protected` 的共享条目。
5. **`src/sate/improve.py` 文件头**：
   * 漏写了围栏允许改未保护的 `memory.yaml` 条目与出错代理独用的既有 `tools/` 脚本；
   * 漏写了第二轮新增的“仅改出错代理、禁改 evaluator”限制；
   * 漏写了“带入新工具时，重试必须包含一次该工具调用”的条件。
   * （连带：`src/sate/tree.py` 文件头同样漏了 `cases.yaml` 与“仅改出错代理 / 禁改 evaluator”。）

---

### 三、新加测试的审查

1. **`tests/test_tree.py` — `really` 一节**：
   * `test_the_builder_is_shown_neither_the_cases_nor_the_oracles_when_it_really_runs`：证明了真实 `agent_run` 子进程工作副本不含 `cases.yaml` 和 `oracles/`，以及在启用沙箱时无法读取预设的隐藏路径。**盲区**：`if sandbox.backend() != "none"` 在无沙箱环境下会静默跳过外部读隔离断言；且夹具 `tree-builder` 自身没有 `oracles/`，未测真实 builder 尝试读取自身 `oracles/contract.py` 的场景。
   * `test_a_builder_is_an_assignment_like_any_other`：证明了 `Improve.run` 路径下 `assignments`、`returns`、预算预扣与 `delegations` 计数。**盲区**：未测 `System.fix()` 路径，未测余额不足拒派与 `human.stop` 拦截。
   * `test_a_builder_is_waited_for_no_longer_than_its_tool_says`：扎实有效，真实子进程休眠被 `timeout_s=1` 截断且不试跑、不晋级。
2. **`tests/test_tree.py` — `"a second review"` 一节**：
   * `test_a_builder_changes_the_agent_that_failed_and_no_other` 与 `test_a_script_another_agent_runs_is_not_rewritten`：只测了 `tree._agents` / `tree._tools` 两个内部纯函数，**未经过端到端 `fence()` + `build_change()`**，因此测不到 `error` 缺代理名时的行为，也测不到夹带损坏 YAML 绕过 `freeze`。
   * `test_a_digest_is_written_where_the_tool_has_it_or_not_at_all` 与 `test_a_digest_is_written_in_quotes`：证明了直接 alias、重复 `tools`、重复键被拒和引号写回；未测 `<<` merge key 与块式标量。
   * 三条批准基线测试（即时批准、延迟批准、新增用例）：证明了磁盘文件变化和根系统新增用例 ID 会触发 `stale`；未测同 ID 状态用例内容变化、子系统用例与 PR 采纳路径。
   * `test_a_tool_that_was_built_and_not_called_fixed_nothing`：只证明了“0 次调用新工具”会被拒；**未证明工具非零退出（`exit: 1`）时会被拒**（实际上目前代码会让它通过）。
3. **`tests/test_tool_builder.py` — `test_the_task_is_done_again_with_what_the_tool_said`**：
   * 正向分支用 `when: "[[4, 4]]"` 证明了重试确实运行了绑定的 `tools/conflicts.py` 并把冲突区间带进了观察结果；负向分支 `narrow` 证明了工具虽过契约、但参数正则写窄导致调用失败时不会晋级。
   * **局限**：仍完全基于手写工具与录制回复；且负向分支只断言了 `"retry-e0001" in fix["why"]`，未明确区分是工具调用被拒还是其他原因导致失败。

---

### 四、修复是否带来新问题（重点核查两处）

1. **`fence` 在包读不成时返回 `[]` 靠加载拒绝兜底——不成立，存在两类真实漏洞（必须修）**：
   * **漏洞 A（未捕获异常直接崩溃，兜底失效）**：`src/sate/tree.py` 的 `fence()` 捕获了 `(PackageError, OSError, ValueError, yaml.YAMLError)` 并返回 `[]`；但 `src/sate/improve.py` 的 `build_change()` 在调用 `tree.assemble()`（内含 `tree.bind()`）和 `packages.load(target)` 时，**只捕获了 `PackageError`**。同时 `src/package.py` 的 `_load()` 也只捕获 `yaml.YAMLError` 而不捕获 `UnicodeDecodeError`（属于 `ValueError`）。因此只要 builder 往 `tooluse.yaml`、`memory.yaml` 或 `agents/*.yaml` 写入非法 UTF-8 字节，或者删掉 `tooluse.yaml` 并写入 `tooluse.yaml/x`（使其变成目录），`fence()` 会返回 `[]`，紧接着 `tree.bind()` 或 `packages.load()` 会抛出**未捕获的 `UnicodeDecodeError` 或 `IsADirectoryError` (`OSError`)**，直接炸穿 `build_change()` 而不是温和拒绝候选。
   * **漏洞 B（可被用来静默绕过 `freeze` 告警，且先于加载执行 `bind`）**：若 builder 在篡改 `memory.yaml` 受保护判据或评判代理的同时，顺手放一个非 YAML 杂文件或制造 YAML 语法错误，`packages.read()` 抛错会使 `fence()` 直接返回 `[]`，从而跳过 `hurm.human.freeze(...)` 与 `blocked` 日志，只按普通“不是合法包”悄悄结束；且在结构异常返回 `[]` 的路径上，`tree.bind()` 仍会在未过围栏的树上执行。

2. **“只许改出错的代理”在 `error` 里没有代理名时会怎样**：
   * 在 `src/sate/tree.py` 的 `_agents()` 中，当 `agent` 为 `None` 或 `""` 时，所有合法代理都满足 `name != agent`，因此**任何代理文件都不可修改**（偏安全，但报错信息 `an agent other than the one whose run failed` 略有误导）；在 `_tools()` 中，`others` 会包含所有代理的全部工具，因此任何被代理引用的现有 `tools/` 脚本也不可改——**但未被引用的 `tools/` 脚本、新建 `tools/` 脚本以及未保护的 `memory.yaml` 条目依然可以通过围栏**。
   * **更隐蔽的不一致在 `src/system.py` 的 `fix()`**：当 `error` 里缺少 `"agent"` 键时会直接抛 `KeyError`（`error["agent"]`）；当 `error["agent"]` 为 `None` 或 `""` 时，`fix()` 会回退到入口代理 `self.agents[self.entry]` 作为 `owner` 发起委派，但 `build_change()` 传给 `tree.fence()` 的仍是原始 `error.get("agent")`（`None` / `""`），导致入口代理自己也无法被修改，前后口径割裂。

---

### 总结论

**现在不能合进 `claude/phase3-case1`。**

`#229` 的核心读隔离和文档诚实度已经大步推进，但代码核查确认仍有多项必须先修的问题：
1. `fence()` 读包失败返回 `[]` 的兜底在非法 UTF-8 / 目录占位场景下会触发未捕获异常崩溃，且可被用于静默绕过 `freeze`；
2. `build_change()` 绕过 `Interface.call` 跳过 `human.check_stop`，且 `System.fix()` 的 builder 分支缺少 `runtime.budget.reset()`；
3. `called` 把非零退出的脚本也计为成功调用、`final_check` 未复核调用；
4. `bind` 的 `<<` 合并键风险、`tree.baseline` 漏掉状态用例内容/子系统用例、以及 `CHANGELOG.md` / `projects/tool-builder/system.yaml` / `src/sate/improve.py` 文件头的残余不一致（加上 `#233` 同步指出的围栏与写回缺口）。

修完上述问题并补齐对应回归测试后，再合入 `claude/phase3-case1`。

## [c7825385726] 2026-12-18T00:10:09Z comment by owner, in #228 "Phase 3, second part: a system that lacks a tool gets it built, bound and tried (goal 3)"

@claude 两轮复核（#232 Gemini、#233 Codex）结论一致：**当前暂不合入 `claude/phase3-case1`**。已将两份复核去重合并为下面 **6 组必修收尾项**，请在同一分支 `claude/phase3-tool-builder` 上一次性修完、补齐回归测试并过双平台 CI 后回帖复核：

---

### 一、必修清单（按优先级）

1. **`fence()` 兜底崩溃与安全告警绕过（`src/sate/tree.py`、`src/sate/improve.py`、`src/package.py`、`src/system.py`）**
   * `src/package.py` 的 `_load()` 捕获 `UnicodeDecodeError` / `OSError` 并转为 `PackageError`；`improve.py` 的 `build_change()` 在 `assemble()` / `load()` 处确保非合法文件不会以未捕获异常炸穿流程（如非法 UTF-8 字节、或把 `tooluse.yaml` 删掉并建成目录）。
   * 读包失败时不得在未过围栏前执行 `bind()`；若改动同时触及受保护文件（如 `memory.yaml` / 非出错代理）并夹带坏 YAML 或杂文件，应走受保护拒绝 / `freeze` 而非静默跳过。
   * 补齐围栏盲区：禁止改写出错代理独用但参与其自身评判的 `tools/` 脚本；禁止改动目标目录下的子包定义；禁止改动被其他代理或评判读取的 `memory.yaml` 源条目（防止借未保护共享条目影响评判/校准）。
   * 统一 `error` 缺少代理名（缺 `"agent"` 键、`None` 或 `""`）时的行为：`System.fix()` 不得抛 `KeyError`，且不要出现 `System.fix()` 回退到 `self.entry` 派单、传给 `fence()` 却是 `None` 导致入口代理也改不了的口径割裂。

2. **`bind()` 写回防 `<<` 合并键串改与块式标量破坏（`src/sate/tree.py`）**
   * 拒绝 YAML `<<` merge key（或在写回后重读展开后的有效工具定义，断言**只有目标 `tools/` 条目的 `sha256` 发生变化**、其余条目有效值完全不变，并重跑一次围栏）。
   * 处理块式标量 `sha256`（节点范围含末尾换行）时避免写坏后续键。

3. **委派协议补齐停机检查与预算重置（`src/sate/improve.py`、`src/system.py`）**
   * `Improve.run()` 与 `System.fix()` 调 builder 前补上 `hurm.human.check_stop(...)` 并补齐 `tool-calls` 记录（不再绕开停机与调用日志）。
   * `System.fix()` 的 builder 分支包上 `with runtime.budget.reset():`（与 Evolver 分支走 `self.run()` 对齐，避免扣在上一任务的残留账本上）。

4. **新工具调用归因收真 + `final_check` 复核（`src/hurm/runtime.py`、`src/interface.py`、`src/sate/improve.py`）**
   * `called` 必须区分脚本退出码：脚本非零退出（`exit != 0`）不得计入“成功调用新工具”。
   * `adopt_tree()` 跑 `final_check()` 时同样复核本次带入的工具确实成功调用过。
   * 对 `tooluse.yaml` 的 `argv` 绕过实际脚本的问题：若能顺手在契约/试跑处校验 `argv` 确实执行目标脚本更好；若暂不改契约执行器，请确保在文档弱点中保留清晰说明。

5. **批准基线覆盖用例内容与子系统用例（`src/sate/tree.py`、`src/sate/improve.py`）**
   * `tree.baseline()` 不仅记录根系统 `case_ids`，改为记录根系统及所有子系统的状态用例内容摘要（防同 ID 状态用例内容被改或子系统新增状态用例后旧批准仍通过）。
   * `via: pull_request` 路径写入新分支副本前核对该副本基线。

6. **文档与文件头同步清理**
   * `CHANGELOG.md`：删改同 `[Unreleased]` 区块下方过时的 `a folder of YAML files and nothing else` 及旧版工具/检查列表，消除与顶部的自相矛盾。
   * `projects/tool-builder/system.yaml`：将 `the agents' files` 更新为仅出错的非 evaluator 代理，并同步弱点清单。
   * `src/sate/improve.py`、`src/sate/tree.py` 文件头与 `README.md`（`--fix` 段落）：补齐 `cases.yaml`、仅改出错代理/禁改 evaluator、新工具成功调用要求与未保护记忆条目边界。

---

### 二、回归测试要求

为上面第 1–5 项各补一条失败先行的回归测试（覆盖：非法 UTF-8 / `tooluse.yaml` 目录占位不崩溃、坏 YAML 夹带受保护改动不跳过 `freeze`、`<<` merge key 拒绝、`human.stop` 拦截 builder、`System.fix()` 独立预算重置、脚本非零退出不算成功调用、`final_check` 复核调用、同 ID 状态用例内容变化触发 `stale`）。

---

### 三、交付方式

* 在本 PR 推新提交，回帖给出最新 SHA、6 组逐项处理结果、本地全量 `pytest` / `break_the_code.py` / `check_sate.py` / `check_docs.py` 结果及双平台 CI 绿灯链接。
* 推完后**暂不自合并**，等复核确认后合入 `claude/phase3-case1`。

## [b234] 2026-12-18T01:04:15Z description by owner, in #234 "[codex] 第三次复核 #228：空壳对照、锁与回滚、白名单围栏、条目比对"

base: claude/phase3-tool-builder
mode: answer

第三次复核草稿 PR #228，针对提交 `f665cd1`（“A tool has to be what the task passed by; an adoption is one write or none”）。只读不改，结论直接回在本帖，不开 PR。你的工作副本就是这条分支现在的文件，没有 `.git`。回复里不要写任何绝对路径（连举例也不要），否则回复会被扣下。

每一条请给出：**已修 / 部分修 / 没修 / 修出了新问题**，并指出依据在哪个文件的哪个函数或哪条测试。以代码为准，不以本帖的说法为准。最后给一句总的结论：现在能不能合进 `claude/phase3-case1`；如果不能，只列“必须修”的条目，每条配一个具体的失败情形（输入是什么、错在哪一步）。

## 你上一轮（#233）指出的问题，作者的处理

1. **`build_change` 里未捕获的异常**（非法字节、`tooluse.yaml` 变成目录）→ `src/package.py` 的 `_load` 把读不成文本的文件转成 `PackageError`；`src/sate/improve.py` 的 `build_change` 在组装和加载处捕获 `(PackageError, OSError, ValueError)`。测试：`tests/test_tree.py` 的 `test_what_a_builder_leaves_that_is_no_text_ends_the_try_and_not_the_run`（三种）、`test_a_tree_that_cannot_be_put_together_ends_the_try_and_not_the_run`。
2. **围栏读不成包就放行** → `src/sate/tree.py` 的 `fence`：读不成或形状不对一律给出拒绝行（于是冻结并告知人）。路径改成白名单：只许 `tools/` 下的脚本、`tooluse.yaml`、`agents/<名字>.yaml`（只许改，不许增删）；`memory.yaml` 整个不许改；目标包里嵌着的包不许动。`_tools`：别的代理、评判代理、任何检查（criteria 的 `tool:`）用到的脚本不许重写；新工具不能借用已有工具的脚本。
3. **绑定**：`bind` 拒绝合并键 `<<` 和块式摘要。
4. **停机与日志**：`build_change` 在计费前调 `hurm.human.check_stop`；`Improve.run` 经 `_asked` 记一条工具调用；`src/system.py` 的 `fix()` 的造工具分支包在 `runtime.budget.reset(None)` 里。
5. **“调用过”的含义**：`src/records.py` 的 `ToolCall.exit`，`src/interface.py` 写入，`src/hurm/runtime.py` 的 `run_cases` 里退出码非零的不算；`adopt_tree` 在终检后再核一次。
6. **归因**（上一轮说“以后再做”，这次做了）：`tree.emptied` 把本次带来的每个工具的脚本换成不说话、正常退出的空命令，`build_change` 用它把失败的任务再跑一遍，仍然通过就判 `no_gain`。测试：`test_a_tool_whose_answer_is_not_used_fixed_nothing`。
7. **基线**：`tree.baseline` 的 `cases` 现在是每个系统（含子系统）每条用例的内容摘要（`_cases`）。
8. **并发与半途失败**（上一轮没做，这次做了）：`tree.write_into` 在包自己的锁下写；锁内再核对一次（`made_from`、`still`），不符抛 `tree.Moved`，调用处记为过期；写到一半失败由 `_take_back` 逐文件退回。`via: pull_request` 的副本也用 `made_from` 核对。
9. **`error` 没有代理名**：`fix()` 里统一当作入口代理的。
10. **契约执行器**（`bench/case1/contract_check.py`）：输出的键必须恰好是契约列的那几个；每条用例再跑一遍“所有路径挪到一个目录下”的变体（`moved`）；作为判据运行时还核对 `tooluse.yaml` 最后一个条目与契约逐字一致（`listed`，只有三个参数模式是造工具单元写的）。契约页面 `bench/case1/merge-conflicts.md` 加了“How the tool is listed”一节。

## 请你做的

1. 上面十条逐条复核。
2. 重点再攻四处，每处请尽量给出能复现的写法：
   - **空壳对照**：`tree.emptied` 能不能被绕开——例如新工具的脚本不止一个文件、脚本再调用 `tools/` 下另一个本次新增的文件、工具条目的 `argv` 不执行 `{script}`、同名脚本被两个新工具共用；录好的回复里无条件的回复会让对照永远“仍然通过”，这在真跑（模型作答）时意味着什么。
   - **锁与回滚**：`write_into` 的锁文件位置、`flock` 的语义、`_take_back` 在自己也失败时的状态；`still` 在锁内读 `tree.baseline(hurm)` 时，另一个进程改的是状态目录里的用例而不是包文件，会不会漏。
   - **白名单围栏**：在只许三类路径的前提下，还有没有办法改变评判结果或让别的代理得到新权限（符号链接、`tools/` 下的非脚本文件、`agents/` 下文件名与代理名不一致、大小写、`tooluse.yaml` 里新工具的 `kind` 之外的键）。
   - **`listed`**：按行比对最后一个条目的做法，有没有 YAML 写法能通过比对却让加载器读到另一个启动命令（文件前部的锚点与别名、同名键、文档分隔符、行内注释、缩进）。
3. 修复有没有带来新问题：`ToolCall` 新增的 `exit` 字段对已有记录和比较的影响；`fence` 现在对任何读不成的改动都冻结并告知人，会不会让一个只是写错 YAML 的造工具单元把系统冻住而不该冻；`Moved` 继承 `PackageError` 会不会被别处宽泛的捕获吞掉。

每条发现标注：必须修 / 应该修 / 可以以后。请把“必须修”留给能造成错误采纳、越权或崩溃的问题。
