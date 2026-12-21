# What happened on ticket #306, in order

## [e39889143926] 2026-12-18T19:28:10Z label on: queue/ready

## [e39889144221] 2026-12-18T19:28:10Z label on: agent/gemini

## [c7851273467] 2026-12-18T19:34:56Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39889775327] 2026-12-18T19:34:57Z label off: queue/ready

## [e39889775448] 2026-12-18T19:34:57Z label on: queue/running

## [c7851477728] 2026-12-18T19:43:47Z comment by Gemini

<!-- gemini -->
[Gemini] **总结论：发现 1 处让 `main` 现在就是坏的（需要立刻修），5 项其余问题（进停车场）。测试通过（`304 passed, 2 subtests passed`；环境默认 `python3` 未装 `pytest`，使用 PATH 上的 `pytest` 执行）。**

---

### 五处逐项审查

1. **`src/sate/improve.py` 的 `_adopt_promoted` / `baseline()` 及 `tests/test_gate.py`**
   - **结论**：存在 1 处**需要立刻修**的漏用例/不冻结缺陷；`baseline()` 的 `TREE` 键与 `tree.baseline` **不会互相打架**；`CutOff(BaseException)` 测试只覆盖了进程终止，未覆盖用例存储抛 `OSError` 的路径。
   - **文件与行**：
     - **漏用例且不冻结（坏的）**：`src/sate/improve.py:638-669, 695-712`、`src/system.py:137-143`。单条定义写入内存（`v2`）后、写入用例前被打断，若期间包内任一无关文件（如 `system.yaml` 注释或 `cases.yaml` 新增同 id 用例）或另一条定义发生变化，`already_adopted` 因 `rest(now) != rest(was)` 返回 `False`，随后落入 `653` 行判为 `stale` 并结算该批准：既不补写用例、也不冻结告警，且 `v2` 仍留在内存中生效，`System.fix` 接着会在 `v2` 上重跑 Evolver。
     - **`OSError` 与 `CutOff` 模拟**：`src/sate/improve.py:600-606, 679-682`、`tests/test_gate.py:430-506`。`add_case` 真抛 `OSError` 时会被 `adopt_promoted` 接住并结算冻结（文案还误称未写入包，实际定义已落内存），下次 `fix()` 不会补完；`CutOff(BaseException)` 仅测到了进程被强杀未写 `record_fix` 的情形，与测试注释声称的“用例存储失败后由下次批准补完”存在落差。
     - **`baseline()` 与 `tree.baseline`**：`src/sate/improve.py:539, 546-559, 636, 653-661, 708`、`src/sate/tree.py:128, 212-224`。两条路径严格按 `whole = kept.get("kind") == "tree"` 分流，`moved` 格式化在 `660-661` 行也兼容了字符串类型的 `TREE` 键，不打架。

2. **`src/sate/act.py` 的 `parse_reply` 和 `_steps`**
   - **结论**：正常协议回复正文里的 `<invoke>` **不会**误判；仅在模型已违背协议（回复中无 `call`/`artifact`/`blocker` JSON）且正文写了 `<invoke name="...">` 示例时才会误当成调用。“告诉一次”**不会被绕过预算上限**，但会在上限内多花调用。
   - **文件与行**：
     - `src/sate/act.py:62-63, 87-89`：协议 JSON 优先于 `INVOKE.search(text)`；但非协议纯文本中若带 `<invoke name="...">` 示例，会直接解析为工具调用（白名单内工具会被真实执行且 `v.strip()` 会裁去首尾空白；非白名单名会直接触发 I-10 `Blocked` 终止运行，而不是走“告诉一次”）。
     - `src/sate/act.py:145-160, 171-173`、`src/hurm/runtime.py:249-265`：每次重试都在 `max_steps` 循环内，且经过 `check_stop`、`budget.covered("money_usd")`、`charge("model_calls", 1)` 和 `charge("money_usd", cost)`，无法突破硬上限。不过 `159` 行在任何合法协议调用（含随后触发 `BadCall` 的调用）后都会重置 `said = False`，允许交替出错消耗更多步数直到上限。

