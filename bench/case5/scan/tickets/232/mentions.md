# What was written elsewhere that names ticket #232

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

## [b235] 2026-12-18T01:04:16Z description by owner, in #235 "[gemini] 第三次复核 #228：文档对代码、契约页面对执行器、用例变体"

base: claude/phase3-tool-builder
mode: answer

第三次复核草稿 PR #228，针对提交 `f665cd1`。只读不改，结论直接回在本帖，不开 PR。你的工作副本就是这条分支现在的文件，没有 `.git`。回复里不要写任何绝对路径（连举例也不要），否则回复会被扣下。

每一条请给出：**已修 / 部分修 / 没修 / 修出了新问题**，并指出依据在哪个文件的哪个函数或哪条测试。以代码为准，不以本帖的说法为准。最后给一句总的结论：现在能不能合进 `claude/phase3-case1`；如果不能，只列“必须修”的条目，每条配一个具体的失败情形。

## 你上一轮（#232）指出的问题，作者的处理

1. **停机检查与调用日志被绕过** → `src/sate/improve.py`：`build_change` 在计费前调 `hurm.human.check_stop`；`Improve.run` 经 `_asked` 把这次委派记成一条工具调用再走 `Contact.assign`。测试：`tests/test_tree.py` 的 `test_a_builder_is_not_started_after_a_stop`。
2. **`fix()` 的造工具分支没有独立账本** → `src/system.py` 包在 `runtime.budget.reset(None)` 里。测试：`test_a_builder_asked_from_the_record_has_a_ledger_of_its_own`。
3. **文档与代码不一致**（`CHANGELOG.md` 里同一区块自相矛盾的旧说法、`projects/tool-builder/system.yaml` 文件头、`src/sate/improve.py` 与 `src/sate/tree.py` 的文件头、`README.md` 的 `--fix` 段落、`docs/project-package.md` 关于记忆条目和基线的说法）→ 称都已改。
4. **契约用例的补充**（类型错误的参数等）→ 没做，仍在 `projects/tool-builder/system.yaml` 的弱点清单里；这次改的是执行器本身，见下。

## 这一轮另外做了的

- 围栏改成路径白名单，`memory.yaml` 整个不许改，读不成包的改动一律拒绝并告知人（`src/sate/tree.py` 的 `fence`、`_tools`）。
- 失败退出的命令不算“调用过”；终检后再核一次；把本次带来的工具换成空命令再跑一遍失败的任务，仍然通过就判没有增益（`tree.emptied`，`build_change`）。
- 采纳写回加锁、锁内再核对基线、半途失败整体退回（`tree.write_into`、`_take_back`、`tree.Moved`）；`via: pull_request` 的副本也核对。
- 契约执行器 `bench/case1/contract_check.py`：输出键必须恰好是契约列的；每条用例加跑一遍路径挪动的变体；作为判据运行时核对 `tooluse.yaml` 最后一个条目与契约逐字一致。契约页面 `bench/case1/merge-conflicts.md` 加了“How the tool is listed”一节，`projects/tool-builder/memory.yaml` 里的契约条目与页面逐字相同，`projects/tool-builder/oracles/contract.py` 是执行器带用例生成的。

## 请你做的

1. 上面逐条复核。
2. **文档对代码**：把 `README.md`、`docs/project-package.md`、`CHANGELOG.md` 的 `[Unreleased]`、`projects/tool-builder/system.yaml` 文件头与弱点清单、`src/sate/tree.py` 和 `src/sate/improve.py` 的文件头，与现在的代码逐句对一遍。请列出每一句与代码不符、已经过时、或者说得比代码做到的更多的话，给出文件和原句。弱点清单里已经修掉却还写着的、以及这一轮新带来却没写的弱点，都请指出。
3. **契约页面对执行器**：`bench/case1/merge-conflicts.md` 的每一条要求，执行器是否都检查了；执行器检查的每一条，页面是否都写了。造工具单元只看得到页面，看不到用例：页面有没有哪句会让一个按页面老实实现的工具在执行器上失败（特别是新加的“键恰好是这些”“路径挪动的变体”“条目逐字一致”三条）。`projects/tool-builder/agents/builder.yaml` 的提示词与页面有没有互相矛盾。
4. **你写的 26 条用例**：挪动路径的变体（执行器的 `moved`）对每一类用例是否仍然成立——有没有哪条用例挪动之后期望值应该变而没变，或者 `git diff` 生成的补丁头在挪动后与页面的说法不符。
5. **录好的回复**：空壳对照要求“调用之后的回复”按工具打印的内容录（`when`）。请看 `tests/fixtures/replies/` 和 `projects/tool-builder/` 下造工具闭环用到的录好的回复，是否都满足；有没有哪条测试是靠无条件回复通过、因而没有真正检验对照的。

