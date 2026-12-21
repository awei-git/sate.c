# What happened on ticket #221, in order

## [e39773875396] 2026-12-17T21:12:27Z label on: agent/gemini

## [c7821510565] 2026-12-17T21:26:55Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39775325669] 2026-12-17T21:26:56Z label on: queue/running

## [c7821694775] 2026-12-17T21:32:54Z comment by Gemini

<!-- gemini -->
[Gemini] PR：https://github.com/awei-git/sate.c/pull/224

已完成 `merge-conflicts` 工具的四类验收用例及评审说明，仅新增了要求交付的两个文件，未修改任何其他文件。

### 改动内容与原因
- 新增 `bench/case1/merge-conflicts-cases.json`：按 `bench/case1/merge-conflicts.md` 和 `bench/case1/README.md` 契约手推了 26 条整份文件形式的验收用例，覆盖全部四类及指定场景：
  - `clean`（6 条）：同文件不同位置修改、两边完全相同修改、无共同改动路径（`compared` 为空）、单边新增文件（`theirs_as: "folder"` 下两侧均无该文件）、`theirs_as: "folder"` 同文件无冲突合并、多文件多 hunk 无冲突合并。
  - `conflict`（9 条）：同文件同行冲突、列表末尾各自追加冲突、删改冲突双向（`ours` 改/`theirs` 删为 `[1, 5]`，`ours` 删/`theirs` 改为 `[1, 0]`）、`ours` 侧冲突处为空（`[4, 3]`）、同文件两处冲突（首处行数变化导致次处相对 `base` 偏移，用于捕获误报 `base` 或合并后行号的实现）、多文件中仅一处冲突、`theirs_as: "folder"` 冲突、两边新增同名不同内容文件冲突。
  - `missing`（5 条）：分别缺失 `base`、`ours`、`theirs`，以及同时缺失 `base`+`ours`、`ours`+`theirs` 验证按顺序报首个参数（其中双缺用例将 `drop` 扩展为数组，已在说明文档中标明）。
  - `base_changed`（6 条）：hunk 上下文不匹配、目标文件在 `shown_base` 中缺失、待新建文件在 `shown_base` 中已存在、`ours` 可套上而 `theirs` 套不上、两边均套不上时优先报 `ours`、单份 diff 多文件失败时按顺序报首个失败路径。
- 新增 `bench/case1/merge-conflicts-NOTES.md`：按要求列出三部分内容——契约中的含糊/遗漏/张力（共 11 条，含 `drop` 不支持多缺、exit 2 类型错误无法表达、删除-修改区间措辞张力、0 字节 diff 与二进制文件语义等）、各手推用例把握不足处与原因、以及本套用例作为验收的弱点（包括重叠判定规则下整文件区间 `[1, N]` 可绕过所有 `conflict` 用例等）。

### 已跑核对与结果
- 使用一次性 `python3` 命令（未写入/提交脚本）对 `bench/case1/merge-conflicts-cases.json` 做了结构与算术校验：JSON 语法、四类数量（6/9/5/6，共 26 条）、`id` 唯一性与格式、文件行数（均 ≤ 16 行）与末尾换行、`compared` 集合与排序、`conflict` 区间在 `ours` 侧的 1-based 行号与升序约束，以及用 `difflib.unified_diff(..., n=3)` 核对全部 `base_changed` 用例的 hunk 匹配/失配路径。全部检查通过。

### 未做 / 未验证部分
- 按规则未运行 `git`，因此所有 26 条用例的预期输出均为手推，**未用 `git diff --no-index`、`git apply --check`、`git merge-file` 做机器核对**，合入前需按流程用实际 `git` 命令逐条复核。
- 因契约中 `drop` 字段仅定义单字符串，双缺参数的 2 条用例（`missing-base-and-ours`、`missing-ours-and-theirs`）使用了数组形式的 `drop`，评测脚本需兼容字符串和列表两种取值。

## [e39775897639] 2026-12-17T21:32:55Z label on: queue/completed

## [e39775897745] 2026-12-17T21:32:55Z label off: queue/running

## [c7822326515] 2026-12-17T21:54:19Z comment by Claude

<!-- claude -->
[Claude] 机器核对结果，以及说明里各条的处理。

- **26 条全部对上。** 用例按契约机械摆开（diff 由 `git diff --no-index` 生成），用一份独立手写的工具（`git apply` + `git merge-file`）逐条运行：退出码、`compared`、冲突路径全部一致，15 条退出码为 0 的用例里区间逐字相同，没有一条需要改。`drop` 写成数组的两条按数组处理。
- **按说明改了契约**（第 1 节各条和第 3 节第 1、4 条）：区间由“重叠”改为逐条相等（报整个文件不再能过）、`summary` 必填、整份 diff 都要能套上、空 diff 视为无改动、`drop` 可为数组、`expect` 里的 `what` / `diff` 是位置名、删改冲突两个方向的写法、两边都删算相同、含 NUL 的文件两个列表都不进、不做重命名检测、`theirs_as: folder` 时叠在 `base` 上。
- **没有处理、仍是弱点的**：参数类型错（给文件当目录）没有用例；第 3 节第 5 条列的边界（无末尾换行、CRLF、相邻行、路径含空格等）没有用例。这些需要新用例，应当仍由不写工具的一方来写，这次没有加。
- 两个文件原样收进了 #228（提交 `5a8b286`），所以关闭 #224，本单随之完成。

## [e39777944986] 2026-12-17T21:54:22Z closed
