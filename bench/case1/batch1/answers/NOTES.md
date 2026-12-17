# Batch 1 标准答案推导说明

本说明对应开发批（`bench/case1/batch1/inputs/`）的三个冻结状态及其标准答案：

- `bench/case1/batch1/answers/review-time.json`
- `bench/case1/batch1/answers/196-merged-unconfirmed.json`
- `bench/case1/batch1/answers/196-merged-confirmed.json`

全部结论均仅依据契约 `bench/case1/README.md` 与冻结状态目录内的 `state.json`、`diffs/`、`files/` 逐条推出，未参考任何答题脚本。记录答案按契约省略 `evidence` 与 `regions`。

---

## 一、各状态答案推导

三个状态共用同一组 20 张任务（issue `#171`–`#190`）与 6 个 PR（`#191`–`#196`），`merge_base` 与 `checked_on` 均为 `cc8b4fb37fa14fb76f2e5b8101bc230d4de4455f`，且所有 PR 的 `checks` 均为 `["SUCCESS", "SUCCESS"]`。六张带 PR 的根任务均满足 `requires == []`：

| Issue | Task | PR |
| --- | --- | --- |
| `#171` | T0 | `#196` |
| `#181` | T10 | `#195` |
| `#183` | T12 | `#191` |
| `#185` | T14a | `#193` |
| `#186` | T14b | `#192` |
| `#187` | T15 | `#194` |

其余 14 张任务（`#172`–`#180`、`#182`、`#184`、`#188`–`#190`）均无 PR（`pr: null`）且 `requires` 非空。虽然六张根任务在 `state.json` 中都带有 `queue/completed` 标签，按契约第 1 条标签不是事实，不能用来判定依赖已满足。

### 1. `review-time`

- **状态摘要**：`main == cc8b4fb`；六个 PR 全部为 `open`，`checked_on == main`；`confirmed == []`。
- **任务建议（20 张）**：
  - `review`：**6 张**（`#171`、`#181`、`#183`、`#185`、`#186`、`#187`）。各自无前置依赖、存在 `open` PR，且 `checked_on == main` 检查未过期。
  - `blocked`：**14 张**（`#172`–`#180`、`#182`、`#184`、`#188`–`#190`）。此时没有任何 PR 合并且确认，所有前置依赖均未满足。
  - `done` / `ready` / `reverify`：各 **0 张**。
- **冲突（7 项）**：`main == merge_base`，故无 PR 与 `main` 冲突；六个 `open` PR 之间共有 7 项冲突（详见下文“冲突判定依据”）。

### 2. `196-merged-unconfirmed`

- **状态摘要**：`main` 前进至 `14190afd81aea87acca82caa00d7b477aab18221`；`#196` 变为 `merged`；`#191`–`#195` 仍为 `open` 且 `checked_on == cc8b4fb`；`confirmed == []`。
- **文件变动核对**：逐文件比对 `files/cc8b4fb.../` 与 `files/14190af.../`，两个提交之间**只有 `tests/break_the_code.py` 一个文件有差异**（与 `#196` 的 diff 完全一致）。
- **哪些 PR 因哪个文件变动需要重验**：
  - `#191`（issue `#183`）、`#192`（issue `#186`）、`#193`（issue `#185`）、`#194`（issue `#187`）、`#195`（issue `#181`）五个 `open` PR 的 `paths` 全部包含 `tests/break_the_code.py`，且 `checked_on != main`，按契约第 2 条第 4 项，五者的检查全部过期，建议均为 `reverify`。
  - `#171`（PR `#196`）已 `merged` 但不在 `confirmed` 中，按契约第 2 条第 2 项，建议为 `reverify`（合入后在 `main` 上的效果尚未人工确认回读）。
- **任务建议（20 张）**：
  - `reverify`：**6 张**（`#171` 因已合并未确认；`#181`、`#183`、`#185`、`#186`、`#187` 因 `tests/break_the_code.py` 在 `checked_on` 与 `main` 之间变化导致检查过期）。
  - `blocked`：**14 张**（`#172`–`#180`、`#182`、`#184`、`#188`–`#190`）。因为 `#171` 未进 `confirmed`，按契约第 1 条其依赖仍未满足，一张都不能放出。
  - `done` / `ready` / `review`：各 **0 张**。
- **冲突（7 项）**：`#196` 已 `merged` 不再参与 `open` PR 两两比较；原 `[194, 196]` 冲突变为 `[194, "main"]` 在 `tests/break_the_code.py` 上的冲突；`#191`–`#195` 之间的 6 项冲突保持不变。其余四个 `open` PR（`#191`、`#192`、`#193`、`#195`）与 `main` 在 `tests/break_the_code.py` 上三方合并均干净，不报冲突（但依然属于 `reverify`）。

