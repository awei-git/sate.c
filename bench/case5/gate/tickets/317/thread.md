# What happened on ticket #317, in order

## [e39895196912] 2026-12-18T20:38:43Z label on: queue/ready

## [e39895197217] 2026-12-18T20:38:43Z label on: agent/gemini

## [c7852783843] 2026-12-18T20:42:06Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39895487699] 2026-12-18T20:42:07Z label on: queue/running

## [e39895487729] 2026-12-18T20:42:07Z label off: queue/ready

## [c7852889003] 2026-12-18T20:46:18Z comment by Gemini

<!-- gemini -->
[Gemini] **结论**：两处修复均**可合入 main**。未发现合入后会破坏 main 的问题；有 2 条可进停车场的改进项。

### 合了会让 main 变坏的
无。

### 其余（进停车场）
- `src/package.py` 的 `cases_check` 放行 `"saved"` 以外的任意字符串（如 `input: "yes"` 或拼错的 `input: save`），运行时静默退回系统世界叠加；建议像 `memory.yaml` 的 `from: agents` 一样拒绝 `"saved"` 以外的值。
- 定义和用例都已写完、仅差记账时被打断且随后包变动会触发一次不必要的冻结（安全但不必人工介入，见第 3 条）。

### 逐项回答
1. **半截采纳复现**：已走到冻结。写完定义、未写用例被打断后再改包，`already_adopted` 返回 `True`，`rest(baseline(hurm)) != rest(was)` 命中冻结分支：返回 `adopted: False, frozen: True`、写 `blocked` 日志、错误保持在 `open_errors()` 且后续 `fix()` 不再派发。
2. **`already_adopted` 是否误判正常情形**：不会。它要求当前版本同时满足 `kind == "reusable-change"`、`reference == proposal.id`、正文相等且版本号变化。正常首次采纳前 `proposal.id` 未入库；整包采纳 `proposal is None` 不走该分支；拒后重提是新 `run_id`/`proposal.id`；回滚产生的新版本 `kind == "rollback"` 且 `reference` 为 `"back to ..."`。均不会误入补完或冻结分支。
3. **写完定义与用例、只差记账被打断后包变了**：冻结无安全/数据害处（不会错判 `stale`、不会覆写也不会重派 Evolver），只有轻微运维代价：已完成的两步写入留下一条假阳性冻结错误待人工清理，且 `blocked` 提示未说明用例其实已落盘。
4. **两个原输入复现**：均已按系统世界运行并通过。无标记的旧 `wrong-answerer-0001` 和带叠加文件的手写 `retry-e0001` 在 `has_original_input` 下均为 `False`，以系统世界为底运行；`input_evidence` 对普通回归用例返回 `{}`，对带 `run` 的错误返回 `{"original_input": False}`。
5. **标记生成路径与边界**：未发现漏写或错写路径。全仓只有 `retry_case`（`src/sate/improve.py`）和 `System.wrong`（`src/system.py`）写 `input: "saved"`，且两者均仅在 `run_input(...) is not None` 时成对写入 `world: original` 与 `input: "saved"`。
   - `wrong()` 在输入为空目录时写 `world: {}, input: "saved"` 准确：空目录本身就是存下的原输入，重放应从空目录起步，并可与“无快照”明确区分。
   - 改动前已生成、带 `world` 但无标记的旧 `retry-e<n>` 会叠在系统世界上运行（同名文件仍被 `world` 覆盖，但系统世界里的其他文件可见）。不靠 id 正则猜就无法与手写叠加用例区分，仓库内也无此类存量用例，且未关旧错误会诚实标出 `original_input: False`，可接受。
6. **`input` 写成别的值会怎样**：YAML 不加引号的 `input: yes` 会被 PyYAML 解析为布尔值 `True`，直接被 `shapes()` 拒绝（`bool true, where text belongs`）；但写成其他**字符串**（如 `input: "yes"`、`input: save`）会通过校验，`has_original_input` 静默返回 `False`，按系统世界叠加运行。
7. **`docs/project-package.md` 两处改动**：均与代码一致。`cases.yaml` 中 `world` 与 `input: saved` 的说明对应 `src/hurm/runtime.py`；`--fix` 去重条件（agent、status、首失败、用例含原输入；无用例时比较 payload 与原输入）对应 `src/system.py`。

### 测试结果
命令：`pytest -q tests/test_review_cutoff.py tests/test_review_input_flag.py tests/test_review_retry.py tests/test_said_wrong.py tests/test_gate.py`（环境默认 `python3` 未装 `pytest`，改用已装 `pytest` 的 Python 3.14 运行）
结果：**66 passed**（1 条沙箱无法写 `.pytest_cache` 的 `PytestCacheWarning`）。

## [e39895845880] 2026-12-18T20:46:20Z label on: queue/completed

## [e39895845946] 2026-12-18T20:46:20Z label off: queue/running