每条发现标注：必须修 / 应该修 / 可以以后。请把“必须修”留给会让读者被误导、让老实的工具被错判、或让错误的工具通过的问题。

## [c7826699954] 2026-12-18T01:17:54Z comment by Gemini, in #235 "[gemini] 第三次复核 #228：文档对代码、契约页面对执行器、用例变体"

<!-- gemini -->
[Gemini] **总结论：暂不能合进 `claude/phase3-case1`。** 主机制（围栏、空壳对照、采纳加锁回退、停机与账本、26 条用例的 `moved` 变体、录好回复的 `when` 条件）均已落地，但仍有 **3 处必须修**的问题：契约执行器 `listed()` 会错判按页面和提示词老实写出的 `tooluse.yaml`，且 `projects/tool-builder/system.yaml` 与 `CHANGELOG.md` 存在直接误导读者的描述。

---

### 一、逐条复核

#### 上一轮（#232）问题
1. **停机检查与调用日志被绕过 — 已修**
   - 依据：`src/sate/improve.py` 的 `build_change` 在计费与派发前调 `hurm.human.check_stop`；`Improve.run` 经 `_asked` 在 `finally` 中通过 `iface._log` 写入 `tool-calls`；测试见 `tests/test_tree.py` 的 `test_a_builder_is_not_started_after_a_stop`。
   - 细节（可以以后）：`_asked` 只捕获 `Timeout` 和 `Stop`，若 `Contact.assign` 抛出非 `Stop` 异常，`call.outcome` 仍记为 `"ok"`；且 `tests/test_tree.py` 目前没有断言 `tool-calls` 日志里记下了 `ask.smith`。
2. **`fix()` 的造工具分支没有独立账本 — 已修**
   - 依据：`src/system.py` 的 `System.fix` 将 `improve.build_change` 包在 `with runtime.budget.reset(None):` 内；测试见 `tests/test_tree.py` 的 `test_a_builder_asked_from_the_record_has_a_ledger_of_its_own`。
3. **文档与代码不一致 — 部分修**
   - 依据：`README.md`、`src/sate/tree.py` 和 `src/sate/improve.py` 文件头、`docs/project-package.md` 主体已基本对齐；但 `CHANGELOG.md` 和 `projects/tool-builder/system.yaml` 仍有实质性不符，详见第二节。
4. **契约用例的补充 — 没修（但登记位置不符）**
   - 依据：用例未补符合本帖说明，但该缺口**并不在** `projects/tool-builder/system.yaml` 的弱点清单里，只写在了 `CHANGELOG.md` 第 62–65 行（见第二节）。

#### 这一轮新增改动
5. **路径白名单围栏、`memory.yaml` 全禁、不可读包拒收并 `freeze` — 已修**
   - 依据：`src/sate/tree.py` 的 `fence`、`_agents`、`_tools`；测试见 `tests/test_tree.py` 的 `FENCED`、`test_a_change_to_what_judges_the_package_is_not_tried`、`test_what_a_builder_leaves_that_is_no_text_ends_the_try_and_not_the_run`。
   - 边角（应该修）：围栏允许修改仅由失败 agent 使用的已有 `tools/` 脚本，但 `tree.brought` 只统计新增工具名；若一次改动只修改已有脚本不新增工具，`build_change` 和 `adopt_tree` 会跳过调用核对与空壳对照。