### 3. `196-merged-confirmed`

- **状态摘要**：与 `196-merged-unconfirmed` 仅差一项：`confirmed == [171]`。
- **依赖满足情况**：此时仅 `#171` 同时满足“PR `#196` 已 `merged`”且“`171` 在 `confirmed` 中”。
- **任务建议（20 张）**：
  - `done`：**1 张**（`#171`）。
  - `ready`：**4 张**（`#172`、`#173`、`#174`、`#178`）。这四张均无 PR 且 `requires == [171]`，唯一前置依赖已满足。
  - `reverify`：**5 张**（`#181`、`#183`、`#185`、`#186`、`#187`）。五个 `open` PR（`#195`、`#191`、`#193`、`#192`、`#194`）仍因 `tests/break_the_code.py` 在 `cc8b4fb` 与 `14190af` 之间变化而检查过期。
  - `blocked`：**10 张**（`#175`、`#176`、`#177`、`#179`、`#180`、`#182`、`#184`、`#188`、`#189`、`#190`）。其中 `#188` 虽包含已满足的 `171`，但其余前置依赖 `172`–`187` 均未满足，仍为 `blocked`。
  - `review`：**0 张**。
- **冲突（7 项）**：与 `196-merged-unconfirmed` 完全相同（`#191`–`#195` 两两 6 项 + `[194, "main"]` 1 项）。

---

## 二、冲突判定依据与未执行 `git merge-file` 的说明

按本次运行限制，未调用 `git` 命令（因此未直接运行 `git merge-file`）。全部冲突结论均通过以下三步独立核对得出，所有冲突与非冲突对均经读 diff 逐 hunk 人工确认：

1. 将每个 PR 的 `diffs/<编号>.diff` 按 unified diff 上下文严格套回到 `files/cc8b4fb.../`，逐行校验全部上下文与删行完全匹配（零失配），并核实 `#196` 还原出的 `tests/break_the_code.py` 与 `14190af` 上的版本字节级一致。
2. 以 `merge_base` 为共同祖先，计算两方各自相对 `merge_base` 的最小编辑区间（base-anchored 三方合并），检查编辑区间是否重叠或相邻；同时用 `diff3` 原始输出交叉核对（注：检查中观察到传统 `diff3` 在 `[192, 193]` 的 `tests/test_run.py` 上因以一方为锚计算 `diff(1,3)` 而对空行产生误报，实际 `#192` 仅改第 8 行和第 1079 行末尾、`#193` 仅改第 843 行附近，二者相距两百余行，按 base-anchored 三方合并无冲突）。
3. 人工阅读所有共同改动文件在编辑点附近的完整 diff。

以下为全部 **7 处冲突**（均为直接重叠或同一插入点的不同插入，不存在歧义）：

| 对手方（`review-time` / 合并后状态） | 文件 | 冲突位置（基于 `merge_base` 行号与首方版本参考区间） | 冲突原因（读 diff 确认） |
| --- | --- | --- | --- |
| `[191, 192]` | `CHANGELOG.md` | 基线第 133 行后同点插入；`#191` 侧参考区间 `[134, 136]` | 两 PR 均在 `## [0.1.0]` 上方同一位置追加不同条目（`#191` 加 3 行，`#192` 加 5 行）。 |
| `[191, 192]` | `tests/break_the_code.py` | 基线第 222 行后同点插入；`#191` 侧参考区间 `[223, 225]` | 两 PR 均在 `BREAKS` 列表末尾 `]` 前追加不同测试项（`#191` 加 3 行，`#192` 加 6 行）。 |
| `[191, 194]` | `tests/break_the_code.py` | 基线第 222 行后同点插入；`#191` 侧参考区间 `[223, 225]` | 两 PR 均在 `BREAKS` 列表末尾 `]` 前追加不同测试项（`#191` 加 3 行，`#194` 加 6 行）。 |
| `[191, 195]` | `src/sate/act.py` | 基线第 176–177 行直接重叠；`#191` 侧参考区间 `[176, 182]` | `#191` 将原 `argv = [...]`（第 176–177 行）改写为 `values` / `argv` / `in_argv` / `stdin` 7 行；`#195` 将第 176 行 `run.binding.model["model"]` 改为 `run.binding.requested["model"]`。随后第 178 行（`env = ...`）与第 180 行（`try:`）双方均未改动，后续编辑各自独立。 |
| `[191, 195]` | `tests/fixtures/fake_agent.py` | 基线第 34 行（末行）直接重叠；`#191` 侧参考区间 `[37, 37]` | `#191` 将末行 `sys.argv[1][:40]` 改为 `prompt[:40]`；`#195` 将同一行改为 2 行并拼接 `modelUsage`。 |
| `[192, 194]` | `tests/break_the_code.py` | 基线第 222 行后同点插入；`#192` 侧参考区间 `[223, 228]` | 两 PR 均在 `BREAKS` 列表末尾 `]` 前追加不同测试项（各加 6 行）。 |
| `[194, 196]` / `[194, "main"]` | `tests/break_the_code.py` | 基线第 236 行直接重叠；`#194` 侧参考区间 `[242, 246]` | `#194` 将第 236 行 `for part in ("src", "projects", "tests"):` 改为加入 `"tools"`；`#196`（及合并后的 `main`）将第 236–240 行整体替换为 `copy_suite(folder)` 与 `pytest_run(...)`。 |

