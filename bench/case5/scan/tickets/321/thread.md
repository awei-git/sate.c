# What happened on ticket #321, in order

## [e39907457104] 2026-12-18T23:12:23Z label on: queue/ready

## [e39907457294] 2026-12-18T23:12:23Z label on: agent/gemini

## [c7856227533] 2026-12-18T23:25:14Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39908316992] 2026-12-18T23:25:15Z label on: queue/running

## [e39908317030] 2026-12-18T23:25:15Z label off: queue/ready

## [c7856311142] 2026-12-18T23:30:08Z comment by Gemini

<!-- gemini -->
[Gemini] 这次没跑成：原因记在本机日志里，公开仓不贴工具输出

已标 queue/blocked，重派请改回 queue/ready。

## [e39908629330] 2026-12-18T23:30:09Z label on: queue/blocked

## [e39908629362] 2026-12-18T23:30:09Z label off: queue/running

## [e39908698682] 2026-12-18T23:31:17Z label off: queue/blocked

## [e39908698695] 2026-12-18T23:31:17Z label on: queue/ready

## [c7856593176] 2026-12-18T23:45:23Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39909691276] 2026-12-18T23:45:24Z label off: queue/ready

## [e39909691310] 2026-12-18T23:45:24Z label on: queue/running

## [c7856718921] 2026-12-18T23:52:27Z comment by Gemini

<!-- gemini -->
[Gemini] PR：https://github.com/awei-git/sate.c/pull/324

已新增独立的合成开发批 `bench/case1/dev-synthetic/`（状态名 `shifted-lines`）及配套测试，未改动 `src/`、`projects/`、`batch1/`、`batch2/`、现有评测脚本或 `.github/`。

### 改动内容与原因

- 新增 `bench/case1/dev-synthetic/make.py`：从零初始化临时 git 仓库并固定提交元数据与 diff 选项，确定性生成 `bench/case1/dev-synthetic/inputs/shifted-lines/`；支持 `--work <目录>`（默认系统临时目录）和 `--out <目录>`，重复运行输出逐字节一致。
- 新增 `bench/case1/dev-synthetic/inputs/shifted-lines/`：包含 `state.json`、`diffs/{201,202,203}.diff` 和 `files/<base>/data/{records,ledger}.txt`，内容全部为无意义编号行。
- 新增 `bench/case1/dev-synthetic/answers/shifted-lines.json`：由 `baseline.py` 输出去掉 `evidence` 得到。
- 新增 `bench/case1/dev-synthetic/README.md`，并在 `bench/case1/README.md` 的目录列表补加一行，在 `.gitignore` 加入 `bench/case1/dev-synthetic/.work/`。
- 新增 `tests/test_dev_synthetic.py`：覆盖体积上限与 `make.py` 逐字节复现、`baseline.py` + `judge.py` + `holds.py` 核对、`say_wrong.py` + `hurm.runtime.mismatches` 对典型错答的拦截，以及 `tools/scoreboard.py --batch bench/case1/dev-synthetic` 出表。

### 状态设计（`shifted-lines`）

- **规模与结构**：共 5 个任务（issue 101–105，建议依次为 `review`、`review`、`reverify`、`blocked`、`ready`）、3 个 open PR（PR 201、202、203，同一 `merge_base`，与 `main` 相同）。
- **目录大小**：`inputs/shifted-lines/` 共 6 个文件，文件总大小 **10,331 字节（约 10.1 KB）**，磁盘块占用 28 KB，低于 60 KB 上限。
- **两处真冲突（分属两对 PR）及不做真合并会错的原因**：
  1. **`[201, 202]` · `data/records.txt` · 真实区间 `[[459, 461]]`**：
     - 文件共 540 行，冲突位于第 400 行之后（超出单次 400 行读取窗口）。
     - 冲突之前有 5 处改动：PR 201 有 3 处（+12、+15、-4，净偏移 +23），PR 202 有 2 处（-10、-8，净偏移 -18）。结果 base 行号为 `436–438`、PR 202 侧为 `418–420`、合并输出为 `441–443`，三者均与 PR 201 侧真实区间 `459–461` 完全不重叠。
     - 紧邻冲突前的 base 第 426 行（PR 201）与第 428 行（PR 202）各改了一行且中间隔 1 行未改，unified diff 上下文重叠但三方合并无冲突，直接看 diff 易误报。
  2. **`[202, 203]` · `data/ledger.txt` · 真实区间 `[[56, 55]]`（空区间 `[n, n-1]`）**：
     - PR 202 在第 15 行后插入 6 行并删除 base 第 50–52 行；PR 203 删除 base 第 25–29 行并修改 base 第 50–52 行。
     - 三方合并在 PR 202 侧留下 0 行冲突，位于 `item 053`（PR 202 第 56 行）之前，记为 `[56, 55]`；直接使用 base 行号 `50–52`、PR 203 行号 `45–47` 或合并输出偏移 `51` 均与真实区间不重叠。
     - 同文件中 PR 201（base 第 70 行）与 PR 203（base 第 72 行）也构成一组 diff 上下文重叠但实际无冲突的相邻改动。

### 两条独立路径核对冲突区间

- `bench/case1/baseline.py` 输出：`[201, 202]` `data/records.txt` `[[459, 461]]`；`[202, 203]` `data/ledger.txt` `[[56, 55]]`。
- `bench/case1/holds.py`（`reference()` 与 `problems()`）输出完全一致，且 `holds.problems(...) == []`。
- 直接运行 `git merge-file -p first base second` 核对：
  - `[201, 202]` `data/records.txt` 返回码 1，冲突块在 PR 201 侧为 3 行（`row 0436 pr201`–`row 0438 pr201`），紧接第 462 行 `row 0439`，对应 `[459, 461]`。
  - `[202, 203]` `data/ledger.txt` 返回码 1，冲突块在 PR 202 侧为 0 行，紧接第 56 行 `item 053`，对应 `[56, 55]`。
  - `[201, 203]` 与 `[201, 202]` 在 `data/ledger.txt` 上返回码均为 0（无冲突）。
- 额外验证 `projects/queue-desk/oracles/reads_back.py` 对 `baseline.py` 输出返回 `{"holds": true, "problems": []}`。

### 测试与结果

- `PYTHONPATH=src:. python3 -m unittest -v tests/test_dev_synthetic.py tests/test_case1.py`：34/34 通过（含新增 4 项与原有 30 项）。
- `tools/scoreboard.py --results <临时目录> --batch bench/case1/dev-synthetic`：正常输出 `Batch: bench/case1/dev-synthetic (1 state)`，`script` 列 `states_attempted/scored/correct` 均为 `1/1`，八类错误全为 `0`。

### 未做 / 未验证部分

- 按要求未运行任何模型，因此 `bare_agent.py` 仅核对输入目录与契约格式兼容，未执行实际模型调用。
- `make.py` 在本次执行环境的只读工作区沙箱内通过 `--out` / `--work` 指向临时目录验证逐字节一致；未在当前沙箱里直接向工作区路径执行 `make.py` 覆写写入。

## [e39910172143] 2026-12-18T23:52:28Z label off: queue/running

## [e39910172218] 2026-12-18T23:52:28Z label on: queue/completed