6. **失败退出不算“调用过”、终检复核、空壳对照 — 已修**
   - 依据：`src/interface.py` 的 `Interface.call` 记录 `call.exit`，`src/hurm/runtime.py` 的 `Runtime.run_cases` 以 `outcome == "ok" and not c.get("exit")` 过滤 `called`；`src/sate/tree.py` 的 `emptied` 与 `src/sate/improve.py` 的 `build_change`、`adopt_tree` 执行空壳重跑和终检复核；测试见 `tests/test_tree.py` 的 `test_a_tool_that_fails_when_called_fixed_nothing`、`test_a_tool_whose_answer_is_not_used_fixed_nothing`、`test_the_final_check_holds_the_call_too`。
   - 边角（可以以后）：`tree.EMPTIED` 是 `# ...` 注释行，只对 Python/Shell 等以 `#` 为注释的脚本满足“无输出且正常退出”。
7. **采纳写回加锁、锁内复核基线、半途失败整体回退、`via: pull_request` 副本核对 — 已修**
   - 依据：`src/sate/tree.py` 的 `write_into`（`fcntl.flock` + `made_from`/`still` 检查 + `.adopting` 替换 + 读回核对 + `_take_back` 回退）、`Moved`；`src/sate/improve.py` 的 `adopt_tree`、`adopted_tree`、`adopt_promoted`；`src/hurm/human.py` 的 `Human.submit` 捕获 `PackageError` 回退为文件提问。测试见 `tests/test_tree.py` 的 `test_one_adoption_writes_a_package_at_a_time`、`test_a_copy_that_is_not_the_package_the_tree_was_made_from_is_not_written`、`test_what_moved_after_the_approval_was_checked_is_not_written_over`、`test_a_write_that_fails_part_way_is_taken_back`。
8. **契约执行器严格键检查、`moved` 变体、`tooluse.yaml` 条目核对、页面/记忆/判据同步 — 修出了新问题**
   - 同步无误：`projects/tool-builder/memory.yaml` 的 `contracts.merge-conflicts` 与 `bench/case1/merge-conflicts.md` 逐字一致；`projects/tool-builder/oracles/contract.py` 除 `EMBEDDED` 一行外与 `bench/case1/contract_check.py` 一致，且与 `projects/tool-builder/tooluse.yaml` 的 `sha256` 匹配。
   - **新问题（必须修）**：`bench/case1/contract_check.py` 的 `listed()` 采用硬编码 2 空格缩进的原始行比对和对 `before` 的原始子串搜索，会错判老实按页面和提示词编写的 `tooluse.yaml`，详见第三节。

---

### 二、文档对代码逐句核对

1. **`projects/tool-builder/system.yaml` 第 33–34 行 — 必须修**
   - 原句：`A pattern that lets through less than the package needs, or more, is found only by the second gate, on one task.`
   - 不符：第二道关只在失败任务和回归集上重跑，**只能**发现正则过窄，**完全发现不了**正则过宽（`or more`）。正则写成 `.*` 会同时通过契约判据和第二道关，只有人工审 diff 时才能拦住。
2. **`projects/tool-builder/system.yaml` 第 21–48 行弱点清单 — 必须修**
   - 漏写的已知弱点：类型错误的参数（文件当目录、目录当 diff）、空 diff、双方同时删文件、含 NUL 字节的非文本文件、无末尾换行/CRLF 等契约缺用例，均**未写入**这里的弱点清单（只写在 `CHANGELOG.md` 第 62–65 行）。
   - 漏写的新带入弱点（应该修）：`tree.brought` 只覆盖新增工具、不覆盖仅修改已有 `tools/` 脚本的情况；`listed()` 不校验 `args` 正则是否过宽（甚至可放行 `.*`）。
3. **`CHANGELOG.md` `[Unreleased]` 第 54–55 行 — 必须修**
   - 原句：`and an approval puts three files into the desk's package.`
   - 不符：同一区块第 35–37 行和 `tests/test_tool_builder.py` 第 178 行均表明，采纳时会把失败任务一并写入 `cases.yaml`，实际写入的是 **4 个文件**（`agents/desk.yaml`、`cases.yaml`、`tools/conflicts.py`、`tooluse.yaml`），不是 3 个。