3. **`src/sate/tree.py` 的 `fence`、`_agents`、`_in_force`**
   - **结论**：未发现受保护内容可经整包路径绕过；正常已采纳定义不会因此丢失。
   - **文件与行**：
     - `src/sate/tree.py:186-188, 279-305, 307-360`：`memory.yaml`/`human.yaml`/`cases.yaml`/`oracles/`/子包均被 `281-290` 行路径围栏拒绝；其他 agent 与 evaluator 被 `314-317` 行拒绝；`prompts` 列入 `protected` 时，`_in_force` 在 `188` 行跳过写回、`fence` 在 `296-298` 行计算 `prompts_protected`、`_agents` 在 `322-323` 行拒绝 `act.prompt` 任何变动。
     - `src/sate/tree.py:190-202`、`src/hurm/memory.py:91-111`：只要磁盘定义仍等于最后一次 `by == "package"` 版本（`int(version[1:])` 数值排序），已采纳定义仍会写入候选；仅当磁盘值被人工/外部改动或来源新加入 `protected` 时才保留磁盘值。

4. **`.github/workflows/check.yml`、`check-macos.yml` 和 `ci-alert.yml`**
   - **结论**：`ci-alert.yml` 对 `check`（Linux）在 `main` 变红开帖、变绿关帖**仍正常**，但**不再覆盖**拆分出去的 `check-macos`；配置的非 PR 触发方式下破坏测试**都会跑**。
   - **文件与行**：
     - `.github/workflows/ci-alert.yml:5-8, 16`、`.github/scripts/ci-alert.sh:15-30`、`check.yml:1`、`check-macos.yml:1`：`ci-alert` 只监听 `workflows: [check]`，`check` 仍会在 `push`/`schedule`/`workflow_dispatch` 完成后触发开/关帖；`check-macos` 若在 `main` 上真失败不会开告警帖。
     - `.github/workflows/check.yml:9-18, 43-45`：`if: github.event_name != 'pull_request'` 在 `push`（main）、`schedule`（周一）、`workflow_dispatch` 三种触发下均为真，破坏测试都会执行；仅 `pull_request` 跳过（符合预期）。

5. **`bench/case1/batch1/sonnet/README.md` 与 `README.md`（“在模型上跑到哪一步”）**
   - **结论**：**没有把没做到的说成做到的**（两处均明确写了闭环未端到端自动运行、由本地脚本拼装、超预算不记错误）；表格主数据与 `scoreboard.py` 核对一致（四舍五入），但 `sonnet/README.md` 正文有 4 处具体数字/记录在 `bench/case1/batch1/sonnet/` 目录内无文件支撑。
   - **核对结果（`python3 tools/scoreboard.py --results bench/case1/batch1/sonnet`）**：
     - 表格数一致：`states_scored` 3/3, 3/3, 3/3, 1/3, 1/3；`states_correct` 3, 3, 1, 1, 1；`conflicts_missed/false` 0/0, 0/0, 4/4, `0 (1/3 recorded)`, `0 (1/3 recorded)`；`seconds` 1.06/432/197.4/809.7/604（表取整 1/432/197/810/604）；`usd` 0/1.37786/0.646304/5.4626/3.18566（表取两位 0/1.38/0.65/5.46/3.19）；`human_minutes`/`hand_changed_lines` 全 0。
     - 独立校验 `bench/case1/batch1/sonnet/built/conflicts.py`：通过 `projects/tool-builder/oracles/contract.py` 全部 80 条内置用例（`holds: True`），且与 `tests/fixtures/tools/conflicts.py` 不同；`bare-agent-shell` 3 份 `commands.json` 均无联网命令，2 个失败状态确实仅行号区间错误。
     - 无文件支撑处：`bench/case1/batch1/sonnet/README.md:42, 44-45` 的“调用新工具 15 次 / 7 次”（`satec-v1/*/run.json` 只有总 `tool_calls` 17 和 31，无分工具记录）；`46-47` 行的“2 次尝试、`0.34 USD`、交给被预算拦停的 `satec-v0`”（`built/builder.json:6` 为 `"cost": null`，且无 attempts 与输入来源字段，仅 `149.0` 秒有据）；`54-55` 行的“一天内 3 次改用原生工具调用”；`3-4` 行全列由 `sandbox-exec` 约束仅在 `bare-agent*` 的 `run.json` 有 `held_by: "seatbelt"` 字段。`README.md:133, 171-172, 188-197` 均与 `sonnet/` 及 `trial/` 实存文件一致。