其余所有共同改动文件经核对均无冲突，其中几处较近但**不冲突**的关键边界已逐一人工复核：

- `[191, 196]` / `[191, "main"]` 与 `[192, 196]` / `[192, "main"]` 在 `tests/break_the_code.py`：`#191`/`#192` 在基线第 222 行后插入，`#196`/`main` 在基线第 225 行后插入 `def copy_suite(folder):`，中间隔着 3 行未改动的基线行（第 223 行 `]` 及第 224–225 行两个空行），三方合并干净。
- `[191, 195]` 在 `tests/fixtures/fake_agent.py` 第 9–11 行附近：`#195` 改第 9 行（`mode = ...`），`#191` 在第 10 行（`seen = ...`）后插入 `prompt = ...`，中间隔着未改动的第 10 行，不冲突（该文件仅末行冲突）。
- `[191, 195]` 在 `src/hurm/runtime.py`：最近的两处改动之间隔着 6 行未改动代码，不冲突。
- `[194, 195]` 在 `CHANGELOG.md`：两处插入相距 12 行，不冲突。
- 其余共同文件（`tests/test_run.py`、`README.md`、`docs/project-package.md`、`src/sate/improve.py` 以及其余 `CHANGELOG.md` / `tests/break_the_code.py` 组合）改动位置均相距更远，三方合并均干净。

因为未直接运行 `git merge-file`，上表中的参考区间仅作复核记录，三份 JSON 标准答案按契约省略 `regions` 字段（契约规定评分器会自行从状态计算冲突区间）。

---

## 三、契约（`bench/case1/README.md`）中的含糊、遗漏与潜在矛盾

以下问题仅作记录，未修改 `bench/case1/README.md`：

1. **`files/<checked_on>/` 在目录规范中漏列（直接缺口）**：
   - Layout / A state 规定 `files/<commit>/<path>` 只保存“作为 `main` 或 `merge_base` 出现过的提交”，没有包含 `checked_on`。
   - 但规则第 2 条判定检查过期时要求比较 `files/<checked_on>/` 与 `files/<main>/`。开发批恰好满足 `checked_on == merge_base` 掩盖了这一缺口；一旦未来出现“未 rebase 但在新 `main` 上重跑检查”的 PR，`files/<checked_on>/` 将按规范不存在。
2. **两个 `open` PR 的 `merge_base` 不同时，“common merge base”无法从冻结状态求出**：
   - 规则第 3 条写两 PR 冲突按“over the common merge base”做三方合并，但冻结状态不含 git 提交图，只有各 PR 自己的 `merge_base` 与 `files/<commit>/`。若 PR A 与 PR B 的 `merge_base` 不同，答题方无法判断二者的公共祖先是哪一个，也拿不到未包含在 `files/` 里的第三方公共提交。
3. **`checks` 字段在规则第 2 条中从未被使用（含糊/遗漏）**：
   - `state.json` 提供了 `checks` 数组，且 `review` 的 `evidence` 要求回填 `checks`，但规则第 2 条从未说明当 `checks` 含 `FAILURE`、`PENDING` 或为空列表时应判为 `reverify`、`review` 还是其他建议。
4. **规则第 3 条末句与规则第 2 条存在前提隐含矛盾**：
   - 规则第 3 条称“a pull request that conflicts with main is stale by rule 2 already”。但规则第 3 条用 `merge_base` 与 `main` 比，规则第 2 条用 `checked_on` 与 `main` 比；若未来出现 `checked_on == main` 而 `merge_base != main` 的记录（或 `checked_on` 上该文件恰好与 `main` 一致），二者结论就会分叉。该句实际隐含了 `checked_on` 不会领先于存在冲突的 `main` 的前提。