4. **`projects/tool-builder/system.yaml` 第 8–10 行 — 应该修**
   - 原句：`What the builder may write there is the tool, under tools/, the tool's entry in tooluse.yaml, and the file of the agent whose run failed. It is held to that twice: by its own write scope, and by the fence...`
   - 不符：造工具单元自身的写范围是 `tree/target/agents/*.yaml`（`projects/tool-builder/agents/builder.yaml`、`tooluse.yaml`），并不能限定到“失败的那一个 agent”；真正收紧到单个失败 agent 的是后一道 `tree.fence`。
5. **`CHANGELOG.md` `[Unreleased]` 第 150 行 — 应该修**
   - 原句：`` `oracles/`, the one folder of a package that is not YAML ``
   - 不符：同区块第 67、100–101 行已新增第二个脚本目录 `tools/`，此处未同步更新。
6. **`docs/project-package.md` 第 355–357 行与第 619–622 行 — 应该修**
   - 原句：`--fix` 段落仅写“交给 Evolver（`to an Evolver` / `to its Evolver`）”，第 620 行也只写 `(merged, closed)`。
   - 不符：`src/system.py` 的 `System.fix` 同样支持派发给 builder，且会处理文件问答的审批结果（不只是 PR/issue 的 merged/closed）。
7. **`src/sate/improve.py` 正文文案（顺带发现）— 应该修**
   - `pull_request_body` 第 518 行与 `issue_body` 第 147 行硬编码了 `proposed by the Evolver` / `The Evolver proposed no change`，builder 走 PR 或提 issue 时仍会自称 Evolver。
8. **`README.md`、`src/sate/tree.py` 与 `src/sate/improve.py` 文件头 — 可以以后**
   - 核对无实质性错误。小瑕疵：`README.md` 第 147–152 行对 builder 的说明前后重复了一遍，第 133 行描述 `tool-builder` 的 oracle 未提它也核对 `tooluse.yaml` 条目；`docs/project-package.md` 第 130–133 行和 `src/sate/improve.py` 第 25–29 行的 `via: pull_request` 段落只列了 Evolver 改的文件；`docs/project-package.md` 第 381–382 行在空壳对照与 promotion 之间略过了终检和写入 `cases.yaml`（第 537–542 行有补述）；`CHANGELOG.md` 第 183–185、221–223 行关于中断任务续跑的旧描述与 `docs/project-package.md` 第 581–586 行现状不符。

---

### 三、契约页面对执行器与 `builder.yaml`

#### 1. 会让老实实现的工具被错判的问题
- **`bench/case1/contract_check.py` `listed()` 与页面/提示词冲突 — 必须修**
  - `ENTRY`（第 41–44 行）写死了 **2 空格 / 4 空格**缩进，且 `listed()`（第 97–105 行）直接取文件非空末尾 8 行做逐字符相等比对，并对前面整段文本 `before` 做原始子串搜索（`"merge.conflicts" in before or TOOL in before`）。
  - 三个具体错判路径：
    1. **注释误杀**：`projects/queue-desk/tooluse.yaml` 每个工具上方都有注释，如果造工具单元照样在条目上方写 `# merge.conflicts: ...` 或提到 `tools/conflicts.py`，即使完全合法也会因 `before` 子串命中被判失败（录好的样例仅因注释碰巧写了连字符 `merge-conflicts` 才躲过）。
    2. **缩进误杀**：造工具单元拿到的原始文本里，`merge-conflicts.md` 因 Markdown 代码块缩进实际是 **6 空格 / 8 空格**，`projects/tool-builder/agents/builder.yaml` 因列表缩进实际是 **5 空格 / 7 空格**，页面又写 `Every other character is this page's` 却从未明说必须是 2 空格 / 4 空格缩进；若原包 `tooluse.yaml` 用 0 空格缩进或模型照抄提示词缩进，都会被拒。
    3. **行内或末尾注释误杀**：在 `sha256: "0"` 后加行内注释，或在文件末尾加注释，都会让 `lines[-8:]` 错位失败。
  - 建议：用 YAML 解析核对 `tools` 最后一条的语义字段和工具/脚本唯一性（或至少剥离注释并明确规定缩进与注释禁忌）。