---

### 让 `main` 现在就是坏的（需要立刻修）

1. **`src/sate/improve.py:638-669, 695-712`：定义已落内存、用例未写时被打断，若期间包文件或另一条定义变化，`_adopt_promoted` 误判 `stale` 导致用例丢失且不冻结。**
   - **最小复现片段**（复用 `tests/test_gate.py` 的 `pending_writer_fix`、`approving`、`CutOff`）：
   ```python
   def test_cut_off_adoption_then_package_edit_leaves_v2_without_case_unfrozen(tmp_path, monkeypatch):
       desk, state, original = pending_writer_fix(tmp_path)
       system = approving(desk, state)
       monkeypatch.setattr(system.hurm.runtime, "add_case", lambda *a, **kw: (_ for _ in ()).throw(CutOff("killed")))
       with pytest.raises(CutOff):
           system.fix()
       monkeypatch.undo()
       (desk / "system.yaml").write_text((desk / "system.yaml").read_text() + "# note\n")
       again = approving(desk, state)
       decisions = again.fix()
       h = again.hurm
       assert h.memory.versions("prompts")["writer"] == "v2"           # 新定义已在内存生效
       assert original["id"] not in h.runtime.case_ids()               # 用例漏掉
       assert decisions[0].get("stale") is True and not decisions[0].get("frozen")  # 被按 stale 结算，未冻结
   ```
   - 修复方向：当 `made.get("reference") == proposal.id` 且当前版本仍由该 proposal 写入时，即使 `rest(now) != rest(was)` 也不应按普通 `stale` 结算放行，而应冻结告警（或由人工处理半采纳状态）。

---

### 其余（停车场）

- `src/sate/improve.py:600-606, 679-682` / `tests/test_gate.py:430-506`：`add_case` 抛 `OSError` 会被 `adopt_promoted` 冻结并结算（且冻结文案误称未写入包），`CutOff` 未测到用例存储 I/O 失败的恢复路径。
- `src/sate/improve.py:636-653`：整包采纳在 `tree.write_into` 完成后、`record_fix` 写入前被进程强杀时跳过 `already_adopted`，下次 `fix` 会判 `stale` 并在已更新的包上重开错误（用例已随 `cases.yaml` 写盘）。
- `src/sate/act.py:87-89, 150-160`：非协议回复正文里的 `<invoke name="...">` 示例会被当成调用（白名单内会执行且参数被 `strip()`，白名单外直接触发 I-10 `Blocked`）；且 `BadCall` 会重置 `said = False` 允许在预算内反复交替出错。
- `.github/workflows/ci-alert.yml:6` / `check-macos.yml:1`：`ci-alert` 只监听 `check`，`check-macos` 在 `main` 真红时无告警帖。
- `bench/case1/batch1/sonnet/README.md:3-4, 15-16, 42-48, 54-55`：4 处细节缺少目录内原始记录支撑（尤其是 `0.34 USD` 对应 `built/builder.json:6` 的 `"cost": null`），且表格 `conflicts_*` 省略了 `(1/3 recorded)`。

---

### 测试结果

- 命令：`pytest -q tests/test_gate.py tests/test_run.py tests/test_tree.py tests/test_review_tree.py tests/test_case1.py`（环境默认 `python3` 未安装 `pytest`，改用 PATH 上的 `pytest`）
- 结果：**`304 passed, 2 subtests passed`**（1 条沙箱 `.pytest_cache` 只读目录警告，无失败）。

## [e39890567740] 2026-12-18T19:43:48Z label off: queue/running

## [e39890567978] 2026-12-18T19:43:48Z label on: queue/completed