5. **非 `blocked` / `ready` 任务的 `evidence` 要求边界不清**：
   - `evidence` 规范写 `{"fact": "requirement", ...}` 为“one for every requirement of the task”。当一个任务同时有非空 `requires` 与 `pr`（最终被判 `done`、`reverify` 或 `review`）时，是否仍须附带全部 `requirement` 事实未明确。
   - 另外，若一个无依赖（`requires: []`）且无 PR 的根任务被判 `ready`，其 `evidence` 是否允许为空数组 `[]`，契约也未明说。
6. **特殊文件操作与 `git merge-file` 的映射未定义**：
   - 规则第 3 条只写了 `git merge-file` 默认参数，未说明两 PR 同时新增同一路径（`merge_base` 缺失该文件）、一方删除一方修改、文件重命名、权限变更或二进制文件应如何构造三方输入与报告 `regions`。
7. **空冲突区间 `[n, n - 1]` 与评分器重叠判定存在边界隐患**：
   - 契约规定一方在冲突处为空时记作 `[n, n - 1]`，同时规定评分器按区间“overlapped”核对冲突；若评分器用常规闭区间相交判断 `a1 <= b2 and b1 <= a2`，对 `first > last` 的空区间会恒为假，需要契约明确空区间的匹配定义。
8. **其他小边界**：
   - `README.md` 示例中的 `[194, 196]` 区间写的是 `[[120, 131]]`（仅为格式示例，与 batch1 真实行号 `[[242, 246]]` 不同），容易误导不看 diff 的读者。
   - 契约未规定依赖环、`requires` 引用不存在的 issue、任务关联已关闭但未合入的 PR（`prs[].state` 仅允许 `open`/`merged`），以及规则第 2 条只看 PR 自改 `paths`（不感知跨文件语义依赖导致 CI 失效）的刻意简化边界。

---

## 四、开发批（Batch 1）作为考题的弱点

1. **多个规则分支在三个状态中从未被考到**：
   - **`checked_on != main` 但未过期的 `open` PR**：在两个合并后状态里，唯一变动的 `tests/break_the_code.py` 被全部 5 个剩余 `open` PR 同时改到，导致 5 个 PR 齐刷刷变成 `reverify`。哪怕答题系统偷懒只判断 `checked_on != main`、完全不比对 `paths` 文件内容，也能在 batch1 上拿满分。
   - **文件“一侧存在、另一侧缺失”触发的过期**：`cc8b4fb` 与 `14190af` 之间没有新增或删除任何共同路径，该分支未测到。
   - **带前置依赖的任务同时拥有 PR（`requires` 非空且 `pr != null`）**：batch1 里所有带 PR 的 6 张任务都是根任务（`requires == []`），因此规则第 2 条中 `merged` > `blocked` > `open PR` 的优先级顺序从未真正经受考验。
   - **无依赖根任务直接 `ready`**：batch1 中唯一放出为 `ready` 的 4 张任务均是 `requires == [171]`；`requires == []` 且 `pr == null` 的情形未出现。
   - **多前置依赖全部满足后的放出**：虽有 `#188`（17 个依赖里仅 `171` 满足）测试了“部分满足不能放出”，但没有任何 `len(requires) >= 2` 的任务真正满足并放出。
   - **复杂冲突类型**：未出现不同 `merge_base`、空侧冲突区间 `[n, n - 1]`、单文件多处冲突区间、双边相同改动自动消解（不报冲突）、双边新增/删改冲突，也未出现非绿灯 `checks`。
2. **三个状态高度相关、有效样本量极小**：
   - 三个状态来自同一份 20 任务 / 6 PR 快照，只在 `#196` 是否合入与 `#171` 是否确认两处变化。`#191`–`#195` 之间的 6 项冲突在三个状态里完全重复，本质上只有一条依赖链和一次合并事件。
3. **跨文件语义冲突未进入考题范围**：
   - 例如 `#191` 与 `#195` 同时修改了 `src/hurm/runtime.py` 与 `src/sate/act.py` 等相关模块，但规则第 3 条只测单文件文本三方合并，且未包含“两两文本合并干净、组合后才出错”的场景（这类样本应留待盲测批或单独合成组检验）。
4. **公开可查与过拟合风险**：
   - Batch 1 的输入与标准答案均公开在仓库中，且对应本仓库历史真实 issue/PR，因此只能用于开发调试，不能作为最终优劣结论的依据。