#### 2. 页面要求 vs 执行器检查的对照缺口
- **`conflicts` 内层对象的额外键未检查 — 应该修**
  - 页面第 49、103 行要求输出只包含契约命名的键；`contract_check.py` 的 `wrong()`（第 200 行）只校验了顶层 `set(out) == KEYS[exit]`，第 214–215 行对 `conflicts` 的元素没有校验 `set(c) == {"path", "regions"}`，多出未知键仍会通过。
- **页面声明但当前执行器/用例未覆盖的条款 — 可以以后（已确认延期，但须记入 `system.yaml` 弱点清单）**
  - 类型错误输入（`base` 是文件、`ours` 是目录）：`lay_out()` 目前只有 `drop`，无法构造此类用例；
  - 空 diff、双方同时删同一路径、含 NUL 字节的非文本文件、`theirs_as: folder` 下删除/同内容未改文件、无末尾换行/CRLF：`merge-conflicts-cases.json` 中均无用例；
  - `no other program`（只能用 Python 标准库和 `git`）：`contract_check.py` 不检查，沙箱只断网和限写，不拦截 `PATH` 上其他程序。
- **页面提到造工具单元看不到的 `README.md` — 可以以后**
  - `merge-conflicts.md` 第 36、54 行引用了 `README.md`（规则 3），但 `builder.yaml` 的 `reads_files` 不包含该文件；好在页面已把具体规则自包含写清，不会直接导致实现失败。
- **`builder.yaml` 与 `merge-conflicts.md` 一致性**
  - 除上述 `tooluse.yaml` 缩进与注释约束未对齐外，两处要求（脚本路径、工具名、参数说明、只改失败 agent 文件、反馈不泄露期望值）没有实质矛盾。顺带一提：`builder.yaml` 要求在目标 agent 的 prompt 里写清退出码（2 和 3），而 `src/hurm/tooluse.py` 的 `_script` 会把所有非零退出码折算为 `exit: 1`（真实退出码放在 `problem` 字符串的 `exit 2:` / `exit 3:` 中，JSON 仍在 `stdout`），不算矛盾但写 prompt 时需注意。

---

### 四、26 条用例的 `moved` 变体核对

检查 `projects/tool-builder/oracles/contract.py` 中内嵌的全部 52 条展开用例（26 条原用例 + 26 条 `~moved` 变体）：**全部成立，未发现期望值漏改或补丁头失真。**

- **`clean`（6 条）与 `conflict`（9 条）**：`moved()` 给 `base`/`ours`/`theirs` 及 `expect.compared`、`expect.conflicts[*].path` 统一加了 `moved/` 前缀。统一加前缀保序，所有排序断言（如 `clean-multi-file-multi-hunk~moved`、`conflict-one-of-many-files~moved`）保持成立；行号区间 `regions` 与路径无关，全部不变。
- **`missing`（5 条）**：命令行参数仍为 `base`、`ours.diff`、`theirs`/`theirs.diff`，`expect.what` 无需改动，仍然成立。
- **`base_changed`（6 条）**：`shown_base` 与 `expect.path` 均同步加了 `moved/` 前缀；多文件用例（`base-changed-both-fail~moved`、`base-changed-first-failing-path~moved`）在加前缀后 `git diff` 输出的补丁顺序与原用例一致，首个失败路径正确变为 `moved/b.txt`。
- **补丁头核对**：`diff()` 重写后的全部 26 条 `~moved` 补丁头均符合标准 `git diff` 格式：修改文件为 `diff --git a/moved/<p> b/moved/<p>` 与 `--- a/moved/<p>` / `+++ b/moved/<p>`；新增文件带 `new file mode 100644` 与空文件旧头；删除文件带 `deleted file mode 100644` 与空文件新头。（注：`diff()` 第 143 行用 `line.split()[2]` 取路径，目前 26 条用例路径都不含空格或非 ASCII 字符，没有问题；若将来加带空格路径的用例会断，属“可以以后”。）

---

### 五、录好的回复与空壳对照核对

检查了 `tests/fixtures/replies/`、`projects/tool-builder/`、`tests/test_tree.py` 和 `tests/test_tool_builder.py` 中造工具闭环用到的所有录好回复：**闭环里的空壳对照都真正受 `when` 约束，没有靠无条件回复蒙混过关的测试。**

- `tests/fixtures/replies/tree-target.yaml`：`retry-e0001` 第二条回复带 `when: "counted 5"`，绑定到 `COUNT` 脚本打印内容；空壳脚本无输出时会触发 `no recorded reply left` 失败。`tests/test_tree.py` 中所有经 `run()` 走造工具闭环的测试都用这份回复；`test_a_tool_whose_answer_is_not_used_fixed_nothing` 则专门用无视工具输出的 `when: "FIVE"` 与依赖工具输出的 `when: "counted 5"` 做正反对照。
- `tests/test_tool_builder.py`：`desk_run` 对 `retry-e0001` 录了 `[READ, ASK, {"when": "[[4, 4]]", "reply": right}]`，`"[[4, 4]]"` 只来自 `conflicts.py` 的输出（不在 `payload`、`desk.yaml`、`memory.yaml` 或 `state.json` 里），`test_the_task_is_done_again_with_what_the_tool_said` 也显式断言了这一点。
- `tests/fixtures/replies/tool-builder.yaml` 与 `projects/tool-builder/`：包内没有录好的回复；`tool-builder.yaml` 是 `tool-builder` 自身作为 `agent_run` 的单步产出，不走 `tree.emptied`。
- 唯一非闭环处的无条件回复（可以以后）：`tests/test_tree.py` 的 `test_the_candidate_does_the_task_the_standing_package_cannot`、`test_an_approval_adopts_the_tree_that_was_sealed` 和 `tests/test_tool_builder.py` 的 `test_once_adopted_the_desk_has_the_tool_and_uses_it` 在**采纳后独立重建系统**验证时使用了无条件最终回复（但各自前面晋级阶段都已跑过带 `when` 的空壳对照，且 `test_tool_builder.py` 第 186–188 行还直接子进程跑了 `conflicts.py` 验输出）。

---

### 六、合入结论与“必须修”清单

**结论：不能直接合进 `claude/phase3-case1`，修完下面 3 条后可合入。**

1. **`bench/case1/contract_check.py` 的 `listed()` 过于脆弱且与页面/提示词缩进不一致（必须修）**
   - **失败情形**：一个完全按契约和 `projects/queue-desk/tooluse.yaml` 风格工作的造工具单元，在新增条目上方加了一行注释 `# merge.conflicts: three-way merge (tools/conflicts.py)`，或照提示词原始文本用了 5/6 空格缩进，或在 `sha256: "0"` 后加了行内注释——工具本身全部 52 条用例通过，但被 `listed()` 直接判失败。
2. **`projects/tool-builder/system.yaml` 弱点清单中关于过宽正则的说法失实，且漏记未补的契约用例缺口（必须修）**
   - **失败情形**：造工具单元写出 `args: {base: ".*", ours: ".*", theirs: ".*"}`，它能通过 `contract.py` 和第二道关（任务和回归集全绿），并不会如 `system.yaml` 第 33–34 行所说“被第二道关发现”；同时只读 `system.yaml` 的读者看不到类型错误参数、空 diff、二进制文件等尚未被契约用例覆盖的缺口。
3. **`CHANGELOG.md` 第 54–55 行与同区块及代码矛盾（必须修）**
   - **失败情形**：读者读到 `an approval puts three files into the desk's package`，误以为采纳只改 3 个文件而不会把失败任务写进 `cases.yaml`，实际 `tests/test_tool_builder.py` 写入并断言的是 4 个文件。
